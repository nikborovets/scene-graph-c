"""Control of the bigger-object side experiment (post hoc, not declared): small-object SAM 3 pipeline, half the frames.

Builds <root>/seg/sam3/<scene>/ with symlinks to the cached small-object masks of every 2nd stored frame
(sorted(stored)[::2], the same rule by which the side experiment took every 2nd frame) and a manifest limited to them;
GT graphs and visibility are linked from the original frozen runs. Then runs the frozen config d6dcbbcf with the
default (small-object) vocabulary. <root> is SGC_POSTHOC/a13/large_side/half_small/root.

Usage: python side_half_frames.py <scene> [<scene> ...]
Reads: SGC_OUTPUTS/a9 (selection scenes) or a12 (others): seg/sam3, gt_graphs, visibility; SGC_DATA;
configs/frozen/sam3.json.
Writes: <root>/seg, gt_graphs, visibility and runs/<run id>/.
Serves: report section 4.11 (side experiment: bigger objects), notebook 13.
"""

from __future__ import annotations

import hashlib
import json
import sys

from paths import DATA, OUTPUTS, POSTHOC, REPO

from scene_graph_c import pipeline, segdet
from scene_graph_c.pipeline import Dirs

ROOT = POSTHOC / "a13/large_side/half_small/root"
SRC = {s: "a9" for s in ("cc5237fd77", "acd95847c5", "f9f95681fd")}
FROZEN = REPO / "configs/frozen/sam3.json"


def prep(scene):
    base = OUTPUTS / SRC.get(scene, "a12")
    seg = base / "seg/sam3" / scene
    frames = segdet.stored_frames(seg)
    keep = frames[::2]
    d = ROOT / "seg/sam3" / scene
    d.mkdir(parents=True, exist_ok=True)
    for f in keep:
        t = d / f"frame_{f:06d}.npz"
        if not t.exists() and not t.is_symlink():
            t.symlink_to((seg / f"frame_{f:06d}.npz").resolve())
    m = json.loads((seg / "manifest.json").read_text())
    m["frames"] = keep
    m["frames_on_disk"] = keep
    if isinstance(m.get("per_frame"), list):
        m["per_frame"] = [r for r in m["per_frame"] if r.get("frame") in set(keep)]
    m["note"] = "half-frame control: every 2nd stored frame of " + str(seg)
    (d / "manifest.json").write_text(json.dumps(m))
    for sub, names in (
        ("gt_graphs", [f"{scene}.json"]),
        ("visibility", [f"{scene}_ids_depthres.npz", f"{scene}_visibility.csv"]),
    ):
        (ROOT / sub).mkdir(parents=True, exist_ok=True)
        for n in names:
            t = ROOT / sub / n
            if not t.is_symlink() and not t.exists():
                t.symlink_to((base / sub / n).resolve())
    print(scene, "stored", len(frames), "kept", len(keep))


def main() -> None:
    config = pipeline.load_frozen_config(FROZEN)
    assert pipeline.config_hash(config) == "d6dcbbcf"
    clearance = pipeline.EvaluationClearance(
        FROZEN, hashlib.sha1(FROZEN.read_bytes()).hexdigest(),
        pipeline.config_hash(config), pipeline.config_digest(config),
    )  # fmt: skip
    for scene in sys.argv[1:]:
        prep(scene)
        dirs = Dirs(data=DATA, outputs=ROOT, repo=REPO)
        run_dir = pipeline.run(scene, config, dirs, clearance=clearance)
        print(pipeline.format_summary(json.loads((run_dir / "summary.json").read_text())))
        print("run directory:", run_dir)


if __name__ == "__main__":
    main()
