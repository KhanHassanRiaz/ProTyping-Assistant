"""Layer 2: offline grammar correction with a small local model.

The model rewrites a sentence, so its answer is only trusted word by word:
protected words are restored and suspicious answers are thrown away.
"""
import difflib
import re
import string
import threading
from collections import Counter

from spelling import NOT_MISSPELLINGS, ROMAN_URDU, SHORTHAND, looks_roman_urdu

# Never shown to the model: links, addresses, and anything outside Latin text and
# ordinary punctuation (emoji, Urdu script, other symbols).
UNTOUCHABLE = re.compile(r"(https?://\S+|www\.\S+|\S+@\S+\.\w+|[^\x00-\u024F\u2010-\u2027]+)")
SENTENCE_BREAK = re.compile(r"((?<=[.!?])\s+)")
# A full stop after these does not end a sentence, nor does one after "e.g" or "p.m".
ABBREVIATIONS = frozenset("mr mrs ms dr prof sr jr st vs etc no rs approx dept mon tue wed thu fri sat sun "
                          "jan feb mar apr jun jul aug sep sept oct nov dec".split())
NEGATION = re.compile(r"\b(?:not|no|never|none|nothing|cannot|\w+n['\u2019]t|dont|doesnt|didnt|isnt|wasnt|"
                      r"arent|werent|cant|wont|havent|hasnt|hadnt|couldnt|shouldnt|wouldnt)\b", re.IGNORECASE)
MAX_SENTENCE = 600  # characters; longer ones are left alone

# Words a correction may add, drop or swap. Every other word must survive in some form.
FUNCTION_WORDS = frozenset("a an the to of in on at for with from by about since and that than as is am are was "
                           "were be been being have has had having do does did doing will would can could shall "
                           "should may might more most such so there".split())
NUMBER_WORDS = frozenset("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                         "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety "
                         "hundred thousand million lakh crore once twice thrice half first second third".split())
PRONOUNS = ("i me my mine myself im", "we us our ours ourselves", "you your yours yourself youre", "he him his himself",
            "she her hers herself", "it its itself", "they them their theirs themselves theyre")
FORMS = ("am is are was were be been being", "have has had having", "do does did done doing dont doesnt didnt",
         "go goes went gone going", "buy bought", "bring brought", "think thought", "take took taken",
         "see saw seen", "come came", "give gave given", "get got gotten", "make made", "say said", "tell told",
         "send sent", "pay paid", "meet met", "leave left", "write wrote written", "eat ate eaten",
         "know knew known", "speak spoke spoken", "run ran", "feel felt", "keep kept", "find found",
         "can cant cannot could couldnt", "will wont would wouldnt", "a an", "child children", "man men",
         "woman women", "person people", "good better best")


def _words(text):
    """Lower-case words without punctuation or apostrophes."""
    return re.findall(r"[^\W_]+", text.lower().replace("'", "").replace("\u2019", ""))


def _stems(word):
    """The word with each possible ending removed, so work, works and worked look alike."""
    stems = {word[:-len(end)] for end in ("s", "d", "es", "ed", "ing") if word.endswith(end)} | {word}
    return {re.sub(r"y$|ie$", "i", stem) if stem.endswith(("y", "ie")) else re.sub(r"e$", "", stem)
            for stem in stems if len(stem) >= 2}


def _related(old, new):
    """Whether new can be a corrected form of old."""
    if old == new:
        return True
    if any(old in group.split() and new in group.split() for group in PRONOUNS + FORMS):
        return True
    if any(word in NUMBER_WORDS or any(word in group.split() for group in PRONOUNS) for word in (old, new)):
        return False
    # Only another form of the same word: spelling is the first layer's job.
    return any(a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a) and abs(len(a) - len(b)) <= 3)
               for a in _stems(old) for b in _stems(new))


