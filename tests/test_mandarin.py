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
    ("把浏览器放到最前面。", True),
    ("浏览下一个帖子", True),
    ("浏览器打开了", False),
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

    monkeypatch.setattr(whisper, "_load_model", lambda size: SimpleNamespace(transcribe=decode))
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
    monkeypatch.setattr(whisper, "_load_model", lambda size: None)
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


def test_gpu_requires_explicit_cuda_and_local_weights(tmp_path, monkeypatch):
    import sys

    for name in ("model.bin", "config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"):
        (tmp_path / name).touch()
    monkeypatch.setattr(whisper, "GPU_MODEL_DIR", tmp_path)
    monkeypatch.setattr(whisper, "_cuda_libraries", lambda: None)
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace(get_cuda_device_count=lambda: 1))
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=lambda path, **kw: kw))
    whisper._load_model.cache_clear()
    try:
        stt = make_stt("whisper:large-v3", Config())
        assert stt.model["device"] == "cuda"
        assert stt.model["compute_type"] == "float16"
        assert stt.model["local_files_only"]
        whisper._load_model.cache_clear()
        monkeypatch.setattr(sys.modules["ctranslate2"], "get_cuda_device_count", lambda: 0)
        with pytest.raises(RuntimeError, match="No CUDA"):
            make_stt("whisper:large-v3", Config())
    finally:
        whisper._load_model.cache_clear()


def test_silero_joins_brief_gaps_and_flushes(monkeypatch):
    pytest.importorskip("faster_whisper")
    from freefall.audio.silero import SileroVAD

    vad = SileroVAD()
    scores = iter([0.8]*4 + [0.0]*16 + [0.8]*3 + [0.1]*21 + [0.8]*4)
    monkeypatch.setattr(vad, "_probability", lambda block: next(scores))
    pcm = bytes(48 * 1024 + 22)
    events = []
    for pos in range(0, len(pcm), 960):
        events += vad.feed(pcm[pos:pos+960])
    assert len(events) == 1 and len(events[0].pcm) == 44 * 1024
    assert len(vad.flush()[0].pcm) == 4 * 1024 + 22
    assert not vad.flush()


def test_listen_uses_configured_gpu(monkeypatch, tmp_path, capsys):
    sizes = []
    monkeypatch.setenv("FREEFALL_STT", "whisper:large-v3")
    monkeypatch.setattr(whisper, "_load_model", sizes.append)
    path = tmp_path / "empty.wav"
    write_wav(path, b"", 16000)
    assert main(["listen", "--voice-file", str(path)]) == 0
    assert sizes == ["large-v3"]
    assert "CUDA FP16" in capsys.readouterr().err


def test_gpu_browser_homophone_and_prompt_echo():
    from types import SimpleNamespace
    from freefall.audio.whisper import MandarinWhisper

    pytest.importorskip("numpy")
    replies = iter(["查看游览器 X.com", "输入游览器", "使用简体中文。", "打开邮箱"])
    stt = MandarinWhisper.__new__(MandarinWhisper)
    stt.size = "large-v3"
    stt.model = SimpleNamespace(transcribe=lambda *a, **kw: ([SimpleNamespace(text=next(replies))], None))
    assert stt._decode(bytes(32000), 16000) == "查看浏览器 X.com"
    assert stt._decode(bytes(32000), 16000) == "输入游览器"
    assert stt._decode(bytes(32000), 16000) == "打开邮箱"
