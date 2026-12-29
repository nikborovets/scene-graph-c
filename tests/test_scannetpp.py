from __future__ import annotations

import zlib
from pathlib import Path

import numpy as np
import pytest

from scene_graph_c.lifting import check_pose, transform_points
from scene_graph_c.scannetpp import (
    colmap_to_cam2world,
    depth_intrinsics,
    frame_index,
    load_colmap,
    quat_to_rotation,
    read_depth_frames,
    scene_paths,
)

CAMERAS = """# Camera list
# Number of cameras: 1
1 OPENCV 1920 1440 1434.4 1436.88 955.9 719.534 0.065 -0.076 -0.0007 -0.0001
"""

# Identity rotation at the origin; a 90 degree turn about z (qw=qx=0, qz=sqrt(.5)) with translation.
S = np.sqrt(0.5)
IMAGES = f"""# Image list with two lines of data per image:
#   IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME
#   POINTS2D[] as (X, Y, POINT3D_ID)
# Number of images: 2, mean observations per image: 0.0
0 1 0 0 0 0 0 0 1 frame_000000.jpg

1 {S} 0 0 {S} 1 2 3 1 frame_000010.jpg

"""


def write_colmap(tmp_path: Path) -> Path:
    (tmp_path / "cameras.txt").write_text(CAMERAS)
    (tmp_path / "images.txt").write_text(IMAGES)
    return tmp_path


def test_frame_index() -> None:
    assert frame_index("frame_000123.jpg") == 123
    assert frame_index("frame_000000.jpg") == 0
    with pytest.raises(ValueError):
        frame_index("DSC00123.JPG")


def test_scene_paths() -> None:
    p = scene_paths("/data/data", "abc")
    assert p.rgb == Path("/data/data/abc/iphone/rgb.mkv")
    assert p.depth.name == "depth.bin"
    assert p.colmap == Path("/data/data/abc/iphone/colmap")
    assert p.mesh.parent.name == "scans"
    assert p.segments_anno.name == "segments_anno.json"
    assert p.rgb_mask.name == "rgb_mask.mkv"


def test_quaternion_order_is_wxyz() -> None:
    """(qw, qx, qy, qz) = (sqrt .5, 0, 0, sqrt .5) is +90 degrees about z: x axis -> y axis."""
    R = quat_to_rotation(S, 0, 0, S)
    assert np.allclose(R @ [1, 0, 0], [0, 1, 0])
    assert np.allclose(R @ [0, 1, 0], [-1, 0, 0])
    # a quaternion read as (x, y, z, w) would give a different answer (rotation about x here)
    assert not np.allclose(quat_to_rotation(0, 0, S, S) @ [1, 0, 0], [0, 1, 0])


def test_load_colmap(tmp_path: Path) -> None:
    cam, poses = load_colmap(write_colmap(tmp_path))
    assert (cam.width, cam.height, cam.model) == (1920, 1440, "OPENCV")
    assert np.allclose(cam.K, [[1434.4, 0, 955.9], [0, 1436.88, 719.534], [0, 0, 1]])
    assert cam.distortion == (0.065, -0.076, -0.0007, -0.0001)
    assert list(poses) == ["frame_000000.jpg", "frame_000010.jpg"]
    assert np.allclose(poses["frame_000000.jpg"], np.eye(4))
    for T in poses.values():
        check_pose(T)


def test_inversion_to_cam2world(tmp_path: Path) -> None:
    """World-to-camera (R, t) of frame 10 is inverted: the camera centre in the world is -R^T t."""
    _, poses = load_colmap(write_colmap(tmp_path))
    T = poses["frame_000010.jpg"]
    R = quat_to_rotation(S, 0, 0, S)
    assert np.allclose(T[:3, 3], -R.T @ [1, 2, 3])
    assert np.allclose(transform_points(T, np.zeros((1, 3))), -R.T @ [1, 2, 3])
    # round trip: world -> camera with the stored (R, t) and back with T_cam2world
    p_world = np.array([[0.3, -1.2, 2.0]])
    p_cam = p_world @ R.T + [1, 2, 3]
    assert np.allclose(transform_points(T, p_cam), p_world)


def test_colmap_to_cam2world_random_round_trip() -> None:
    rng = np.random.default_rng(1)
    q = rng.normal(size=4)
    t = rng.normal(size=3)
    T = colmap_to_cam2world(tuple(q), tuple(t))
    check_pose(T)
    p_world = rng.normal(size=(5, 3))
    p_cam = p_world @ quat_to_rotation(*q).T + t
    assert np.allclose(transform_points(T, p_cam), p_world)


def test_depth_intrinsics() -> None:
    K = np.array([[1440.0, 0, 960.0], [0, 1440.0, 720.0], [0, 0, 1]])
    Kd = depth_intrinsics(K, (1920, 1440))
    s = 256 / 1920
    assert np.isclose(Kd[0, 0], 1440 * s)
    assert np.isclose(Kd[0, 2], (960 + 0.5) * s - 0.5)
    assert np.isclose(Kd[1, 2], (720 + 0.5) * (192 / 1440) - 0.5)


def write_depth_bin(path: Path, frames: list[np.ndarray], codec: str) -> None:
    with path.open("wb") as f:
        for fr in frames:
            if codec == "lz4":
                import lz4.block

                chunk = lz4.block.compress(fr.astype(np.uint16).tobytes(), store_size=False)
            else:
                comp = zlib.compressobj(wbits=-zlib.MAX_WBITS)
                chunk = comp.compress((fr / 1000.0).astype(np.float32).tobytes()) + comp.flush()
            f.write(len(chunk).to_bytes(4, "little") + chunk)


def synthetic_frames(n: int) -> list[np.ndarray]:
    rng = np.random.default_rng(0)
    return [rng.integers(0, 5000, size=(192, 256)).astype(np.uint16) for _ in range(n)]


def test_read_depth_frames_lz4(tmp_path: Path) -> None:
    pytest.importorskip("lz4.block")
    frames = synthetic_frames(5)
    write_depth_bin(tmp_path / "depth.bin", frames, "lz4")
    out = read_depth_frames(tmp_path / "depth.bin", [3, 0])
    assert sorted(out) == [0, 3]
    assert out[3].dtype == np.uint16 and out[3].shape == (192, 256)
    assert np.array_equal(out[0], frames[0]) and np.array_equal(out[3], frames[3])
    with pytest.raises(KeyError):
        read_depth_frames(tmp_path / "depth.bin", [7])


def test_read_depth_frames_zlib_fallback(tmp_path: Path) -> None:
    frames = synthetic_frames(3)
    write_depth_bin(tmp_path / "depth.bin", frames, "zlib")
    out = read_depth_frames(tmp_path / "depth.bin", {2})
    # float32 metres * 1000 truncated to uint16: allow 1 mm of rounding
    assert np.abs(out[2].astype(int) - frames[2].astype(int)).max() <= 1
