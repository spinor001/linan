"""Ubuntu regressions. No real desktop, model, or input device required."""
import os
import shutil
import subprocess
import sys
import time
from contextlib import closing

import pytest

from freefall import cli
from freefall.act.interrupt import UserInputMonitor
from freefall.brain.prompt import system_prompt
from freefall.capture.backends import CaptureError, make_backend
from freefall.commands import parse_line
from freefall.safety import KillSwitch, SafetyGate

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Ubuntu desktop")


def test_linux_shortcuts_and_deletion():
    prompt = system_prompt("pixels")
    assert "Ubuntu" in prompt and "ctrl+l" in prompt and "Spotlight" not in prompt
    assert parse_line("press backspace").args["keys"] == ["delete"]
    assert parse_line("press delete").args["keys"] == ["forwarddelete"]
    for combo in ("shift+delete", "rightshift+del", "delete"):
        assert SafetyGate(mode="off").rule_check(parse_line("press " + combo)).action == "confirm"


def test_wayland_never_drives_xwayland(monkeypatch, capsys):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(cli, "_run_async", lambda *_: pytest.fail("unexpected input"))
    args = ["run", "--live", "--yes-live", "--provider", "ollama:test"]
    assert cli.main(args) == 2
    assert "Ubuntu on Xorg" in capsys.readouterr().out
    assert cli.main(args + ["--no-tap"]) == 2
    assert "requires the Esc" in capsys.readouterr().out
    with pytest.raises(CaptureError, match="exclude-app"):
        make_backend("auto", ["private"])
    with pytest.raises(CaptureError, match="Wayland"):
        make_backend("mss")


def test_portal_stream(monkeypatch):
    # Exercise actual GStreamer and the subprocess protocol with a test pattern.
    if not shutil.which("gst-inspect-1.0") or not os.path.exists("/usr/bin/python3"):
        pytest.skip("system GStreamer unavailable")
    from freefall.capture import portal

    for plugin in ("videotestsrc", "appsink", "jpegenc"):
        if subprocess.run(["gst-inspect-1.0", plugin], stdout=subprocess.DEVNULL).returncode:
            pytest.skip("test plugins unavailable")
    if subprocess.run(["/usr/bin/python3", "-I", "-c", "import dbus, gi; gi.require_version('Gst','1.0')"]).returncode:
        pytest.skip("system Python bindings unavailable")
    spawn = subprocess.Popen

    def test_pattern(cmd, **kwargs):
        return spawn([cmd[0], "-c", 'from _screencast import stream; stream("videotestsrc is-live=true")'],
                     cwd=os.path.dirname(cmd[-1]), **kwargs)

    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setattr(portal.subprocess, "Popen", test_pattern)
    with closing(make_backend()) as backend:
        assert backend.grab(backend.display, 160).size == (160, 120)
        assert backend.grab(backend.display, 320).size == (320, 240)
    assert backend.proc.poll() is not None


@pytest.mark.skipif(not shutil.which("Xvfb"), reason="install xvfb for isolated input integration")
def test_xorg_desktop(monkeypatch):
    from Xlib import X
    from Xlib.display import Display
    from freefall.act.backend import live_backend
    from freefall.act.events import OSEvent
    from freefall.capture.displays import cursor_position, pick_display

    with subprocess.Popen(["Xvfb", "-noreset", "-displayfd", "1", "-screen", "0", "800x600x24", "-nolisten", "tcp"],
                          stdout=subprocess.PIPE) as server:
        try:
            number = server.stdout.readline().strip()
            assert number.isdigit()
            monkeypatch.setenv("DISPLAY", ":" + number.decode())
            monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
            monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
            display = pick_display()
            assert make_backend().grab(display, 400).size == (400, 300)
            monitor = UserInputMonitor(KillSwitch()).start()
            try:
                assert not monitor.error
                with closing(Display()) as observer, closing(live_backend()) as backend:
                    root = observer.screen().root
                    root.change_attributes(event_mask=X.KeyPressMask | X.ButtonPressMask)
                    observer.sync()
                    backend.post(OSEvent("mouse_move", 32, 64))
                    backend.post(OSEvent("mouse_down"))
                    backend.post(OSEvent("mouse_up"))
                    backend.post(OSEvent("unicode", text="Hi!"))
                    backend.post(OSEvent("scroll", dy=-1))
                    assert cursor_position() == (32, 64)
                    observer.sync()
                    events = [observer.next_event() for _ in range(observer.pending_events())]
                    assert [e.detail for e in events if e.type == X.ButtonPress] == [1, 5]
                    assert any(e.type == X.KeyPress for e in events)
                    time.sleep(0.15)
                    assert not monitor.error and not monitor.user_events
            finally:
                monitor.stop()
        finally:
            server.terminate()


def test_raw_escape_ignores_xtest_and_repeat():
    import struct
    from types import SimpleNamespace
    from Xlib.ext import xinput as xi
    from freefall.act.linux import _handle_raw

    monitor = UserInputMonitor(KillSwitch())

    def escape(source, flags=0):
        packet = bytes(6) + struct.pack("=IHHI", 9, source, 0, flags)
        event = SimpleNamespace(data=packet, evtype=xi.RawKeyPress)
        _handle_raw(monitor, event, {4, 5}, 9, "key_down")

    escape(5)
    escape(10)
    escape(10, 1 << 16)
    assert monitor.user_events == 1 and not monitor.killswitch.stopped
    escape(10)
    assert monitor.killswitch.stopped
