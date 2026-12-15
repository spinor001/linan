"""Ubuntu session detection and X11 display coordinates."""
import os
from contextlib import closing

from .types import DisplayGeometry

XORG_HINT = "For --live, log out and select Ubuntu on Xorg from the login screen gear menu."


def wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland")


def require_x11():
    if wayland() or not os.environ.get("DISPLAY"):
        raise RuntimeError("A native X11 desktop is required. " + XORG_HINT)


def list_displays():
    import mss

    require_x11()
    with mss.MSS() as sct:
        screens = sct.monitors[1:] or sct.monitors
        screens = sorted(screens, key=lambda m: not m.get("is_primary", False))
        return [DisplayGeometry(i, m["left"], m["top"], m["width"], m["height"], 1, i == 1)
                for i, m in enumerate(screens, 1)]


def cursor_position():
    from Xlib.display import Display

    require_x11()
    with closing(Display()) as display:
        p = display.screen().root.query_pointer()
        return p.root_x, p.root_y
