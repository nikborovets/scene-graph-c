"""Check a ScanNet++ download made by ``scannetpp_download.py`` for completeness.

For every scene and expected asset:
1. A state record exists, so the download finished, the size matched Content-Length and zip CRCs passed.
2. The downloaded byte count equals the size measured independently beforehand
   (``docs/measurements/scannetpp_sizes_nvs_sem_val.csv``), wherever the CSV has that asset.
3. Every file is on disk with the recorded size: the zip members for zipped assets, the file itself otherwise.

    python3 scripts/scannetpp_verify.py --root "$SGC_DATA" \\
        --scenes-file splits/nvs_sem_val.txt --groups required useful pointcloud \\
        --csv docs/measurements/scannetpp_sizes_nvs_sem_val.csv

Standard library only (runs on Python 3.10+).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scannetpp_download import GROUPS  # noqa: E402  (same asset list as the downloader)


def check_scene(root: Path, scene: str, assets: dict[str, str], measured: dict[str, str]) -> tuple[list[str], int]:
    problems, on_disk = [], 0
    for name, remote_rel in assets.items():
        state = root / ".state" / scene / f"{name}.json"
        if not state.exists():
            problems.append(f"{name}: not downloaded")
            continue
        record = json.loads(state.read_text())
        expected = measured.get(f"{name}_download_B")
        if expected not in (None, "") and int(expected) != record["downloaded_bytes"]:
            problems.append(f"{name}: {record['downloaded_bytes']} B != measured {expected} B")
        base = root / "data" / scene / remote_rel
        files = (
            {base.parent / member: size for member, size in record["members"].items()}
            if "members" in record
            else {base: record["downloaded_bytes"]}
        )
        for path, size in files.items():
            if not path.is_file():
                problems.append(f"{name}: missing {path.relative_to(root)}")
            elif path.stat().st_size != size:
                problems.append(f"{name}: {path.name} is {path.stat().st_size} B, expected {size} B")
            else:
                on_disk += size
    return problems, on_disk


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--scenes-file", type=Path, required=True, help="one scene id per line (relative to --root)")
    parser.add_argument("--groups", nargs="+", default=["required"], choices=sorted(GROUPS))
    parser.add_argument("--csv", type=Path, help="measured sizes, one row per scene")
    args = parser.parse_args(argv)

    scenes_path = args.scenes_file if args.scenes_file.is_absolute() else args.root / args.scenes_file
    scenes = [line.strip() for line in scenes_path.read_text().splitlines() if line.strip()]
    assets: dict[str, str] = {}
    for group in args.groups:
        assets.update(GROUPS[group])
    measured: dict[str, dict[str, str]] = {}
    if args.csv:
        with args.csv.open() as f:
            measured = {row["scene_id"]: row for row in csv.DictReader(f)}

    bad, total = 0, 0
    for scene in scenes:
        problems, on_disk = check_scene(args.root, scene, assets, measured.get(scene, {}))
        total += on_disk
        print(f"{scene} {'OK' if not problems else 'PROBLEMS'} {on_disk / 1e9:.2f} GB")
        for problem in problems:
            print(f"    {problem}")
        bad += bool(problems)
    print(f"{len(scenes) - bad}/{len(scenes)} scenes complete, {total / 1e9:.1f} GB verified on disk")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
