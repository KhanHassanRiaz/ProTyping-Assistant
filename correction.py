"""Take the selected text (or the whole box), correct it and put it back."""
import ctypes
import threading
import time

import keyboard
import pyperclip

from voice import paste_lock, paste_via_clipboard

MAX_LENGTH = 10_000

# Here Ctrl+C interrupts a program, or Ctrl+A selects files instead of text.
NO_TEXT_WINDOWS = frozenset({"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS",
                             "CabinetWClass", "Progman", "WorkerW"})


def _window_class():
    name = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(ctypes.windll.user32.GetForegroundWindow(), name, len(name))
    return name.value


class NotReady(Exception):
    """The corrector has not finished loading."""


def _copy_selection():
    """Return the selected text, or "" when nothing is selected."""
    pyperclip.copy("")
    keyboard.send("ctrl+c")
    for _ in range(10):
        time.sleep(0.05)
        text = pyperclip.paste()
        if text:
            return text
    return ""


class TextCorrection:
    def __init__(self, correct, *, speak, beep):
        self.correct = correct
        self.speak = speak
        self.beep = beep
        self.original = None
        self._busy = threading.Lock()

    def run(self):
        if not self._busy.acquire(blocking=False):
            return
        try:
            with paste_lock:  # dictation waits until the text is back
                message = self._run()
        except NotReady:
            message = "Still loading, try again"
        except Exception:
            message = "Correction failed"
        finally:
            self._busy.release()
        if message.endswith("corrected"):
            self.beep(1000, 100)
        self.speak(message)

    def _run(self):
        time.sleep(0.3)  # let the user's fingers leave the hotkey
        keyboard.release("alt")
        if _window_class() in NO_TEXT_WINDOWS:
            return "This is not a text box"
        clipboard = pyperclip.paste()
        select_all_pending = False
        try:
            text = _copy_selection()
            selected = bool(text)
            if not selected:
                keyboard.send("ctrl+a")
                select_all_pending = True
                text = _copy_selection()
            if not text.strip():
                return "No text found"
            too_long = len(text) > MAX_LENGTH
            fixed = text if too_long else self.correct(text)
            if fixed == text:
                return "Text is too long" if too_long else "No corrections needed"
            self.original = text
            pyperclip.copy(clipboard)  # paste_via_clipboard puts this back afterwards
            paste_via_clipboard(fixed)
            select_all_pending = False
            return "Selection corrected" if selected else "Text corrected"
        finally:
            if select_all_pending:
                keyboard.send("right")  # so that typing does not replace everything
            pyperclip.copy(clipboard)

    def copy_original(self):
        if self.original is None:
            self.speak("Nothing to restore")
            return
        pyperclip.copy(self.original)
        self.speak("Original text copied")
