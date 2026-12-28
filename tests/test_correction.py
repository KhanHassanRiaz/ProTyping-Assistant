import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import correction
import voice


class FakeApp:
    """A text box plus the clipboard, driven by the keys the tool sends."""

    def __init__(self, text, selection=""):
        self.text = text
        self.selection = selection
        self.clipboard = "user clipboard"
        self.keys = []
        self.window = 1

    def send(self, key):
        self.keys.append(key)
        if key == "ctrl+c" and self.selection:
            self.clipboard = self.selection
        elif key == "ctrl+a":
            self.selection = self.text
        elif key == "right":
            self.selection = ""

    def paste(self, value):
        self.text = self.text.replace(self.selection, value, 1)
        self.selection = ""


class CorrectionTest(unittest.TestCase):
    def setUp(self):
        self.spoken = []
        self.beeps = []

    def make(self, app, correct=lambda text, selected: text.replace("teh", "the")):
        for target, name, value in (
            (correction.keyboard, "send", app.send),
            (correction, "_press_right", lambda: app.send("right")),
            (correction.keyboard, "release", lambda key: None),
            (correction.pyperclip, "copy", lambda value: setattr(app, "clipboard", value)),
            (correction.pyperclip, "paste", lambda: app.clipboard),
            (correction.time, "sleep", lambda seconds: None),
            (correction, "paste_via_clipboard", app.paste),
            (correction, "_window_class", lambda: "Notepad"),
            (correction, "_window_handle", lambda: app.window),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return correction.TextCorrection(correct, speak=self.spoken.append,
                                         beep=lambda f, ms: self.beeps.append(f))

    def test_only_the_selection_is_replaced(self):
        app = FakeApp("teh one and teh two", selection="teh two")
        self.make(app).run()
        self.assertEqual(app.text, "teh one and the two")
        self.assertEqual(self.spoken, ["Selection corrected"])
        self.assertNotIn("ctrl+a", app.keys)
        self.assertEqual(app.clipboard, "user clipboard")

    def test_the_corrector_is_told_whether_the_text_was_selected(self):
        seen = []
        for selection in ("teh", ""):
            self.make(FakeApp("teh", selection), lambda text, selected: seen.append(selected) or text).run()
        self.assertEqual(seen, [True, False])

    def test_the_new_spelling_of_one_selected_word_is_spoken(self):
        app = FakeApp("teh end", selection="teh ")
        self.make(app).run()
        self.assertEqual(self.spoken, ["Corrected to the"])
        self.assertEqual(self.beeps, [1000])

    def test_without_a_selection_the_whole_text_is_corrected(self):
        app = FakeApp("teh one and teh two")
        self.make(app).run()
        self.assertEqual(app.text, "the one and the two")
        self.assertEqual(self.spoken, ["Text corrected"])
        self.assertEqual(app.clipboard, "user clipboard")

    def test_nothing_to_fix_releases_the_select_all(self):
        app = FakeApp("all good")
        self.make(app).run()
        self.assertEqual(self.spoken, ["No corrections needed"])
        self.assertEqual(app.keys, ["ctrl+c", "ctrl+a", "ctrl+c", "right"])
        self.assertEqual(app.clipboard, "user clipboard")

    def test_empty_box(self):
        app = FakeApp("")
        self.make(app).run()
        self.assertEqual(self.spoken, ["No text found"])
        self.assertEqual(app.clipboard, "user clipboard")

    def test_very_long_text_is_refused(self):
        app = FakeApp("teh " * 3000)
        self.make(app).run()
        self.assertEqual(self.spoken, ["Text is too long"])
        self.assertEqual(app.text, "teh " * 3000)
        self.assertEqual(app.clipboard, "user clipboard")

    def test_a_failure_is_spoken_and_clipboard_restored(self):
        def broken(text, selected):
            raise ValueError

        app = FakeApp("teh", selection="teh")
        self.make(app, broken).run()
        self.assertEqual(self.spoken, ["Correction failed"])
        self.assertEqual(app.clipboard, "user clipboard")

    def test_pressed_before_the_dictionary_is_ready(self):
        def not_ready(text, selected):
            raise correction.NotReady

        app = FakeApp("teh", selection="teh")
        self.make(app, not_ready).run()
        self.assertEqual(self.spoken, ["Still loading, try again"])

    def test_no_failure_leaves_everything_selected(self):
        def broken(text, selected):
            raise correction.NotReady

        app = FakeApp("teh")
        self.make(app, broken).run()
        self.assertEqual(app.keys[-1], "right")

    def test_empty_copy_does_not_leave_everything_selected(self):
        app = FakeApp("")
        self.make(app).run()
        self.assertEqual(app.keys[-1], "right")

    def test_consoles_and_file_windows_get_no_keys(self):
        for window in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "CabinetWClass", "Progman"):
            app = FakeApp("teh")
            self.spoken.clear()
            tool = self.make(app)
            with mock.patch.object(correction, "_window_class", lambda: window):
                tool.run()
            self.assertEqual((app.keys, self.spoken), ([], ["This is not a text box"]))

    def test_dictation_cannot_paste_in_the_middle_of_a_correction(self):
        free = []

        def try_lock():
            got = voice.paste_lock.acquire(blocking=False)
            free.append(got)
            if got:
                voice.paste_lock.release()

        def correct(text, selected):
            other = threading.Thread(target=try_lock)
            other.start()
            other.join()
            return text

        self.make(FakeApp("teh"), correct).run()
        self.assertEqual(free, [False])

    def test_nothing_is_pasted_if_the_user_moved_to_another_window(self):
        app = FakeApp("teh", selection="teh")

        def slow(text, selected):
            app.window = 2
            return "the"

        self.make(app, slow).run()
        self.assertEqual(app.text, "teh")
        self.assertEqual(self.spoken, ["Window changed, nothing replaced"])
        self.assertEqual(app.clipboard, "user clipboard")

    def test_the_correction_can_be_chosen_per_run(self):
        app = FakeApp("teh", selection="teh")
        self.make(app).run(lambda text, selected: "other")
        self.assertEqual(app.text, "other")

    def test_text_is_not_left_selected_while_it_is_checked(self):
        app = FakeApp("teh")
        seen = []
        self.make(app, lambda text, selected: seen.append(app.selection) or "the").run()
        self.assertEqual(seen, [""])
        self.assertEqual(app.text, "the")

    def test_nothing_is_pasted_if_the_text_changed_during_the_check(self):
        app = FakeApp("teh")

        def user_types(text, selected):
            app.text = "teh and more"
            return "the"

        self.make(app, user_types).run()
        self.assertEqual(app.text, "teh and more")
        self.assertEqual(self.spoken, ["Text changed, nothing replaced"])
        self.assertEqual(app.selection, "")

    def test_nothing_is_pasted_if_the_selection_was_dropped(self):
        app = FakeApp("teh end", selection="teh")

        def user_clicks(text, selected):
            app.selection = ""
            return "the"

        self.make(app, user_clicks).run()
        self.assertEqual(app.text, "teh end")

    def test_second_press_while_running_is_ignored(self):
        app = FakeApp("teh")
        calls = []

        def correct(text, selected):
            calls.append(text)
            tool.run()
            return text

        tool = self.make(app, correct)
        tool.run()
        self.assertEqual(calls, ["teh"])

    def test_original_text_can_be_copied_back(self):
        app = FakeApp("teh end")
        tool = self.make(app)
        tool.copy_original()
        self.assertEqual(self.spoken, ["Nothing to restore"])
        tool.run()
        tool.copy_original()
        self.assertEqual(app.clipboard, "teh end")
        self.assertEqual(self.spoken[-1], "Original text copied")


class ArrowKeyTest(unittest.TestCase):
    def test_right_is_the_real_arrow_key_even_with_num_lock_on(self):
        # keyboard.send("right") is the numeric keypad key, which leaves text selected.
        with mock.patch.object(correction.ctypes.windll.user32, "keybd_event") as event:
            correction._press_right()
        self.assertEqual([(c.args[0], c.args[2]) for c in event.call_args_list], [(0x27, 1), (0x27, 3)])


if __name__ == "__main__":
    unittest.main()
