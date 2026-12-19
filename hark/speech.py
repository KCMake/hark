"""Speech to text with Whisper on the Mac's GPU through MLX.
Call from ONE thread only: MLX ties its GPU stream to the thread that made it."""
import numpy as np


class Whisper:
    def __init__(self, model, language=""):
        self.model, self.language = model, language or None

    def warm_up(self):
        self._run(np.zeros(16_000, np.float32), None)   # downloads and loads the model

    def transcribe(self, audio, words=()) -> str:
        # Whisper treats the prompt as text that came just before, so listing
        # names here pushes it toward those spellings.
        prompt = "Glossary: " + ", ".join(words) + "." if words else None
        result = self._run(audio, prompt)
        kept = [s["text"] for s in result["segments"]
                if not (s["no_speech_prob"] > 0.6 and s["avg_logprob"] < -1.0)]
        return "".join(kept).strip()

    def _run(self, audio, prompt):
        import mlx_whisper
        return mlx_whisper.transcribe(
            audio, path_or_hf_repo=self.model, language=self.language,
            initial_prompt=prompt, condition_on_previous_text=False, verbose=None)
