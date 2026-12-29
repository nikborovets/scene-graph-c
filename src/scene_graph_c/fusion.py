"""Stage [4]: fusion of per-frame detections into 3D objects (D-9, R-3), version 3.

Input: ``Detection`` records (``scene_graph_c.detections``), each with the world points of one mask in one frame.
Output: ``FusedObject`` records, one per physical object, seen in at least ``k`` distinct frames.

History. v1 (greedy voxel overlap / centroid distance) gave 3.4 objects per thing and merged neighbouring books.
v2 matched by point overlap, rejected views by their centroids and used the largest connected part of the kept
points. An Opus check of v2 found: (1) touching same-class things (standing books, two mugs) joined through the 3 cm
overlap rule (567 overlap joins into another instance's track against 39 by distance; five books became one
object); (2) one view straddling two objects chained them, and a track with < 3 views cannot reject it; (3) the
centroid rejection discarded good complete views of large objects after partial early views and kept ~87 % of bad
views; (4) ``merge_iou`` never fired; (5) the absolute frame count ``k`` depends on the scene length and was tuned on
oracle masks. v3 addresses 1-4 and leaves the fragment filter of point 5 to ``scene_graph_c.support`` (support
ratio); ``k`` stays as a floor. v3 is the last iteration tuned on oracle masks.

Conventions
    * Metres, world frame of the poses. Points are float32 (N, 3). Fusion is per class: a detection only joins an
      object of the SAME class (``classes.normalise_label``); the raw labels are kept in ``label_votes``.
    * Every detection is downsampled to one point per ``keep_voxel`` (1 cm) voxel first (also gives the points an
      area-uniform weight), and its centroid is the mean of its raw points.
    * 1. Matching with FRAME EXCLUSIVITY (new in v3). Detections are processed frame by frame (sorted by frame). Within
      one frame and one class, the detections are assigned to the tracks that existed BEFORE the frame by a one-to-one
      assignment (Hungarian, ``benchmark.assign``). A pair (detection, track) is allowed if the share of the
      detection's points within ``match_radius`` (3 cm) of the track's kept points is at least ``fuse_overlap``; its
      cost is ``1 - share`` (below 1). Otherwise, if ``fuse_dist > 0``, it is allowed
      if the track's robust centroid (geometric median of its view centroids) is within ``fuse_dist`` of the
      detection centroid, at cost ``1 + dist / fuse_dist`` in [1, 2]: every overlap join is cheaper than every
      distance join (the distance rule is the weak one). The assignment maximises the number of joins first and
      minimises the cost second, so among close same-class things a detection that overlaps its own track can still
      be sent to a neighbouring track by distance if that allows one more join. Two detections of one frame can never
      join the same track; unassigned detections start new tracks (created after the assignment, so also not joinable
      within the frame). Two masks of one frame are two objects (or an unavoidable error of the detector), which is
      the only evidence of "these are different things" that a single frame gives.
    * 2. View rejection (``reject_mode``). A track keeps its detections ("views"); only the kept views build the
      geometry. Rejected views stay in ``FusedObject.rejected`` (diagnostics). Only with at least 3 views (two views
      cannot outvote each other). The test is a function of all views of the track and is evaluated again whenever the
      views change (so also after a merge and at the end).
        - ``"points"`` (default, new): a view is rejected if the fraction of its points farther than ``reject_dist``
          (5 cm) from the union of the points of the OTHER kept views exceeds ``reject_frac`` (0.5). All views over
          the limit are dropped in one pass (never below 2 remaining: then the worst ones go first); the passes
          repeat to a fixed point (at most 3). A partial view of a large object is kept (its points lie on surfaces
          the other views also saw); a view half on a wall behind the object is rejected when the other views do not
          see that wall. Limits: a view of a surface that no other kept view saw cannot be told from a wrong view
          (disjoint partial views of one object can reject each other, the worst first); a wrong view supported by
          another wrong view of the same surface survives.
        - ``"centroid"``: the v2 rule, kept for the ablation: a view whose centroid is farther from the geometric
          median (Weiszfeld, 10 iterations) of the view centroids than ``max(reject_min, reject_k * median deviation)``
          is rejected. ``RejectedView.deviation`` / ``threshold`` are metres here, fractions in ``"points"`` mode.
        - ``"off"``: nothing is rejected.
    * 3. Robust geometry. The points of the kept views are united (1 cm voxel mean) and reduced to the LARGEST
      CONNECTED COMPONENT of the occupied cells of a ``cc_cell`` (3 cm) grid (26-neighbourhood, size = number of
      points), which removes whole displaced pieces (a mask half on the object, half on the wall behind it).
      ``bbox`` is the ``box_percentile`` (2nd-98th) per-axis percentile box of those points (D-11), ``centroid`` their
      mean (D-12). Option ``box_min_views`` (default 1 = the above): ``bbox`` and ``centroid`` are taken from only
      those of the points that lie in a ``cc_cell`` (3 cm) cell hit by at least ``box_min_views`` KEPT views (a cell
      counts a view once however many of its points it holds), because a surface seen by one view only carries that
      view's depth errors and mask spill; with fewer than ``BOX_MIN_POINTS`` such points all points are used.
      ``FusedObject.points`` stays the full robust point set, and so does the geometry of the post-merge.
    * 4. Post-merge, after all frames: two same-class tracks merge if the point-overlap share of either one in the
      other is at least ``merge_overlap``, unless they are CO-VISIBLE: they share at least ``merge_max_shared_frames``
      (1) frames among ALL their views (kept or rejected), i.e. some frame showed them as separate masks (0 switches the
      guard off). The pair with the highest share merges first, repeated until nothing merges (the guard is re-checked
      with the pooled frames). ``merge_iou`` (box IoU rule) is off by default (0): in v2 it never fired because every
      pair with an IoU above 0.3 already passes the 0.25 overlap share; set it above 0 for the old rule. Merging pools
      the views and re-applies points 2-3. Then the ``k`` filter: an object needs ``k`` DISTINCT frames among its kept
      views; survivors are renumbered 0, 1, ... The support-ratio filter is applied by the caller (``support.py``).
    * 5. ``FusionParams.exclude_frames`` ignores all detections of those frames (the D-33 inference-side flag).
    * ``n_detections`` counts kept views; ``frames`` lists their distinct frames (with exclusivity and the
      guard on, every kept view has its own frame). ``instance_ids`` (oracle GT ids, -1 excluded) are for diagnostics
      only.
    * Nearest-neighbour backend: ``scipy.spatial.cKDTree`` if importable (the image), else a numpy voxel-hash
      fallback with the same answers (the laptop).
"""

