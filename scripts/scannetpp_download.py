"""Resumable ScanNet++ downloader that never prints or logs the token (D-28).

Replaces the official ``download_scannetpp.py``, which prints the token. Standard library only, so it
runs with the server's system Python (3.10+).

    # the token comes from the environment only (SCANNETPP_TOKEN); SGC_DATA is a folder outside this repository
    python3 scripts/scannetpp_download.py --root "$SGC_DATA" \\
        --scenes-file splits/nvs_sem_val.txt --groups required useful pointcloud --workers 2

Layout under ``--root`` mirrors the official script (``data/<scene>/iphone/...``, ``splits/``, ``metadata/``),
so the official toolkit works on it unchanged.

Per asset:
1. Download to ``<file>.part``, resuming with an HTTP Range request if the part exists.
2. Check the byte count against ``Content-Length``.
3. For zips, test every member's CRC, extract next to the zip (as the official script does) and delete the zip.
4. Write a state record to ``.state/<scene>/<asset>.json``. A re-run skips assets that have one.

Log lines contain only scene ids, asset names, byte counts and status.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT_URL = "https://scannetpp.mlsg.cit.tum.de/scannetpp/download/v2?version=v1&token={token}&file={path}"

# asset name -> remote path relative to data/<scene>/ ; zips are extracted into the zip's directory
GROUPS = {
    "required": {
        "iphone_video": "iphone/rgb.mkv",
        "iphone_depth": "iphone/depth.zip",
        "iphone_pose_intrinsic_imu": "iphone/pose_intrinsic_imu.zip",
        "iphone_colmap": "iphone/colmap.zip",
        "scan_mesh": "scans/mesh_aligned_0.05.zip",
        "scan_mesh_segs": "scans/segments.zip",
        "scan_anno_json": "scans/segments_anno.zip",
    },
    "useful": {
        "scan_sem_mesh": "scans/mesh_aligned_0.05_semantic.zip",
        "iphone_video_mask": "iphone/rgb_mask.zip",
        "iphone_exif": "iphone/exif.zip",
        "iphone_nerfstudio": "iphone/nerfstudio/transforms.zip",
        "scan_mesh_mask": "scans/mesh_aligned_0.05_mask.txt",
    },
    "pointcloud": {
        "scan_pc": "scans/pc_aligned.zip",
        "scan_pc_mask": "scans/pc_aligned_mask.txt",
    },
}
META_FILES = [
    "splits/nvs_sem_train.txt",
    "splits/nvs_sem_val.txt",
    "splits/nvs_test.txt",
    "splits/sem_test.txt",
    "splits/nvs_test_iphone.txt",
    "metadata/scene_types.json",
    "metadata/semantic_classes.txt",
    "metadata/instance_classes.txt",
    "metadata/semantic_benchmark/top100.txt",
    "metadata/semantic_benchmark/top100_instance.txt",
    "metadata/semantic_benchmark/map_benchmark.csv",
]
CHUNK = 8 * 1024 * 1024
RETRIES = 6
_log_lock = threading.Lock()


def log(*parts: object) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + " ".join(str(p) for p in parts)
    with _log_lock:
        print(line, flush=True)


def token() -> str:
    value = os.environ.get("SCANNETPP_TOKEN", "").strip().strip('"').strip("'")
    if not value:
        sys.exit("SCANNETPP_TOKEN is not set")
    return value


def safe(error: BaseException) -> str:
    """Error text with the token removed (urllib errors may contain the URL)."""
    return f"{type(error).__name__}: {error}".replace(token(), "<token>")


def fetch(remote: str, target: Path) -> int:
    """Download one remote file to ``target`` via ``target.part``, resuming if possible. Returns its size."""
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    url = ROOT_URL.format(token=token(), path=remote)
    for attempt in range(1, RETRIES + 1):
        have = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                if have and response.status != 206:  # server ignored Range: start over
                    have = 0
                    part.unlink()
                length = response.headers.get("Content-Length")
                total = have + int(length) if length is not None else None
                with part.open("ab" if have else "wb") as out:
                    shutil.copyfileobj(response, out, CHUNK)
            size = part.stat().st_size
            if total is not None and size != total:
                raise OSError(f"size {size} != expected {total}")
            part.replace(target)
            return size
        except urllib.error.HTTPError as error:
            if error.code == 416 and have:  # part already complete
                part.replace(target)
                return target.stat().st_size
            if error.code in (401, 403, 404, 406):
                raise RuntimeError(f"HTTP {error.code}") from None
            log("retry", remote.split("/", 2)[-1], attempt, safe(error))
        except (OSError, urllib.error.URLError) as error:
            log("retry", remote.split("/", 2)[-1], attempt, safe(error))
        time.sleep(min(60, 5 * attempt))
    raise RuntimeError(f"gave up after {RETRIES} attempts")


def extract(archive: Path) -> dict[str, int]:
    """CRC-test and extract a zip next to itself, then delete it. Returns {member path: unpacked bytes}."""
    with zipfile.ZipFile(archive) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CRC error in member {bad}")
        members = zf.infolist()
        for m in members:
            if m.filename.startswith("/") or ".." in Path(m.filename).parts:
                raise RuntimeError(f"unsafe member path {m.filename}")
        zf.extractall(archive.parent)
    archive.unlink()
    return {m.filename: m.file_size for m in members if not m.is_dir()}


def get_asset(root: Path, scene: str, name: str, remote_rel: str) -> dict:
    state_file = root / ".state" / scene / f"{name}.json"
    if state_file.exists():
        return json.loads(state_file.read_text())
    remote = f"data/{scene}/{remote_rel}"
    target = root / remote
    start = time.time()
    downloaded = fetch(remote, target)
    record = {"scene": scene, "asset": name, "remote": remote_rel, "downloaded_bytes": downloaded}
    if target.suffix == ".zip":
        record["members"] = extract(target)  # paths relative to the zip's directory
        record["unpacked_bytes"] = sum(record["members"].values())
    record["seconds"] = round(time.time() - start, 1)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(record))
    mb_s = downloaded / 1e6 / max(record["seconds"], 0.1)
    log("done", scene, name, downloaded, "B", f"{mb_s:.1f} MB/s")
    return record


def get_scene(root: Path, scene: str, assets: dict[str, str]) -> bool:
    ok = True
    for name, remote_rel in assets.items():
        try:
            get_asset(root, scene, name, remote_rel)
        except Exception as error:  # keep going with the other assets; a re-run retries this one
            ok = False
            log("FAILED", scene, name, safe(error))
    log("scene", scene, "complete" if ok else "INCOMPLETE")
    return ok


def root_folder(text: str) -> Path:
    """``--root`` as a path. An empty value (an unset ``$SGC_DATA``) would mean the current folder, so it is refused."""
    if not text.strip():
        raise argparse.ArgumentTypeError("empty path (is SGC_DATA set?)")
    return Path(text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=root_folder, required=True)
    parser.add_argument("--scenes", default="", help="comma-separated scene ids")
    parser.add_argument("--scenes-file", type=Path, help="text file with one scene id per line (relative to --root)")
    parser.add_argument("--groups", nargs="+", default=["required"], choices=sorted(GROUPS))
    parser.add_argument("--workers", type=int, default=2, help="scenes downloaded in parallel")
    args = parser.parse_args(argv)
    token()  # fail early without a token

    for meta in META_FILES:
        target = args.root / meta
        if not target.exists():
            try:
                fetch(meta, target)
            except Exception as error:
                log("FAILED", "meta", meta, safe(error))

    scenes = [s for s in args.scenes.split(",") if s]
    if args.scenes_file:
        path = args.scenes_file if args.scenes_file.is_absolute() else args.root / args.scenes_file
        scenes += [line.strip() for line in path.read_text().splitlines() if line.strip()]
    assets: dict[str, str] = {}
    for group in args.groups:
        assets.update(GROUPS[group])
    log("start", len(scenes), "scenes,", len(assets), "assets each:", " ".join(assets))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda s: get_scene(args.root, s, assets), scenes))
    failed = [s for s, ok in zip(scenes, results, strict=True) if not ok]
    log("finished", len(scenes) - len(failed), "complete,", len(failed), "incomplete:", " ".join(failed) or "-")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
