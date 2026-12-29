"""Loaders for ScanNet++ v2 iPhone data (pipeline stage [1]).

Conventions (see lifting.py for the shared ones, D-16..D-22)
------------------------------------------------------------
* Poses returned by :func:`load_colmap` are ``T_cam2world`` (4x4). COLMAP's ``images.txt`` stores the
  *world-to-camera* transform as a quaternion ``qw qx qy qz`` (scalar first) and a translation
  ``tx ty tz``: ``p_cam = R(q) @ p_world + t``. We invert it at the boundary (D-17).
* COLMAP intrinsics belong to the full RGB resolution (1920x1440). Lens distortion parameters are kept
  but never applied (D-22).
* Frame names are ``frame_%06d.jpg`` (toolkit ``extract_rgb``); the number is the 0-based index of the
  frame in ``rgb.mkv`` and in ``depth.bin``.
* Depth is stored as 192x256 uint16 millimetres (0 = no measurement); convert with
  ``lifting.depth_to_metres`` (D-19). RGB frames are returned as RGB (not BGR) uint8 arrays.
* Heavy packages (cv2, lz4) are imported inside the functions that need them.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scene_graph_c.lifting import invert_pose, rescale_intrinsics

DEPTH_SIZE = (256, 192)  # (width, height) of iPhone depth maps (V1)
_FRAME_RE = re.compile(r"^frame_(\d+)\.\w+$")


@dataclass(frozen=True)
class ScenePaths:
    """Locations of the files of one scene; existence is not checked."""

    root: Path
    rgb: Path
    depth: Path
    colmap: Path
    mesh: Path
    segments: Path
    segments_anno: Path
    rgb_mask: Path


def scene_paths(root: str | Path, scene: str) -> ScenePaths:
    """Paths of one scene under ``root`` (the directory that contains one folder per scene, ``.../data``)."""
    base = Path(root) / scene
    iphone = base / "iphone"
    scans = base / "scans"
    return ScenePaths(
        root=base,
        rgb=iphone / "rgb.mkv",
        depth=iphone / "depth.bin",
        colmap=iphone / "colmap",
        mesh=scans / "mesh_aligned_0.05.ply",
        segments=scans / "segments.json",
        segments_anno=scans / "segments_anno.json",
        rgb_mask=iphone / "rgb_mask.mkv",
    )


@dataclass(frozen=True)
class Camera:
    """COLMAP camera: ``K`` (3x3, pixels, full resolution), image size and the unused distortion."""

    K: np.ndarray
    width: int
    height: int
    model: str
    distortion: tuple[float, ...]


def frame_index(frame_name: str) -> int:
    """Video frame index from a COLMAP image name, e.g. ``frame_000123.jpg`` -> 123."""
    m = _FRAME_RE.match(Path(frame_name).name)
    if m is None:
        raise ValueError(f"not a ScanNet++ frame name: {frame_name!r}")
    return int(m.group(1))


def quat_to_rotation(qw: float, qx: float, qy: float, qz: float) -> np.ndarray:
    """3x3 rotation matrix of a unit quaternion (scalar first, as in COLMAP). The input is normalised."""
    q = np.array([qw, qx, qy, qz], dtype=np.float64)
    q /= np.linalg.norm(q)
    w, x, y, z = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def colmap_to_cam2world(qvec: tuple[float, ...], tvec: tuple[float, ...]) -> np.ndarray:
    """COLMAP world-to-camera (qw qx qy qz, tx ty tz) -> ``T_cam2world`` (4x4)."""
    T_world2cam = np.eye(4)
    T_world2cam[:3, :3] = quat_to_rotation(*qvec)
    T_world2cam[:3, 3] = tvec
    return invert_pose(T_world2cam)


def _data_lines(path: Path) -> list[str]:
    return [ln.strip() for ln in path.read_text().splitlines() if ln.strip() and not ln.startswith("#")]


def load_cameras(cameras_txt: str | Path) -> Camera:
    """Read the single camera of ``cameras.txt`` (models PINHOLE, SIMPLE_PINHOLE, OPENCV are supported)."""
    lines = _data_lines(Path(cameras_txt))
    if len(lines) != 1:
        raise ValueError(f"expected exactly one camera, found {len(lines)}")
    parts = lines[0].split()
    model, width, height = parts[1], int(parts[2]), int(parts[3])
    p = [float(x) for x in parts[4:]]
    if model == "SIMPLE_PINHOLE":
        fx = fy = p[0]
        cx, cy = p[1], p[2]
        dist: list[float] = []
    elif model in ("PINHOLE", "OPENCV"):
        fx, fy, cx, cy = p[:4]
        dist = p[4:]
    else:
        raise ValueError(f"unsupported COLMAP camera model {model}")
    K = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]])
    return Camera(K=K, width=width, height=height, model=model, distortion=tuple(dist))


def load_poses(images_txt: str | Path) -> dict[str, np.ndarray]:
    """Read ``images.txt`` -> {frame name: ``T_cam2world``}.

    Each image takes two lines (pose line, then 2D points line, which may be empty); a pose line is one
    with 10 fields whose last field is the image name. All other lines are skipped. Names are keyed by their
    basename: some exports write ``iphone/frame_000000.jpg`` instead of ``frame_000000.jpg`` (scene 1ada7a0617).
    Raises ValueError if no pose line is found, so a format change cannot silently yield an empty scene.
    """
    poses: dict[str, np.ndarray] = {}
    for ln in Path(images_txt).read_text().splitlines():
        parts = ln.split()
        if ln.startswith("#") or len(parts) != 10:
            continue
        name = Path(parts[9]).name
        if _FRAME_RE.match(name) is None:
            continue
        q = tuple(float(x) for x in parts[1:5])
        t = tuple(float(x) for x in parts[5:8])
        poses[name] = colmap_to_cam2world(q, t)
    if not poses:
        raise ValueError(f"no frame poses found in {images_txt}")
    return poses


def load_colmap(colmap_dir: str | Path) -> tuple[Camera, dict[str, np.ndarray]]:
    """Camera (full-resolution intrinsics) and {frame name: ``T_cam2world``} of ``iphone/colmap``."""
    d = Path(colmap_dir)
    return load_cameras(d / "cameras.txt"), load_poses(d / "images.txt")


def depth_intrinsics(
    K_rgb: np.ndarray, rgb_size: tuple[int, int], depth_size: tuple[int, int] = DEPTH_SIZE
) -> np.ndarray:
    """Intrinsics of the depth map: RGB ``K`` rescaled to ``depth_size`` (D-20). Sizes are (width, height)."""
    return rescale_intrinsics(K_rgb, rgb_size, depth_size)


def _decode_depth_chunk(chunk: bytes) -> np.ndarray:
    """One per-frame chunk -> uint16 mm (192, 256). lz4 block first, else raw-deflate float32 metres."""
    import lz4.block  # a missing lz4 must fail loudly, not fall back to zlib

    h, w = DEPTH_SIZE[1], DEPTH_SIZE[0]
    try:
        data = lz4.block.decompress(chunk, uncompressed_size=h * w * 2)
        return np.frombuffer(data, dtype=np.uint16).reshape(h, w)
    except lz4.block.LZ4BlockError:  # toolkit fallback: zlib float32 metres
        data = zlib.decompress(chunk, wbits=-zlib.MAX_WBITS)
        return (np.frombuffer(data, dtype=np.float32).reshape(h, w) * 1000).astype(np.uint16)


def depth_frame_count(depth_bin: str | Path) -> int:
    """Number of frames in a per-frame-compressed ``depth.bin``, by scanning chunk sizes only."""
    return len(_scan_depth_offsets(Path(depth_bin)))


def _scan_depth_offsets(depth_bin: Path) -> list[tuple[int, int]]:
    """(offset, size) of every chunk: 4-byte little-endian size, then the chunk."""
    out: list[tuple[int, int]] = []
    with depth_bin.open("rb") as f:
        pos = 0
        while head := f.read(4):
            size = int.from_bytes(head, "little")
            out.append((pos + 4, size))
            pos += 4 + size
            f.seek(pos)
    return out


def read_depth_frames(depth_bin: str | Path, indices: set[int] | list[int]) -> dict[int, np.ndarray]:
    """Decode only the requested frames of ``depth.bin`` -> {index: uint16 mm array (192, 256)}.

    Chunk sizes are scanned sequentially (seeking past unrequested chunks); only wanted chunks are read and
    decoded. Raises KeyError if an index is beyond the last frame.
    """
    want = set(indices)
    out: dict[int, np.ndarray] = {}
    if not want:
        return out
    last = max(want)
    with Path(depth_bin).open("rb") as f:
        i = 0
        while i <= last and (head := f.read(4)):
            size = int.from_bytes(head, "little")
            if i in want:
                out[i] = _decode_depth_chunk(f.read(size))
            else:
                f.seek(size, 1)
            i += 1
    missing = want - out.keys()
    if missing:
        raise KeyError(f"depth frames not in file ({i} frames): {sorted(missing)[:5]}")
    return out


def rgb_frame_count(rgb_mkv: str | Path) -> int:
    """Number of video frames reported by the container (may be approximate for some files)."""
    import cv2  # ty: ignore[import-not-found]

    cap = cv2.VideoCapture(str(rgb_mkv))
    try:
        return int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        cap.release()


def iter_rgb_frames(rgb_mkv: str | Path, indices: set[int] | list[int]) -> Iterator[tuple[int, np.ndarray]]:
    """Yield ``(index, (H, W, 3) uint8 RGB)`` for the requested frames of ``rgb.mkv``, in increasing order.

    The video is read sequentially (``grab`` for skipped frames, ``retrieve`` only for wanted ones); seeking is
    avoided because it can be inexact for H.264. Only one frame is held at a time (a full frame is about 8 MB).
    Raises KeyError if the video ends before the last requested index.
    """
    import cv2  # ty: ignore[import-not-found]

    want = set(indices)
    if not want:
        return
    last, done = max(want), set()
    cap = cv2.VideoCapture(str(rgb_mkv))
    try:
        i = 0
        while i <= last and cap.grab():
            if i in want:
                ok, bgr = cap.retrieve()
                if not ok:
                    break
                done.add(i)
                yield i, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            i += 1
    finally:
        cap.release()
    missing = want - done
    if missing:
        raise KeyError(f"video frames not decoded ({i} frames read): {sorted(missing)[:5]}")


def read_rgb_frames(rgb_mkv: str | Path, indices: set[int] | list[int]) -> dict[int, np.ndarray]:
    """All requested frames of ``rgb.mkv`` as {index: (H, W, 3) uint8 RGB}. For many frames use ``iter_rgb_frames``."""
    return dict(iter_rgb_frames(rgb_mkv, indices))
