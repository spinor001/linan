"""Fetch pinned Systran faster-whisper model files without credentials."""
import argparse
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
LARGE_REV = "edaa852ec7e145841d8ffdb056a99866b5f0a478"
LARGE_FILES = {
    "config.json": "75336feae814999bae6ccccdecf177639ffc6f9d",
    "preprocessor_config.json": "931c77a740890c46365c7ae0c9d350ba3cca908f",
    "tokenizer.json": "3a5e2ba63acdcac9a19ba56cf9bd27f185bfff61",
    "vocabulary.json": "0adcd01e7c237205d593b707e66dd5d7bc785d2d",
    "model.bin": "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1",
}


def verified(path, digest):
    if not path.is_file():
        return False
    # Git blob IDs for repository files, SHA-256 for the large LFS weight file.
    check = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            check.update(chunk)
    return check.hexdigest() == digest


def install(model):
    revision, files = (LARGE_REV, LARGE_FILES) if model == "large-v3" else (REV, FILES)
    dest = Path.home() / ".local/share/freefall" / f"whisper-{model}"
    dest.mkdir(parents=True, exist_ok=True)
    for name, digest in files.items():
        target = dest / name
        if verified(target, digest):
            continue
        print("Downloading", name, flush=True)
        with NamedTemporaryFile(dir=dest, delete=False) as temp:
            path = Path(temp.name)
            try:
                with urlopen(f"https://huggingface.co/Systran/faster-whisper-{model}/resolve/{revision}/{name}",
                             timeout=120) as response:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        temp.write(chunk)
                temp.flush()
                if not verified(path, digest):
                    raise RuntimeError(f"Invalid checksum for {name}")
                path.replace(target)
            finally:
                path.unlink(missing_ok=True)
    print("Whisper verified:", dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", nargs="?", choices=("small", "large-v3"), default="small")
    install(parser.parse_args().model)
