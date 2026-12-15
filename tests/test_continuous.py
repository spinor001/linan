import asyncio
from types import SimpleNamespace

import pytest

from freefall import audio, cli
from freefall.decide.local import LocalDecider
from freefall.safety import KillSwitch


@pytest.mark.parametrize("flag", ["--voice-file", "--text"])
def test_continuous_requires_microphone(flag):
    assert cli.main(["run", "--continuous", flag, "fixture"]) == 2


def test_consecutive_commands(monkeypatch):
    transcripts = iter(["今天是周一", "请打开浏览器", "向下滚动页面", "停止监听。"])
    state = []

    async def mic():
        state.append("open")
        try:
            while True:
                for _ in range(10):
                    yield b"\x00\x20" * 480, 16000
                for _ in range(20):
                    yield bytes(960), 16000
        finally:
            state.append("close")

    async def decode(pcm, rate):
        return next(transcripts)

    async def execute(text):
        assert state[-1] == "close"
        state.append(text)
        return 0

    monkeypatch.setattr(audio, "mic_chunks", mic)
    monkeypatch.setattr(audio, "make_stt", lambda *_: SimpleNamespace(name="test", transcribe=decode))
    assert asyncio.run(cli._continuous_voice(cli.Config(), LocalDecider(), KillSwitch(), execute, print)) == 0
    assert state == ["open", "close", "请打开浏览器", "open", "close", "向下滚动页面", "open", "close"]


@pytest.mark.parametrize("busy", [False, True])
def test_kill_while_idle_or_busy(monkeypatch, busy):
    stop = KillSwitch()
    closed = []

    async def mic():
        try:
            if busy:
                for _ in range(10):
                    yield b"\x00\x20" * 480, 16000
                for _ in range(20):
                    yield bytes(960), 16000
            stop.trigger("Esc x2")
            await asyncio.Future()
        finally:
            closed.append("mic")

    async def execute(text):
        try:
            stop.trigger("Esc x2")
            await asyncio.Future()
        finally:
            closed.append("task")

    monkeypatch.setattr(audio, "mic_chunks", mic)
    monkeypatch.setattr(audio, "make_stt", lambda *_: audio.FakeSTT("打开浏览器"))

    async def run():
        return await asyncio.wait_for(cli._continuous_voice(cli.Config(), LocalDecider(), stop, execute, print), 2)

    assert asyncio.run(run()) == 0
    assert closed == (["mic", "task"] if busy else ["mic"])


def test_continuous_confirms_live_once(monkeypatch):
    prompts = []
    monkeypatch.setattr("freefall.linux.require_x11", lambda: None)
    monkeypatch.setattr("builtins.input", lambda prompt: prompts.append(prompt) or "live")

    async def run(args, cfg):
        assert args.live and args.continuous
        return 0

    monkeypatch.setattr(cli, "_run_async", run)
    assert cli.main(["run", "--voice", "--live", "--continuous", "--provider", "chatgpt:"]) == 0
    assert len(prompts) == 1


def test_record_mp4(monkeypatch, tmp_path):
    from freefall import recording

    monkeypatch.setattr(recording.subprocess, "check_output", lambda *a, **kw: str(tmp_path))
    monkeypatch.setenv("DISPLAY", ":99")
    path = recording.recording_path()
    assert path.parent == tmp_path / "linan"
    assert path.suffix == ".mp4" and path != recording.recording_path()
    args = recording.ffmpeg_args("1280x768", path)
    assert args[-3:] == ["-f", "mp4", str(path)]
    assert "libx264" in args and "aac" in args and "pulse" in args
    assert not cli.build_parser().parse_args(["run", "--continuous"]).record
    assert cli.build_parser().parse_args(["run", "--continuous", "--record"]).record


def test_record_refuses_wayland_before_task(monkeypatch):
    from freefall import recording

    monkeypatch.setattr(recording.sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert asyncio.run(recording.run_recorded(lambda: pytest.fail("unexpected task"))) == 2
