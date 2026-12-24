import io
import os
import sys
import unittest
import wave
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sounds


class BeepTest(unittest.TestCase):
    def test_beep_is_played_as_a_wave_sound_of_the_asked_length(self):
        # winsound.Beep is silent on some PCs; PlaySound goes the same way as speech.
        with mock.patch.object(sounds.winsound, "PlaySound") as play:
            sounds.beep(1000, 200)
        data, flags = play.call_args[0]
        self.assertEqual(flags, sounds.winsound.SND_MEMORY)
        with wave.open(io.BytesIO(data)) as w:
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 0.2, places=2)

    def test_a_failing_sound_device_does_not_break_the_caller(self):
        with mock.patch.object(sounds.winsound, "PlaySound", side_effect=RuntimeError):
            sounds.beep(500, 100)


if __name__ == "__main__":
    unittest.main()