from __future__ import annotations

import importlib
import itertools
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from scene_graph_c.benchmark import assign
from scene_graph_c.classes import normalise_label


def _import_ktree() -> Any:
    """``scipy.spatial.cKDTree`` if scipy is installed (the image), else None (the laptop)."""
    try:
        return importlib.import_module("scipy.spatial").cKDTree
    except ImportError:  # pragma: no cover - depends on the environment
        return None


cKDTree = _import_ktree()

if TYPE_CHECKING:  # the module is written in parallel; only the annotations need it
    from collections.abc import Callable, Sequence

    from scene_graph_c.detections import Detection

OVERLAP_VOXEL_M = 0.02
KEEP_VOXEL_M = 0.01
_VOXEL_OFFSET = 1 << 20  # voxel indices are shifted to be positive; 21 bits per axis (|coordinate| < 20 km at 2 cm)
_WEISZFELD_ITERATIONS = 10
_MIN_VIEWS_FOR_REJECTION = 3
BOX_MIN_POINTS = 20  # with fewer points in multi-view cells the box_min_views rule falls back to all points
_REJECT_PASSES = 3  # passes of the point-based view rejection (fixed point in practice after 1-2)
REJECT_MODES = ("points", "centroid", "off")
_NEIGHBOUR_OFFSETS = np.array(list(itertools.product((-1, 0, 1), repeat=3)), dtype=np.int64)  # (27, 3)


@dataclass(frozen=True)
class FusionParams:
    """Thresholds of fusion v3 (D-9 R-3); ``k`` is set on the development scene, then frozen."""

    fuse_overlap: float = 0.25  # share of a detection's points within match_radius of an object to join it
    fuse_dist: float = 0.15  # m; robust-centroid distance that joins the nearest same-class object (0 = off)
    k: int = 2  # minimum number of distinct frames among the kept views of an object
    overlap_voxel: float = OVERLAP_VOXEL_M  # only used by the voxel helpers / v1 callers
    keep_voxel: float = KEEP_VOXEL_M  # points are downsampled to one per voxel of this edge
    match_radius: float = 0.03  # m; "within" of the point-overlap share
    reject_mode: str = "points"  # "points" | "centroid" (v2 rule, ablation) | "off"
    reject_dist: float = 0.05  # m ("points"): a view point farther than this from the other kept views is "unsupported"
    reject_frac: float = 0.5  # ("points"): a view is rejected if MORE than this fraction of its points is unsupported
    reject_min: float = 0.1  # m ("centroid"): rejected beyond max(reject_min, reject_k * median deviation)
    reject_k: float = 3.0  # ("centroid")
    cc_cell: float = 0.03  # m; cell of the connected-component filter
    box_percentile: float = 2.0  # the box spans the [p, 100 - p] percentiles of the kept points
    box_min_views: int = 1  # bbox / centroid from points in cells seen by >= this many kept views (1 = all points)
    merge_overlap: float = 0.25  # post-merge: point-overlap share (either direction) that merges two objects
    merge_iou: float = (
        0.0  # post-merge: 3D IoU of the robust boxes that merges two objects (0 = off; never fired in v2)
    )
    merge_max_shared_frames: int = 1  # post-merge: tracks sharing >= this many frames never merge (0 = guard off)
    exclude_frames: frozenset[int] = frozenset()  # detections from these frames are ignored (D-33, caller supplies)

    def __post_init__(self) -> None:
        if self.box_min_views < 1:
            raise ValueError(f"box_min_views must be at least 1, got {self.box_min_views}")
        if self.reject_mode not in REJECT_MODES:
            raise ValueError(f"reject_mode must be one of {REJECT_MODES}, got {self.reject_mode!r}")


@dataclass(frozen=True)
class RejectedView:
    """A detection removed from an object by the view rejection (diagnostics)."""

    frame: int
    centroid: np.ndarray  # (3,) float64
    deviation: float  # "points": fraction of unsupported points; "centroid": m from the consensus
    threshold: float  # the limit it exceeded (same unit)
    n_points: int
    instance_id: int = -1


@dataclass(frozen=True)
class FusedObject:
    """One fused 3D object. ``bbox`` is (2, 3): min corner, max corner; ``centroid`` the mean of ``points`` (D-12).

    With ``FusionParams.box_min_views > 1`` the box and the centroid come from the part of ``points`` seen by that many
    kept views (module doc, point 3), so the centroid is then not the mean of all ``points``.
    """

    id: int
    label: str  # normalised class
    points: np.ndarray  # (N, 3) float32
    centroid: np.ndarray  # (3,) float64
    bbox: np.ndarray  # (2, 3) float64
    n_detections: int
    frames: tuple[int, ...]  # distinct frames, sorted
    score: float  # mean detection score
    instance_ids: tuple[int, ...] = ()  # GT instance ids of the merged detections (oracle masks only), diagnostics
    label_votes: dict[str, int] = field(default_factory=dict)  # raw detection labels -> count, diagnostics
    rejected: tuple[RejectedView, ...] = ()  # views removed by the view rejection (fusion v2/v3), diagnostics
    views: tuple[tuple[int, int], ...] = ()  # (frame, Detection.source_index) of the kept views, sorted (embeddings)


