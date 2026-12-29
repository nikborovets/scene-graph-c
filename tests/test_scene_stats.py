"""Tests of scripts/scene_stats.py on a synthetic PLY and instance list (no data, no torch)."""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

_spec = importlib.util.spec_from_file_location("scene_stats", Path(__file__).parents[1] / "scripts" / "scene_stats.py")
assert _spec is not None and _spec.loader is not None
ss = importlib.util.module_from_spec(_spec)
sys.modules["scene_stats"] = ss
_spec.loader.exec_module(ss)


def write_ply(path: Path, xyz: np.ndarray) -> None:
    """Binary little-endian PLY in the ScanNet++ layout: float xyz, uchar rgb, then a face element."""
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\n"
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
    )
    body = b"".join(struct.pack("<fffBBB", *p, 1, 2, 3) for p in xyz)
    path.write_bytes(header.encode() + body + struct.pack("<Biii", 3, 0, 1, 2))


def test_read_ply_vertices_roundtrip(tmp_path):
    xyz = np.array([[0.0, 1.0, 2.0], [3.5, -4.0, 0.25]])
    write_ply(tmp_path / "m.ply", xyz)
    np.testing.assert_allclose(ss.read_ply_vertices(tmp_path / "m.ply"), xyz)


def test_read_ply_rejects_ascii(tmp_path):
    (tmp_path / "a.ply").write_bytes(b"ply\nformat ascii 1.0\nend_header\n")
    with pytest.raises(ValueError):
        ss.read_ply_vertices(tmp_path / "a.ply")


def test_anchor_class_is_case_insensitive_and_exact():
    assert ss.anchor_class("Kitchen Cabinet") == "cabinet"
    assert ss.anchor_class("BOOKSHELF") == "shelf"
    assert ss.anchor_class("cabinet door") is None
    assert ss.anchor_class("book") is None


def test_instance_aabbs_and_small_filter():
    verts = np.array([[0, 0, 0], [0.2, 0.1, 0.1], [5, 5, 0], [6, 5, 1.0], [1, 1, 1]], dtype=float)
    seg = np.array([0, 0, 1, 1, 2])
    groups = [
        {"label": "Cup", "segments": [0]},  # 0.2 m: small
        {"label": "table", "segments": [1]},  # anchor
        {"label": "box", "segments": [3]},  # no vertices
        {"label": "power socket", "segments": [2]},  # fixture, tiny
    ]
    inst = ss.instance_aabbs(verts, seg, groups)
    s = ss.summarise("s", inst, [6, 5, 1], 10.0, 200)
    assert s.n_small == 1 and s.small_labels == {"cup": 1}
    assert s.anchors["table"] == 1 and s.n_no_geometry == 1 and s.n_instances == 4


def test_big_object_is_not_small():
    inst = [ss.Instance("chair", np.zeros(3), np.array([0.6, 0.2, 0.2]))]
    assert ss.summarise("s", inst, [1, 1, 1], 1.0, 1).n_small == 0


def test_floor_area_counts_cells():
    xs, ys = np.meshgrid(np.arange(0, 1.0, 0.1), np.arange(0, 1.0, 0.1))
    verts = np.stack([xs.ravel(), ys.ravel(), np.zeros(100)], axis=1)
    seg = np.zeros(100, dtype=np.int64)
    assert ss.floor_area_m2(verts, seg, [{"label": "floor", "segments": [0]}]) == pytest.approx(1.0)
    assert ss.floor_area_m2(verts, seg, [{"label": "wall", "segments": [0]}]) == 0.0


def test_count_colmap_images_ignores_empty_points_line(tmp_path):
    f = tmp_path / "images.txt"
    f.write_text("# comment\n1 1 0 0 0 0 0 0 1 a.jpg\n\n2 1 0 0 0 0 0 0 1 b.jpg\n10.0 20.0 5 30.0 40.0 -1\n")
    assert ss.count_colmap_images(f) == 2


def test_csv_roundtrip_and_ranking():
    inst = [ss.Instance("mug", np.zeros(3), np.full(3, 0.1)) for _ in range(3)]
    stats = ss.summarise("s1", inst, [3, 3, 2.5], 12.0, 300)
    stats.anchors.update(table=1, desk=1, shelf=2)
    row = dict(zip(ss.csv_header(), map(str, ss.csv_row(stats)), strict=True))
    assert ss.parse_top(row["top_small_labels"]) == {"mug": 3}
    per_scene = {"s1": stats.small_labels}
    assert ss.global_small_labels(per_scene) == [("mug", 3, 1)]
    ranked = ss.rank_scenes([row], per_scene, {"mug"})
    assert [r["scene"] for _, r in ranked] == ["s1"]
    assert ss.rank_scenes([{**row, "n_colmap_frames": "100"}], per_scene, {"mug"}) == []


def test_chair_is_furniture_not_small():
    inst = [ss.Instance("Chair", np.zeros(3), np.full(3, 0.3))]
    assert ss.summarise("s", inst, [1, 1, 1], 1.0, 1).n_small == 0


def test_broad_vocabulary_prefers_labels_in_many_scenes():
    from collections import Counter

    per_scene = {"a": Counter(book=100, cup=1), "b": Counter(cup=1), "c": Counter(cup=2, pen=1)}
    assert ss.broad_vocabulary(per_scene, 1) == {"cup"}
