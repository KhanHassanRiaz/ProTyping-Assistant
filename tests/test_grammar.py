import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import grammar


def fix(text, answers=None, protected=frozenset()):
    """answers maps a sentence sent to the model onto what the model replies."""
    sent = []

    def generate(sentence):
        sent.append(sentence)
        return (answers or {}).get(sentence, sentence)

    fix.sent = sent
    return grammar.apply_corrections(text, generate, protected)


class GrammarTest(unittest.TestCase):
    def test_the_models_correction_is_used(self):
        self.assertEqual(fix("He have a car.", {"He have a car.": "He has a car."}), "He has a car.")

    def test_sentences_and_lines_are_sent_separately_and_breaks_are_kept(self):
        answers = {"He go.": "He goes.", "She go.": "She goes."}
        self.assertEqual(fix("He go.  She go.\r\n\r\nHe go.", answers), "He goes.  She goes.\r\n\r\nHe goes.")

    def test_roman_urdu_lines_are_not_sent(self):
        fix("mujhe aap se kaam hai")
        self.assertEqual(fix.sent, [])

    def test_emoji_urdu_links_and_addresses_are_never_sent(self):
        text = "see you there 🙂 میرا نام https://x.com/teh or ali.khan@x.com now please"
        self.assertEqual(fix(text), "See you there 🙂 میرا نام https://x.com/teh or ali.khan@x.com now please")
        self.assertEqual(fix.sent, ["see you there", "now please"])

    def test_protected_words_are_kept_and_other_fixes_still_apply(self):
        answers = {"ProQuiz r he go u": "Pro Quiz are he goes you"}
        self.assertEqual(fix("ProQuiz r he go u", answers, {"proquiz"}), "ProQuiz r he goes u")

    def test_numbers_and_code_are_not_changed(self):
        answers = {"pay Rs. 2500 for x = <b> now": "pay Rs .2500 for x equals b now"}
        self.assertEqual(fix("pay Rs. 2500 for x = <b> now", {"pay Rs.": "pay Rs."}), "Pay Rs. 2500 for x = <b> now")
        self.assertEqual(fix("it cost 2500 rupees", {"it cost 2500 rupees": "It costs 25,000 rupees"}),
                         "It costs 2500 rupees")

    def test_punctuation_may_be_added_after_a_protected_word(self):
        self.assertEqual(fix("Dear ProQuiz we is here", {"Dear ProQuiz we is here": "Dear ProQuiz, we are here"},
                             {"proquiz"}), "Dear ProQuiz, we are here")

    def test_no_full_stop_is_added_but_a_question_mark_is(self):
        self.assertEqual(fix("He go home", {"He go home": "He goes home."}), "He goes home")
        self.assertEqual(fix("Where you are going", {"Where you are going": "Where are you going?"}),
                         "Where are you going?")

    def test_capitals_and_doubled_words(self):
        self.assertEqual(fix("the the time i spent, i'm sure"), "The time I spent, I'm sure")
        self.assertEqual(fix("ok thanks"), "ok thanks")

    def test_mistakes_the_model_leaves_behind(self):
        self.assertEqual(fix("your welcome"), "You're welcome")
        self.assertEqual(fix("whats your name"), "What's your name")
        self.assertEqual(fix("your welcome letter came"), "Your welcome letter came")
        self.assertEqual(fix("I sent it, kindly check", {"I sent it, kindly check": "I sent it. kindly check"}),
                         "I sent it. Kindly check")
        self.assertEqual(fix("bring fruit e.g. apples"), "Bring fruit e.g. apples")

    def unchanged(self, line, answer):
        self.assertEqual(fix(line, {line: answer}), line)

    def test_words_and_numbers_are_never_swapped_for_others(self):
        self.unchanged("I pray namaz five times a day", "I pray twice a day")
        self.unchanged("I need five copies today", "I need six copies today")
        self.unchanged("You should go not him", "You should not go to him")

    def test_an_unknown_word_is_not_turned_into_an_english_one(self):
        self.unchanged("I pray namaz five times a day", "I pray for names five times a day")
        self.unchanged("That was so funny", "That was such fun")
        for wrong, right in (("He work there", "He works there"), ("It is schedule today", "It is scheduled today"),
                             ("She marry him yesterday", "She married him yesterday"),
                             ("The bus stop there now", "The bus stopped there now"),
                             ("If you needs it", "If you need it"), ("I feeds the cat", "I feed the cat"),
                             ("I am here .Where are you", "I am here. Where are you")):
            self.assertEqual(fix(wrong, {wrong: right, "I am here .Where are you": "I am here. Where are you"}), right)

    def test_who_is_being_talked_about_never_changes(self):
        self.unchanged("He told me that you are ill", "He told me that I was ill")
        self.unchanged("He asked me where you are", "He asked me where I was")
        self.unchanged("My teacher said you are absent", "My teacher said we are absent")

    def test_normal_corrections_still_pass_the_checks(self):
        for wrong, right in (("Yesterday I buy a phone", "Yesterday I bought a phone"),
                             ("He suggested me to wait", "He suggested I wait"),
                             ("Where you are going", "Where are you going"),
                             ("We was busy but it is solve", "We were busy but it is resolved"),
                             ("I am agree with you", "I agree with you"),
                             ("Buy milk,eggs and bread", "Buy milk, eggs and bread")):
            self.assertEqual(fix(wrong, {wrong: right}), right)

    def test_the_models_spacing_is_not_accepted(self):
        self.unchanged("- buy milk today", "-buy milk today")
        self.unchanged("He said \u201cI am busy\u201d and left", "He said \u201c I am busy \u201d and left")

    def test_file_names_paths_handles_and_emoticons_are_kept(self):
        for line in ("Send me report.pdf please", "I bought it from daraz.pk today", "Send it to @ali now",
                     "Thank you so much :D", "It is in C:/Users/me now"):
            self.unchanged(line, line.replace(".", ". ").replace("@", " @").replace(":", " :"))

    def test_abbreviations_do_not_start_a_sentence(self):
        for line in ("Meet at 5 p.m. in room two", "The match is on Mon. at five",
                     "Send a file e.g. the old one", "Ask Dr. ahmed about it"):
            self.assertEqual(fix(line), line)

    def test_common_slips_are_fixed(self):
        self.assertEqual(fix("your the best"), "You're the best")
        self.assertEqual(fix("im sure i cant go"), "I'm sure I can't go")

    def test_an_answer_that_loses_or_invents_text_is_ignored(self):
        line = "Please send the file to me today"
        for bad in ("", "File.", line + " fg." * 20):
            self.assertEqual(fix(line, {line: bad}), line)

    def test_an_answer_that_drops_a_negation_is_ignored(self):
        line = "Please do not delete the file"
        self.assertEqual(fix(line, {line: "Please do delete the file"}), line)
        self.assertEqual(fix("He dont know", {"He dont know": "He doesn't know"}), "He doesn't know")

    def test_an_extremely_long_sentence_is_left_alone(self):
        fix("word " * 300)
        self.assertEqual(fix.sent, [])


if __name__ == "__main__":
    unittest.main()