def _keeps_meaning(before, after):
    old, new = _words(before), _words(after)
    removed, added = list((Counter(old) - Counter(new)).elements()), list((Counter(new) - Counter(old)).elements())
    # Every word that matters needs a counterpart, and each counterpart is used once.
    for words, others, forward in ((removed, added, True), (added, removed, False)):
        for word in [w for w in words if w not in FUNCTION_WORDS]:
            if word not in words:
                continue
            match = next((o for o in others if (_related(word, o) if forward else _related(o, word))), None)
            if match is None:
                return False
            words.remove(word)
            others.remove(match)
    # "not" must stay with the word it denied.
    pattern = re.compile(NEGATION.pattern + r"\W+(\w+)", re.IGNORECASE)
    denied, now = pattern.findall(before), pattern.findall(after)
    return len(denied) == len(now) and all(_related(a.lower(), b.lower()) for a, b in zip(denied, now))


def _is_protected(word, protected):
    core = word.strip(string.punctuation).lower()
    words = set(re.findall(r"[^\W\d_]+", core))
    return bool(words & (protected | SHORTHAND | ROMAN_URDU)
                or re.search(r"[\d_<>{}\\^~|`#=*]", word)  # numbers and code
                or re.search(r"\w[./\\:]\w|^[@:;]", word)  # file names, paths, handles, emoticons
                or re.search(r"(.)\1\1", core))


def _only_punctuated(old, new):
    return new.startswith(old) and all(c in ",.!?;:" for c in new[len(old):])


def _merge(sentence, answer, protected):
    """The model's answer, keeping the user's spacing and every protected word."""
    tokens = re.findall(r"\S+\s*", sentence)
    old, new = [t.rstrip() for t in tokens], answer.split()
    result = ""
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        original = "".join(tokens[i1:i2])
        before, after = "".join(old[i1:i2]), "".join(new[j1:j2])
        # The model's own spacing is not a correction, except a space after a comma.
        # Only a space moved to just after punctuation counts as a correction.
        punctuation_spacing = j2 - j1 >= max(i2 - i1, 2) and all(w.endswith((",", ".", "?", "!")) for w in new[j1:j2 - 1])
        respaced = before == after and not punctuation_spacing
        if tag == "equal" or respaced:
            result += original
        elif i2 - i1 == j2 - j1:  # word for word
            for token, word, replacement in zip(tokens[i1:i2], old[i1:i2], new[j1:j2]):
                if _is_protected(word, protected) and not _only_punctuated(word, replacement):
                    replacement = word
                result += replacement + token[len(word):]
        elif any(_is_protected(word, protected) for word in old[i1:i2]):
            result += original
        else:
            added = " ".join(new[j1:j2])
            if tag == "insert":
                result += ("" if not result or result[-1].isspace() else " ") + added
                result += " " if i1 < len(tokens) else ""
            elif added:
                result += added + tokens[i2 - 1][len(old[i2 - 1]):]
    return result.rstrip()


def _correct_sentence(sentence, generate, protected):
    if len(sentence.split()) < 2 or len(sentence) > MAX_SENTENCE:
        return sentence
    # Fixed first: the model tends to "correct" these by dropping a word.
    sentence = re.sub(r"\b([Yy]ou)r (welcome(?=$|[.!,])|the\b)", r"\1're \2", sentence)
    answer = " ".join(generate(sentence).split())
    # An answer that lost or invented text, or dropped a "not", is not a correction.
    if not (len(sentence) * 0.6 <= len(answer) <= len(sentence) * 1.4 + 12):
        return sentence
    if len(NEGATION.findall(answer)) != len(NEGATION.findall(sentence)):
        return sentence
    merged = _merge(sentence, answer, protected)
    if not _keeps_meaning(sentence, merged):
        return sentence
    if not sentence.endswith((".", "!", "?")) and merged.endswith("."):
        merged = merged[:-1]  # chat messages often have no full stop
    return merged


def _is_abbreviation(word):
    stem = word[:-1].lower()
    return word.endswith(".") and (stem in ABBREVIATIONS or "." in stem or len(stem) == 1)


