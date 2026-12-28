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
goin nite tonite cya thru coz cuz enuf
u r ur abt idc tbh lmao rofl srsly wtf ppl hru sry hii ttyl smh ngl fyi irl jk np ofc tmrw
""".split())

# Newer words the frequency dictionary does not have, and contractions typed
# without the apostrophe (grammar, so Layer 2's job).
NOT_MISSPELLINGS = frozenset("""
selfie emoji wifi whatsapp youtube facebook instagram gmail google online offline
namaz roza zakat hajj umrah dua quran ramzan iftar sehri jumma azaan biryani roti daal
dont cant wont isnt didnt doesnt im ive youre thats
wasnt werent arent hasnt havent hadnt couldnt shouldnt wouldnt youll theyll youve theyre
hes shes whats heres theres lets aint
""".split())

# Frequent Roman Urdu words that are not English words.
ROMAN_URDU = frozenset("""
aao aaye aap abhi accha acha agar aik alaikum apna apni apne assalam baad baje bata batao
bhai bhe bhi bohat bahut chahiye chalo dekho diya dono eid gaya gaye gayi ghar han haan hain
hai hamain ho hoga hogi hota hoti hua hui hun hoon hu inshallah jaa jaisay jaise jab jaldi
jao ka kab kaha kahan kaisay kaise kal karain karein karna karo karun karoon kar kay ke kha
khana ki kia kitna kitnay kitne kiya ko koi kuch kya kyun laykin lekin liya liye mainay
mashallah mera meri milte mubarak mujhe nahi nahin ne paas paani pehlay pehle phir raha
rahay rahe rahi sab sahi salam saath se shukriya sirf tha thay theek thi tum tumhara
jaana jana kidher kidhar mjhe nai pta kaam karta karte karti krna pary parhna
waghera walaikum wala wali woh wohi yaar yahan yeh zaroor zyada
""".split())

# Used only for text the user selected. Chat spellings and slips whose meaning is
# clear but which are real words, too short, or too far from the right word to guess.
SELECTED_FIXES = dict(pair.split(":") for pair in """
plz:please pls:please thx:thanks tnx:thanks ty:thanks u:you ur:your r:are gud:good gd:good nite:night
tonite:tonight goin:going thru:through coz:because cuz:because bcoz:because enuf:enough abt:about
tmrw:tomorrow msg:message gn:night
thay:they tha:the thi:this nd:and fo:of si:is wsa:was hve:have wrk:work wnt:want wat:what thik:think
wth:with fone:phone foto:photo wether:whether calender:calendar pleas:please mobil:mobile fourty:forty
finaly:finally collegue:colleague buetiful:beautiful rember:remember thanx:thanks rong:wrong
abl:able wensday:wednesday lisen:listen
dont:don't cant:can't wont:won't isnt:isn't didnt:didn't doesnt:doesn't im:I'm ive:I've youre:you're
thats:that's wasnt:wasn't werent:weren't arent:aren't hasnt:hasn't havent:haven't hadnt:hadn't
couldnt:couldn't shouldnt:shouldn't wouldnt:wouldn't youll:you'll theyll:they'll youve:you've
theyre:they're hes:he's shes:she's whats:what's heres:here's theres:there's aint:ain't
""".split())

PHONETIC_MIN_LENGTH = 4
PHONETIC_MIN_SIMILARITY = 0.4
FREQUENCY_WEIGHT = 0.1  # per factor of ten, against similarity on a 0-1 scale
# Rare dictionary words are more likely a wrong guess than what was meant, and a
# capitalised word starting a sentence may be a name, so it needs a commoner one.
MIN_COUNT = 1_000_000
NAME_MIN_COUNT = 5_000_000
# A sound match spelled quite differently must be this much longer than what was
# typed (silent letters, as in "nolij"). Without this, names turn into other words.
DISTANT_EXTRA_LETTERS = 2
ACRONYM_MAX_LENGTH = 5
USER_WORD_COUNT = 999_999
CLEAR_WINNER_RATIO = 10
# For selected text: a rarer word is acceptable, and sounding alike counts for much but not everything.
SELECTED_MIN_COUNT = 100_000
SAME_SOUND_BONUS = 0.3
# Next to Roman Urdu an unknown word is probably Urdu too, so only near-certain fixes.
# 0.83 is one slip in six letters; it also guards capitalised words, often names.
CERTAIN_CLOSENESS = 0.83


def read_entries(path):
    """The non-empty lines of a file the user edits in Notepad, in any encoding it saves."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return []
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("mbcs", errors="replace")  # Notepad's "ANSI"
    return [line.strip() for line in text.splitlines() if line.strip()]