# ---- voxels ----------------------------------------------------------------------------------------------------


def _cell_index(points: np.ndarray, voxel: float) -> np.ndarray:
    """Integer cell coordinates (N, 3), shifted to be positive, of the grid of edge ``voxel`` anchored at the origin."""
    return np.floor(np.asarray(points, dtype=np.float64) / voxel).astype(np.int64) + _VOXEL_OFFSET


def _pack_index(idx: np.ndarray) -> np.ndarray:
    """int64 key of each integer cell coordinate row (21 bits per axis)."""
    return (idx[:, 0] << 42) | (idx[:, 1] << 21) | idx[:, 2]


def _unpack(keys: np.ndarray) -> np.ndarray:
    """Inverse of ``_pack_index``: (N, 3) integer cell coordinates."""
    mask = (1 << 21) - 1
    return np.stack([(keys >> 42) & mask, (keys >> 21) & mask, keys & mask], axis=1)


def _pack(points: np.ndarray, voxel: float) -> np.ndarray:
    """int64 key of the voxel (edge ``voxel``, global grid anchored at the origin) of each point."""
    return _pack_index(_cell_index(points, voxel))


def voxel_keys(points: np.ndarray, voxel: float) -> np.ndarray:
    """Sorted unique int64 keys of the voxels of edge ``voxel`` hit by ``points``."""
    return np.unique(_pack(points, voxel))


def voxel_downsample(points: np.ndarray, voxel: float) -> np.ndarray:
    """One point per occupied voxel of edge ``voxel``: the mean of the points in it (float32, (M, 3))."""
    if len(points) == 0:
        return np.empty((0, 3), dtype=np.float32)
    _, inverse = np.unique(_pack(points, voxel), return_inverse=True)
    inverse = inverse.ravel()
    count = np.bincount(inverse).astype(np.float64)
    mean = np.stack([np.bincount(inverse, weights=points[:, d]) / count for d in range(3)], axis=1)
    return mean.astype(np.float32)


# ---- nearest neighbours ----------------------------------------------------------------------------------------


class PointIndex:
    """Which query points have a reference point within ``radius``: a k-d tree, or a numpy voxel hash without scipy.

    The hash puts the reference points in cells of edge ``radius``; a query point can only be within ``radius`` of
    points in its own or the 26 adjacent cells, whose points are then compared exactly. Both backends give the same
    answers (up to float rounding at exactly ``radius``). ``use_scipy=None`` picks scipy when it is importable.
    """

    def __init__(self, points: np.ndarray, radius: float, use_scipy: bool | None = None):
        self.radius = float(radius)
        self.points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        self._tree = None
        if (cKDTree is not None if use_scipy is None else use_scipy) and len(self.points):
            self._tree = cKDTree(self.points, balanced_tree=False, compact_nodes=False)  # cheap to build, same answers
        elif len(self.points):
            keys = _pack(self.points, self.radius)
            order = np.argsort(keys, kind="stable")
            self._sorted_keys = keys[order]
            self._sorted_points = self.points[order]
            _, counts = np.unique(self._sorted_keys, return_counts=True)
            self._max_per_cell = int(counts.max())

    def within(self, query: np.ndarray) -> np.ndarray:
        """Boolean (M,): True where a reference point lies within ``radius`` of the query point."""
        query = np.asarray(query, dtype=np.float64).reshape(-1, 3)
        if len(self.points) == 0 or len(query) == 0:
            return np.zeros(len(query), dtype=bool)
        if self._tree is not None:
            dist, _ = self._tree.query(query, distance_upper_bound=self.radius * (1 + 1e-9))
            return np.isfinite(dist)
        return self._within_hash(query)

    def _within_hash(self, query: np.ndarray) -> np.ndarray:
        """The voxel-hash backend of :meth:`within`."""
        found = np.zeros(len(query), dtype=bool)
        cells = _cell_index(query, self.radius)
        r2 = self.radius**2 * (1 + 1e-9)
        for offset in _NEIGHBOUR_OFFSETS:
            todo = np.flatnonzero(~found)
            if len(todo) == 0:
                break
            keys = _pack_index(cells[todo] + offset)
            lo = np.searchsorted(self._sorted_keys, keys, side="left")
            hi = np.searchsorted(self._sorted_keys, keys, side="right")
            for j in range(self._max_per_cell):
                has = lo + j < hi
                if not has.any():
                    break
                sel = np.flatnonzero(has)
                diff = query[todo[sel]] - self._sorted_points[lo[sel] + j]
                found[todo[sel[(diff**2).sum(axis=1) <= r2]]] = True
        return found

    def share(self, query: np.ndarray) -> float:
        """Fraction of the query points with a reference point within ``radius`` (0 for an empty query)."""
        return float(self.within(query).mean()) if len(query) else 0.0


# ---- views and geometry helpers --------------------------------------------------------------------------------


