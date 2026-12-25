import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import grammar


def match(line, wrong, right, issue="grammar", rule="SOME_RULE", category="GRAMMAR"):
    return SimpleNamespace(offset=line.index(wrong), error_length=len(wrong), replacements=[right, "other"],
                           rule_issue_type=issue, rule_id=rule, category=category)


def fix(text, *rules, protected=frozenset()):
    """rules are (wrong, right) or (wrong, right, {match fields})."""
    lines = text.splitlines()

    def check(line):
        # Like the engine, nothing more to report once a line has been corrected.
        if line not in lines:
            return []
        return [match(line, r[0], r[1], **(r[2] if len(r) > 2 else {})) for r in rules if r[0] in line]

    return grammar.apply_corrections(text, check, protected)


class GrammarTest(unittest.TestCase):
    def test_all_matches_are_applied_with_the_first_replacement(self):
        self.assertEqual(fix("he go to school 🙂 yesterday", ("go", "went"), ("school", "the school")),
                         "he went to the school 🙂 yesterday")

    def test_a_line_is_checked_again_until_nothing_changes(self):
        steps = {"he dont know": ("dont", "don't"), "he don't know": ("don't", "doesn't")}

        def check(line):
            return [match(line, *steps[line])] if line in steps else []

        self.assertEqual(grammar.apply_corrections("he dont know", check, set()), "he doesn't know")

    def test_suggestions_that_keep_flipping_stop(self):
        calls = []

        def check(line):
            calls.append(line)
            return [match(line, *(("a", "an") if line == "a apple" else ("an", "a")))]

        grammar.apply_corrections("a apple", check, set())
        self.assertLessEqual(len(calls), grammar.MAX_PASSES)

    def test_one_letter_chat_words_are_left_alone(self):
        self.assertEqual(fix("u r great", ("u r", "you are")), "u r great")

    def test_overlapping_matches_keep_the_first(self):
        self.assertEqual(fix("he go home", ("he go", "he goes"), ("go", "went")), "he goes home")

    def test_line_breaks_are_kept_and_roman_urdu_lines_are_not_sent(self):
        text = "he go\r\n\r\nmujhe aap se kaam hai go\nshe go"
        self.assertEqual(fix(text, ("go", "goes")), "he goes\r\n\r\nmujhe aap se kaam hai go\nshe goes")

    def test_custom_words_and_shorthand_are_not_changed(self):
        text = "ProQuiz plz"
        self.assertEqual(fix(text, ("ProQuiz", "Pro Quiz"), ("plz", "ply"), protected={"proquiz"}), text)

    def test_names_are_not_respelled(self):
        spelling = {"issue": "misspelling", "category": "TYPOS"}
        text = "ask Hassan and NVDA"
        self.assertEqual(fix(text, ("Hassan", "Hessian", spelling), ("NVDA", "NADA", spelling)), text)

    def test_addresses_are_not_changed(self):
        text = "mail ali.khan@x.com or https://x.com/teh now"
        self.assertEqual(fix(text, ("khan", "Khan"), ("teh", "the")), text)

    def test_wording_and_typography_suggestions_are_ignored(self):
        text = 'very unique "word"...'
        self.assertEqual(fix(text, ("very unique", "unique", {"issue": "style", "category": "STYLE"}),
                             ('"word"', "“word”", {"rule": "EN_QUOTES"}),
                             ("...", "…", {"rule": "ELLIPSIS"})), text)

    def test_offsets_are_converted_from_the_servers_utf16(self):
        reply = {"matches": [{"offset": 3, "length": 2, "replacements": [{"value": "goes"}],
                              "rule": {"id": "X", "issueType": "grammar", "category": {"id": "GRAMMAR"}}}]}
        (found,) = grammar.parse_matches("\U0001F642 go", reply)
        self.assertEqual((found.offset, found.error_length, found.replacements), (2, 2, ["goes"]))
        reply["matches"][0].update(offset=0, length=4)
        (found,) = grammar.parse_matches("a\U0001F642b", reply)
        self.assertEqual((found.offset, found.error_length), (0, 3))

    def test_spell_checker_keeps_the_spelling_layers_caution(self):
        spelling = {"issue": "misspelling", "category": "TYPOS"}
        for wrong, right in (("sooo", "soon"), ("kidher", "kidder"), ("jaana", "Jana"),
                             ("usama", "us")):
            line = f"{wrong} nice"
            self.assertEqual(fix(line, (wrong, right, spelling)), line)
        self.assertEqual(fix("teh end", ("teh", "the", spelling)), "the end")

    def test_a_match_without_replacement_is_ignored(self):
        empty = SimpleNamespace(offset=0, error_length=2, replacements=[], rule_issue_type="grammar",
                                rule_id="X", category="GRAMMAR")
        self.assertEqual(grammar.apply_corrections("he go", lambda line: [empty], set()), "he go")


if __name__ == "__main__":
    unittest.main()
