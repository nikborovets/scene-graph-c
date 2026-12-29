"""Detection container, lifting of raw masks and the npz round trip."""

from __future__ import annotations

import numpy as np

from scene_graph_c.cleaning import clean_depth
from scene_graph_c.detections import Detection, RawMask, lift_masks, load_detections, save_detections

K = np.array([[100.0, 0, 8.0], [0, 100.0, 6.0], [0, 0, 1.0]])


def make(frame: int, n: int, label: str = "cup", inst: int = -1) -> Detection:
    rng = np.random.default_rng(frame * 100 + n)
    return Detection(
        frame, label, 0.5, rng.random((n, 3)).astype(np.float32), n + 3, inst, np.arange(4, dtype=np.float32)
    )


def test_round_trip(tmp_path):
    dets = [make(0, 4), make(3, 7, "book", 12), make(9, 3)]
    save_detections(tmp_path / "d.npz", dets)
    back = load_detections(tmp_path / "d.npz")
    assert len(back) == 3
    for a, b in zip(dets, back, strict=True):
        assert (a.frame, a.label, a.score, a.n_pixels, a.instance_id) == (
            b.frame,
            b.label,
            b.score,
            b.n_pixels,
            b.instance_id,
        )
        np.testing.assert_array_equal(a.points, b.points)
        np.testing.assert_array_equal(a.box_xyxy, b.box_xyxy)
        assert b.points.dtype == np.float32


def test_round_trip_empty_and_exact_filename(tmp_path):
    save_detections(tmp_path / "empty.npz", [])
    assert load_detections(tmp_path / "empty.npz") == []
    save_detections(tmp_path / "plain", [make(1, 3)])  # no extension: the file must have exactly this name
    assert len(load_detections(tmp_path / "plain")) == 1


def test_lift_masks_drops_small_masks_and_records_raw_pixels():
    depth = clean_depth(np.full((12, 16), 1.5))
    big = np.zeros((12, 16), dtype=bool)
    big[3:9, 3:9] = True
    small = np.zeros((12, 16), dtype=bool)
    small[2, 2] = True
    raws = [RawMask("cup", 0.9, big, -1, np.ones(4)), RawMask("pen", 0.8, small, -1, np.ones(4))]
    dets = lift_masks(2, raws, depth, K, np.eye(4))
    assert [d.label for d in dets] == ["cup"]
    assert dets[0].n_pixels == 36 and dets[0].frame == 2 and dets[0].score == 0.9


def test_load_decompresses_each_array_once(tmp_path, monkeypatch):
    """Indexing an NpzFile decompresses the member each time; the loader must not do it once per detection."""
    save_detections(tmp_path / "d.npz", [make(i, 4 + i) for i in range(20)])
    reads: list[str] = []
    original = np.lib.npyio.NpzFile.__getitem__

    def counting(self, key):
        reads.append(key)
        return original(self, key)

    monkeypatch.setattr(np.lib.npyio.NpzFile, "__getitem__", counting)
    assert len(load_detections(tmp_path / "d.npz")) == 20
    assert len(reads) == 8  # one read per array