@dataclass(frozen=True)
class _View:
    """One detection prepared for fusion: points downsampled to ``keep_voxel``, centroid of the raw points."""

    frame: int
    label: str  # raw label
    score: float
    points: np.ndarray  # (N, 3) float32
    centroid: np.ndarray  # (3,) float64
    n_raw: int
    instance_id: int
    source_index: int = -1
    vid: int = field(default_factory=lambda: next(_VIEW_UID))
    cache: dict[Any, Any] = field(default_factory=dict, compare=False, repr=False)  # point index, coverage by others


_VIEW_UID = itertools.count()


def _make_view(det: Detection, keep_voxel: float) -> _View:
    """Prepare a detection (with at least one point) for fusion."""
    raw = np.asarray(det.points, dtype=np.float32)
    return _View(
        frame=int(det.frame),
        label=det.label,
        score=float(det.score),
        points=voxel_downsample(raw, keep_voxel),
        centroid=raw.mean(axis=0, dtype=np.float64),
        n_raw=len(raw),
        instance_id=int(det.instance_id),
        source_index=int(det.source_index),
    )


def geometric_median(points: np.ndarray, iterations: int = _WEISZFELD_ITERATIONS) -> np.ndarray:
    """Geometric median (Weiszfeld iterations, started at the mean) of (N, 3) points, float64."""
    pts = np.asarray(points, dtype=np.float64)
    median = pts.mean(axis=0)
    for _ in range(iterations):
        dist = np.linalg.norm(pts - median, axis=1)
        weight = 1.0 / np.maximum(dist, 1e-9)
        median = (pts * weight[:, None]).sum(axis=0) / weight.sum()
    return median


def reject_views(centroids: np.ndarray, reject_min: float, reject_k: float) -> tuple[np.ndarray, np.ndarray, float]:
    """View rejection: (consensus (3,), deviations (N,), threshold) for the view centroids (N, 3).

    A view is rejected when ``deviation > threshold = max(reject_min, reject_k * median deviation)``. With fewer than
    3 views nothing can be rejected (the threshold is infinite) and the consensus is the plain mean.
    """
    if len(centroids) < _MIN_VIEWS_FOR_REJECTION:
        mean = np.asarray(centroids, dtype=np.float64).mean(axis=0)
        return mean, np.linalg.norm(centroids - mean, axis=1), float("inf")
    consensus = geometric_median(centroids)
    deviation = np.linalg.norm(np.asarray(centroids, dtype=np.float64) - consensus, axis=1)
    return consensus, deviation, max(reject_min, reject_k * float(np.median(deviation)))


def _view_index(view: _View, radius: float) -> PointIndex:
    """Nearest-neighbour index of one view's points at ``radius`` (cached on the view)."""
    key = ("index", radius)
    if key not in view.cache:
        view.cache[key] = PointIndex(view.points, radius)
    return view.cache[key]


def _view_box(view: _View) -> np.ndarray:
    """Min/max box (2, 3) of one view's points, float32 as the points (cached on the view)."""
    if "box" not in view.cache:
        view.cache["box"] = np.stack([view.points.min(axis=0), view.points.max(axis=0)])
    return view.cache["box"]


def _in_box(points: np.ndarray, box: np.ndarray, margin: float) -> np.ndarray:
    """Boolean (N,): which points lie in ``box`` grown by ``margin`` (a necessary condition of being within it)."""
    return np.all((points >= box[0] - margin) & (points <= box[1] + margin), axis=1)


