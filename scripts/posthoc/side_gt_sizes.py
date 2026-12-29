"""Sizes of the annotated instances (ground-truth side only), for the side experiment with bigger objects.

One row {scene, objectId, label, norm, kind, max_side, size} per annotated instance with a box; kind marks anchors,
structure, fixtures, junk, seats and the rest, max_side is the longest side of the axis-aligned box.

Usage: python side_gt_sizes.py <out.json> <scene> [<scene> ...]
       (the stored file is SGC_POSTHOC/a13/large_side/gt_large_stats.json)
Reads: SGC_DATA/data/<scene>/scans (segments_anno.json, segments.json, mesh_aligned_0.05.ply). Writes: <out.json>.
Serves: report section 4.11 (side experiment: bigger objects), notebook 13.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from paths import DATA

from scene_graph_c import classes


def main() -> None:
    import scene_stats  # scripts/, on sys.path once paths is imported

    scenes = sys.argv[2:]
    out = Path(sys.argv[1])
    rows = []
    for s in scenes:
        root = DATA / "data" / s / "scans"
        anno = json.loads((root / "segments_anno.json").read_text())
        seg = np.asarray(json.loads((root / "segments.json").read_text())["segIndices"], dtype=np.int64)
        verts = scene_stats.read_ply_vertices(root / "mesh_aligned_0.05.ply")
        groups = anno["segGroups"]
        insts = scene_stats.instance_aabbs(verts, seg, groups)
        for g, inst in zip(groups, insts, strict=False):
            if inst.aabb_min is None:
                continue
            size = inst.aabb_max - inst.aabb_min
            raw = inst.label
            kind = (
                "anchor" if classes.anchor_class(raw) else "structure" if classes.is_structure(raw) else
                "fixture" if classes.is_fixture(raw) else "junk" if classes.is_junk(raw) else
                "seat" if classes.is_seat(raw) else "other"
            )  # fmt: skip
            rows.append(
                dict(
                    scene=s,
                    objectId=int(g["objectId"]),
                    label=raw,
                    norm=classes.normalise_label(raw),
                    kind=kind,
                    max_side=float(size.max()),
                    size=[float(x) for x in size],
                )  # fmt: skip
            )
        print(s, len(groups), flush=True)
    out.write_text(json.dumps(rows))


if __name__ == "__main__":
    main()
