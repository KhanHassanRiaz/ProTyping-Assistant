import os
import sys
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import ui

app = QApplication.instance() or QApplication([])


class ChoiceDialogTest(unittest.TestCase):
    def setUp(self):
        self.chosen = []
        self.dialog = ui.ChoiceDialog(self.chosen.append)
        self.dialog.open_for(0)

    def press(self, key):
        QTest.keyClick(self.dialog.options, key)

    def test_both_options_are_listed_and_the_first_is_selected(self):
        texts = [self.dialog.options.item(i).text() for i in range(self.dialog.options.count())]
        self.assertEqual(texts, ["Fix spelling only", "Fix spelling and grammar"])
        self.assertEqual(self.dialog.options.currentRow(), 0)

    def test_enter_chooses_the_highlighted_option(self):
        self.press(Qt.Key_Down)
        self.press(Qt.Key_Return)
        self.assertEqual(self.chosen, ["grammar"])
        self.assertFalse(self.dialog.isVisible())

    def test_number_keys_choose_directly(self):
        self.press(Qt.Key_1)
        self.assertEqual(self.chosen, ["spelling"])

    def test_escape_chooses_nothing(self):
        self.press(Qt.Key_Escape)
        self.assertEqual(self.chosen, [])
        self.assertFalse(self.dialog.isVisible())


class DownloadQuestionTest(unittest.TestCase):
    def setUp(self):
        self.setup_ = ui.EngineSetup(None, speak=lambda text: None, on_ready=lambda: None)
        self.started = []
        self.setup_._start = lambda: self.started.append(True)
        # Showing a QMessageBox crashes Qt's headless platform, not real Windows.
        with mock.patch.object(ui.QMessageBox, "show"):
            self.setup_.offer()

    def test_it_does_not_block_other_windows(self):
        self.assertEqual(self.setup_.box.windowModality(), Qt.NonModal)

    def test_a_stray_enter_does_not_start_the_download(self):
        QTest.keyClick(self.setup_.box.defaultButton(), Qt.Key_Return)
        self.assertEqual(self.started, [])

    def test_yes_starts_the_download(self):
        self.setup_.box.button(ui.QMessageBox.Yes).click()
        self.assertEqual(self.started, [True])


if __name__ == "__main__":
    unittest.main()
