"""Layer 1: offline spelling correction by sound and edit distance."""
import difflib
import math
import re

import jellyfish
from metaphone import doublemetaphone
from symspellpy import Verbosity

SHORTHAND = frozenset("""
plz pls thx tnx ty btw brb lol omg idk imo asap msg pic vid info bro sis dm
gud gn gm ok okay hmm hmmm ya yah yep nope gonna wanna gotta kinda lemme
goin nite cya thru coz cuz enuf
""".split())

# Newer words the frequency dictionary does not have, and contractions typed
# without the apostrophe (grammar, so Layer 2's job).
NOT_MISSPELLINGS = frozenset("""
selfie emoji wifi whatsapp youtube facebook instagram gmail google online offline
dont cant wont isnt didnt doesnt im ive youre thats
""".split())

# Frequent Roman Urdu words that are not English words.
ROMAN_URDU = frozenset("""
aap abhi accha acha agar aik apna apni bhai bhe bhi bohat bahut chahiye chalo dekho
diya gaya gayi han haan hain hai hamain hoga hogi hota hoti hua hui jaisay jaise jab
kab kaha kahan kaisay kaise kal kam karain karein karna karo karun karoon kay kiya
kuch kya kyun laykin lekin liye mainay mera meri mujhe nahi nahin paas pehlay pehle
phir raha rahay rahe rahi sab sahi saath shukriya sirf tha thay theek thi tum tumhara
waghera wala wali woh wohi yaar yahan yeh zaroor zyada kia hun hoon
""".split())

PHONETIC_MIN_LENGTH = 4
PHONETIC_MIN_SIMILARITY = 0.4
FREQUENCY_WEIGHT = 0.1  # per factor of ten, against similarity on a 0-1 scale
# Rare dictionary words are more likely a wrong guess than what was meant, and a
# capitalised word starting a sentence may be a name, so it needs a commoner one.
MIN_COUNT = 1_000_000
NAME_MIN_COUNT = 5_000_000
CLEAR_WINNER_RATIO = 10


def protected_words(custom_map, extra_lines=()):
    """Every word the user put in the custom dictionary, lower-cased."""
    entries = list(custom_map) + list(custom_map.values()) + list(extra_lines)
    return {word for entry in entries for word in re.findall(r"[^\W\d_]+", entry.lower())}


def _sound_keys(word):
    keys = {key for key in doublemetaphone(word) if key}
    return keys or {jellyfish.soundex(word)}


def _similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def _closeness(a, b):
    """1 for equal words; a swapped pair of letters counts as one edit."""
    return 1 - jellyfish.damerau_levenshtein_distance(a, b) / max(len(a), len(b))


def _looks_roman_urdu(line):
    words = re.findall(r"[a-z]+", line.lower())
    hits = sum(word in ROMAN_URDU for word in words)
    return hits >= 2 or (hits == 1 and len(words) <= 3)


class SpellCorrector:
    def __init__(self, sym_spell):
        self.sym_spell = sym_spell
        self.index = {}
        for word in list(sym_spell.words):  # may grow while we read
            if word.isalpha():
                for key in _sound_keys(word):
                    self.index.setdefault(key, []).append(word)

    def correct(self, text, protected):
        return "".join(line if _looks_roman_urdu(line) else self._correct_line(line, protected)
                       for line in text.splitlines(keepends=True))

    def _correct_line(self, line, protected):
        def replace(match):
            chunk = match.group()
            start, core, end = re.match(r"^(\W*)(.*?)(\W*)$", chunk, re.DOTALL).groups()
            # Anything but plain letters inside: address, number, code, contraction.
            if not core.isalpha():
                return chunk
            before = line[:match.start()].rstrip(" \t\"'(")
            sentence_start = not before or before[-1] in ".!?"
            return start + self._correct_word(core, protected, sentence_start) + end

        return re.sub(r"\S+", replace, line)

    def _correct_word(self, word, protected, sentence_start):
        lower = word.lower()
        capitalised = word[0].isupper() and word[1:].islower()
        if (len(word) < 3
                or lower in protected or lower in SHORTHAND or lower in ROMAN_URDU
                or lower in NOT_MISSPELLINGS
                or lower in self.sym_spell.words
                or not (word.islower() or word.isupper() or capitalised)
                or (capitalised and not sentence_start)):
            return word
        best = self._best_match(lower)
        minimum = NAME_MIN_COUNT if capitalised else MIN_COUNT
        if best is None or self.sym_spell.words.get(best, 0) < minimum:
            return word
        if word.isupper():
            return best.upper()
        return best.capitalize() if capitalised else best

    def _best_match(self, word):
        keys = _sound_keys(word)
        near = [s for s in self.sym_spell.lookup(word, Verbosity.ALL, max_edit_distance=2)
                if s.term.isalpha()]

        # 1. Words that sound the same: close in spelling, or, for longer words,
        # spelled quite differently ("nolij"). Likeness and how common it is decide.
        sounding = {s.term for s in near if keys & _sound_keys(s.term)}
        if len(word) >= PHONETIC_MIN_LENGTH:
            sounding.update(w for key in keys for w in self.index.get(key, ())
                            if _similarity(word, w) >= PHONETIC_MIN_SIMILARITY)
        if sounding:
            return max(sounding, key=lambda w: (
                _closeness(word, w)
                + FREQUENCY_WEIGHT * math.log10(self.sym_spell.words[w])))

        # 2. One letter off, and one candidate is far more common than the rest.
        one_off = sorted((s for s in near if s.distance == 1), key=lambda s: -s.count)
        if one_off and (len(one_off) == 1
                        or one_off[0].count >= CLEAR_WINNER_RATIO * one_off[1].count):
            return one_off[0].term
        return None
