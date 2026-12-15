"""Xorg input through XTEST, with a separate XI 2.1 raw device monitor."""
import select
import struct
from contextlib import closing

from Xlib import X, XK
from Xlib.display import Display
from Xlib.ext import xinput as xi, xtest

from ..linux import require_x11
from .interrupt import ESC_KEYCODE

_NAMES = {
    "control": "Control_L", "option": "Alt_L", "cmd": "Super_L", "shift": "Shift_L",
    "rightcontrol": "Control_R", "rightoption": "Alt_R", "rightcmd": "Super_R", "rightshift": "Shift_R",
    "delete": "BackSpace", "forwarddelete": "Delete", "pageup": "Prior", "pagedown": "Next",
    "capslock": "Caps_Lock", "space": "space", "\n": "Return", "\r": "Return", "\t": "Tab",
}


class LinuxBackend:
    name = "xtest"

    def __init__(self):
        require_x11()
        self.display = Display()
        if not self.display.has_extension("XTEST"):
            self.display.close()
            raise RuntimeError("XTEST is unavailable")

    def close(self):
        self.display.close()

    def _code(self, key):
        symbol = ord(key) if len(key) == 1 and key.isprintable() else XK.string_to_keysym(
            _NAMES.get(key, key.capitalize()))
        code = self.display.keysym_to_keycode(symbol) if symbol else 0
        if not code:
            raise ValueError(f"Key unavailable on this X11 layout: {key!r}")
        return code

    def _send(self, kind, code):
        xtest.fake_input(self.display, kind, code)

    def _tap(self, key):
        code = self._code(key)
        self._send(X.KeyPress, code)
        self._send(X.KeyRelease, code)

    def _type(self, char):
        # GTK/IBus Unicode input for characters outside the current layout.
        if not char.isascii():
            ctrl, shift = self._code("control"), self._code("shift")
            self._send(X.KeyPress, ctrl)
            self._send(X.KeyPress, shift)
            try:
                self._tap("u")
            finally:
                self._send(X.KeyRelease, shift)
                self._send(X.KeyRelease, ctrl)
            for digit in format(ord(char), "x"):
                self._tap(digit)
            self._tap("space")
            return
        code = self._code(char)
        shift = char.isprintable() and self.display.keycode_to_keysym(code, 0) != ord(char)
        if shift:
            if self.display.keycode_to_keysym(code, 1) != ord(char):
                raise ValueError("Unsupported keyboard layout")
            self._send(X.KeyPress, self._code("shift"))
        try:
            self._tap(char)
        finally:
            if shift:
                self._send(X.KeyRelease, self._code("shift"))

    def post(self, ev):
        if ev.kind in ("mouse_move", "mouse_drag"):
            xtest.fake_input(self.display, X.MotionNotify, x=int(ev.x), y=int(ev.y))
        elif ev.kind in ("mouse_down", "mouse_up"):
            self._send(X.ButtonPress if ev.kind == "mouse_down" else X.ButtonRelease,
                       {"left": 1, "middle": 2, "right": 3}[ev.button])
        elif ev.kind == "scroll":
            for delta, button in ((ev.dy, 4), (ev.dx, 6)):
                for _ in range(abs(delta)):
                    self._send(X.ButtonPress, button + (delta < 0))
                    self._send(X.ButtonRelease, button + (delta < 0))
        elif ev.kind in ("key_down", "key_up"):
            self._send(X.KeyPress if ev.kind == "key_down" else X.KeyRelease, self._code(ev.key))
        elif ev.kind == "unicode":
            if ev.flags:
                raise ValueError("Release modifiers before typing")
            for char in ev.text:
                self._type(char)
        else:
            raise ValueError(ev.kind)
        self.display.sync()


def _handle_raw(monitor, event, synthetic, escape, kind):
    # python-xlib leaves xXIRawEvent unparsed after the 10-byte GE header.
    detail, source, _, flags = struct.unpack_from("=IHHI", event.data, 6)
    if source in synthetic or (event.evtype == xi.RawKeyPress and flags & (1 << 16)):
        return
    monitor.handle(kind, ESC_KEYCODE if detail == escape else None, False)


def run_hook(monitor):
    require_x11()
    with closing(Display()) as d:
        opcode = d.query_extension(xi.extname).major_opcode
        version = xi.XIQueryVersion(display=d.display, opcode=opcode, major_version=2, minor_version=1)
        if (version.major_version, version.minor_version) < (2, 1):
            raise RuntimeError("XInput 2.1 required to distinguish XTEST input")
        synthetic = {dev.deviceid for dev in d.xinput_query_device(xi.AllDevices).devices
                     if dev.name in ("Virtual core XTEST pointer", "Virtual core XTEST keyboard")}
        escape = d.keysym_to_keycode(XK.XK_Escape)
        if not escape or len(synthetic) != 2:
            raise RuntimeError("Cannot identify Escape or XTEST devices")
        kinds = {xi.RawKeyPress: "key_down", xi.RawButtonPress: "mouse_down", xi.RawMotion: "mouse_move"}
        errors = []
        d.set_error_handler(lambda error, request: errors.append(error))
        d.screen().root.xinput_select_events([(xi.AllMasterDevices, sum(1 << k for k in kinds))])
        d.sync()
        if errors:
            raise RuntimeError(str(errors[0]))
        monitor._ready.set()
        while not monitor._shutdown.is_set():
            if not d.pending_events() and not select.select([d], [], [], 0.1)[0]:
                continue
            event = d.next_event()
            if getattr(event, "extension", None) != opcode or event.evtype not in kinds:
                continue
            _handle_raw(monitor, event, synthetic, escape, kinds[event.evtype])
