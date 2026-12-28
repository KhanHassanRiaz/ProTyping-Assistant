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


def _window_handle():
    return ctypes.windll.user32.GetForegroundWindow()


def _window_class():
    name = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(_window_handle(), name, len(name))
    return name.value


class NotReady(Exception):
    """The corrector has not finished loading."""


def _press_right():
    """Drop a selection. keyboard.send("right") is the keypad key, which does not."""
    for flags in (1, 3):  # extended key: down, then up
        ctypes.windll.user32.keybd_event(0x27, 0x4D, flags, 0)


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

    def run(self, correct=None):
        if not self._busy.acquire(blocking=False):
            return
        try:
            with paste_lock:  # dictation waits until the text is back
                message = self._run(correct or self.correct)
        except NotReady:
            message = "Still loading, try again"
        except Exception:
            message = "Correction failed"
        finally:
            self._busy.release()
        if message.endswith("corrected") or message.startswith("Corrected to"):
            self.beep(1000, 100)
        self.speak(message)

    def _run(self, correct):
        time.sleep(0.3)  # let the user's fingers leave the hotkey
        keyboard.release("alt")
        if _window_class() in NO_TEXT_WINDOWS:
            return "This is not a text box"
        clipboard = pyperclip.paste()
        window = _window_handle()
        try:
            text = _copy_selection()
            selected = bool(text)
            if not selected:
                text = self._select_all()
                _press_right()  # nothing stays selected while we work
            if not text.strip():
                return "No text found"
            if len(text) > MAX_LENGTH:
                return "Text is too long"
            fixed = correct(text, selected)
            if fixed == text:
                return "No corrections needed"
            if _window_handle() != window:
                return "Window changed, nothing replaced"
            # The user may have typed or clicked while the text was being checked.
            current = _copy_selection() if selected else self._select_all()
            if current != text:
                if not selected:
                    _press_right()
                return "Text changed, nothing replaced"
            self.original = text
            pyperclip.copy(clipboard)  # paste_via_clipboard puts this back afterwards
            paste_via_clipboard(fixed)
            if selected and len(text.split()) == 1:
                return f"Corrected to {fixed.strip()}"  # one word is a guess, so say it
            return "Selection corrected" if selected else "Text corrected"
        finally:
            pyperclip.copy(clipboard)

    def _select_all(self):
        keyboard.send("ctrl+a")
        return _copy_selection()

    def copy_original(self):
        if self.original is None:
            self.speak("Nothing to restore")
            return
        pyperclip.copy(self.original)
        self.speak("Original text copied")
