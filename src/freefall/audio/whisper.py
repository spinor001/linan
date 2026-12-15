"""Local Mandarin transcription. Model installation is explicit, never on first use."""
import asyncio
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

from .sources import resample

MODEL_DIR = Path.home() / ".local/share/freefall/whisper-small"
GPU_MODEL_DIR = MODEL_DIR.with_name("whisper-large-v3")


@lru_cache(maxsize=1)
def _cuda_libraries():
    """Load NVIDIA wheels for this process only, leaving the OS and child processes alone."""
    import ctypes

    libs = []
    for package, folder, names in (
        ("cuda-runtime", "cuda_runtime", ["libcudart.so.12"]),
        ("cuda-nvrtc", "cuda_nvrtc", ["libnvrtc.so.12"]),
        ("cublas", "cublas", ["libcublasLt.so.12", "libcublas.so.12"]),
        ("cudnn", "cudnn", ["libcudnn.so.9"]),
    ):
        try:
            dist = distribution(f"nvidia-{package}-cu12")
        except PackageNotFoundError:
            continue  # CTranslate2 can also use system CUDA libraries.
        for name in names:
            path = dist.locate_file(f"nvidia/{folder}/lib/{name}")
            libs.append(ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL))
    return libs


@lru_cache(maxsize=2)
def _load_model(size="small"):
    gpu = size == "large-v3"
    path = GPU_MODEL_DIR if gpu else MODEL_DIR
    extras = ("preprocessor_config.json", "vocabulary.json") if gpu else ("vocabulary.txt",)
    if not all((path / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json", *extras)):
        raise RuntimeError(f"Whisper {size} is missing. Run python3 scripts/install-whisper.py {size}")
    if gpu:
        _cuda_libraries()
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        extra = "whisper-gpu" if gpu else "whisper"
        raise RuntimeError(f"Install local speech support with pip install -e '.[{extra}]'") from exc
    if gpu:
        import ctranslate2
        if not ctranslate2.get_cuda_device_count():
            raise RuntimeError("No CUDA device available. Select whisper:small to use CPU explicitly.")
    return WhisperModel(str(path), device="cuda" if gpu else "cpu",
                        compute_type="float16" if gpu else "int8", cpu_threads=6,
                        local_files_only=True)


class MandarinWhisper:
    final_only = True

    def __init__(self, size="small"):
        self.size = size
        self.name = f"whisper:{size}"
        self.model = _load_model(size)
        if size == "large-v3":
            self.name += " (CUDA FP16)"

    def make_vad(self, rate):
        from .vad import EnergyVAD

        if self.size == "large-v3" and rate == 16000:
            from .silero import SileroVAD
            return SileroVAD()
        return EnergyVAD(rate=rate)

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
        if self.size == "large-v3":
            text = decode(initial_prompt="使用简体中文。浏览器、文件管理器、网页、窗口、标签页、页面。")
            if "简体中文。" in text or "浏览器、文件管理器、网页" in text:
                text = decode()
            # Correct this homophone only in desktop commands, leaving dictation alone.
            if text.startswith(("打开", "查看", "把", "将", "切换", "关闭")):
                text = text.replace("游览器", "浏览器", 1)
            return text
        text = decode(initial_prompt="简体中文。", hotwords="浏览器 文件管理器 网页 窗口 标签页 页面")
        if "浏览器 文件管理器" in text or "简体中文。" in text:
            return decode()
        return text

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        if not pcm:
            return ""
        return await asyncio.to_thread(self._decode, pcm, rate)
