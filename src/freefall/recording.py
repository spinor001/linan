"""Record an Xorg session and the default PulseAudio input to a private MP4."""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .linux import require_x11


def recording_path() -> Path:
    try:
        directory = subprocess.check_output(["xdg-user-dir", "VIDEOS"], text=True, timeout=3).strip()
    except (OSError, subprocess.SubprocessError):
        directory = ""
    base = Path(directory) if Path(directory).is_absolute() else Path.home() / "Videos"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return base / "linan" / f"linan-{stamp}-{uuid4().hex[:6]}.mp4"


def ffmpeg_args(size, path):
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
        "-thread_queue_size", "16", "-f", "x11grab", "-framerate", "20",
        "-video_size", size, "-i", os.environ["DISPLAY"],
        "-thread_queue_size", "512", "-f", "pulse", "-i", "default",
        "-map", "0:v", "-map", "1:a", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v", "libx264", "-preset", "ultrafast", "-threads", "5", "-crf", "23",
        "-pix_fmt", "yuv420p", "-g", "40", "-c:a", "aac", "-b:a", "128k", "-ac", "1",
        # Keep completed fragments readable even after an unexpected interruption.
        "-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-flush_packets", "1", "-f", "mp4", str(path),
    ]


async def run_recorded(run):
    try:
        if sys.platform != "linux":
            raise RuntimeError("--record requires Ubuntu on Xorg")
        require_x11()
        from Xlib.display import Display

        with closing(Display()) as display:
            screen = display.screen()
            size = f"{screen.width_in_pixels}x{screen.height_in_pixels}"
        path = recording_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        proc = await asyncio.create_subprocess_exec(*ffmpeg_args(size, path), umask=0o077)
    except Exception as exc:
        print(f"无法启动录制，检查 Xorg、FFmpeg 和麦克风。{exc}", file=sys.stderr)
        return 2

    finished = asyncio.create_task(proc.wait())
    task = None
    try:
        # Wait for the MP4 header before allowing the agent to start.
        for _ in range(100):
            if finished.done() or (path.is_file() and path.stat().st_size):
                break
            await asyncio.wait({finished}, timeout=0.1)
        else:
            print("等待录制启动超时，未启动任务。", file=sys.stderr)
            return 2
        if not finished.done():
            print(f"正在录制整个桌面和麦克风 → {path}", flush=True)
            task = asyncio.create_task(run())
            await asyncio.wait({task, finished}, return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                return task.result()
        print("录制意外停止，已中止本次会话。", file=sys.stderr)
        return 2
    finally:
        if task is not None and not task.done():
            task.cancel()
        if proc.returncode is None:
            try:
                proc.send_signal(signal.SIGINT)
            except ProcessLookupError:
                pass
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if not (await asyncio.wait({finished}, timeout=8))[0]:
            proc.kill()
            await finished
        if path.is_file() and path.stat().st_size:
            print(f"录制已结束。文件位置 {path}", flush=True)