class _Coverage:
    """Which view covers each point of each view: ``first[i][q]`` is the lowest index ``j != i`` of a view of the track
    with a point within ``radius`` of point ``q`` of view ``i`` (-1 if there is none).

    The point-based rejection only asks whether a point is covered by any ACTIVE other view, and which points lose
    their cover when a view is dropped; this answers both without the pairwise coverage of all view pairs of the first
    version of v3 (identical decisions, about 3 to 5 times faster on real scenes). Views are appended in track order;
    :meth:`extend` brings the structure up to date and costs only the new views:

    * a point of the new view is tested against the older views in order, only while it is uncovered and only if it
      lies in the box of that view (grown by ``radius``);
    * the still uncovered points of ALL older views sit in one pool and are tested against the new view in a single
      k-d tree query.

    ``flat`` holds all ``first`` arrays one after the other (``offsets``), ``n_unc[i]`` counts the -1 of view ``i``.
    """

    def __init__(self, radius: float):
        self.radius = float(radius)
        self.margin = self.radius * (1 + 1e-6) + 1e-9  # exceeds the tree's own tolerance, so the box test is safe
        self.n = 0
        self.offsets = [0]
        self.flat = np.empty(256, dtype=np.int32)
        self.n_unc = np.zeros(0, dtype=np.int64)
        self.boxes = np.empty((0, 2, 3))
        self.pool_pts = np.empty((0, 3))  # the uncovered points of all views (float64)
        self.pool_id = np.empty(0, dtype=np.int64)  # their index in ``flat``
        self.pool_view = np.empty(0, dtype=np.int64)  # the view they belong to

    def first(self, i: int, flat: np.ndarray | None = None) -> np.ndarray:
        """The ``first`` array of view ``i`` (a slice of ``flat``, default the structure's own)."""
        return (self.flat if flat is None else flat)[self.offsets[i] : self.offsets[i + 1]]

    def extend(self, views: Sequence[_View]) -> None:
        """Add the views of ``views`` that are not yet in the structure (its order is the track order)."""
        for k in range(self.n, len(views)):
            view = views[k]
            box = _view_box(view).astype(np.float64)
            start, size = self.offsets[-1], len(view.points)
            if start + size > len(self.flat):
                self.flat = np.concatenate([self.flat, np.empty(max(start + size, len(self.flat)), dtype=np.int32)])
            self.flat[start : start + size] = -1
            first_k = self.flat[start : start + size]
            if k:
                overlap = np.all(self.boxes[:, 0] <= box[1] + self.margin, axis=1) & np.all(
                    self.boxes[:, 1] >= box[0] - self.margin, axis=1
                )
                for j in np.flatnonzero(overlap):  # the new view's points against the older views, in order
                    unc = np.flatnonzero(first_k < 0)
                    if len(unc) == 0:
                        break
                    sel = unc[_in_box(view.points[unc], self.boxes[j], self.margin)]
                    if len(sel):
                        first_k[sel[_view_index(views[int(j)], self.radius).within(view.points[sel])]] = j
                cand = np.flatnonzero(_in_box(self.pool_pts, box, self.margin))  # older uncovered points, one query
                if len(cand):
                    hit = cand[_view_index(view, self.radius).within(self.pool_pts[cand])]
                    if len(hit):
                        self.flat[self.pool_id[hit]] = k
                        self.n_unc -= np.bincount(self.pool_view[hit], minlength=k)
                        keep = np.ones(len(self.pool_id), dtype=bool)
                        keep[hit] = False
                        self.pool_pts, self.pool_id, self.pool_view = (
                            self.pool_pts[keep],
                            self.pool_id[keep],
                            self.pool_view[keep],
                        )
            unc = np.flatnonzero(first_k < 0)
            self.pool_pts = np.concatenate([self.pool_pts, view.points[unc].astype(np.float64)])
            self.pool_id = np.concatenate([self.pool_id, start + unc])
            self.pool_view = np.concatenate([self.pool_view, np.full(len(unc), k, dtype=np.int64)])
            self.n_unc = np.append(self.n_unc, len(unc))
            self.boxes = np.concatenate([self.boxes, box[None]])
            self.offsets.append(start + size)
            self.n = k + 1

    def drop(self, views: Sequence[_View], flat: np.ndarray, dropped: Sequence[int], active: Sequence[int]) -> None:
        """Update ``flat`` (a working copy of ``self.flat``, valid for the views active before) after the views
        ``dropped`` left: the points of the ``active`` views that they covered first look for the next active view
        in track order (views before the old one did not cover the point, as it was the first)."""
        gone = np.asarray(dropped)
        for i in active:
            w = self.first(i, flat)
            hit = np.flatnonzero(np.isin(w, gone))
            if len(hit) == 0:
                continue
            old = w[hit]
            w[hit] = -1
            for j in active:
                if j == i or j <= int(old.min()):
                    continue
                open_ = w[hit] < 0
                if not open_.any():
                    break
                pend = hit[open_ & (old < j)]
                if len(pend) == 0:
                    continue
                sel = pend[_in_box(views[i].points[pend], self.boxes[j], self.margin)]
                if len(sel):
                    w[sel[_view_index(views[j], self.radius).within(views[i].points[sel])]] = j


def reject_views_by_points(views: Sequence[_View], cover: _Coverage, frac: float) -> tuple[list[bool], list[float]]:
    """Point-based view rejection (module doc, point 2): (kept flags, unsupported fraction at rejection or at the end).

    ``cover`` is the up-to-date :class:`_Coverage` of ``views``. Needs at least 3 views. Each pass drops every active
    view whose unsupported fraction (points with no other ACTIVE view within the radius) exceeds ``frac`` (at most
    ``len(active) - 2`` of them, the worst first), up to ``_REJECT_PASSES`` passes. The returned fractions are those of
    the last evaluation of each view (for a rejected view: the one that rejected it).
    """
    n = len(views)
    kept = [True] * n
    fractions = [0.0] * n
    if n < _MIN_VIEWS_FOR_REJECTION:
        return kept, fractions
    fractions = (cover.n_unc / np.diff(cover.offsets)).tolist()  # every view active: no point lost its cover yet
    flat: np.ndarray | None = None  # working copy of cover.flat, made when a view drops out
    for _ in range(_REJECT_PASSES):
        active = [i for i in range(n) if kept[i]]
        if len(active) < _MIN_VIEWS_FOR_REJECTION:
            break
        if flat is not None:
            for i in active:
                fractions[i] = float((cover.first(i, flat) < 0).mean())
        bad = sorted((i for i in active if fractions[i] > frac), key=lambda i: -fractions[i])[: len(active) - 2]
        if not bad:
            break
        for r in bad:
            kept[r] = False
        if flat is None:
            flat = cover.flat[: cover.offsets[-1]].copy()
        cover.drop(views, flat, bad, [i for i in active if kept[i]])
    return kept, fractions


def largest_component(points: np.ndarray, cell: float) -> np.ndarray:
    """The points of the largest connected component (by point count) of the occupied ``cell`` grid, 26-connected."""
    if len(points) == 0:
        return points
    keys, inverse, counts = np.unique(_pack(points, cell), return_inverse=True, return_counts=True)
    inverse = inverse.ravel()
    cells = _unpack(keys)
    parent = np.arange(len(keys))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for offset in _NEIGHBOUR_OFFSETS[_NEIGHBOUR_OFFSETS.any(axis=1)]:
        nb = _pack_index(cells + offset)
        pos = np.searchsorted(keys, nb)
        pos[pos == len(keys)] = 0
        for i in np.flatnonzero(keys[pos] == nb):
            a, b = find(int(i)), find(int(pos[i]))
            if a != b:
                parent[a] = b
    roots = np.array([find(i) for i in range(len(keys))])
    sizes = np.bincount(roots, weights=counts, minlength=len(keys))
    return points[roots[inverse] == int(np.argmax(sizes))]


