"""Microphone to a 16 kHz mono float32 array, which is what Whisper expects.
Audio stays in memory and is never written to disk."""
import numpy as np

RATE = 16_000
SILENCE = 0.0015    # loudest 50 ms below this = nothing was said


class Recorder:
    def __init__(self):
        self.stream, self.chunks, self.level = None, [], 0.0

    def start(self):
        import sounddevice as sd
        # PortAudio only lists devices at init; redo it so newly
        # connected AirPods are noticed.
        sd._terminate()
        sd._initialize()
        self.chunks, self.level = [], 0.0
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                     callback=self._on_audio)
        self.stream.start()

    def _on_audio(self, data, frames, when, status):
        self.chunks.append(data[:, 0].copy())
        self.level = float(np.sqrt(np.mean(data ** 2)))

    def stop(self) -> np.ndarray:
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        chunks, self.chunks, self.level = self.chunks, [], 0.0
        return np.concatenate(chunks) if chunks else np.zeros(0, np.float32)


def prepare(audio: np.ndarray):
    """Return audio boosted to a normal level (so whispering works), or None if
    silent. Whisper invents text like "Thank you." when it is fed silence."""
    frame = RATE // 20
    if len(audio) < RATE * 0.3:
        return None
    frames = audio[: len(audio) // frame * frame].reshape(-1, frame)
    if np.sqrt((frames ** 2).mean(axis=1)).max() < SILENCE:
        return None
    gain = min(0.9 / max(float(np.abs(audio).max()), 1e-6), 30.0)
    return (audio * max(gain, 1.0)).astype(np.float32)
