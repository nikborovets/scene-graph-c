"""Where the post hoc scripts read and write. They name no path of a particular machine.

    SGC_OUTPUTS   outputs root of the pipeline (runs, masks, GT graphs), only read. Default /outputs.
    SGC_DATA      ScanNet++ root that holds data/<scene>/, only read. Default /data.
    SGC_POSTHOC   root of the post hoc outputs (a13/, n14/, n15/), read and written. Default: SGC_OUTPUTS.

The defaults are the mounts of docker/run.sh.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUTPUTS = Path(os.environ.get("SGC_OUTPUTS", "/outputs"))
DATA = Path(os.environ.get("SGC_DATA", "/data"))
POSTHOC = Path(os.environ.get("SGC_POSTHOC", str(OUTPUTS)))

for _p in (REPO / "src", REPO / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def recorded(path: str | Path) -> Path:
    """A path as a run manifest recorded it (``/outputs/...`` in the container) on this machine."""
    p = Path(path)
    return OUTPUTS / p.relative_to("/outputs") if p.is_relative_to("/outputs") else p
