"""Depth and mask cleaning before lifting (pipeline stage [3], D-26).

Conventions (see lifting.py for the shared ones)
------------------------------------------------
* Everything here works at *depth resolution* (192x256 for the iPhone): ``depth`` is z-depth in metres, 0 or
  non-finite = no measurement; ``mask`` is a boolean array of the same shape.
* Each filter is a pure function of arrays. :func:`clean_depth` chains the two depth filters (range gate, flying
  pixels), :func:`select_pixels` chains the mask filters (erosion, valid depth, MAD) and returns the kept pixels.
* "MAD" is the raw median absolute deviation (no 1.4826 factor) of the depths of the mask pixels, measured along
  the camera z axis (depth along the ray direction, not Euclidean distance in 3D). Because depth is quantised to
  1 mm and a tiny mask can have MAD = 0, the MAD is floored at ``mad_floor`` metres.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from scene_graph_c.lifting import lift_mask


@dataclass(frozen=True)
class CleaningParams:
    """D-26 cleaning parameters; the defaults are the adopted values."""

    max_range: float = 4.0  # m, range gate
    flying_rel: float = 0.05  # relative depth step that marks a flying pixel
    erode: bool = True  # erode masks by 1 px (at depth resolution)
    min_erode_px: int = 4  # erosion is skipped if fewer pixels would remain
    mad_k: float = 2.5  # drop depths farther than k MAD from the median depth of the mask
    mad_floor: float = 0.01  # m, lower bound for the MAD
    min_points: int = 3  # a detection needs at least this many points


DEFAULT_PARAMS = CleaningParams()


def valid_depth(depth: np.ndarray) -> np.ndarray:
    """Boolean map of pixels with a measurement (finite and > 0)."""
    return np.isfinite(depth) & (depth > 0)


def range_gate(depth: np.ndarray, max_range: float) -> np.ndarray:
    """Copy of ``depth`` with every pixel farther than ``max_range`` metres set to 0 (no measurement)."""
    out = np.where(valid_depth(depth) & (depth <= max_range), depth, 0.0)
    return out.astype(depth.dtype, copy=False)


def _neighbours(a: np.ndarray, fill):
    """Yield the 8 shifted copies of ``a`` (neighbour values at every pixel); outside the image is ``fill``."""
    h, w = a.shape
    padded = np.pad(a, 1, constant_values=fill)
    for dv in (-1, 0, 1):
        for du in (-1, 0, 1):
            if dv or du:
                yield padded[1 + dv : 1 + dv + h, 1 + du : 1 + du + w]


def flying_pixel_mask(depth: np.ndarray, rel: float = 0.05) -> np.ndarray:
    """True where a pixel is kept by the 3x3 relative-range filter.

    A pixel is a flying pixel (False) if any of its 8 neighbours with valid depth differs from it by more than
    ``rel`` times its own depth. Neighbours without a measurement and the image border are ignored. Pixels without
    a measurement themselves are False.
    """
    d = np.where(valid_depth(depth), depth, 0.0).astype(np.float64)
    flying = np.zeros(d.shape, dtype=bool)
    for n in _neighbours(d, 0.0):
        flying |= (n > 0) & (np.abs(n - d) > rel * d)
    return (d > 0) & ~flying


def clean_depth(depth: np.ndarray, params: CleaningParams = DEFAULT_PARAMS) -> np.ndarray:
    """Range gate, then flying-pixel filter; removed pixels become 0. Run once per frame, not per mask."""
    gated = range_gate(depth, params.max_range)
    return np.where(flying_pixel_mask(gated, params.flying_rel), gated, 0.0).astype(depth.dtype, copy=False)


def erode_mask(mask: np.ndarray, min_pixels: int = 4) -> np.ndarray:
    """Erode a boolean mask by 1 pixel (3x3 square), unless fewer than ``min_pixels`` pixels would remain.

    The image border does not count as background: a mask that touches the border is not eroded there.
    """
    mask = mask.astype(bool)
    eroded = mask.copy()
    for n in _neighbours(mask, True):
        eroded &= n
    return eroded if eroded.sum() >= min_pixels else mask


def mad_inliers(z: np.ndarray, k: float = 2.5, floor: float = 0.01) -> np.ndarray:
    """Boolean inlier flags: |z - median(z)| <= k * max(MAD(z), floor). An empty input gives an empty result."""
    if z.size == 0:
        return np.zeros(0, dtype=bool)
    med = np.median(z)
    mad = max(float(np.median(np.abs(z - med))), floor)
    return np.abs(z - med) <= k * mad


def select_pixels(mask: np.ndarray, depth_clean: np.ndarray, params: CleaningParams = DEFAULT_PARAMS) -> np.ndarray:
    """Pixels of ``mask`` that survive the mask-level filters; ``depth_clean`` comes from :func:`clean_depth`.

    Order: erosion, drop pixels without (cleaned) depth, MAD filter on the remaining depths. Returns a boolean map
    (possibly with fewer than ``params.min_points`` pixels; the caller applies that threshold).
    """
    m = erode_mask(mask, params.min_erode_px) if params.erode else mask.astype(bool)
    m = m & valid_depth(depth_clean)
    keep = np.zeros(m.shape, dtype=bool)
    v, u = np.nonzero(m)
    keep[v, u] = mad_inliers(depth_clean[v, u], params.mad_k, params.mad_floor)
    return keep


def clean_and_lift(
    mask: np.ndarray,
    depth_clean: np.ndarray,
    K: np.ndarray,
    T_cam2world: np.ndarray,
    params: CleaningParams = DEFAULT_PARAMS,
) -> np.ndarray | None:
    """Cleaned world-frame points (N, 3) float32 of one mask, or None if fewer than ``params.min_points`` remain."""
    keep = select_pixels(mask, depth_clean, params)
    if keep.sum() < params.min_points:
        return None
    return lift_mask(keep, depth_clean, K, T_cam2world).astype(np.float32)
