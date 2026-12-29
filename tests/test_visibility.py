"""Counting logic of visibility.py on synthetic id maps (no open3d, no data)."""

from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c import visibility as vis


def id_map(*blocks: tuple[int, int]) -> np.ndarray:
    """8x8 map of -1 with, for each (id, n_pixels), the next n_pixels pixels in row-major order set to id."""
    m = np.full(64, -1, dtype=np.int32)
    pos = 0
    for obj, n in blocks:
        m[pos : pos + n] = obj
        pos += n
    return m.reshape(8, 8)


def test_count_pixels_ignores_no_hit():
    assert vis.count_pixels(id_map((5, 3), (9, 10))) == {5: 3, 9: 10}
    assert vis.count_pixels(np.full((4, 4), -1, dtype=np.int32)) == {}


def test_area_matrix_places_counts_and_rejects_unknown_ids():
    a = vis.area_matrix([{5: 3}, {9: 2, 5: 1}, {}], [5, 9])
    np.testing.assert_array_equal(a, [[3, 0], [1, 2], [0, 0]])
    with pytest.raises(ValueError):
        vis.area_matrix([{7: 1}], [5, 9])


def test_median_is_over_visible_frames_only():
    areas = np.array([[0, 4], [10, 0], [20, 0], [0, 0]])
    np.testing.assert_array_equal(vis.n_visible(areas), [2, 1])
    np.testing.assert_allclose(vis.median_visible(areas), [15.0, 4.0])


def test_summarise_best_frame_ties_and_never_visible():
    frames = [10, 11, 12]
    full = vis.area_matrix([{1: 5, 2: 100}, {1: 9}, {1: 9, 2: 100}], [1, 2, 3])
    depth = vis.area_matrix([{1: 1}, {}, {1: 3}], [1, 2, 3])
    r1, r2, r3 = vis.summarise([1, 2, 3], {1: "cup", 2: "box"}, frames, full, depth)
    assert (r1.label, r1.n_frames, r1.n_frames_depth, r1.max_area, r1.max_area_depth) == ("cup", 3, 2, 9, 3)
    assert r1.median_area == 9.0 and r1.median_area_depth == 2.0
    assert r1.best_frame == 11  # earliest of the tied frames 11 and 12
    assert (r2.n_frames, r2.n_frames_depth, r2.best_frame) == (2, 0, 10)
    assert (r3.label, r3.n_frames, r3.median_area, r3.max_area, r3.best_frame) == ("", 0, 0.0, 0, -1)


def test_summarise_without_frames_and_shape_check():
    r = vis.summarise([1], {1: "cup"}, [], np.zeros((0, 1), dtype=np.int64), np.zeros((0, 1), dtype=np.int64))
    assert r[0].n_frames == 0 and r[0].best_frame == -1
    with pytest.raises(ValueError):
        vis.summarise([1], {}, [0, 1], np.zeros((1, 1), dtype=np.int64), np.zeros((1, 1), dtype=np.int64))


def test_csv_roundtrip(tmp_path):
    frames = [0, 1]
    full = vis.area_matrix([{1: 7}, {1: 3}], [1, 2])
    depth = vis.area_matrix([{1: 2}, {}], [1, 2])
    rows = vis.summarise([1, 2], {1: "cup", 2: "lamp, big"}, frames, full, depth)
    vis.write_csv(tmp_path / "v.csv", rows)
    assert (tmp_path / "v.csv").read_text().splitlines()[0] == ",".join(vis.CSV_COLUMNS)
    assert vis.read_csv(tmp_path / "v.csv") == rows
