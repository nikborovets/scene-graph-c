"""Queue of the threshold sweep: runs sweep.py for every scene of one half and both models.

``dev`` is the selection scenes plus the diagnosis half, ``conf`` the confirmation half. A job whose output file
exists already is skipped.

usage: python sweep_run.py <dev | conf> <processes>
reads: what sweep.py reads
writes: POSTHOC/n15/out/<scene>_<model>.json
serves: report section 4.12, notebook 15
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402
from multiprocessing import Pool  # noqa: E402

import sweep  # noqa: E402
from audit_lib import CONF, DIAG, SELECTION  # noqa: E402


def work(a):
    scene, model = a
    out = sweep.OUT_DIR / f"{scene}_{model}.json"
    if out.exists():
        return (scene, model, "skip")
    t0 = time.time()
    try:
        r = sweep.job(scene, model)
        r["seconds"] = round(time.time() - t0, 1)
        out.write_text(json.dumps(r))
        return (scene, model, f"ok {r['seconds']:.0f}s {r['frozen_reproduced']}")
    except Exception:
        return (scene, model, "FAIL " + traceback.format_exc()[-1200:])


def main() -> None:
    which, procs = sys.argv[1], int(sys.argv[2])
    scenes = list(SELECTION) + list(DIAG) if which == "dev" else list(CONF)
    assert which in ("dev", "conf")
    jobs = [(s, m) for s in scenes for m in ("sam3", "gdino_sam2")]
    jobs.sort(key=lambda j: (j[0] not in ("3f15a9266d", "09c1414f1b", "5942004064"), j[1] != "sam3"))
    sweep.OUT_DIR.mkdir(parents=True, exist_ok=True)
    with Pool(procs) as p:
        for r in p.imap_unordered(work, jobs):
            print(*r, flush=True)
    print("ALLDONE", which, flush=True)


if __name__ == "__main__":
    main()
