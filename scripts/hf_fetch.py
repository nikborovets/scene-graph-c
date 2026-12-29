"""Fetch selected files of a public Hugging Face model repo into a plain directory (D-29).

Equivalent to ``hf download <repo> --local-dir <dir> --include "*.safetensors" "*.json" "*.txt"`` for servers
without ``huggingface_hub``. Standard library only (Python 3.10+). Each file is checked against the size and,
for LFS files, the SHA-256 that the Hugging Face API reports. Existing files that pass the check are skipped.

    python3 scripts/hf_fetch.py IDEA-Research/grounding-dino-base "$SGC_WEIGHTS/grounding-dino-base"
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

PATTERNS = ("*.safetensors", "*.json", "*.txt")


def checksum_ok(path: Path, size: int, sha256: str | None) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    if sha256 is None:
        return True
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == sha256


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    repo, out, revision = argv[0], Path(argv[1]), argv[2] if len(argv) == 3 else "main"
    api = f"https://huggingface.co/api/models/{repo}/tree/{revision}?recursive=true"
    with urllib.request.urlopen(api, timeout=60) as response:
        tree = json.load(response)
    files = [e for e in tree if e["type"] == "file" and any(fnmatch.fnmatch(e["path"], p) for p in PATTERNS)]
    failed = 0
    for entry in files:
        path, size = out / entry["path"], entry["size"]
        sha256 = entry.get("lfs", {}).get("oid")
        if checksum_ok(path, size, sha256):
            print("ok (present)", entry["path"], size)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{entry['path']}"
        with urllib.request.urlopen(url, timeout=120) as response, part.open("wb") as f:
            shutil.copyfileobj(response, f, 8 * 1024 * 1024)
        part.replace(path)
        ok = checksum_ok(path, size, sha256)
        failed += not ok
        print("ok" if ok else "CHECKSUM FAILED", entry["path"], size, "sha256" if sha256 else "size only")
    print(f"{repo}: {len(files) - failed}/{len(files)} files ok in {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
