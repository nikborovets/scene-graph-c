"""Per-frame quality of the COLMAP poses, measured against the GT mesh (evaluation side only).

Two metrics that fail differently:

* depth agreement: the mesh z-depth rendered at the COLMAP pose against the iPhone depth map (256x192, K rescaled per
  D-20). A large value means that pose, depth or mesh is off; it does not say which.
* image alignment: a vertex-colour render of the mesh against the RGB photo, both turned into smoothed gradient
  magnitude, and the 2D shift that maximises their normalised cross-correlation. A pose error shows up as a shift;
  depth noise does not.

Conventions (see lifting.py and render.py for the shared ones, D-16..D-22)
------------------------------------------------------------------------
* Poses are ``T_cam2world``. Pixel centres sit at integer coordinates. Lens distortion is ignored when rendering
  (D-22), as everywhere in the pipeline; only :func:`pnp_refit` uses it.
* Shift ``(dx, dy)`` is the displacement of a feature from the render to the photo: ``photo(p + shift) ~ render(p)``.
  ``dy > 0`` means the object appears lower in the photo than in the render.
* Depth is compared only where the render and the iPhone map are both valid and the iPhone value is at most
  ``MAX_RANGE_M``. Differences are in metres; the CSV columns are in cm.
* The alignment search window is +-``MAX_SHIFT_PX`` at the reduced resolution (``ALIGN_SIZE``, 480x360 = 1/4 of the
  RGB image); shifts are reported at 1920x1440 scale.
* Heavy packages (open3d, cv2) are imported inside the functions that need them.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scene_graph_c.lifting import backproject, invert_pose, rescale_intrinsics, transform_points
from scene_graph_c.render import (
    RenderScene,
    build_render_scene,
    face_instance_ids,
    load_segments,
    pixel_rays,
    render_depth_and_ids,
    vertex_instance_ids,
)
from scene_graph_c.scannetpp import ScenePaths

MAX_RANGE_M = 4.0  # iPhone depth beyond this is not compared
DEPTH_TOL_M = 0.05  # "bad pixel" threshold of the depth share
ALIGN_SIZE = (480, 360)  # (width, height) of the alignment images
MAX_SHIFT_PX = 64  # search window at ALIGN_SIZE (a 7.5 deg error is about 50 px there)
BLUR_SIGMA_PX = 2.0  # smoothing before the gradient: the vertex colours are far blurrier than the photo
MASK_ERODE_PX = 6  # render pixels this close to a miss are left out of the correlation (edge artefacts)
TILE_GRID = (3, 3)  # rows, columns of the local alignment
TILE_MIN_PX = 4000  # a tile needs this many comparable render pixels (of 19 200 at 480x360) ...
TILE_MIN_NCC = 0.6  # ... and some match at least this good (at zero shift or at the best one) ...
TILE_MIN_GAIN = 0.1  # ... and a shift counts only if it raises the NCC by this much
MIN_OVERLAP = 0.5  # a shift is considered only if half of the valid render pixels still overlap the photo
FRAME_COLUMNS = (
    "frame", "depth_med_cm", "depth_share_5cm", "shift_px", "ncc0", "ncc_best", "n_valid_px", "dx_px", "dy_px",
    "tile_shift_max_px", "tile_shift_med_px", "tile_n_ok",
)  # fmt: skip
THING_COLUMNS = ("frame", "objectId", "n_px", "depth_med_cm", "n_valid_px")


# ---- Depth agreement ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DepthAgreement:
    """|iPhone - mesh| over the pixels valid in both maps: median (m), share above ``DEPTH_TOL_M``, pixel count."""

    median_abs_m: float
    share_over: float
    n_valid: int


def valid_depth_pixels(rendered: np.ndarray, measured: np.ndarray, max_range: float = MAX_RANGE_M) -> np.ndarray:
    """Pixels where both depths are positive and the measured one is within ``max_range`` metres."""
    return (rendered > 0) & (measured > 0) & (measured <= max_range)


def depth_agreement(
    rendered: np.ndarray, measured: np.ndarray, max_range: float = MAX_RANGE_M, tol: float = DEPTH_TOL_M
) -> DepthAgreement:
    """Median |measured - rendered| and the share of pixels differing by more than ``tol`` (NaN if no valid pixel)."""
    valid = valid_depth_pixels(rendered, measured, max_range)
    n = int(valid.sum())
    if n == 0:
        return DepthAgreement(float("nan"), float("nan"), 0)
    diff = np.abs(measured[valid] - rendered[valid])
    return DepthAgreement(float(np.median(diff)), float((diff > tol).mean()), n)


@dataclass(frozen=True)
class ThingDepth:
    """Depth agreement on the pixels of one rendered instance id (``depth_med_m`` NaN if no valid pixel)."""

    object_id: int
    n_px: int
    depth_med_m: float
    n_valid: int


def thing_depth_agreement(
    rendered: np.ndarray,
    measured: np.ndarray,
    ids: np.ndarray,
    object_ids: Iterable[int] | None = None,
    max_range: float = MAX_RANGE_M,
) -> list[ThingDepth]:
    """Per instance id visible in ``ids`` (>= 1 pixel): pixel count and median |diff| over its valid pixels.

    ``object_ids`` restricts the result to those ids (e.g. the small things); None means every id >= 0.
    """
    valid = valid_depth_pixels(rendered, measured, max_range)
    diff = np.abs(measured - rendered)
    wanted = None if object_ids is None else {int(o) for o in object_ids}
    out = []
    for obj in np.unique(ids[ids >= 0]):
        if wanted is not None and int(obj) not in wanted:
            continue
        here = ids == obj
        ok = here & valid
        med = float(np.median(diff[ok])) if ok.any() else float("nan")
        out.append(ThingDepth(int(obj), int(here.sum()), med, int(ok.sum())))
    return out


# ---- Image alignment ----------------------------------------------------------------------------------------------


def _blur_axis(img: np.ndarray, kernel: np.ndarray, axis: int) -> np.ndarray:
    """1D convolution along ``axis`` with edge replication (small kernels: a sum of shifted slices)."""
    r = len(kernel) // 2
    pad = [(0, 0)] * img.ndim
    pad[axis] = (r, r)
    padded = np.pad(img, pad, mode="edge")
    n = img.shape[axis]
    out = np.zeros_like(img, dtype=np.float32)
    for i, w in enumerate(kernel):
        out += np.float32(w) * np.take(padded, np.arange(i, i + n), axis=axis)
    return out


def gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Separable Gaussian blur of a 2D float image (kernel radius 3 sigma, edges replicated)."""
    r = max(int(np.ceil(3 * sigma)), 1)
    x = np.arange(-r, r + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    kernel /= kernel.sum()
    return _blur_axis(_blur_axis(img.astype(np.float32), kernel, 0), kernel, 1)


def gradient_magnitude(gray: np.ndarray, sigma: float = BLUR_SIGMA_PX) -> np.ndarray:
    """Gradient magnitude of the Gaussian-smoothed 2D image (float32)."""
    gy, gx = np.gradient(gaussian_blur(gray, sigma))
    return np.hypot(gx, gy).astype(np.float32)


def to_gray(rgb: np.ndarray) -> np.ndarray:
    """Luma of an (H, W, 3) image as float32 in the input's scale."""
    return (rgb[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).astype(np.float32)


def erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Binary erosion by a (2 radius + 1) square; the image border counts as set."""
    out = mask.astype(bool)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(out, pad, mode="edge")
        n = out.shape[axis]
        acc = np.ones_like(out)
        for i in range(2 * radius + 1):
            acc &= np.take(padded, np.arange(i, i + n), axis=axis)
        out = acc
    return out


def _is_smooth(n: int) -> bool:
    for f in (2, 3, 5):
        while n % f == 0:
            n //= f
    return n == 1


def _fast_len(n: int) -> int:
    """Smallest integer >= ``n`` with only the prime factors 2, 3, 5 (other FFT sizes are slow)."""
    while not _is_smooth(n):
        n += 1
    return n


def _correlate(a: np.ndarray, b: np.ndarray, max_shift: int, size: tuple[int, int]) -> np.ndarray:
    """``c[dy, dx] = sum_p a(p) b(p + (dx, dy))`` for |dx|, |dy| <= max_shift, with zero outside the images (FFT)."""
    c = np.fft.irfft2(np.conj(np.fft.rfft2(a, size)) * np.fft.rfft2(b, size), size)
    idx = np.arange(-max_shift, max_shift + 1)
    return c[np.ix_(idx % size[0], idx % size[1])]


def shift_surface(
    a: np.ndarray, mask_a: np.ndarray, b: np.ndarray, max_shift: int = MAX_SHIFT_PX, min_overlap: float = MIN_OVERLAP
) -> np.ndarray:
    """NCC of ``a`` (render, valid where ``mask_a``) against ``b`` (photo) for every shift in the search window.

    Entry ``[max_shift + dy, max_shift + dx]`` is the Pearson correlation, over the pixels ``p`` with ``mask_a(p)``
    and ``p + (dx, dy)`` inside the image, of ``a(p)`` and ``b(p + (dx, dy))``. Shifts that keep less than
    ``min_overlap`` of the valid pixels, and shifts where either side is constant, are NaN.
    """
    h, w = a.shape
    size = (_fast_len(h + max_shift + 1), _fast_len(w + max_shift + 1))
    am = np.where(mask_a, a, 0.0).astype(np.float64)
    ma = mask_a.astype(np.float64)
    mb = np.ones_like(ma)
    b = b.astype(np.float64)

    def corr(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return _correlate(x, y, max_shift, size)

    n = corr(ma, mb)
    sa, sb = corr(am, mb), corr(ma, b)
    saa, sbb, sab = corr(am * am, mb), corr(ma, b * b), corr(am, b)
    with np.errstate(divide="ignore", invalid="ignore"):
        cov = sab - sa * sb / n
        var = (saa - sa**2 / n) * (sbb - sb**2 / n)
        ncc = cov / np.sqrt(var)
    ncc[(n < min_overlap * ma.sum()) | ~(var > 1e-12)] = np.nan
    return ncc


@dataclass(frozen=True)
class Alignment:
    """Best 2D shift (pixels of the alignment images) and the NCC at zero shift and at the best shift."""

    dx: int
    dy: int
    ncc0: float
    ncc_best: float


def best_shift(surface: np.ndarray) -> Alignment:
    """Argmax of an NCC surface from :func:`shift_surface`; all-NaN surfaces give shift 0 and NaN scores."""
    m = surface.shape[0] // 2
    ncc0 = float(surface[m, m])
    if np.all(np.isnan(surface)):
        return Alignment(0, 0, ncc0, float("nan"))
    iy, ix = np.unravel_index(int(np.nanargmax(surface)), surface.shape)
    return Alignment(int(ix) - m, int(iy) - m, ncc0, float(surface[iy, ix]))


@dataclass(frozen=True)
class AlignmentInputs:
    """Gradient magnitudes of render and photo (same size) and the render pixels that may be compared."""

    grad_render: np.ndarray
    grad_photo: np.ndarray
    mask: np.ndarray


def alignment_inputs(photo_rgb: np.ndarray, render_rgb: np.ndarray, render_hit: np.ndarray) -> AlignmentInputs:
    """Smoothed gradient images of a photo and a vertex-colour render (both (H, W, 3), hit mask (H, W))."""
    return AlignmentInputs(
        gradient_magnitude(to_gray(render_rgb)),
        gradient_magnitude(to_gray(photo_rgb)),
        erode(render_hit, MASK_ERODE_PX),
    )


def align(inputs: AlignmentInputs, region: np.ndarray | None = None, max_shift: int = MAX_SHIFT_PX) -> Alignment:
    """Best shift of the render pixels inside ``region`` (default: all comparable pixels) against the photo."""
    mask = inputs.mask if region is None else inputs.mask & region
    return best_shift(shift_surface(inputs.grad_render, mask, inputs.grad_photo, max_shift))


def align_photo_to_render(
    photo_rgb: np.ndarray, render_rgb: np.ndarray, render_hit: np.ndarray, max_shift: int = MAX_SHIFT_PX
) -> Alignment:
    """Global shift between a photo and a vertex-colour render of the same size."""
    return align(alignment_inputs(photo_rgb, render_rgb, render_hit), max_shift=max_shift)


def tile_regions(shape: tuple[int, int], rows: int = TILE_GRID[0], cols: int = TILE_GRID[1]) -> list[np.ndarray]:
    """Boolean masks of a ``rows`` x ``cols`` grid of equal tiles, row-major."""
    h, w = shape
    out = []
    for i in range(rows):
        for j in range(cols):
            m = np.zeros(shape, dtype=bool)
            m[i * h // rows : (i + 1) * h // rows, j * w // cols : (j + 1) * w // cols] = True
            out.append(m)
    return out


def tile_alignments(inputs: AlignmentInputs, max_shift: int = MAX_SHIFT_PX) -> np.ndarray:
    """Per-tile alignment, shape (n_tiles, 5): dx, dy (alignment pixels), ncc0, ncc_best, comparable pixels in the tile.

    A global shift cannot show an error whose rotation and translation parts cancel for far content but not for near
    objects; tiles localise it.
    """
    rows = []
    for region in tile_regions(inputs.mask.shape):
        al = align(inputs, region, max_shift)
        rows.append([al.dx, al.dy, al.ncc0, al.ncc_best, float((inputs.mask & region).sum())])
    return np.array(rows, dtype=np.float64)


def tile_shift_summary(tiles: np.ndarray, scale: float) -> tuple[float, float, int]:
    """(max, median) shift magnitude in full-resolution px over the usable tiles, and their number.

    A tile is usable if enough of it is covered by the render (``TILE_MIN_PX``) and it has structure that matches at
    least somewhere (``max(ncc0, ncc_best) >= TILE_MIN_NCC``). Its shift counts only if the best NCC beats the NCC at
    zero shift by ``TILE_MIN_GAIN``; otherwise the tile counts as unshifted (a far shift with a marginally higher NCC
    is the typical false peak of a repetitive or flat tile). Without usable tiles both numbers are NaN.
    """
    ncc0, best = tiles[:, 2], tiles[:, 3]
    ok = (tiles[:, 4] >= TILE_MIN_PX) & (np.fmax(ncc0, best) >= TILE_MIN_NCC)
    if not ok.any():
        return float("nan"), float("nan"), 0
    shifted = (best - ncc0) >= TILE_MIN_GAIN
    mag = np.where(shifted, scale * np.hypot(tiles[:, 0], tiles[:, 1]), 0.0)[ok]
    return float(mag.max()), float(np.median(mag)), int(ok.sum())


# ---- Colour rendering (needs open3d) ------------------------------------------------------------------------------


@dataclass
class ColourScene:
    """Mesh for ray casting with per-face instance ids and per-vertex colours (float, 0..1)."""

    render: RenderScene
    faces: np.ndarray  # (F, 3) int64
    colours: np.ndarray  # (N, 3) float32


@dataclass(frozen=True)
class ColourRender:
    """Vertex-colour image (H, W, 3) float32, z-depth (H, W) float32 (0 = miss) and hit mask."""

    rgb: np.ndarray
    depth: np.ndarray
    hit: np.ndarray


def load_colour_scene(paths: ScenePaths) -> ColourScene:
    """Read the scene mesh with its vertex colours and GT instance ids (one file read)."""
    import open3d as o3d  # ty: ignore[import-not-found]

    mesh = o3d.io.read_triangle_mesh(str(paths.mesh))
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.triangles, dtype=np.int64)
    colours = np.asarray(mesh.vertex_colors, dtype=np.float32)
    if len(colours) != len(vertices):
        raise ValueError(f"mesh {paths.mesh} has no vertex colours")
    seg, seg_to_object = load_segments(paths.segments, paths.segments_anno)
    face_ids = face_instance_ids(faces, vertex_instance_ids(seg, seg_to_object))
    return ColourScene(build_render_scene(vertices, faces, face_ids), faces, colours)


def render_colour(cs: ColourScene, K: np.ndarray, T_cam2world: np.ndarray, width: int, height: int) -> ColourRender:
    """Render vertex colours (barycentric interpolation of the three vertices of the hit face) and z-depth."""
    import open3d as o3d  # ty: ignore[import-not-found]

    rays = pixel_rays(K, T_cam2world, width, height).reshape(-1, 6)
    hits = cs.render.scene.cast_rays(o3d.core.Tensor(rays))
    t = hits["t_hit"].numpy()
    prim = hits["primitive_ids"].numpy().astype(np.int64)
    uv = hits["primitive_uvs"].numpy()
    hit = np.isfinite(t) & (prim != 0xFFFFFFFF)
    rgb = np.zeros((width * height, 3), dtype=np.float32)
    w1, w2 = uv[hit, 0:1], uv[hit, 1:2]
    corners = cs.colours[cs.faces[prim[hit]]]  # (n, 3 vertices, 3 channels)
    rgb[hit] = (1 - w1 - w2) * corners[:, 0] + w1 * corners[:, 1] + w2 * corners[:, 2]
    depth = np.where(hit, t, 0.0).astype(np.float32)
    return ColourRender(rgb.reshape(height, width, 3), depth.reshape(height, width), hit.reshape(height, width))


def resize_photo(photo_rgb: np.ndarray, size: tuple[int, int] = ALIGN_SIZE) -> np.ndarray:
    """Area-averaged resize of an (H, W, 3) uint8 photo to ``size`` = (width, height)."""
    import cv2  # ty: ignore[import-not-found]

    return cv2.resize(photo_rgb, size, interpolation=cv2.INTER_AREA)


# ---- One frame ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FrameQuality:
    """The CSV row of one frame; ``dx_px`` / ``dy_px`` are the best shift at 1920x1440 scale."""

    frame: int
    depth_med_cm: float
    depth_share_5cm: float
    shift_px: float
    ncc0: float
    ncc_best: float
    n_valid_px: int
    dx_px: float
    dy_px: float
    tile_shift_max_px: float
    tile_shift_med_px: float
    tile_n_ok: int


@dataclass(frozen=True)
class FrameGeometry:
    """Intrinsics and sizes of one scene: depth map, alignment images, and the scale of the latter to full size."""

    K_depth: np.ndarray
    depth_size: tuple[int, int]
    K_align: np.ndarray
    align_size: tuple[int, int]
    align_scale: float  # full-resolution pixels per alignment pixel


def make_geometry(
    K_full: np.ndarray,
    full_size: tuple[int, int],
    depth_size: tuple[int, int],
    align_size: tuple[int, int] = ALIGN_SIZE,
) -> FrameGeometry:
    """Rescale the full-resolution ``K`` to the depth map and to the alignment images (D-20)."""
    return FrameGeometry(
        K_depth=rescale_intrinsics(K_full, full_size, depth_size),
        depth_size=depth_size,
        K_align=rescale_intrinsics(K_full, full_size, align_size),
        align_size=align_size,
        align_scale=full_size[0] / align_size[0],
    )


def measure_frame(
    cs: ColourScene,
    geo: FrameGeometry,
    frame: int,
    T: np.ndarray,
    photo_rgb: np.ndarray,
    depth_m: np.ndarray,
    thing_ids: Iterable[int] | None = None,
) -> tuple[FrameQuality, list[ThingDepth], np.ndarray]:
    """Both metrics of one frame, and the tile alignments (alignment px, see ``tile_alignments``).

    ``photo_rgb`` is (360, 480, 3) in 0..255 (``ALIGN_SIZE``), ``depth_m`` is (192, 256) in metres.
    """
    wd, hd = geo.depth_size
    rendered, ids = render_depth_and_ids(cs.render, geo.K_depth, T, wd, hd)
    agreement = depth_agreement(rendered, depth_m)
    things = thing_depth_agreement(rendered, depth_m, ids, thing_ids)
    wa, ha = geo.align_size
    colour = render_colour(cs, geo.K_align, T, wa, ha)
    inputs = alignment_inputs(photo_rgb / 255.0, colour.rgb, colour.hit)
    al, tiles = align(inputs), tile_alignments(inputs)
    s = geo.align_scale
    quality = FrameQuality(
        frame, 100 * agreement.median_abs_m, agreement.share_over, s * float(np.hypot(al.dx, al.dy)),
        al.ncc0, al.ncc_best, agreement.n_valid, s * al.dx, s * al.dy, *tile_shift_summary(tiles, s),
    )  # fmt: skip
    return quality, things, tiles


def object_region_shift(
    cs: ColourScene,
    geo: FrameGeometry,
    T: np.ndarray,
    photo_rgb: np.ndarray,
    object_id: int,
    margin_px: int = 12,
    max_shift: int = 80,
) -> Alignment | None:
    """Shift (alignment px) of one GT instance: the render pixels of ``object_id`` plus ``margin_px`` around them.

    None if the instance does not appear in the render. ``photo_rgb`` is as in :func:`measure_frame`.
    """
    wa, ha = geo.align_size
    _, ids = render_depth_and_ids(cs.render, geo.K_align, T, wa, ha)
    own = ids == object_id
    if not own.any():
        return None
    colour = render_colour(cs, geo.K_align, T, wa, ha)
    region = ~erode(~own, margin_px)  # dilation
    return align(alignment_inputs(photo_rgb / 255.0, colour.rgb, colour.hit), region, max_shift)


# ---- CSV ----------------------------------------------------------------------------------------------------------


def _fmt(x: float) -> str:
    return "nan" if np.isnan(x) else f"{x:.4f}"


def write_frames_csv(path: str | Path, rows: Sequence[FrameQuality]) -> None:
    """Per-frame CSV with ``FRAME_COLUMNS``."""
    with Path(path).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FRAME_COLUMNS)
        for r in rows:
            w.writerow([
                r.frame, _fmt(r.depth_med_cm), _fmt(r.depth_share_5cm), _fmt(r.shift_px), _fmt(r.ncc0),
                _fmt(r.ncc_best), r.n_valid_px, _fmt(r.dx_px), _fmt(r.dy_px), _fmt(r.tile_shift_max_px),
                _fmt(r.tile_shift_med_px), r.tile_n_ok,
            ])  # fmt: skip


def read_frames_csv(path: str | Path) -> list[FrameQuality]:
    """Inverse of :func:`write_frames_csv`."""
    with Path(path).open(newline="") as f:
        return [
            FrameQuality(
                int(r["frame"]), float(r["depth_med_cm"]), float(r["depth_share_5cm"]), float(r["shift_px"]),
                float(r["ncc0"]), float(r["ncc_best"]), int(r["n_valid_px"]), float(r["dx_px"]), float(r["dy_px"]),
                float(r["tile_shift_max_px"]), float(r["tile_shift_med_px"]), int(r["tile_n_ok"]),
            )
            for r in csv.DictReader(f)
        ]  # fmt: skip


def write_things_csv(path: str | Path, rows: Sequence[tuple[int, ThingDepth]]) -> None:
    """Per (frame, thing) CSV with ``THING_COLUMNS``; ``rows`` are (frame, ThingDepth)."""
    with Path(path).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(THING_COLUMNS)
        for frame, t in rows:
            w.writerow([frame, t.object_id, t.n_px, _fmt(100 * t.depth_med_m), t.n_valid])


def read_things_csv(path: str | Path) -> list[tuple[int, ThingDepth]]:
    """Inverse of :func:`write_things_csv`."""
    with Path(path).open(newline="") as f:
        return [
            (int(r["frame"]), ThingDepth(int(r["objectId"]), int(r["n_px"]), float(r["depth_med_cm"]) / 100,
                                         int(r["n_valid_px"])))
            for r in csv.DictReader(f)
        ]  # fmt: skip


# ---- Summaries (pure numpy) ---------------------------------------------------------------------------------------


def percentiles(x: np.ndarray) -> dict[str, float]:
    """p50, p90 and max of the finite values of ``x`` (NaN if there are none)."""
    x = np.asarray(x, dtype=np.float64)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return {"p50": float("nan"), "p90": float("nan"), "max": float("nan")}
    return {"p50": float(np.percentile(x, 50)), "p90": float(np.percentile(x, 90)), "max": float(x.max())}


def average_ranks(x: np.ndarray) -> np.ndarray:
    """Ranks 1..n of ``x``; tied values share the mean of their ranks."""
    x = np.asarray(x, dtype=np.float64)
    order = np.argsort(x, kind="stable")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(1, len(x) + 1)
    for v in np.unique(x):
        tie = x == v
        if tie.sum() > 1:
            ranks[tie] = ranks[tie].mean()
    return ranks


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    """Spearman rank correlation of two equal-length arrays (NaN pairs dropped; NaN if fewer than 3 pairs)."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return float("nan")
    rx, ry = average_ranks(x[ok]), average_ranks(y[ok])
    if rx.std() == 0 or ry.std() == 0:
        return float("nan")
    return float(np.corrcoef(rx, ry)[0, 1])


def bad_clusters(
    frames: Sequence[int], bad: Sequence[bool], max_gap: int, min_size: int = 3
) -> list[tuple[int, int, int]]:
    """Groups of bad frames as (first frame, last frame, count).

    Bad frames join a group while the gap to the previous bad frame is at most ``max_gap`` (in frame indices); groups
    with fewer than ``min_size`` frames are dropped.
    """
    bad_frames = sorted(int(f) for f, b in zip(frames, bad, strict=True) if b)
    groups: list[list[int]] = []
    for f in bad_frames:
        if groups and f - groups[-1][-1] <= max_gap:
            groups[-1].append(f)
        else:
            groups.append([f])
    return [(g[0], g[-1], len(g)) for g in groups if len(g) >= min_size]


def observation_share(
    things: Sequence[tuple[int, ThingDepth]], bad_frames: set[int], min_px: int = 1
) -> tuple[int, int]:
    """(observations, observations on bad frames): (frame, thing) pairs with at least ``min_px`` rendered pixels."""
    frames = [f for f, t in things if t.n_px >= min_px]
    return len(frames), sum(f in bad_frames for f in frames)


def bad_frame_set(
    rows: Sequence[FrameQuality], depth_cm: float | None = None, shift_px: float | None = None
) -> set[int]:
    """Frames with depth_med_cm > ``depth_cm`` or shift_px > ``shift_px`` (a None threshold is not used)."""
    out = set()
    for r in rows:
        by_depth = depth_cm is not None and r.depth_med_cm > depth_cm
        by_shift = shift_px is not None and r.shift_px > shift_px
        if by_depth or by_shift:
            out.add(r.frame)
    return out


@dataclass(frozen=True)
class Verification:
    """Frames flagged by a metric, split by what the PnP refit says about them."""

    flagged: int
    confirmed: int  # refit usable and the pose differs by at least the "big" amounts
    refuted: int  # refit usable and the pose is within them
    unverified: int  # refit failed or too few inliers


def verification(flagged: np.ndarray, usable: np.ndarray, big: np.ndarray) -> Verification:
    """Split the flagged frames (boolean arrays over the same frames) by the PnP check; ``big`` implies ``usable``."""
    flagged, usable, big = (np.asarray(a, dtype=bool) for a in (flagged, usable, big))
    return Verification(
        int(flagged.sum()),
        int((flagged & big).sum()),
        int((flagged & usable & ~big).sum()),
        int((flagged & ~usable).sum()),
    )


# ---- PnP refit: an independent check of a pose (needs cv2 and open3d) ----------------------------------------------


@dataclass(frozen=True)
class PnPFit:
    """Result of one refit: the new ``T_cam2world`` and its support (matches, RANSAC inliers, reprojection errors)."""

    T: np.ndarray
    n_matches: int
    n_inliers: int
    reproj_before_px: float  # median over the inliers, COLMAP pose, with distortion
    reproj_after_px: float  # same inliers, refitted pose


def pose_difference(T_a: np.ndarray, T_b: np.ndarray) -> tuple[float, float]:
    """(rotation angle in degrees, camera-centre distance in cm) between two ``T_cam2world``."""
    R = T_a[:3, :3].T @ T_b[:3, :3]
    angle = np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1.0, 1.0)))
    return float(angle), float(100 * np.linalg.norm(T_a[:3, 3] - T_b[:3, 3]))


