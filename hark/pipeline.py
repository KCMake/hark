"""recording -> transcript -> finished text"""
import time

from . import cleanup
from .audio import RATE, prepare


class Pipeline:
    def __init__(self, cfg, speech, llm):
        self.cfg, self.speech, self.llm = cfg, speech, llm

    def run(self, audio, mode="dictate", selection="", app_id="", log=print):
        """Return text to insert. Raises RuntimeError with a message for the user."""
        ready = prepare(audio)
        if ready is None:
            raise RuntimeError("Didn't hear anything")
        words = self.cfg["dictionary"].get("words", [])
        t0 = time.perf_counter()
        raw = self.speech.transcribe(ready, words)
        t1 = time.perf_counter()
        if not raw:
            raise RuntimeError("Didn't catch that")

        text = cleanup.rules(raw, self.cfg["dictionary"].get("replace"))
        how = "rules"
        if mode == "command":
            if not self.cfg["llm"]["enabled"]:
                raise RuntimeError("Command mode needs AI cleanup on")
            try:
                text, how = self.llm.command(text, selection), "command"
            except Exception as e:
                log(f"  command failed: {e}")
                raise RuntimeError("AI model not reachable") from e
        elif full := cleanup.snippet(text, self.cfg["snippets"]):
            text, how = full, "snippet"
        elif text and self.cfg["llm"]["enabled"]:
            try:
                text, how = self.llm.clean(text, words, self.cfg["styles"].get(app_id)), "AI"
            except Exception as e:
                log(f"  AI cleanup skipped: {e}")
        if not text:
            raise RuntimeError("Didn't catch that")
        log(f"{len(audio) / RATE:.1f}s audio | speech {t1 - t0:.2f}s | "
            f"{how} {time.perf_counter() - t1:.2f}s")
        return text
