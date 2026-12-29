"""Measure ScanNet++ asset sizes without downloading the assets.

Used for docs/data_budget.md. Two measurements per scene:

* ``heads``: HTTP HEAD on each asset URL gives the download size (Content-Length).
* ``unzip``: for zipped assets, two HTTP Range requests read the zip's central directory,
  which lists the unpacked size of every member. The archive itself is not downloaded.

The token is read from the SCANNETPP_TOKEN environment variable and never printed:
output contains scene ids, asset names and byte counts only. Load it without echoing, e.g.

    set -a; source ../.env.scannetpp; set +a
    python scripts/scannetpp_sizes.py heads 7b6477cb95,c50d2d1d42 > heads.jsonl
    python scripts/scannetpp_sizes.py unzip 7b6477cb95 > unzip.jsonl

Remote paths follow the official download script: assets it unzips are fetched as ``<path>.zip``.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request

ROOT_URL = "https://scannetpp.mlsg.cit.tum.de/scannetpp/download/v2?version=v1&token={token}&file={path}"

# remote path relative to data/<scene_id>/ -> asset name used in the download config
ASSETS = {
    "iphone/rgb.mkv": "iphone_video",
    "iphone/rgb_mask.zip": "iphone_video_mask",
    "iphone/depth.zip": "iphone_depth",
    "iphone/pose_intrinsic_imu.zip": "iphone_pose_intrinsic_imu",
    "iphone/colmap.zip": "iphone_colmap",
    "iphone/nerfstudio/transforms.zip": "iphone_nerfstudio",
    "iphone/exif.zip": "iphone_exif",
    "scans/mesh_aligned_0.05.zip": "scan_mesh",
    "scans/mesh_aligned_0.05_mask.txt": "scan_mesh_mask",
    "scans/segments.zip": "scan_mesh_segs",
    "scans/segments_anno.zip": "scan_anno_json",
    "scans/mesh_aligned_0.05_semantic.zip": "scan_sem_mesh",
    "scans/pc_aligned.zip": "scan_pc",
    "dslr/resized_images.zip": "dslr_resized",
    "dslr/original_images.zip": "dslr_original",
    "panocam/depth.zip": "pano_depth",
}

PAUSE_S = 0.2  # the official script also waits between requests


def _token() -> str:
    token = os.environ.get("SCANNETPP_TOKEN")
    if not token:
        sys.exit("SCANNETPP_TOKEN is not set")
    return token


def _url(path: str) -> str:
    return ROOT_URL.format(token=_token(), path=path)


def _safe(error: Exception) -> str:
    """Error text with the token removed (urllib errors can contain the URL)."""
    return str(error).replace(_token(), "<token>")


def content_length(path: str) -> int | None:
    request = urllib.request.Request(_url(path), method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            length = response.headers.get("Content-Length")
            return int(length) if length else None
    except urllib.error.HTTPError:
        return None


def byte_range(path: str, start: int, end: int | None = None) -> bytes:
    """Bytes [start, end] of a remote file; a negative start means the last -start bytes."""
    spec = f"bytes={start}" if start < 0 else f"bytes={start}-{'' if end is None else end}"
    request = urllib.request.Request(_url(path), headers={"Range": spec})
    with urllib.request.urlopen(request, timeout=60) as response:
        if response.status != 206:
            raise RuntimeError(f"server ignored the Range header (status {response.status})")
        return response.read()


def unpacked_size(path: str) -> tuple[int, int]:
    """(number of members, total unpacked bytes) of a remote zip, from its central directory."""
    tail = byte_range(path, -65_557)  # end-of-central-directory record + longest possible comment
    eocd = tail.rfind(b"PK\x05\x06")
    count, cd_size, cd_offset = struct.unpack("<HII", tail[eocd + 10 : eocd + 20])
    if cd_offset == 0xFFFFFFFF or count == 0xFFFF:  # zip64 end record
        z64 = tail.rfind(b"PK\x06\x06")
        count, cd_size, cd_offset = struct.unpack("<QQQ", tail[z64 + 32 : z64 + 56])
    directory = byte_range(path, cd_offset, cd_offset + cd_size - 1)
    members, total, p = 0, 0, 0
    while directory[p : p + 4] == b"PK\x01\x02":
        size = struct.unpack("<I", directory[p + 24 : p + 28])[0]
        name_len, extra_len, comment_len = struct.unpack("<HHH", directory[p + 28 : p + 34])
        if size == 0xFFFFFFFF:  # zip64: the real size is the first field of the 0x0001 extra block
            extra = directory[p + 46 + name_len : p + 46 + name_len + extra_len]
            q = 0
            while q < len(extra):
                block_id, block_len = struct.unpack("<HH", extra[q : q + 4])
                if block_id == 1:
                    size = struct.unpack("<Q", extra[q + 4 : q + 12])[0]
                q += 4 + block_len
        members, total = members + 1, total + size
        p += 46 + name_len + extra_len + comment_len
    return members, total


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in {"heads", "unzip"}:
        print(__doc__)
        return 2
    mode, scene_ids = argv[0], argv[1].split(",")
    for scene_id in scene_ids:
        result: dict[str, object] = {}
        for remote, name in ASSETS.items():
            path = f"data/{scene_id}/{remote}"
            try:
                if mode == "heads":
                    result[name] = content_length(path)
                elif remote.endswith(".zip"):
                    result[name] = unpacked_size(path)[1]
            except Exception as error:  # report and continue with the next asset
                result[name] = f"error: {_safe(error)}"
            time.sleep(PAUSE_S)
        print(json.dumps({"scene_id": scene_id, mode: result}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