def protected_words(custom_map, extra_lines=()):
    """Every word the user put in the custom dictionary, lower-cased."""
    entries = list(custom_map) + list(custom_map.values()) + list(extra_lines)
    return {word for entry in entries for word in re.findall(r"[^\W\d_]+", entry.lower())}


def add_user_word(sym_spell, word):
    """Make a custom-dictionary word known. Safe to call on every reload."""
    missing = USER_WORD_COUNT - sym_spell.words.get(word, 0)
    if missing > 0:
        sym_spell.create_dictionary_entry(word, missing)


def _sound_keys(word):
    keys = {key for key in doublemetaphone(word) if key}
    return keys or {jellyfish.soundex(word)}


def _similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def _closeness(a, b):
    """1 for equal words; a swapped pair of letters counts as one edit."""
    return 1 - jellyfish.damerau_levenshtein_distance(a, b) / max(len(a), len(b))


def _match_case(word, best):
    if word.isupper() and len(word) > 1:
        return best.upper()
    return best[0].upper() + best[1:] if word[0].isupper() else best


def looks_roman_urdu(line):
    words = re.findall(r"[a-z]+", line.lower())
    hits = sum(word in ROMAN_URDU for word in words)
    return hits > 0  # these are not English words, so one is evidence enough


class SpellCorrector:
    def __init__(self, sym_spell):
        self.sym_spell = sym_spell
        self.index = {}
        for word in list(sym_spell.words):  # may grow while we read
            if word.isalpha():
                for key in _sound_keys(word):
                    self.index.setdefault(key, []).append(word)

    def correct(self, text, protected, selected=False):
        """selected: the user picked this text out, so be less cautious, most of all
        when it is a single word."""
        if selected and len(text.split()) == 1:
            return self._replace_words(text, lambda word, start: self._correct_selected_word(word, protected))
        lines = []
        for line in text.splitlines(keepends=True):
            urdu = looks_roman_urdu(line)
            if selected:
                line = self._replace_words(
                    line, lambda word, start: self._correct_word_in_selection(word, protected, urdu))
            elif not urdu:
                line = self._replace_words(
                    line, lambda word, start: self._correct_word(word, protected, start))
            lines.append(line)
        return "".join(lines)

    def _replace_words(self, line, fix):
        """Apply fix(word, starts_sentence) to every plain word."""
        def replace(match):
            chunk = match.group()
            start, core, end = re.match(r"^(\W*)(.*?)(\W*)$", chunk, re.DOTALL).groups()
            # Anything but plain letters inside: address, number, code, contraction.
            if not core.isalpha():
                return chunk
            before = line[:match.start()].rstrip(" \t\"'(")
            sentence_start = not before or before[-1] in ".!?"
            return start + fix(core, sentence_start) + end

        return re.sub(r"\S+", replace, line)

    def _correct_word(self, word, protected, sentence_start):
        lower = word.lower()
        capitalised = word[0].isupper() and word[1:].islower()
        if (len(word) < 3
                or lower in protected or lower in SHORTHAND or lower in ROMAN_URDU
                or lower in NOT_MISSPELLINGS
                or re.search(r"(.)\1\1", lower)  # "sooo", "hiii"
                or (word.isupper() and len(word) <= ACRONYM_MAX_LENGTH)
                or lower in self.sym_spell.words
                or not (word.islower() or word.isupper() or capitalised)
                or (capitalised and not sentence_start)):
            return word
        best = self._best_match(lower)
        minimum = NAME_MIN_COUNT if capitalised else MIN_COUNT
        if best is None or self.sym_spell.words.get(best, 0) < minimum:
            return word
        # A capital may mean a name: only fix swapped or doubled letters there.
        if capitalised and set(best) != set(lower):
            return word
        if word.isupper():
            return best.upper()
        return best.capitalize() if capitalised else best

    def _correct_selected_word(self, word, protected):
        """The user says this word is wrong: only a correct English word, a word of
        theirs, known shorthand or known Roman Urdu stays as it is."""
        lower = word.lower()
        if lower in protected:
            return word
        best = SELECTED_FIXES.get(lower)
        if (best is None and len(word) >= 3 and lower not in SHORTHAND and lower not in ROMAN_URDU
                and lower not in NOT_MISSPELLINGS and lower not in self.sym_spell.words):
            best = self._best_selected_match(lower)
        return _match_case(word, best) if best else word

    def _correct_word_in_selection(self, word, protected, urdu_line):
        """One word of a longer selection; the user did not point at this very word."""
        lower = word.lower()
        if (not urdu_line and word.islower() and lower in SELECTED_FIXES
                and lower not in protected and lower not in SHORTHAND and lower not in ROMAN_URDU):
            return SELECTED_FIXES[lower]
        fixed = self._correct_word(word, protected, True)
        if (urdu_line or not word.islower()) and _closeness(lower, fixed.lower()) < CERTAIN_CLOSENESS:
            return word
        return fixed

    def _best_selected_match(self, word):
        keys = _sound_keys(word)
        counts = self.sym_spell.words
        found = {s.term for s in self.sym_spell.lookup(word, Verbosity.ALL, max_edit_distance=2)
                 if s.term.isalpha()}
        if len(word) >= PHONETIC_MIN_LENGTH:
            found.update(w for key in keys for w in self.index.get(key, ())
                         if len(w) >= len(word) + DISTANT_EXTRA_LETTERS
                         and _similarity(word, w) >= PHONETIC_MIN_SIMILARITY)
        return max((w for w in found if counts[w] >= SELECTED_MIN_COUNT and len(w) >= len(word) - 1),
                   key=lambda w: (_closeness(word, w) + FREQUENCY_WEIGHT * math.log10(counts[w])
                                  + SAME_SOUND_BONUS * bool(keys & _sound_keys(w))),
                   default=None)

    def _best_match(self, word):
        keys = _sound_keys(word)
        near = [s for s in self.sym_spell.lookup(word, Verbosity.ALL, max_edit_distance=2)
                if s.term.isalpha()]

        # 1. Words that sound the same: close in spelling, or, for longer words,
        # spelled quite differently ("nolij"). Likeness and how common it is decide.
        sounding = {s.term for s in near if keys & _sound_keys(s.term)}
        if len(word) >= PHONETIC_MIN_LENGTH:
            sounding.update(w for key in keys for w in self.index.get(key, ())
                            if len(w) >= len(word) + DISTANT_EXTRA_LETTERS
                            and _similarity(word, w) >= PHONETIC_MIN_SIMILARITY)
        sounding = {w for w in sounding if len(w) >= len(word) - 1}
        if sounding:
            return max(sounding, key=lambda w: (
                _closeness(word, w)
                + FREQUENCY_WEIGHT * math.log10(self.sym_spell.words[w])))

        # 2. One letter off, and one candidate is far more common than the rest.
        one_off = sorted((s for s in near if s.distance == 1 and len(s.term) >= len(word) - 1),
                         key=lambda s: -s.count)
        if one_off and (len(one_off) == 1
                        or one_off[0].count >= CLEAR_WINNER_RATIO * one_off[1].count):
            return one_off[0].term
        return None
