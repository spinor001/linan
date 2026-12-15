"""Fetch the four pinned Systran/faster-whisper-small model files without credentials."""
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

REV = "536b0662742c02347bc0e980a01041f333bce120"
FILES = {
    "config.json": "e5047537059bd8f182d9ca64c470201585015187",
    "tokenizer.json": "7818adb6de9fa3064d3ff81226fdd675be1f6344",
    "vocabulary.txt": "c9074644d9d1205686f16d411564729461324b75",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
}
DEST = Path.home() / ".local/share/freefall/whisper-small"


def verified(path, digest):
    if not path.is_file():
        return False
    # Git blob IDs for repository files, SHA-256 for the large LFS weight file.
    check = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            check.update(chunk)
    return check.hexdigest() == digest


def install():
    DEST.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = DEST / name
        if verified(target, digest):
            continue
        print("Downloading", name, flush=True)
        with NamedTemporaryFile(dir=DEST, delete=False) as temp:
            path = Path(temp.name)
            try:
                with urlopen(f"https://huggingface.co/Systran/faster-whisper-small/resolve/{REV}/{name}",
                             timeout=120) as response:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        temp.write(chunk)
                temp.flush()
                if not verified(path, digest):
                    raise RuntimeError(f"Invalid checksum for {name}")
                path.replace(target)
            finally:
                path.unlink(missing_ok=True)
    print("Whisper Small verified:", DEST)


if __name__ == "__main__":
    install()
