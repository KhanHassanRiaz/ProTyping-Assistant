"""Voice typing: listen on the microphone, recognise online with Google, paste the text."""
import queue
import re
import threading
import time

import keyboard
import pyperclip
import speech_recognition as sr

# Defaults shipped by older versions. They replaced ordinary speech, and they are
# still in the voice_corrections.txt of anyone who has already run the app.
LEGACY_DEFAULT_FIXES = {"i know": "hello", "the and": "friend"}

SILENCE_TIMEOUT = 3.5
PHRASE_LIMIT = 15
CLIPBOARD_RESTORE_DELAY = 0.5

# Held by anything that drives the clipboard and keyboard, so pastes never interleave.
paste_lock = threading.RLock()


def apply_voice_filter(text, fixes):
    """Apply only the user's own corrections; leave everything else as recognised."""
    fixes = {bad: good for bad, good in fixes.items() if LEGACY_DEFAULT_FIXES.get(bad) != good}
    whole = fixes.get(text.strip().lower())
    if whole is not None:
        return whole[:1].upper() + whole[1:]
    return re.sub(r"\S+", lambda m: fixes.get(m.group().lower(), m.group()), text)


def paste_via_clipboard(text):
    with paste_lock:
        try:
            old_clip = pyperclip.paste()
        except Exception:
            old_clip = ""
        pyperclip.copy(text)
        keyboard.release("alt")  # the user may still be holding Alt from Alt+F9
        keyboard.send("ctrl+v")
        # The target app reads the clipboard some time after Ctrl+V arrives.
        time.sleep(CLIPBOARD_RESTORE_DELAY)
        if pyperclip.paste() == text:  # do not overwrite something copied meanwhile
            pyperclip.copy(old_clip)


class _StoppableStream:
    """Reports end of audio once stopped, so listen() returns what it has so far."""

    def __init__(self, stream, stopped):
        self._stream = stream
        self._stopped = stopped

    def read(self, size):
        if self._stopped.is_set():
            return b""
        return self._stream.read(size)

    def __getattr__(self, name):
        return getattr(self._stream, name)


class VoiceSession:
    """One dictation run, from Alt+F9 on until stop() or a silence timeout.

    Recording and recognition run on separate threads, so nothing said while an
    earlier phrase is being recognised gets lost.
    """

    def __init__(self, language, *, paste, speak, beep, get_fixes,
                 mic_factory=sr.Microphone, recognizer=None):
        self.language = language
        self.paste = paste
        self.speak = speak
        self.beep = beep
        self.get_fixes = get_fixes
        self.mic_factory = mic_factory
        if recognizer is None:
            recognizer = sr.Recognizer()
            recognizer.pause_threshold = 0.8
            recognizer.operation_timeout = 10
        # Keep the level measured at start-up. The library otherwise raises it while
        # the user speaks, until quieter words count as silence and are cut off.
        recognizer.dynamic_energy_threshold = False
        self.recognizer = recognizer
        self.stopped = threading.Event()

    def stop(self):
        self.stopped.set()

    def run(self):
        phrases = queue.Queue()
        worker = threading.Thread(target=self._recognize_phrases, args=(phrases,), daemon=True)
        worker.start()
        mic_failed = False
        try:
            self._record(phrases)
        except Exception:
            mic_failed = True
        finally:
            timed_out = not self.stopped.is_set() and not mic_failed
            self.stop()
            if timed_out:
                self.beep(500, 200)
            phrases.put(None)
        worker.join()
        if mic_failed:
            self.speak("Microphone is not available")

    def _record(self, phrases):
        with self.mic_factory() as source:
            source.stream = _StoppableStream(source.stream, self.stopped)
            try:
                self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
            except Exception:
                pass
            if self.stopped.is_set():
                return
            self.beep(1000, 200)  # only now is it safe to start speaking
            while not self.stopped.is_set():
                try:
                    audio = self.recognizer.listen(source, timeout=SILENCE_TIMEOUT,
                                                   phrase_time_limit=PHRASE_LIMIT)
                except sr.WaitTimeoutError:
                    return
                if audio.frame_data:
                    # A phrase cut off by stop() is often just silence.
                    phrases.put((audio, self.stopped.is_set()))

    def _recognize_phrases(self, phrases):
        while True:
            item = phrases.get()
            if item is None:
                return
            audio, cut_off = item
            try:
                text = self.recognizer.recognize_google(audio, language=self.language)
            except sr.UnknownValueError:
                if not cut_off:
                    self.beep(400, 150)
                continue
            except sr.RequestError:
                self._fail("Voice typing needs an internet connection")
                return
            except Exception:
                self._fail("Voice typing failed")
                return
            if not text:
                continue
            try:
                self.paste(apply_voice_filter(text, self.get_fixes()) + " ")
            except Exception:
                self._fail("Could not type the text")
                return

    def _fail(self, message):
        self.stop()
        self.speak(message)
