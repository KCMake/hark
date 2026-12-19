import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest

from hark import cleanup, config
from hark.audio import RATE, prepare
from hark.controller import Controller
from hark.pipeline import Pipeline


# ---- keys ----

@pytest.fixture
def keys():
    class T:
        now, log = 0.0, []
    t = T()
    t.log = []
    t.c = Controller(lambda m: t.log.append("start"), lambda m: t.log.append("finish:" + m),
                     lambda m: t.log.append("cancel"), 300, lambda: t.now)
    return t


def hit(t, at, up, mode="dictate"):
    t.now = at
    t.c.press(mode)
    t.now = up
    t.c.release(mode)


def test_hold(keys):
    hit(keys, 0, 2)
    assert keys.log == ["start", "finish:dictate"]


def test_single_tap_does_nothing(keys):
    hit(keys, 0, .1)
    assert keys.log == ["start", "cancel"] and keys.c.state == "idle"


def test_double_tap_is_handsfree_until_next_press(keys):
    hit(keys, 0, .1)
    hit(keys, .3, .4)
    assert keys.c.state == "handsfree"
    keys.c.other_key()                       # typing is fine in hands-free
    assert keys.c.state == "handsfree"
    hit(keys, 20, 20.1)
    assert keys.log[-1] == "finish:dictate" and keys.c.state == "idle"
    hit(keys, 20.2, 20.3)                    # the stopping press is not a first tap
    assert keys.c.state == "idle"


def test_slow_taps_are_not_a_double_tap(keys):
    hit(keys, 0, .1)
    hit(keys, 1, 1.1)
    assert keys.c.state == "idle"


def test_shortcut_cancels(keys):
    keys.c.press("command")
    keys.c.other_key()
    keys.c.release("command")
    assert keys.log == ["start", "cancel"]


def test_escape_and_time_limit(keys):
    hit(keys, 0, .1)
    hit(keys, .3, .4)
    keys.c.other_key(is_escape=True)
    assert keys.log[-1] == "cancel"
    keys.now = 10
    keys.c.press("dictate")
    keys.now = 311
    keys.c.tick()
    assert keys.log[-1] == "finish:dictate"


def test_failed_start_returns_to_idle():
    c = Controller(lambda m: False, None, None)
    c.press("dictate")
    c.release("dictate")
    assert c.state == "idle"


# ---- rules ----

@pytest.mark.parametrize("raw,want", [
    ("Um, so I was, uh, thinking about it.", "So I was thinking about it."),
    ("I went to the the store.", "I went to the store."),
    ("He had had enough.", "He had had enough."),
    ("Keep this. Delete me please. Scratch that. Then this.", "Keep this. Then this."),
    ("Wrong thing, scratch that, right thing.", "Right thing."),
    ("First point. New line. Second point.", "First point.\nSecond point."),
    ("Hi Sam. New paragraph. Thanks for coming.", "Hi Sam.\n\nThanks for coming."),
    ("Add a new line to the file.", "Add a new line to the file."),
    ("The umbrella and the album hum.", "The umbrella and the album hum."),
    ("Open main.py and example.com now.", "Open main.py and example.com now."),
    ("Use e.g. this one.", "Use e.g. this one."),
    ("It works. Uh, so ship it.", "It works. So ship it."),
    ("main.py is broken.", "main.py is broken."),
    ("Um.", ""),
    ("你好，我是学生。", "你好，我是学生。"),
])
def test_rules(raw, want):
    assert cleanup.rules(raw) == want


def test_replace_is_whole_word_and_literal():
    assert cleanup.rules("The cog knee repo", {"cog knee": r"Cogni\1"}) == r"The Cogni\1 repo"
    assert cleanup.rules("A category", {"cat": "dog"}) == "A category"


def test_snippet_only_on_whole_phrase():
    s = {"my github": "URL"}
    assert cleanup.snippet("My GitHub.", s) == "URL"
    assert cleanup.snippet("Look at my GitHub.", s) is None


def test_faithful():
    assert cleanup.faithful("meet me at 6pm actually no 7pm", "Meet me at 7pm.")
    assert not cleanup.faithful("what is the capital of france", "Paris, a city on the Seine river.")
    assert not cleanup.faithful("what is the capital of france", "")


# ---- audio ----

def test_silence_and_whispering():
    assert prepare(np.zeros(RATE, np.float32)) is None
    assert prepare(np.ones(100, np.float32)) is None
    quiet = (0.006 * np.sin(np.arange(RATE) / 10)).astype(np.float32)
    assert prepare(quiet).max() > 0.1


# ---- whole pipeline, with a fake model server speaking the real protocol ----

@pytest.fixture
def server():
    class H(BaseHTTPRequestHandler):
        reply, seen = "", []

        def do_POST(self):
            H.seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"choices": [{"message": {"content": H.reply}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    H.url = f"http://127.0.0.1:{s.server_port}/v1"
    yield H
    s.shutdown()


def pipe(tmp_path, said, url):
    cfg = config.load(tmp_path / "config.toml")
    cfg["llm"]["url"] = url

    class Speech:
        def transcribe(self, audio, words):
            return said
    return Pipeline(cfg, Speech(), cleanup.LLM(cfg["llm"]))


AUDIO = np.ones(RATE, np.float32) * 0.1


def test_ai_cleanup(tmp_path, server):
    server.reply = "Meet me at 7pm."
    p = pipe(tmp_path, "Um, meet me at 6pm, actually no, 7pm.", server.url)
    assert p.run(AUDIO, app_id="com.apple.mail") == "Meet me at 7pm."
    assert "professional email" in server.seen[-1]["messages"][0]["content"]


def test_answering_model_is_rejected(tmp_path, server):
    server.reply = "The answer is Paris, located along the Seine."
    p = pipe(tmp_path, "What's the capital of France?", server.url)
    assert p.run(AUDIO) == "What's the capital of France?"


def test_no_server_falls_back_to_rules(tmp_path):
    p = pipe(tmp_path, "Um, hello there.", "http://127.0.0.1:9/v1")
    assert p.run(AUDIO) == "Hello there."


def test_command(tmp_path, server):
    server.reply = "Short."
    p = pipe(tmp_path, "Make it shorter.", server.url)
    assert p.run(AUDIO, "command", "A very long text") == "Short."
    assert "A very long text" in server.seen[-1]["messages"][1]["content"]


def test_command_without_server_never_pastes_the_instruction(tmp_path):
    p = pipe(tmp_path, "Make it shorter.", "http://127.0.0.1:9/v1")
    with pytest.raises(RuntimeError):
        p.run(AUDIO, "command", "text")
