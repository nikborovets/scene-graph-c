"""scripts/leave_one_scene_out.py on small synthetic grids, and the committed table against its own F1 values."""

from __future__ import annotations

import importlib.util
import itertools
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[1]
TABLE = REPO / "docs" / "tables" / "n16_loso.json"


@pytest.fixture(scope="module")
def loso() -> ModuleType:
    spec = importlib.util.spec_from_file_location("loso", REPO / "scripts" / "leave_one_scene_out.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cells(mod: ModuleType, scores: list[float]) -> list[dict]:
    """One cell per min_score; the other axes have one value."""
    return [dict(zip(mod.AXES, (s, "off", 0.1, 0.5, 3, 0.25), strict=True)) for s in scores]


def grid(mod: ModuleType, scene: str, f1: list) -> dict:
    settings = cells(mod, [0.1 * (i + 1) for i in range(len(f1))])
    return {"scene": scene, "rows": [{"settings": s, "f1": f} for s, f in zip(settings, f1, strict=True)]}


def test_folds_pick_on_two_scenes_and_read_the_third(loso: ModuleType) -> None:
    # all three: means 0.40, 0.50, 0.367 -> cell 1. Without c: 0.45, 0.45, 0.55 -> cell 2, which scores 0 on c
    a, b = grid(loso, "a", [0.4, 0.5, 0.6]), grid(loso, "b", [0.5, 0.4, 0.5])
    c = grid(loso, "c", [0.3, 0.6, None])
    frozen = a["rows"][1]["settings"]
    res = loso.folds([a, b, c], frozen)
    assert res["all_scenes"]["chosen"] == frozen
    last = res["folds"][2]
    assert (last["left_out"], last["picked_on"]) == ("c", ["a", "b"])
    assert last["chosen"] == a["rows"][2]["settings"] and last["differs_from_frozen"] == ["segdet.min_score"]
    assert last["f1_chosen_on_two"] == [0.6, 0.5]
    assert (last["f1_chosen_left_out"], last["f1_frozen_left_out"], last["f1_best_left_out"]) == (0.0, 0.6, 0.6)
    # only cell 2 is within 0.01 of the top mean on a and b
    assert last["near_top_on_two"] == dict.fromkeys(last["near_top_on_two"], 0.0) | {"n_cells": 1}
    assert res["means"]["f1_chosen_left_out"] == pytest.approx(sum(f["f1_chosen_left_out"] for f in res["folds"]) / 3)
    with pytest.raises(ValueError, match="not the frozen"):
        loso.folds([a, b, c], a["rows"][0]["settings"])


def test_join_grids_restores_the_declared_order_and_needs_every_cell_once(loso: ModuleType) -> None:
    combos = list(itertools.product((0.5, 0.9), loso.CONTAINMENT, (0.1,), (0.3, 0.8), (3,), (0.15, 0.25)))
    rows = [{"settings": dict(zip(loso.AXES, c, strict=True)), "f1": i / 100} for i, c in enumerate(combos)]
    parts = [{"scene": "a", "rows": rows[16:]}, {"scene": "a", "rows": rows[:16]}]
    assert loso.join_grids(parts)["rows"] == rows
    with pytest.raises(ValueError, match="full grid"):
        loso.join_grids([parts[1]])
    with pytest.raises(ValueError, match="full grid"):
        loso.join_grids([*parts, {"scene": "a", "rows": rows[:1]}])
    with pytest.raises(ValueError, match="several scenes"):
        loso.join_grids([parts[0], {"scene": "b", "rows": rows[:16]}])


def test_with_all_axes_takes_the_fixed_axes_from_the_base_config(loso: ModuleType) -> None:
    config = {
        "segdet": {"min_score": 0.7, "containment_keep": "off", "min_mask_px": 20},
        "fusion": {"fuse_overlap": 0.1, "k": 3},
        "support": {"min_support": 0.8},
        "gate": 0.25,
    }
    part = {"scene": "a", "base_config": config, "rows": [{"settings": {"fusion.k": 6, "gate": 0.15}, "f1": 0.5}]}
    row = loso.with_all_axes(part, {**config, "gate": 0.15})["rows"][0]
    assert row["f1"] == 0.5 and list(row["settings"].values()) == [0.7, "off", 0.1, 0.8, 6, 0.15]
    with pytest.raises(ValueError, match="outside the six axes"):
        loso.with_all_axes(part, {**config, "segdet": {**config["segdet"], "min_mask_px": 30}})


@pytest.mark.skipif(not TABLE.exists(), reason="table not written yet")
def test_committed_table_follows_from_its_per_cell_f1(loso: ModuleType, capsys: pytest.CaptureFixture) -> None:
    assert loso.main(["--check", str(TABLE)]) == 0
    assert "left out f9f95681fd" in capsys.readouterr().out