def percentile_box(points: np.ndarray, percentile: float) -> np.ndarray:
    """(2, 3) float64 box spanning the [p, 100 - p] percentiles of ``points`` along each axis."""
    return np.percentile(np.asarray(points, dtype=np.float64), [percentile, 100.0 - percentile], axis=0)


def box_iou(a: np.ndarray, b: np.ndarray) -> float:
    """3D IoU of two axis-aligned boxes, each (2, 3) min/max."""
    inter = np.clip(np.minimum(a[1], b[1]) - np.maximum(a[0], b[0]), 0.0, None).prod()
    union = (a[1] - a[0]).prod() + (b[1] - b[0]).prod() - inter
    return float(inter / union) if union > 0 else 0.0


# ---- objects under construction --------------------------------------------------------------------------------

_UID = itertools.count()


class _Track:
    """An object under construction: its views, and cached views of them (consensus, kept points, robust geometry)."""

    def __init__(self, label: str, params: FusionParams, views: Sequence[_View] = ()):
        self.label = label
        self.params = params
        self.uid = next(_UID)
        self.views: list[_View] = list(views)
        self._cache: dict[str, Any] = {}
        self._cover = _Coverage(params.reject_dist)  # who covers whose points (grows with the views)

    def add(self, view: _View) -> None:
        """Add a view; the cached statistics are recomputed on demand."""
        self.views.append(view)
        self._cache.clear()

    def merged_with(self, other: _Track) -> _Track:
        """A new track holding the views of both."""
        return _Track(self.label, self.params, [*self.views, *other.views])

    def _cached(self, name: str, compute: Callable[[], Any]) -> Any:
        """The statistic ``name``, computed on first use and kept until the views change."""
        if name not in self._cache:
            self._cache[name] = compute()
        return self._cache[name]

    def _rejection(self) -> tuple[list[bool], list[float], float]:
        """(kept flag per view, deviation per view, threshold) of the configured ``reject_mode`` (module doc)."""
        p = self.params

        def compute() -> tuple[list[bool], list[float], float]:
            n = len(self.views)
            if p.reject_mode == "off" or n < _MIN_VIEWS_FOR_REJECTION:
                return [True] * n, [0.0] * n, float("inf")
            if p.reject_mode == "centroid":
                _, dev, thr = reject_views(np.stack([v.centroid for v in self.views]), p.reject_min, p.reject_k)
                return [bool(d <= thr) for d in dev], [float(d) for d in dev], float(thr)
            self._cover.extend(self.views)
            kept, frac = reject_views_by_points(self.views, self._cover, p.reject_frac)
            return kept, frac, p.reject_frac

        return self._cached("rejection", compute)

    @property
    def consensus(self) -> np.ndarray:
        """Robust centroid: the geometric median of the view centroids (their mean with fewer than 3 views)."""
        return self._cached("consensus", lambda: reject_views(np.stack([v.centroid for v in self.views]), 0.0, 0.0)[0])

    @property
    def all_box(self) -> np.ndarray:
        """Min/max box (2, 3) of the points of ALL views (a conservative prefilter that needs no rejection)."""

        def compute() -> np.ndarray:
            boxes = np.stack([_view_box(v) for v in self.views])
            return np.stack([boxes[:, 0].min(axis=0), boxes[:, 1].max(axis=0)])

        return self._cached("all_box", compute)

    @property
    def kept(self) -> list[_View]:
        """The views that survive the view rejection."""
        kept, _, _ = self._rejection()
        return [v for v, k in zip(self.views, kept, strict=True) if k]

    @property
    def rejected(self) -> tuple[RejectedView, ...]:
        """The views removed by the view rejection."""
        kept, deviation, threshold = self._rejection()
        return tuple(
            RejectedView(v.frame, v.centroid, float(d), float(threshold), v.n_raw, v.instance_id)
            for v, d, k in zip(self.views, deviation, kept, strict=True)
            if not k
        )

    @property
    def all_frames(self) -> frozenset[int]:
        """Distinct frames of ALL views, kept or rejected (the co-visibility guard of the post-merge)."""
        return self._cached("all_frames", lambda: frozenset(v.frame for v in self.views))

    @property
    def union_points(self) -> np.ndarray:
        """Points of the kept views, one per ``keep_voxel`` voxel (used while matching)."""
        return self._cached(
            "union",
            lambda: voxel_downsample(np.concatenate([v.points for v in self.kept]), self.params.keep_voxel),
        )

    @property
    def union_index(self) -> PointIndex:
        """Nearest-neighbour index of ``union_points`` at the match radius."""
        return self._cached("union_index", lambda: PointIndex(self.union_points, self.params.match_radius))

    @property
    def union_box(self) -> np.ndarray:
        """Min/max box (2, 3) of ``union_points`` (a cheap prefilter for matching)."""
        return self._cached(
            "union_box", lambda: np.stack([self.union_points.min(axis=0), self.union_points.max(axis=0)])
        )

    @property
    def points(self) -> np.ndarray:
        """Robust points: the largest connected component of the union of the kept views."""
        return self._cached("points", lambda: largest_component(self.union_points, self.params.cc_cell))

    @property
    def index(self) -> PointIndex:
        """Nearest-neighbour index of the robust ``points``."""
        return self._cached("index", lambda: PointIndex(self.points, self.params.match_radius))

    @property
    def match_box(self) -> np.ndarray:
        """Percentile box (2, 3) of ALL robust points (D-11); the geometry the post-merge looks at."""
        return self._cached("match_box", lambda: percentile_box(self.points, self.params.box_percentile))

    @property
    def box_points(self) -> np.ndarray:
        """The points that give ``bbox`` and ``centroid``: the robust points in cells seen by ``box_min_views`` kept
        views (module doc point 3); all robust points if that is 1 or leaves fewer than ``BOX_MIN_POINTS``."""

        def compute() -> np.ndarray:
            p, points = self.params, self.points
            if p.box_min_views <= 1:
                return points
            cells = np.concatenate([np.unique(_pack(v.points, p.cc_cell)) for v in self.kept])
            keys, views_per_cell = np.unique(cells, return_counts=True)
            point_keys = _pack(points, p.cc_cell)
            pos = np.minimum(np.searchsorted(keys, point_keys), len(keys) - 1)
            seen = (keys[pos] == point_keys) & (views_per_cell[pos] >= p.box_min_views)
            return points[seen] if seen.sum() >= BOX_MIN_POINTS else points

        return self._cached("box_points", compute)

    @property
    def box(self) -> np.ndarray:
        """Percentile box (2, 3) of ``box_points`` (D-11): the ``bbox`` of the object."""
        return self._cached(
            "box",
            lambda: (
                self.match_box
                if self.box_points is self.points
                else percentile_box(self.box_points, self.params.box_percentile)
            ),
        )

    @property
    def frames(self) -> set[int]:
        """Distinct frames of the kept views."""
        return {v.frame for v in self.kept}

    def freeze(self, object_id: int) -> FusedObject:
        """The finished object: robust points, their mean and percentile box, and the statistics of the kept views."""
        kept = self.kept
        return FusedObject(
            id=object_id,
            label=self.label,
            points=self.points,
            centroid=self.box_points.mean(axis=0, dtype=np.float64),
            bbox=self.box,
            n_detections=len(kept),
            frames=tuple(sorted(self.frames)),
            score=float(np.mean([v.score for v in kept])),
            instance_ids=tuple(sorted({v.instance_id for v in kept if v.instance_id >= 0})),
            label_votes=dict(Counter(v.label for v in kept)),
            rejected=self.rejected,
            views=tuple(sorted((v.frame, v.source_index) for v in kept)),
        )


