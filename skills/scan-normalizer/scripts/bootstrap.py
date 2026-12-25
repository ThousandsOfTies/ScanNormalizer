"""Provision the skill's private runtime. Only the standard library is needed."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
from contextlib import contextmanager

SCRIPTS = Path(__file__).resolve().parent
REQUIREMENTS = SCRIPTS.parent / "requirements-ocr.txt"
PYTHON = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
FLAGS = ["-I", "-B", "-X", "utf8"]
PROBE = """
from importlib.metadata import version
import sys
assert sys.version_info[:2] == (3, 11)
assert version("ndlocr-lite") == "2.0.0"
assert tuple(map(int, version("pymupdf").split(".")[:3])) >= (1, 24, 2)
import numpy, PIL.Image, pymupdf, onnxruntime, ocr, model_download
"""
PREFETCH = """
from pathlib import Path
import model_download as md
for name, digest in md.MODELS.values():
    md.get_model_path(name, digest, Path(md.__file__).parent / "model")
print("ScanNormalizer: OCR models ready.")
"""


def ready(exe):
    if not exe.is_file():
        return False
    try:
        return subprocess.run([exe, *FLAGS, "-c", PROBE], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


@contextmanager
def setup_lock(root):
    """OS releases the lock automatically after a crash or Ctrl+C."""
    with (root / "setup.lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            until = time.monotonic() + 900
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= until:
                        raise TimeoutError("Another ScanNormalizer setup is still running")
                    time.sleep(.5)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def provision(root):
    # Reuse working legacy installations without modifying them. Versioned
    # directories let a skill update install changed requirements separately.
    key = hashlib.sha256(REQUIREMENTS.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
    env = root / ("py311-" + key)
    exe = env / PYTHON
    marker = env / ".ready"
    if marker.is_file() and ready(exe):
        return exe
    legacy = root / "venv" / PYTHON
    if ready(legacy):
        return legacy
    root.mkdir(parents=True, exist_ok=True)
    with setup_lock(root):
        if marker.is_file() and ready(exe):
            return exe
        print("ScanNormalizer: preparing private Python 3.11 environment...", file=sys.stderr, flush=True)
        # Never clear a pre-existing directory or run pip against the base interpreter.
        if env.is_symlink() or (env.exists() and not (env / ".scan-normalizer").is_file()):
            raise ValueError(f"Unmanaged environment at {env}. Choose another SCAN_NORMALIZER_HOME.")
        env.mkdir(exist_ok=True)
        (env / ".scan-normalizer").touch()
        subprocess.run([sys.executable, *FLAGS, "-m", "venv", env], check=True)
        subprocess.run([exe, *FLAGS, "-m", "pip", "--isolated", "--require-virtualenv",
                        "--disable-pip-version-check", "--no-input", "install", "--quiet",
                        "--only-binary=:all:", "-r", REQUIREMENTS], check=True)
        subprocess.run([exe, *FLAGS, "-c", PROBE], check=True)
        marker.touch()
        return exe


def main(args):
    if sys.version_info[:2] != (3, 11):
        raise ValueError("Use launch.ps1 or launch.sh to select Python 3.11.")
    root = Path(os.environ.get("SCAN_NORMALIZER_HOME") or Path.home()/".cache"/"scan-normalizer")
    exe = provision(root.absolute())
    if args == ["--setup-only"]:
        return subprocess.call([exe, *FLAGS, "-c", PREFETCH])
    compare = args[:1] == ["--compare"]
    target = SCRIPTS / ("compare.py" if compare else "run.py")
    return subprocess.call([exe, *FLAGS, target, *(args[1:] if compare else args)])


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ScanNormalizer setup failed: {error}\nCheck network access, write permission and disk space, then retry.",
              file=sys.stderr)
        sys.exit(2)