def _tidy(sentence, protected, starts):
    """Small fixes the model often misses."""
    sentence = re.sub(r"\b(the|a|an|is|to|of|and|in|on)\s+\1\b", r"\1", sentence, flags=re.IGNORECASE)
    sentence = re.sub(r"(?<![\w.])i(?=$|[\s,'\u2019])", "I", sentence)
    for wrong, right in (("whats", "what's"), ("cant", "can't"), ("dont", "don't"), ("isnt", "isn't"),
                         ("didnt", "didn't"), ("doesnt", "doesn't"), ("im", "I'm")):
        if wrong not in protected:
            sentence = re.sub(rf"\b([{wrong[0]}{wrong[0].upper()}]){wrong[1:]}\b",
                              lambda m: (m[1] if right[0].islower() else right[0]) + right[1:], sentence)
    # A full stop the model put in; "e.g." and "i.e." are not ends of sentences.
    sentence = re.sub(r"(\S+)([.!?] )([a-z])",
                      lambda m: m[1] + m[2] + (m[3] if _is_abbreviation(m[1] + m[2].strip()) else m[3].upper()),
                      sentence)
    first = sentence.split(" ", 1)[0]
    if starts and first.rstrip(",.!?").replace("'", "").isalpha() and first.islower() and not _is_protected(first, protected | NOT_MISSPELLINGS):
        sentence = sentence[0].upper() + sentence[1:]
    return sentence


def _correct_segment(segment, generate, protected, starts_line):
    core = segment.strip()
    if not core:
        return segment
    lead, tail = segment[:len(segment) - len(segment.lstrip())], segment[len(segment.rstrip()):]
    pieces = SENTENCE_BREAK.split(core)
    for i in range(0, len(pieces), 2):
        original = pieces[i]
        starts = starts_line if i == 0 else not _is_abbreviation(pieces[i - 2].rsplit(None, 1)[-1])
        fixed = _tidy(_correct_sentence(original, generate, protected), protected, starts)
        # In the middle of a line the model must not add a capital.
        if not starts and fixed[:1] != original[:1] and fixed[:1].lower() == original[:1].lower():
            fixed = original[:1] + fixed[1:]
        pieces[i] = fixed
    return lead + "".join(pieces) + tail


def apply_corrections(text, generate, protected):
    """generate(sentence) returns the model's version. Line breaks are never sent."""
    out = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if body.strip() and not looks_roman_urdu(body):
            parts = UNTOUCHABLE.split(body)  # odd parts are kept as they are
            parts[::2] = [_correct_segment(part, generate, protected, index == 0)
                          for index, part in enumerate(parts[::2])]
            line = "".join(parts) + line[len(body):]
        out.append(line)
    return "".join(out)


class GrammarModel:
    """Loads the model on first use and runs it on this PC."""

    def __init__(self, engine):
        self.engine = engine
        self._loaded = None
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if self._loaded is None:
                import onnxruntime
                from tokenizers import Tokenizer

                tokenizer = Tokenizer.from_file(self.engine.path("tokenizer.json"))
                tokenizer.no_padding()
                tokenizer.no_truncation()
                sessions = [onnxruntime.InferenceSession(self.engine.path(name), providers=["CPUExecutionProvider"])
                            for name in ("encoder_model_quantized.onnx", "decoder_model_merged_quantized.onnx")]
                self._loaded = (tokenizer, *sessions)
        return self._loaded

    def generate(self, sentence):
        import numpy as np

        tokenizer, encoder, decoder = self.start()
        ids = tokenizer.encode("gec: " + sentence).ids
        if ids[-1] != 1:  # end of sentence
            ids.append(1)
        ids = np.array([ids], np.int64)
        mask = np.ones_like(ids)
        hidden = encoder.run(None, {"input_ids": ids, "attention_mask": mask})[0]
        names = [o.name for o in decoder.get_outputs()]
        past = {i.name: np.zeros((1, i.shape[1], 0, i.shape[3]), np.float32)
                for i in decoder.get_inputs() if i.name.startswith("past_key_values")}
        out, token, cached = [], 0, False
        for _ in range(ids.shape[1] * 2 + 10):
            result = dict(zip(names, decoder.run(None, {
                "input_ids": np.array([[token]], np.int64), "encoder_hidden_states": hidden,
                "encoder_attention_mask": mask, "use_cache_branch": np.array([cached]), **past})))
            token = int(result["logits"][0, -1].argmax())
            if token == 1:
                break
            out.append(token)
            for name in past:
                if not (cached and ".encoder." in name):  # computed once, on the first step
                    past[name] = result[name.replace("past_key_values", "present")]
            cached = True
        return tokenizer.decode(out)

    def correct(self, text, protected):
        return apply_corrections(text, self.generate, protected)