# ---- stage 1: matching -----------------------------------------------------------------------------------------


def _near(box: np.ndarray, other: np.ndarray, margin: float) -> bool:
    """Whether two min/max boxes come within ``margin`` of each other on every axis."""
    return bool(np.all(box[0] - margin <= other[1]) and np.all(other[0] - margin <= box[1]))


def _join_cost(view: _View, track: _Track, p: FusionParams) -> float | None:
    """Cost of joining ``view`` to ``track`` (module doc, point 1), or None if the pair is not allowed."""
    if _near(_view_box(view), track.all_box, p.match_radius):
        share = track.union_index.share(view.points)
        if share >= p.fuse_overlap and share > 0:
            return 1.0 - share
    if p.fuse_dist > 0:
        dist = float(np.linalg.norm(track.consensus - view.centroid))
        if dist <= p.fuse_dist:
            return 1.0 + dist / p.fuse_dist
    return None


def _assign_frame(views: Sequence[_View], tracks: list[_Track], p: FusionParams) -> list[int | None]:
    """The track index each view of ONE frame and ONE class joins (one-to-one), or None for a new track."""
    result: list[int | None] = [None] * len(views)
    if not tracks:
        return result
    cost = np.zeros((len(views), len(tracks)))
    allowed = np.zeros(cost.shape, dtype=bool)
    for i, view in enumerate(views):
        for j, track in enumerate(tracks):
            c = _join_cost(view, track, p)
            if c is not None:
                cost[i, j], allowed[i, j] = c, True
    for i, j in assign(cost, allowed):
        result[i] = j
    return result


def _greedy_pass(views: Sequence[tuple[str, _View]], p: FusionParams) -> list[_Track]:
    """Stage 1: frame by frame, assign the detections of each class one-to-one to the tracks of that class."""
    by_label: dict[str, list[_Track]] = {}
    by_frame: dict[int, dict[str, list[_View]]] = {}
    for label, view in views:
        by_frame.setdefault(view.frame, {}).setdefault(label, []).append(view)
    for frame in sorted(by_frame):
        for label, frame_views in by_frame[frame].items():
            tracks = by_label.setdefault(label, [])
            existing = list(tracks)  # tracks created in this frame are not joinable in this frame
            for view, target in zip(frame_views, _assign_frame(frame_views, existing, p), strict=True):
                if target is None:
                    new = _Track(label, p)
                    new.add(view)
                    tracks.append(new)
                else:
                    existing[target].add(view)
    return [t for tracks in by_label.values() for t in tracks]


# ---- stage 4: post-merge ---------------------------------------------------------------------------------------


def _merge_score(a: _Track, b: _Track, p: FusionParams) -> float:
    """How strongly two same-class tracks should merge: 0 if not at all, else the largest passing criterion value."""
    if p.merge_max_shared_frames > 0 and len(a.all_frames & b.all_frames) >= p.merge_max_shared_frames:
        return 0.0  # co-visible: some frame showed them as separate masks
    if not _near(a.match_box, b.match_box, p.match_radius):
        return 0.0
    share = max(a.index.share(b.points), b.index.share(a.points))
    iou = box_iou(a.match_box, b.match_box) if p.merge_iou > 0 else 0.0
    return max(share if share >= p.merge_overlap else 0.0, iou if p.merge_iou > 0 and iou >= p.merge_iou else 0.0)


