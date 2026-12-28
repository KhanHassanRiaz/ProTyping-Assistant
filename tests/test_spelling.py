import os
import sys
import tempfile
import unittest

import symspellpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import spelling

_corrector = None


def setUpModule():
    global _corrector
    sym = symspellpy.SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
    sym.load_dictionary(os.path.join(os.path.dirname(symspellpy.__file__),
                                     "frequency_dictionary_en_82_765.txt"), 0, 1)
    _corrector = spelling.SpellCorrector(sym)


def fix(text, protected=frozenset()):
    return _corrector.correct(text, protected)


class SpellingTest(unittest.TestCase):
    def test_common_misspellings(self):
        self.assertEqual(fix("I will recieve teh file"), "I will receive the file")
        self.assertEqual(fix("my freind"), "my friend")
        self.assertEqual(fix("wich one"), "which one")

    def test_word_spelled_the_way_it_sounds(self):
        self.assertEqual(fix("nolij is power"), "knowledge is power")

    def test_common_words_win_over_rare_ones_that_sound_alike(self):
        self.assertEqual(fix("becoz it is"), "because it is")

    def test_name_starting_a_sentence_is_not_turned_into_a_rare_word(self):
        self.assertEqual(fix("Hassan said hi"), "Hassan said hi")

    def test_a_rare_word_is_never_used_as_a_correction(self):
        self.assertEqual(fix("we met bilal"), "we met bilal")

    def test_new_words_and_dropped_apostrophes_are_left_for_later(self):
        same = "i dont goin, take a selfie nite, cya, enuf"
        self.assertEqual(fix(same), same)

    def test_everyday_roman_urdu_lines_are_untouched(self):
        for line in ("kitnay baje aao gay", "main ghar jaa rahi hu", "assalam alaikum", "walaikum assalam",
                     "main ne khana kha liya", "ye kaam kar do", "jaldi aao", "eid mubarak",
                     "please send me the file jaldi"):
            self.assertEqual(fix(line), line)

    def test_names_are_untouched(self):
        for line in ("Riaz sent it", "Zainab said yes", "Imran said yes", "Rizwan said yes",
                     "Thanks! Zubair will come", "junaid said yes", "use NVDA with JAWS"):
            self.assertEqual(fix(line), line)

    def test_more_chat_shorthand_is_untouched(self):
        same = ("btw idc abt that tbh, lmao rofl srsly wtf ppl hru sry hiii sooo, "
                "wasnt werent arent youll theyll")
        self.assertEqual(fix(same), same)

    def test_reloading_the_custom_dictionary_does_not_add_up(self):
        sym = symspellpy.SymSpell()
        spelling.add_user_word(sym, "kashif")
        spelling.add_user_word(sym, "kashif")
        self.assertEqual(sym.words["kashif"], spelling.USER_WORD_COUNT)

    def test_capitals_are_kept(self):
        self.assertEqual(fix("RECIEVE"), "RECEIVE")
        self.assertEqual(fix("Done. Recieve it"), "Done. Receive it")

    def test_addresses_numbers_code_emoji_shorthand_and_lines_are_untouched(self):
        same = "mail a.b@x.com, see https://x.com/teh, v2.1, my_var, iPhone 50% \U0001F642\n\nplz u ur gud"
        self.assertEqual(fix(same), same)

    def test_punctuation_and_line_breaks_around_a_fix(self):
        self.assertEqual(fix("(teh)\r\n\r\nrecieve!\U0001F642"), "(the)\r\n\r\nreceive!\U0001F642")

    def test_name_inside_a_sentence_is_untouched(self):
        self.assertEqual(fix("ask Hassan about it"), "ask Hassan about it")

    def test_roman_urdu_is_untouched(self):
        for line in ("han bhai mujhe nahi pata, aap kaisay hain", "theek hai", "nahi"):
            self.assertEqual(fix(line), line)

    def test_english_line_next_to_roman_urdu_line_is_still_fixed(self):
        self.assertEqual(fix("aap kaisay hain\nI will recieve it"), "aap kaisay hain\nI will receive it")

    def test_custom_dictionary_words_are_never_changed(self):
        self.assertEqual(fix("teh freind", protected={"teh"}), "teh friend")

    def test_protected_words_come_from_keys_values_and_plain_lines(self):
        words = spelling.protected_words({"pqs": "ProQuiz Simulator"}, ["Khan Devs"])
        self.assertEqual(words, {"pqs", "proquiz", "simulator", "khan", "devs"})


