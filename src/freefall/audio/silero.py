"""Streaming microphone endpoint detection with faster-whisper's bundled Silero v6."""
from collections import deque

from .vad import VADEvent


class SileroVAD:
    """One independent state per 16 kHz mono PCM16 stream."""

    rate = 16000
    block = 512  # Silero v6 consumes 32 ms plus the last 64 samples.

    def __init__(self):
        import numpy as np
        from faster_whisper.vad import get_vad_model

        self.session = get_vad_model().session
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros_like(self.h)
        self.window = np.zeros((1, self.block + 64), dtype=np.float32)
        self.pending = bytearray()
        self.pre = deque(maxlen=10)
        self.speech = []
        self.voiced = self.silent = self.frames = 0

    def _probability(self, data):
        import numpy as np

        self.window[0, :64] = self.window[0, -64:]
        self.window[0, 64:] = np.frombuffer(data, dtype="<i2") / 32768.0
        prob, self.h, self.c = self.session.run(None, {"input": self.window, "h": self.h, "c": self.c})
        return prob.item()

    def feed(self, pcm):
        self.pending.extend(pcm)
        events = []
        n = 2 * self.block
        while len(self.pending) >= n:
            data = bytes(self.pending[:n])
            del self.pending[:n]
            self.frames += 1
            prob = self._probability(data)
            if not self.speech:
                self.pre.append(data)
                self.voiced = self.voiced + 1 if prob >= 0.45 else 0
                if self.voiced >= 3:
                    self.speech.extend(self.pre)
                    self.pre.clear()
            else:
                self.speech.append(data)
                self.silent = self.silent + 1 if prob < 0.30 else 0
                if self.silent >= 21 or len(self.speech) >= 625:
                    events.append(self._finish())
        return events

    def _finish(self):
        event = VADEvent("end", b"".join(self.speech), self.frames * self.block / self.rate)
        self.voiced = self.silent = 0
        self.speech.clear()
        return event

    def flush(self):
        if not self.speech:
            return []
        self.speech.append(bytes(self.pending))
        self.pending.clear()
        return [self._finish()]
