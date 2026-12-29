"""Oracle masks: ground-truth instance masks of small things, rendered at depth resolution (D-20).

Conventions
-----------
* Input is a map of GT ``objectId`` per pixel from ``render.render_depth_and_ids`` (int32, -1 = none), saved by
  ``scripts/visibility_stats.py compute --save-ids`` as ``<scene>_ids_depthres.npz`` (rendered with the depth ``K``).
* Only small things (``classes.is_small_thing``) get masks. They are taken from the thing nodes (id ``obj_<objectId>``)
  of the GT graph, whose ``label`` is the normalised class.
* Oracle masks are occlusion-aware by construction (the id map is the visible surface).
"""

from __future__ import annotations

import numpy as np

from scene_graph_c.cleaning import DEFAULT_PARAMS, CleaningParams, clean_depth
from scene_graph_c.detections import Detection, RawMask, lift_masks

NODE_PREFIX = "obj_"


def thing_ids_from_graph(graph: dict) -> dict[int, str]:
    """{objectId: normalised label} of the thing nodes of a GT graph dict (node ids ``obj_<objectId>``)."""
    return {
        int(n["id"].removeprefix(NODE_PREFIX)): str(n["label"])
        for n in graph["nodes"]
        if n["level"] == "thing" and n["id"].startswith(NODE_PREFIX)
    }


def oracle_masks(ids_depthres: np.ndarray, thing_ids: dict[int, str]) -> list[tuple[int, str, np.ndarray]]:
    """[(objectId, label, bool mask)] for the small things visible in one id map, in increasing objectId order."""
    present = np.unique(ids_depthres[ids_depthres >= 0])
    return [(int(o), thing_ids[int(o)], ids_depthres == o) for o in present if int(o) in thing_ids]


def mask_box_rgb(mask: np.ndarray, rgb_size: tuple[int, int]) -> np.ndarray:
    """Approximate (x0, y0, x1, y1) box in RGB pixels of a depth-resolution mask; ``rgb_size`` is (width, height).

    Depth pixel ``u`` covers the RGB columns ``[u * s, (u + 1) * s)`` with ``s = width_rgb / width_depth``; the box
    spans the covered columns/rows of all mask pixels (x1, y1 exclusive). Returns zeros for an empty mask.
    """
    v, u = np.nonzero(mask)
    if len(u) == 0:
        return np.zeros(4, dtype=np.float32)
    sx, sy = rgb_size[0] / mask.shape[1], rgb_size[1] / mask.shape[0]
    return np.array([u.min() * sx, v.min() * sy, (u.max() + 1) * sx, (v.max() + 1) * sy], dtype=np.float32)


def oracle_detections(
    frame: int,
    ids_depthres: np.ndarray,
    thing_ids: dict[int, str],
    depth_m: np.ndarray,
    K_depth: np.ndarray,
    T_cam2world: np.ndarray,
    rgb_size: tuple[int, int] = (1920, 1440),
    params: CleaningParams = DEFAULT_PARAMS,
) -> list[Detection]:
    """Oracle detections of one frame: GT masks of small things, lifted with ``depth_m`` and cleaned.

    ``depth_m`` is the depth map used for lifting (iPhone or mesh, metres, same shape as the id map). Score is 1.
    """
    raw = [
        RawMask(label, 1.0, mask, obj, mask_box_rgb(mask, rgb_size))
        for obj, label, mask in oracle_masks(ids_depthres, thing_ids)
    ]
    return lift_masks(frame, raw, clean_depth(depth_m, params), K_depth, T_cam2world, params)
