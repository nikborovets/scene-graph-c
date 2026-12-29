"""Run the false-negative audit of audit_lib.py over all 50 scenes, both real segmenters, in a process pool.

Jobs whose output file already exists are skipped.

usage: python audit_run.py [processes]      (default 16)
reads: what audit_lib.py reads
writes: POSTHOC/a13/fn/out/<scene>_<model>.json
serves: report section 4.11, notebook 13 (tables are made by audit_causes.py)
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import argparse  # noqa: E402
import json  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402
from multiprocessing import Pool  # noqa: E402

import audit_lib  # noqa: E402
from paths import POSTHOC  # noqa: E402

OUT_DIR = POSTHOC / "a13/fn/out"
# these scenes are started first (the biggest ones)
FIRST = ("3f15a9266d", "09c1414f1b", "27dd4da69e")


def work(job_key):
    scene, model = job_key
    out = OUT_DIR / f"{scene}_{model}.json"
    if out.exists():
        return (scene, model, "skip")
    t0 = time.time()
    try:
        r = audit_lib.job(scene, model)
        r["seconds"] = time.time() - t0
        out.write_text(json.dumps(r))
        return (scene, model, f"ok {r['seconds']:.0f}s {r['checks']}")
    except Exception:
        return (scene, model, "FAIL " + traceback.format_exc()[-800:])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("processes", type=int, nargs="?", default=16)
    args = parser.parse_args()
    scenes = list(audit_lib.SELECTION) + list(audit_lib.EVALUATION) + list(audit_lib.EXTENDED) + list(audit_lib.B3)
    jobs = [(s, m) for s in scenes for m in ("sam3", "gdino_sam2")]
    jobs.sort(key=lambda j: j[0] not in FIRST)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with Pool(args.processes) as pool:
        for r in pool.imap_unordered(work, jobs):
            print(*r, flush=True)
    print("ALLDONE", flush=True)


if __name__ == "__main__":
    main()
