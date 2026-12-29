from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("embed_nodes", SCRIPTS / "embed_nodes.py")
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
best_views, mask_box_rgb = _mod.best_views, _mod.mask_box_rgb


def test_best_views_takes_the_most_pixels_then_the_earlier_frame_and_skips_absent() -> None:
    ids = np.full((4, 2, 4), -1, dtype=np.int32)
    ids[0, 0, :2] = 7  # 2 px
    ids[1, :, :] = 7  # 8 px
    ids[3, 0, :2] = 7  # 2 px, later frame than map 0
    frames = np.array([10, 20, 30, 40])
    assert best_views(ids, frames, 7, 3) == [(20, 8, 1), (10, 2, 0), (40, 2, 3)]
    assert best_views(ids, frames, 7, 1) == [(20, 8, 1)]
    assert best_views(ids, frames, 9, 3) == []


def test_mask_box_rgb_scales_pixel_edges() -> None:
    m = np.zeros((192, 256), dtype=bool)
    m[10:12, 20:24] = True
    assert mask_box_rgb(m, (1440, 1920)).tolist() == [150.0, 75.0, 180.0, 90.0]