def fix_selected(text, protected=frozenset()):
    return _corrector.correct(text, protected, selected=True)


class SelectedTextTest(unittest.TestCase):
    """Selecting text says "this is wrong", so the cautious guesses for whole texts do not apply."""

    def test_one_selected_word_is_corrected(self):
        for wrong, right in (("thay", "they"), ("tha", "the"), ("thi", "this"), ("nite", "night"), ("plz", "please"),
                             ("dont", "don't"), ("calender", "calendar"), ("wether", "whether"), ("fone", "phone"),
                             ("shcool", "school"), ("suprise", "surprise"), ("chekc", "check"), ("wrok", "work"),
                             ("embarass", "embarrass"), ("dissapoint", "disappoint"), ("collegue", "colleague"),
                             ("finaly", "finally"), ("hllo", "hello"), ("wensday", "wednesday"), ("lisen", "listen"),
                             ("Becuse", "Because"), ("Techer", "Teacher"), ("TEH", "THE"), ("freind ", "friend "),
                             ("nolij", "knowledge"), ("freind,", "friend,")):
            self.assertEqual(fix_selected(wrong), right)

    def test_a_correct_selected_word_is_untouched(self):
        for word in ("friend", "School", "phone", "btw", "wifi", "namaz", "nahi", "theek", "a.b@x.com", "v2.1", "don't"):
            self.assertEqual(fix_selected(word), word)

    def test_the_custom_dictionary_still_wins(self):
        self.assertEqual(fix_selected("thay", {"thay"}), "thay")
        self.assertEqual(fix_selected("my freind", {"freind"}), "my freind")

    def test_english_mistakes_next_to_roman_urdu_are_corrected(self):
        self.assertEqual(fix_selected("mera freind hai"), "mera friend hai")
        self.assertEqual(fix_selected("please recieve the file jaldi"), "please receive the file jaldi")
        self.assertEqual(fix_selected("i saw my Freind today"), "i saw my Friend today")

    def test_a_selected_roman_urdu_message_is_not_turned_into_english(self):
        for line in ("kitnay baje aao gay", "main ghar jaa rahi hu", "ye kaam kar do", "tum ne khana khaya ya nahi",
                     "han bhai mujhe nahi pata, aap kaisay hain", "mera dost kal lahore jaye ga",
                     "mujhe batana kab milna hai", "woh bohat acha larka hai", "main samajh gaya hoon",
                     "aap ki tabiyat kaisi hai", "zindagi mein sabar karna chahiye", "kal subah jaldi uthna hai",
                     "ammi ne kaha hai ghar aa jao", "mujhay paisay chahiye", "yeh kitab bohat achi hai",
                     "woh kaam nahi karte"):
            self.assertEqual(fix_selected(line), line)

    def test_names_in_a_selected_sentence_are_untouched(self):
        for line in ("Riaz sent it to Zainab", "I met Rizwan and Zubair", "ask Hassan or Imran about it", "ask Sadia please"):
            self.assertEqual(fix_selected(line), line)


class LocalWordTest(unittest.TestCase):
    def test_everyday_urdu_words_in_english_are_not_respelled(self):
        line = "I pray namaz and keep roza before iftar"
        self.assertEqual(_corrector.correct(line, set()), line)


class DictionaryFileTest(unittest.TestCase):
    """The user edits these files in Notepad, which can save in several encodings."""

    def read(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "custom_dictionary.txt")
            with open(path, "wb") as f:
                f.write(data)
            return spelling.read_entries(path)

    def test_every_notepad_encoding_gives_the_same_words(self):
        text = "pqs: ProQuiz Simulator\r\n\r\n  Shazia  \r\n"
        for encoding in ("utf-8", "utf-8-sig", "utf-16", "mbcs"):
            self.assertEqual(self.read(text.encode(encoding)), ["pqs: ProQuiz Simulator", "Shazia"], encoding)

    def test_a_missing_file_has_no_words(self):
        self.assertEqual(spelling.read_entries("no-such-file.txt"), [])


if __name__ == "__main__":
    unittest.main()
