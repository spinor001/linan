import asyncio
from types import SimpleNamespace

import pytest

from freefall.audio import VoicePipeline, make_stt, write_wav
from freefall.audio import whisper
from freefall.audio.sources import wav_chunks
from freefall.cli import main
from freefall.config import Config
from freefall.decide.local import LocalDecider, risk_level


@pytest.mark.parametrize("text,expected", [
    ("请帮我打开浏览器。", True),
    ("向下滚动页面", True),
    ("幫我打開檔案管理器", True),
    ("搜索一下今天的天气", True),
    ("他刚才打开了浏览器", False),
    ("不要打开浏览器", False),
    ("今天的天气真好", False),
])
def test_mandarin_intent(text, expected):
    pipeline = VoicePipeline(None, LocalDecider())
    probability, _ = asyncio.run(pipeline._addressed(text))
    assert (probability >= 0.5) == expected


def test_chinese_risk():
    assert risk_level("点击付款") == 4
    assert risk_level("輸入密碼") == 4


def test_local_voice_waits_for_complete_command(monkeypatch, tmp_path):
    pytest.importorskip("numpy")
    calls = []

    def decode(samples, **kwargs):
        calls.append((len(samples), kwargs["language"]))
        return iter([SimpleNamespace(text="请打开"), SimpleNamespace(text="浏览器")]), None

    monkeypatch.setattr(whisper, "_load_model", lambda: SimpleNamespace(transcribe=decode))
    path = tmp_path / "voice.wav"
    write_wav(path, b"\x00\x20" * 24000, 24000)
    intents = []
    pipe = VoicePipeline(make_stt("whisper:small", Config()), LocalDecider(),
                         partial_every_s=0, on_intent=intents.append)
    asyncio.run(pipe.run(wav_chunks(path, realtime=False)))
    assert calls == [(16000, "zh")]
    assert intents == ["请打开浏览器"]


def test_listen_ignores_cloud_settings(monkeypatch, tmp_path, capsys):
    async def decode(self, pcm, rate):
        return "你好"

    monkeypatch.setenv("FREEFALL_STT", "openai:test")
    monkeypatch.setattr(whisper, "_load_model", lambda: None)
    monkeypatch.setattr(whisper.MandarinWhisper, "transcribe", decode)
    path = tmp_path / "sample.wav"
    write_wav(path, b"\x00\x20" * 8000, 16000)
    assert main(["listen", "--voice-file", str(path)]) == 0
    assert "你好" in capsys.readouterr().out


def test_missing_whisper_never_downloads(monkeypatch, tmp_path):
    monkeypatch.setattr(whisper, "MODEL_DIR", tmp_path)
    whisper._load_model.cache_clear()
    with pytest.raises(RuntimeError, match="install-whisper"):
        make_stt("whisper:small", Config())
