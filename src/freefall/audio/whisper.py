"""Local Mandarin transcription. Model installation is explicit, never on first use."""
import asyncio
from functools import lru_cache
from pathlib import Path

from .sources import resample

MODEL_DIR = Path.home() / ".local/share/freefall/whisper-small"


@lru_cache(maxsize=1)
def _load_model():
    if not all((MODEL_DIR / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")):
        raise RuntimeError("Whisper Small is missing. Run python3 scripts/install-whisper.py")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Install local speech support with pip install -e '.[whisper]'") from exc
    return WhisperModel(str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=6,
                        local_files_only=True)


class MandarinWhisper:
    name = "whisper:small"
    final_only = True

    def __init__(self):
        self.model = _load_model()

    def _decode(self, pcm, rate):
        import numpy as np

        samples = np.frombuffer(resample(pcm, rate, 16000), dtype="<i2").astype(np.float32) / 32768

        def decode(**hints):
            segments, _ = self.model.transcribe(
                samples, language="zh", beam_size=5, no_repeat_ngram_size=4,
                temperature=0.0, condition_on_previous_text=False, **hints,
            )
            return "".join(segment.text for segment in segments).strip()

        # Desktop nouns improve short commands. Retry without hints if the
        # decoder repeated the vocabulary instead of transcribing speech.
        text = decode(initial_prompt="简体中文。", hotwords="浏览器 文件管理器 网页 窗口 标签页 页面")
        if "浏览器 文件管理器" in text or "简体中文。" in text:
            return decode()
        return text

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        if not pcm:
            return ""
        return await asyncio.to_thread(self._decode, pcm, rate)
