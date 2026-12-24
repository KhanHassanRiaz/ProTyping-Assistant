"""Voice typing tests. Run from the project root: python -m unittest discover tests"""
import os
import sys
import unittest
from unittest import mock

import speech_recognition as sr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import voice

CHUNK = 1024
LOUD = b"\x00\x40" * CHUNK
QUIET = b"\x00\x00" * CHUNK


class FakeStream:
    def __init__(self, chunks, on_exhausted=None):
        self.chunks = list(chunks)
        self.on_exhausted = on_exhausted

    def read(self, size):
        if self.chunks:
            return self.chunks.pop(0)
        if self.on_exhausted:
            self.on_exhausted()
        return QUIET


class FakeMic(sr.AudioSource):
    SAMPLE_RATE = 16000
    SAMPLE_WIDTH = 2
    CHUNK = CHUNK

    def __init__(self, stream, events):
        self.raw_stream = stream
        self.events = events
        self.stream = None

    def __enter__(self):
        self.events.append("mic open")
        self.stream = self.raw_stream
        return self

    def __exit__(self, *args):
        self.stream = None


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.pasted = []
        self.spoken = []
        self.recognizer = sr.Recognizer()
        self.recognizer.dynamic_energy_threshold = False
        self.recognizer.adjust_for_ambient_noise = lambda source, duration: self.events.append("calibrated")

    def make_session(self, mic_factory, recognize):
        self.recognizer.recognize_google = recognize
        return voice.VoiceSession(
            "en-US",
            mic_factory=mic_factory,
            recognizer=self.recognizer,
            paste=self.pasted.append,
            speak=self.spoken.append,
            beep=lambda freq, ms: self.events.append(f"beep {freq}"),
            get_fixes=dict,
        )

    def test_speech_still_being_captured_when_stopped_is_typed(self):
        stream = FakeStream([LOUD] * 8)
        session = self.make_session(lambda: FakeMic(stream, self.events), lambda a, language: "last words")
        stream.on_exhausted = session.stop  # user presses Alt+F9 mid-sentence
        session.run()
        self.assertEqual(self.pasted, ["last words "])

    def test_quieter_words_at_the_end_of_a_sentence_are_kept(self):
        # Levels as measured on a real laptop mic: room 50, loud words 6000.
        softer = b"\xdc\x05" * CHUNK  # 1500
        heard = []

        def recognize(audio, language):
            heard.append(audio.frame_data)
            return "ok"

        self.recognizer.energy_threshold = 250
        self.recognizer.dynamic_energy_threshold = True  # the library's default
        stream = FakeStream([LOUD] * 40 + [softer] * 20 + [QUIET] * 20)
        session = self.make_session(lambda: FakeMic(stream, self.events), recognize)
        session.run()
        self.assertEqual(b"".join(heard).count(softer), 20)

    def test_ready_beep_comes_after_microphone_is_open_and_calibrated(self):
        stream = FakeStream([])
        session = self.make_session(lambda: FakeMic(stream, self.events), lambda a, language: "")
        stream.on_exhausted = session.stop
        session.run()
        self.assertEqual(self.events[:3], ["mic open", "calibrated", "beep 1000"])

    def test_silence_stops_the_session_with_low_beep(self):
        session = self.make_session(lambda: FakeMic(FakeStream([]), self.events), lambda a, language: "")
        session.run()
        self.assertTrue(session.stopped.is_set())
        self.assertIn("beep 500", self.events)
        self.assertEqual(self.pasted, [])

    def test_no_internet_is_spoken(self):
        def offline(audio, language):
            raise sr.RequestError("offline")

        stream = FakeStream([LOUD] * 8 + [QUIET] * 20)
        session = self.make_session(lambda: FakeMic(stream, self.events), offline)
        session.run()
        self.assertEqual(self.spoken, ["Voice typing needs an internet connection"])
        self.assertTrue(session.stopped.is_set())

    def test_unclear_speech_gives_error_beep(self):
        def unclear(audio, language):
            raise sr.UnknownValueError()

        stream = FakeStream([LOUD] * 8 + [QUIET] * 20)
        session = self.make_session(lambda: FakeMic(stream, self.events), unclear)
        session.run()
        self.assertIn("beep 400", self.events)

    def test_missing_microphone_is_spoken(self):
        def no_mic():
            raise OSError("no default input device")

        session = self.make_session(no_mic, lambda a, language: "")
        session.run()
        self.assertEqual(self.spoken, ["Microphone is not available"])
        self.assertTrue(session.stopped.is_set())


class FilterTest(unittest.TestCase):
    def test_recognized_text_is_left_as_is(self):
        text = "Ali sent the ProQuiz file to NASA"
        self.assertEqual(voice.apply_voice_filter(text, {}), text)

    def test_old_harmful_default_corrections_are_ignored(self):
        fixes = {"i know": "hello", "the and": "friend"}
        self.assertEqual(voice.apply_voice_filter("I know", fixes), "I know")

    def test_user_corrections_keep_their_capitals(self):
        fixes = {"pro quiz": "ProQuiz", "khan": "Khan"}
        self.assertEqual(voice.apply_voice_filter("Pro quiz", fixes), "ProQuiz")
        self.assertEqual(voice.apply_voice_filter("ask khan today", fixes), "ask Khan today")


class PasteTest(unittest.TestCase):
    def run_paste(self, during_wait=None):
        clipboard = {"value": "old secret"}
        log = []

        def sleep(seconds):
            log.append(("sleep", seconds))
            if during_wait:
                clipboard["value"] = during_wait

        with mock.patch.object(voice.pyperclip, "paste", lambda: clipboard["value"]), \
                mock.patch.object(voice.pyperclip, "copy", lambda v: clipboard.update(value=v)), \
                mock.patch.object(voice.keyboard, "send", lambda k: log.append(("send", clipboard["value"]))), \
                mock.patch.object(voice.keyboard, "release", lambda k: None), \
                mock.patch.object(voice.time, "sleep", sleep):
            voice.paste_via_clipboard("dictated")
        return clipboard["value"], log

    def test_old_clipboard_returns_only_after_the_app_had_time_to_paste(self):
        value, log = self.run_paste()
        self.assertEqual(log[0], ("send", "dictated"))
        self.assertGreaterEqual(log[1][1], 0.4)
        self.assertEqual(value, "old secret")

    def test_something_copied_meanwhile_is_not_overwritten(self):
        value, _ = self.run_paste(during_wait="newly copied")
        self.assertEqual(value, "newly copied")


if __name__ == "__main__":
    unittest.main()