def match_features(
    photo_gray: np.ndarray, render_gray: np.ndarray, ratio: float = 0.75
) -> tuple[np.ndarray, np.ndarray]:
    """SIFT matches (Lowe ratio test) between two uint8 gray images -> ((n, 2) photo points, (n, 2) render points)."""
    import cv2  # ty: ignore[import-not-found]

    sift = cv2.SIFT_create()
    kp_p, des_p = sift.detectAndCompute(photo_gray, None)
    kp_r, des_r = sift.detectAndCompute(render_gray, None)
    if des_p is None or des_r is None or len(kp_p) < 2 or len(kp_r) < 2:
        return np.zeros((0, 2)), np.zeros((0, 2))
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des_r, des_p, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < ratio * n.distance]
    pts_photo = np.array([kp_p[m.trainIdx].pt for m in good], dtype=np.float64).reshape(-1, 2)
    pts_render = np.array([kp_r[m.queryIdx].pt for m in good], dtype=np.float64).reshape(-1, 2)
    return pts_photo, pts_render


def lift_render_points(
    pts_render: np.ndarray, depth: np.ndarray, K: np.ndarray, T_cam2world: np.ndarray, max_rel_step: float = 0.05
) -> tuple[np.ndarray, np.ndarray]:
    """World points under render pixels -> ((m, 3) points, (n,) bool mask of the kept input points).

    A point is kept if its pixel has a depth and the 3x3 neighbourhood spans less than ``max_rel_step`` of it
    (no depth edges: a feature on an edge has no well-defined 3D point).
    """
    h, w = depth.shape
    u = np.rint(pts_render[:, 0]).astype(int)
    v = np.rint(pts_render[:, 1]).astype(int)
    inside = (u >= 1) & (u < w - 1) & (v >= 1) & (v < h - 1)
    keep = np.zeros(len(u), dtype=bool)
    for i in np.flatnonzero(inside):
        patch = depth[v[i] - 1 : v[i] + 2, u[i] - 1 : u[i] + 2]
        z = depth[v[i], u[i]]
        keep[i] = z > 0 and patch.min() > 0 and (patch.max() - patch.min()) < max_rel_step * z
    cam = backproject(
        u[keep].astype(np.float64), v[keep].astype(np.float64), depth[v[keep], u[keep]].astype(np.float64), K
    )
    return transform_points(T_cam2world, cam), keep


