"""Everything that talks to macOS: permissions, global keys, pasting, the pill."""
import time

import objc
import Quartz
from AppKit import (
    NSBackingStoreBuffered, NSBezierPath, NSColor, NSEvent, NSFont,
    NSFontAttributeName, NSForegroundColorAttributeName, NSMakeRect, NSPanel,
    NSPasteboard, NSPasteboardItem, NSPasteboardTypeString, NSScreen,
    NSStatusWindowLevel, NSView, NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary, NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel, NSWorkspace,
)
from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
from Foundation import NSString
from PyObjCTools import AppHelper

# name: (key code, bit that is set in the event flags while the key is down)
MODIFIERS = {
    "right_option": (61, 0x40),
    "right_command": (54, 0x10),
    "right_control": (62, 0x2000),
    "right_shift": (60, 0x04),
    "fn": (63, 0x800000),
}
ESCAPE, KEY_C, KEY_V = 53, 8, 9
TERMINALS = {"com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable",
             "com.mitchellh.ghostty", "net.kovidgoyal.kitty"}


def trusted(prompt=False) -> bool:
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))


def front_app() -> str:
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    return str(app.bundleIdentifier() or "") if app else ""


# ---- global keys -----------------------------------------------------------

_ours_until = 0.0      # ignore the Cmd+C / Cmd+V that we send ourselves


class Keys:
    """Listens only. Keys still reach the app in front; nothing is logged."""

    def __init__(self, controller, dictate, command):
        self.controller = controller
        self.hotkeys = {MODIFIERS[dictate][0]: ("dictate", MODIFIERS[dictate][1]),
                        MODIFIERS[command][0]: ("command", MODIFIERS[command][1])}
        self.monitors = [
            NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(1 << 12, self._flags),  # flagsChanged
            NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(1 << 10, self._key),    # keyDown
        ]

    def _flags(self, event):
        if hot := self.hotkeys.get(event.keyCode()):
            mode, bit = hot
            (self.controller.press if event.modifierFlags() & bit else self.controller.release)(mode)

    def _key(self, event):
        if time.monotonic() > _ours_until:
            self.controller.other_key(event.keyCode() == ESCAPE)


def _cmd(key):
    global _ours_until
    _ours_until = time.monotonic() + 0.3
    for down in (True, False):
        e = Quartz.CGEventCreateKeyboardEvent(None, key, down)
        Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)


# ---- text in and out, through the clipboard --------------------------------

def _save(pb):
    return [{t: item.dataForType_(t) for t in item.types()} for item in pb.pasteboardItems() or []]


def _restore(pb, saved):
    pb.clearContents()
    items = []
    for data in saved:
        item = NSPasteboardItem.alloc().init()
        for t, d in data.items():
            if d is not None:
                item.setData_forType_(d, t)
        items.append(item)
    if items:
        pb.writeObjects_(items)


def paste(text):
    """Insert at the cursor, then put the user's clipboard back."""
    if front_app() in TERMINALS:
        text = " ".join(text.split("\n"))     # a pasted newline could run a command
    pb = NSPasteboard.generalPasteboard()
    saved = _save(pb)
    pb.clearContents()
    pb.setString_forType_(text, NSPasteboardTypeString)
    pb.setString_forType_("", "org.nspasteboard.TransientType")   # clipboard managers skip this
    mine = pb.changeCount()
    _cmd(KEY_V)
    # The app reads the clipboard a little later. Skip if the user copied meanwhile.
    AppHelper.callLater(0.6, lambda: _restore(pb, saved) if pb.changeCount() == mine else None)


def selected_text() -> str:
    pb = NSPasteboard.generalPasteboard()
    saved = _save(pb)
    pb.clearContents()
    before = pb.changeCount()
    _cmd(KEY_C)
    deadline = time.monotonic() + 0.4
    while pb.changeCount() == before and time.monotonic() < deadline:
        time.sleep(0.02)
    text = pb.stringForType_(NSPasteboardTypeString) or ""
    _restore(pb, saved)
    return str(text)


def copy(text):
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, NSPasteboardTypeString)


# ---- the floating pill -----------------------------------------------------

W, H, BARS = 190, 38, 18


class PillView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(PillView, self).initWithFrame_(frame)
        if self is not None:
            self.levels, self.text, self.command = [0.0] * BARS, "", False
        return self

    def drawRect_(self, rect):
        NSColor.colorWithWhite_alpha_(0.08, 0.94).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), H / 2, H / 2).fill()
        if self.text:
            attrs = {NSFontAttributeName: NSFont.systemFontOfSize_(12.5),
                     NSForegroundColorAttributeName: NSColor.whiteColor()}
            s = NSString.stringWithString_(self.text)
            size = s.sizeWithAttributes_(attrs)
            s.drawAtPoint_withAttributes_(((W - size.width) / 2, (H - size.height) / 2), attrs)
            return
        (NSColor.systemOrangeColor() if self.command else NSColor.whiteColor()).set()
        left = (W - BARS * 7 + 4) / 2
        for i, level in enumerate(self.levels):
            h = 3 + level * 21
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(left + i * 7, (H - h) / 2, 3, h), 1.5, 1.5).fill()


class Pill:
    """Never takes focus, so the text field you are in stays active."""

    def __init__(self):
        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, H), NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
            NSBackingStoreBuffered, False)
        self.panel.setLevel_(NSStatusWindowLevel)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(NSColor.clearColor())
        self.panel.setIgnoresMouseEvents_(True)
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                          | NSWindowCollectionBehaviorFullScreenAuxiliary)
        self.view = PillView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
        self.panel.setContentView_(self.view)
        self.shown = 0      # so an old message's timer can't hide a newer one

    def _show(self):
        self.shown += 1
        screen = NSScreen.mainScreen().visibleFrame()
        self.panel.setFrameOrigin_((screen.origin.x + (screen.size.width - W) / 2, screen.origin.y + 28))
        self.view.setNeedsDisplay_(True)
        self.panel.orderFrontRegardless()

    def listening(self, command):
        self.view.text, self.view.command, self.view.levels = "", command, [0.0] * BARS
        self._show()

    def level(self, rms):
        self.view.levels = self.view.levels[1:] + [min(1.0, (rms * 12) ** 0.6)]
        self.view.setNeedsDisplay_(True)

    def message(self, text, seconds=None):
        self.view.text = text
        self._show()
        if seconds:
            token = self.shown
            AppHelper.callLater(seconds, lambda: self.hide() if self.shown == token else None)

    def hide(self):
        self.panel.orderOut_(None)
