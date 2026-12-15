"""User-approved, read-only desktop capture under Wayland."""
import io
import select
import subprocess
from pathlib import Path

from PIL import Image

from ..types import DisplayGeometry
from .backends import CaptureError
from .gate import downscale


class PortalBackend:
    name = "wayland-portal"

    def __init__(self):
        helper = Path(__file__).with_name("_screencast.py")
        self.proc = subprocess.Popen(["/usr/bin/python3", "-I", str(helper)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            self.first = self._read(120)
            self.display = DisplayGeometry(1, 0, 0, *self.first.size, 1)
        except BaseException:
            self.close()
            raise

    def _read(self, timeout):
        p = self.proc
        p.stdin.write(b"frame\n")
        p.stdin.flush()
        if not select.select([p.stdout], [], [], timeout)[0]:
            raise CaptureError("Screen sharing timed out")
        size = int.from_bytes(p.stdout.read(4), "big")
        if not 0 < size <= 64 * 1024 * 1024:
            raise CaptureError("Wayland sharing stopped or unavailable. See docs/ubuntu.md")
        with Image.open(io.BytesIO(p.stdout.read(size))) as image:
            return image.convert("RGB")

    def grab(self, display, max_edge):
        frame, self.first = self.first, None
        return downscale(frame if frame is not None else self._read(7), max_edge)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()