def _reprojection_errors(
    world: np.ndarray, image: np.ndarray, T_cam2world: np.ndarray, K: np.ndarray, dist: np.ndarray
) -> np.ndarray:
    import cv2  # ty: ignore[import-not-found]

    T_w2c = invert_pose(T_cam2world)
    rvec, _ = cv2.Rodrigues(T_w2c[:3, :3])
    projected, _ = cv2.projectPoints(world, rvec, T_w2c[:3, 3], K, dist)
    return np.linalg.norm(projected.reshape(-1, 2) - image, axis=1)


def pnp_refit(
    cs: ColourScene,
    photo_rgb: np.ndarray,
    K_full: np.ndarray,
    full_size: tuple[int, int],
    distortion: Sequence[float],
    T_cam2world: np.ndarray,
    work_size: tuple[int, int] = (960, 720),
    reproj_px: float = 8.0,
) -> PnPFit | None:
    """Refit a pose from SIFT matches between the photo and a vertex-colour render at ``T_cam2world``.

    ``photo_rgb`` is the full-resolution uint8 RGB photo. 3D points come from the rendered depth (the iPhone depth is
    not used); PnP + RANSAC uses the full-resolution ``K`` and the COLMAP distortion. Returns None if there are fewer
    than 6 usable matches or no RANSAC solution.
    """
    import cv2  # ty: ignore[import-not-found]

    K_work = rescale_intrinsics(K_full, full_size, work_size)
    colour = render_colour(cs, K_work, T_cam2world, *work_size)
    photo_small = cv2.resize(photo_rgb, work_size, interpolation=cv2.INTER_AREA)
    gray_p = cv2.cvtColor(photo_small, cv2.COLOR_RGB2GRAY)
    gray_r = cv2.cvtColor((255 * colour.rgb).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    pts_photo, pts_render = match_features(gray_p, gray_r)
    world, keep = lift_render_points(pts_render, colour.depth, K_work, T_cam2world)
    if len(world) < 6:
        return None
    scale = full_size[0] / work_size[0]
    image = (pts_photo[keep] + 0.5) * scale - 0.5  # pixel centres at integers (D-18)
    dist = np.asarray(distortion, dtype=np.float64) if len(distortion) else np.zeros(4)
    try:
        ok, rvec, tvec, inliers = cv2.solvePnPRansac(
            world, image, K_full, dist, iterationsCount=5000, reprojectionError=reproj_px, flags=cv2.SOLVEPNP_SQPNP
        )
    except cv2.error:  # degenerate point sets (all matches in one spot)
        return None
    if not ok or inliers is None or len(inliers) < 6:
        return None
    idx = inliers.ravel()
    rvec, tvec = cv2.solvePnPRefineLM(world[idx], image[idx], K_full, dist, rvec, tvec)
    T_w2c = np.eye(4)
    T_w2c[:3, :3], T_w2c[:3, 3] = cv2.Rodrigues(rvec)[0], tvec.ravel()
    T_new = invert_pose(T_w2c)
    before = _reprojection_errors(world[idx], image[idx], T_cam2world, K_full, dist)
    after = _reprojection_errors(world[idx], image[idx], T_new, K_full, dist)
    return PnPFit(T_new, len(world), len(idx), float(np.median(before)), float(np.median(after)))


def pnp_refit_two_pass(
    cs: ColourScene,
    photo_rgb: np.ndarray,
    K_full: np.ndarray,
    full_size: tuple[int, int],
    distortion: Sequence[float],
    T_cam2world: np.ndarray,
) -> PnPFit | None:
    """:func:`pnp_refit` from ``T_cam2world``, then once more from its result (the render is then closer to the photo).

    Returns the second fit, or the first one if the second fails, or None if the first fails.
    """
    first = pnp_refit(cs, photo_rgb, K_full, full_size, distortion, T_cam2world)
    if first is None:
        return None
    return pnp_refit(cs, photo_rgb, K_full, full_size, distortion, first.T) or first


def object_centroid(ids: np.ndarray, object_id: int) -> tuple[float, float] | None:
    """Pixel centroid (u, v) of one instance id in an id map, None if the instance is not visible."""
    v, u = np.nonzero(ids == object_id)
    return None if len(u) == 0 else (float(u.mean()), float(v.mean()))
