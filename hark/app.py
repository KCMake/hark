"""Menu bar app. The main thread runs the interface, one worker thread runs the
models, so a slow model never freezes the keyboard or the pill."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

if sys.platform != "darwin":
    sys.exit("Hark only runs on macOS.")

from AppKit import (  # noqa: E402
    NSApplication, NSApplicationActivationPolicyAccessory, NSMenu, NSMenuItem,
    NSObject, NSStatusBar, NSTimer, NSVariableStatusItemLength,
)
from PyObjCTools import AppHelper  # noqa: E402

from . import config, mac  # noqa: E402
from .audio import Recorder  # noqa: E402
from .cleanup import LLM  # noqa: E402
from .controller import Controller  # noqa: E402
from .pipeline import Pipeline  # noqa: E402
from .speech import Whisper  # noqa: E402


class MenuTarget(NSObject):
    """Cocoa menus call an Objective-C object; this one forwards to Python."""

    def fire_(self, item):
        self.actions[item.tag()]()


class App:
    def __init__(self):
        self.cfg = config.load()
        self.recorder, self.pill = Recorder(), mac.Pill()
        self.llm = LLM(self.cfg["llm"])
        speech = self.cfg["speech"]
        self.pipeline = Pipeline(self.cfg, Whisper(speech["model"], speech["language"]), self.llm)
        self.controller = Controller(self.begin, self.finish, self.cancel, speech["max_seconds"])
        self.worker, self.side = ThreadPoolExecutor(1), ThreadPoolExecutor(1)
        self.keys, self.last, self.ready, self.pending = None, "", False, 0
        self.build_menu()

        print("Loading the speech model (the first run downloads about 1.6 GB)...")
        self.worker.submit(self.load_model)
        if not mac.trusted(prompt=True):
            print("Waiting for permission: System Settings > Privacy & Security > Accessibility.\n"
                  "Turn on the app you launched this from (Terminal, iTerm, VS Code...).")
        self.timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(1 / 30, True, self.tick)

    # ---- menu ----

    def build_menu(self):
        self.status = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self.status.button().setTitle_("◌")
        menu = NSMenu.alloc().init()
        self.target = MenuTarget.alloc().init()
        self.target.actions = []

        def add(title, action, key=""):
            item = menu.addItemWithTitle_action_keyEquivalent_(title, "fire:", key)
            item.setTarget_(self.target)
            item.setTag_(len(self.target.actions))
            self.target.actions.append(action)
            return item
        self.ai_item = add("AI cleanup", self.toggle_ai)
        self.ai_item.setState_(int(self.cfg["llm"]["enabled"]))
        add("Copy last dictation", self.copy_last)
        menu.addItem_(NSMenuItem.separatorItem())
        add("Edit settings", self.edit_config)
        add("Reload settings", self.reload)
        menu.addItem_(NSMenuItem.separatorItem())
        add("Quit Hark", self.quit, "q")
        self.status.setMenu_(menu)

    def toggle_ai(self):
        on = not self.cfg["llm"]["enabled"]
        self.cfg["llm"]["enabled"] = on
        self.ai_item.setState_(int(on))

    def copy_last(self):
        if self.last:
            mac.copy(self.last)

    def edit_config(self):
        subprocess.Popen(["open", "-t", str(config.USER)])

    def reload(self):
        try:
            self.cfg = config.load()
        except Exception as e:
            print("Settings not reloaded:", e)
            return self.pill.message("Error in settings file", 3)
        self.llm = LLM(self.cfg["llm"])
        self.pipeline.cfg, self.pipeline.llm = self.cfg, self.llm
        self.ai_item.setState_(int(self.cfg["llm"]["enabled"]))
        self.pill.message("Settings reloaded", 1.2)

    def quit(self):
        self.recorder.stop()
        AppHelper.stopEventLoop()

    # ---- recording (main thread) ----

    def tick(self, _):
        if self.keys is None and mac.trusted():
            self.keys = mac.Keys(self.controller, self.cfg["keys"]["dictate"], self.cfg["keys"]["command"])
            print("Keyboard permission OK.")
        if self.controller.state != "idle":
            self.pill.level(self.recorder.level)
            self.controller.tick()

    def begin(self, mode):
        if not self.ready:
            self.pill.message("Still loading...", 1.2)
            return False
        try:
            self.recorder.start()
        except Exception as e:
            print("Microphone error:", e)
            self.pill.message("Can't open microphone", 2.5)
            return False
        self.pill.listening(mode == "command")
        if self.cfg["llm"]["enabled"]:
            self.side.submit(self.warm_llm, self.llm)

    def cancel(self, mode):
        self.recorder.stop()
        self.pill.hide()

    def finish(self, mode):
        audio = self.recorder.stop()
        app_id = mac.front_app()
        selection = mac.selected_text() if mode == "command" else ""
        self.pill.message("Thinking...")
        self.pending += 1
        self.worker.submit(self.process, audio, mode, selection, app_id)

    # ---- worker threads ----

    def load_model(self):
        try:
            self.pipeline.speech.warm_up()
        except Exception as e:
            print("Could not load the speech model:", e)
            return AppHelper.callAfter(self.status.button().setTitle_, "⚠")
        AppHelper.callAfter(self.model_ready)

    def warm_llm(self, llm):
        try:
            llm.warm_up()
        except Exception:
            pass        # not running: the rules version is used

    def process(self, audio, mode, selection, app_id):
        try:
            text, error = self.pipeline.run(audio, mode, selection, app_id), None
        except RuntimeError as e:
            text, error = "", str(e)
        except Exception as e:
            print("Error:", repr(e))
            text, error = "", "Something went wrong"
        AppHelper.callAfter(self.deliver, text, error, mode)

    # ---- back on the main thread ----

    def model_ready(self):
        self.ready = True
        self.status.button().setTitle_("◉")
        key = self.cfg["keys"]["dictate"].replace("_", " ")
        print(f"Ready. Hold {key} and talk.")

    def deliver(self, text, error, mode):
        self.pending -= 1
        recording = self.controller.state != "idle"     # already on the next one
        if error:
            if not recording:
                self.pill.message(error, 1.8)
            return
        self.last = text
        mac.paste(text + (" " if self.cfg["output"]["trailing_space"] and mode == "dictate" else ""))
        if not recording and not self.pending:
            self.pill.hide()


def main():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)   # no Dock icon
    hark = App()      # keep a reference while the event loop runs  # noqa: F841
    AppHelper.runEventLoop(installInterrupt=True)


if __name__ == "__main__":
    main()
