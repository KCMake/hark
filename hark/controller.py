"""Decides what a key press means. Pure logic: no macOS, no audio, easy to test.

  hold            record while held, finish on release
  double-tap      hands-free: keeps recording until the next press
  Esc             throw the recording away
  any other key   while holding: you meant a shortcut (Option+E), so cancel
"""
import time

TAP = 0.25          # shorter than this is a tap, not a hold
DOUBLE_TAP = 0.40   # max gap between two taps


class Controller:
    def __init__(self, on_start, on_finish, on_cancel, max_seconds=300, clock=time.monotonic):
        self.on_start, self.on_finish, self.on_cancel = on_start, on_finish, on_cancel
        self.max_seconds, self.clock = max_seconds, clock
        self.state = "idle"      # idle | holding | handsfree
        self.mode = None         # dictate | command
        self.started = 0.0
        self.last_tap = (None, float("-inf"))
        self.second_tap = False

    def press(self, mode):
        now = self.clock()
        if self.state == "handsfree":
            self._end(self.on_finish)
        elif self.state == "holding":     # both hotkeys together
            self._end(self.on_cancel)
        else:
            tap_mode, tap_time = self.last_tap
            self.second_tap = tap_mode == mode and now - tap_time < DOUBLE_TAP
            self.state, self.mode, self.started = "holding", mode, now
            if self.on_start(mode) is False:   # e.g. no microphone
                self.state = "idle"

    def release(self, mode):
        if self.state != "holding" or mode != self.mode:
            return
        now = self.clock()
        if now - self.started >= TAP:
            self._end(self.on_finish)
        elif self.second_tap:
            self.state = "handsfree"
        else:
            self._end(self.on_cancel)
            self.last_tap = (mode, now)

    def other_key(self, is_escape=False):
        if self.state == "holding" or (self.state == "handsfree" and is_escape):
            self._end(self.on_cancel)

    def tick(self):
        if self.state != "idle" and self.clock() - self.started > self.max_seconds:
            self._end(self.on_finish)

    def _end(self, callback):
        mode, self.state = self.mode, "idle"
        self.last_tap = (None, float("-inf"))
        callback(mode)