def _candidate_pairs(tracks: Sequence[_Track], margin: float) -> list[tuple[int, int]]:
    """Index pairs i < j whose robust boxes come within ``margin`` of each other (vectorised prefilter)."""
    if len(tracks) < 2:
        return []
    boxes = np.stack([t.match_box for t in tracks])  # (n, 2, 3)
    lo, hi = boxes[:, 0], boxes[:, 1]
    near = np.all(lo[:, None] - margin <= hi[None], axis=2) & np.all(lo[None] - margin <= hi[:, None], axis=2)
    return [(int(i), int(j)) for i, j in zip(*np.nonzero(np.triu(near, k=1)), strict=True)]


def _merge_class(tracks: list[_Track], p: FusionParams) -> list[_Track]:
    """Stage 4 for the tracks of one class: merge the best pair until no pair passes."""
    live = {t.uid: t for t in tracks}
    scores: dict[tuple[int, int], float] = {}
    for i, j in _candidate_pairs(tracks, p.match_radius):
        score = _merge_score(tracks[i], tracks[j], p)
        if score > 0:
            scores[(tracks[i].uid, tracks[j].uid)] = score
    while scores:
        (ua, ub), _ = max(scores.items(), key=lambda kv: (kv[1], -kv[0][0], -kv[0][1]))
        merged = live.pop(ua).merged_with(live.pop(ub))
        scores = {pair: s for pair, s in scores.items() if ua not in pair and ub not in pair}
        for other in live.values():
            score = _merge_score(merged, other, p)
            if score > 0:
                scores[(other.uid, merged.uid)] = score
        live[merged.uid] = merged
    return list(live.values())


def _post_merge(tracks: list[_Track], p: FusionParams) -> list[_Track]:
    """Stage 4: merge same-class tracks by point overlap or box IoU (class by class)."""
    out: list[_Track] = []
    for label in dict.fromkeys(t.label for t in tracks):
        out.extend(_merge_class([t for t in tracks if t.label == label], p))
    return out


def _finish_tracks(tracks: Sequence[_Track], k: int) -> list[FusedObject]:
    """Keep tracks with ``k`` distinct frames among their kept views and number them 0, 1, ... in creation order."""
    survivors = sorted((t for t in tracks if len(t.frames) >= k), key=lambda t: min(v.frame for v in t.kept))
    return [t.freeze(i) for i, t in enumerate(survivors)]


def fuse_detections(detections: Sequence[Detection], params: FusionParams = FusionParams()) -> list[FusedObject]:
    """Fusion v3 of detections into objects (module doc); skips detections without points or in excluded frames."""
    usable = [d for d in detections if len(d.points) > 0 and int(d.frame) not in params.exclude_frames]
    views = [
        (normalise_label(d.label), _make_view(d, params.keep_voxel)) for d in sorted(usable, key=lambda d: d.frame)
    ]
    tracks = _post_merge(_greedy_pass(views, params), params)
    return _finish_tracks(tracks, params.k)


# ---- the fusion ceiling (unchanged from v1) --------------------------------------------------------------------


class _Accumulator:
    """A growing object for the oracle fusion: point union and the statistics of its detections."""

    def __init__(self, label: str, params: FusionParams):
        self.label = label
        self.params = params
        self.points = np.empty((0, 3), dtype=np.float32)
        self.centroid = np.zeros(3)
        self.n = 0
        self.frames: set[int] = set()
        self.scores: list[float] = []
        self.instance_ids: set[int] = set()
        self.votes: Counter[str] = Counter()

    def add(self, det: Detection) -> None:
        """Merge a detection: union the points (1 cm downsample) and the statistics."""
        pts = np.asarray(det.points, dtype=np.float32)
        self.points = voxel_downsample(np.concatenate([self.points, pts]), self.params.keep_voxel)
        self.centroid = self.points.mean(axis=0, dtype=np.float64)
        self.n += 1
        self.frames.add(int(det.frame))
        self.scores.append(float(det.score))
        if det.instance_id >= 0:
            self.instance_ids.add(int(det.instance_id))
        self.votes[det.label] += 1

    def freeze(self, object_id: int) -> FusedObject:
        return FusedObject(
            id=object_id,
            label=self.label,
            points=self.points,
            centroid=self.centroid,
            bbox=np.stack([self.points.min(axis=0), self.points.max(axis=0)]).astype(np.float64),
            n_detections=self.n,
            frames=tuple(sorted(self.frames)),
            score=float(np.mean(self.scores)),
            instance_ids=tuple(sorted(self.instance_ids)),
            label_votes=dict(self.votes),
        )


def _finish(accs: list[_Accumulator], k: int) -> list[FusedObject]:
    """Drop objects with fewer than ``k`` detections and number the rest 0, 1, ..."""
    return [acc.freeze(i) for i, acc in enumerate(a for a in accs if a.n >= k)]


def oracle_fusion(detections: Sequence[Detection], k: int = 2, keep_voxel: float = KEEP_VOXEL_M) -> list[FusedObject]:
    """The fusion ceiling: detections grouped by their GT ``instance_id`` (detections with id < 0 are ignored).

    The class of a group is the most frequent normalised label (ties: alphabetical). Points are the union of the
    masks (1 cm voxel mean), without view rejection or outlier filtering, so the ceiling is the pure effect of
    perfect grouping; objects are numbered in order of first appearance.
    """
    groups: dict[int, list[Detection]] = {}
    for det in sorted((d for d in detections if len(d.points) > 0 and d.instance_id >= 0), key=lambda d: d.frame):
        groups.setdefault(int(det.instance_id), []).append(det)
    accs = []
    for dets in groups.values():
        votes = Counter(normalise_label(d.label) for d in dets)
        label = min(votes, key=lambda name: (-votes[name], name))
        acc = _Accumulator(label, FusionParams(k=k, keep_voxel=keep_voxel))
        for det in dets:
            acc.add(det)
        accs.append(acc)
    return _finish(accs, k)
