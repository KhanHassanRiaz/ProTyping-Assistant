"""Beeps played as ordinary wave audio.

winsound.Beep is silent on some PCs even though speech is audible there.
"""
import functools
import io
import math
import struct
import winsound
import wave

SAMPLE_RATE = 44100
VOLUME = 16000  # about half of the 16-bit maximum
FADE_SECONDS = 0.005  # avoids a click at the start and end


@functools.lru_cache(maxsize=16)
def _tone(freq, ms):
    count = SAMPLE_RATE * ms // 1000
    fade = int(SAMPLE_RATE * FADE_SECONDS)
    samples = (
        int(VOLUME * min(1, i / fade, (count - i) / fade)
            * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))
        for i in range(count)
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return buffer.getvalue()


def beep(freq, ms):
    try:
        winsound.PlaySound(_tone(freq, ms), winsound.SND_MEMORY)
    except Exception:
        pass
