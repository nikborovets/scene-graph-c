"""scripts/posthoc: the published verdict table, the 40-item draw, and no path of a particular machine."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[1]
POSTHOC = REPO / "scripts" / "posthoc"
TABLE = json.loads((REPO / "docs" / "tables" / "n13_verdicts.json").read_text())
ITEMS = TABLE["items"]


def load(name: str, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(POSTHOC), *sys.path])
    spec = importlib.util.spec_from_file_location(f"posthoc_{name}", POSTHOC / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.delitem(sys.modules, "paths", raising=False)
    return mod


def test_verdict_table_holds_only_the_described_fields() -> None:
    allowed = {"id", "scene", "model", "sonnet", "sonnet_second", "opus", "final", "n_fps", "size"}
    assert set(TABLE["fields"]) == allowed
    assert len(ITEMS) == len({i["id"] for i in ITEMS}) == 767
    for i in ITEMS:
        assert set(i) == allowed
        assert re.fullmatch(r"(sam3|gdino)_[0-9a-f]{10}_\d{3}", i["id"]) and i["scene"] in i["id"]
        assert i["model"] in ("sam3", "gdino_sam2") and i["size"] in ("small", "large")
        assert {i["sonnet"], i["opus"], i["final"], i["sonnet_second"] or i["final"]} <= set(TABLE["categories"])
        assert i["final"] == i["opus"]


def test_class_counts_agree_with_the_items() -> None:
    large = set(json.loads((REPO / "configs" / "held_out_b3.json").read_text())["order"])
    from_items: Counter = Counter()
    for i in ITEMS:
        from_items[i["model"], "large" if i["scene"] in large else "other", i["final"], i["size"]] += i["n_fps"]
    from_classes: Counter = Counter()
    for model, group, final, size, _, n in TABLE["class_counts"]["rows"]:
        from_classes[model, group, final, size] += n
    assert from_classes == from_items and sum(from_items.values()) == 2336


def test_report_numbers_follow_from_the_published_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """Section 4.11, full adjudication: every number that the table can give, as printed in the report."""
    b3 = json.loads((REPO / "docs" / "tables" / "b3.json").read_text())
    res = load("fp_table", monkeypatch).results(TABLE, b3)

    def two(row: list[float]) -> tuple[str, ...]:
        return tuple(f"{x:.2f}" for x in row)

    k = res["sonnet_opus"]
    assert (k["agree"], k["n"], f"{k['raw']:.2f}", f"{k['kappa']:.2f}") == (686, 767, "0.89", "0.75")
    k = res["sonnet_sonnet"]
    assert (k["agree"], k["n"], f"{k['raw']:.2f}", f"{k['kappa']:.2f}") == (141, 156, "0.90", "0.81")
    assert res["commonest_disagreement"] == [["duplicate_or_fragment", "real_unlabelled_object"], 31]

    boot = res["bootstrap"]
    s, g = boot["sam3|opus|all"], boot["gdino_sam2|opus|all"]
    assert (two(s["U"]), two(g["U"])) == (("0.80", "0.75", "0.85"), ("0.60", "0.46", "0.73"))
    assert (two(s["S"]), two(g["S"])) == (("0.64", "0.58", "0.70"), ("0.38", "0.26", "0.51"))
    assert (two(s["R"]), two(g["R"])) == (("0.91", "0.87", "0.95"), ("0.79", "0.69", "0.88"))
    assert (f"{s['Pl'][0]:.3f}", f"{g['Pl'][0]:.3f}") == ("0.133", "0.224")
    assert (two(s["Ps"]), two(g["Ps"])) == (("0.69", "0.64", "0.74"), ("0.52", "0.41", "0.63"))
    assert (two(s["Pu"]), two(g["Pu"])) == (("0.83", "0.78", "0.87"), ("0.69", "0.58", "0.79"))
    s, g = boot["sam3|sonnet|all"], boot["gdino_sam2|sonnet|all"]
    assert [f"{x[key][0]:.2f}" for key in ("R", "Ps", "Pu") for x in (s, g)] == [
        "0.89", "0.84", "0.67", "0.56", "0.80", "0.74",
    ]  # fmt: skip
    s, g = boot["sam3|opus|excl"], boot["gdino_sam2|opus|excl"]
    assert f"{s['Pu'][0]:.2f}" == "0.79"
    assert (two(g["U"]), two(g["Pu"])) == (("0.47", "0.34", "0.61"), ("0.59", "0.49", "0.71"))

    published = {  # large set: FPs, shares by final category, 0.5 m or more and how many of these are real
        "sam3": (1329, (0.80, 0.11, 0.05, 0.00, 0.03, 0.00, 0.00), 231, 216),
        "gdino_sam2": (482, (0.60, 0.19, 0.11, 0.07, 0.00, 0.02, 0.01), 147, 108),
    }
    for model, (fps, shares, big, real) in published.items():
        b = res["blocks"][model]["large"]
        assert (b["fps"], b["large"], b["large_real"]) == (fps, big, real)
        assert tuple(round(b["by_category"].get(c, 0) / fps, 2) for c in TABLE["categories"]) == shares
    real_share = {}
    for model, blocks in res["blocks"].items():
        for block, b in blocks.items():
            n = b["by_category"]
            real_share[model, block] = (n["real_unlabelled_object"] + n.get("real_object_other_label", 0)) / b["fps"]
    assert f"{real_share['sam3', 'evaluation']:.2f}" == "0.85" and real_share["gdino_sam2", "evaluation"] == 1.0
    assert (f"{real_share['sam3', 'extended']:.2f}", f"{real_share['gdino_sam2', 'extended']:.2f}") == ("0.92", "0.90")
    classes = {m: rows[:3] for m, rows in res["small_unlabelled_classes"].items()}
    assert classes == {
        "sam3": [["paper", 327], ["bottle", 201], ["box", 108]],
        "gdino_sam2": [["bottle", 48], ["computer tower", 36], ["box", 30]],
    }


def test_the_40_item_draw_is_the_one_that_was_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    sample = load("draw_check_sample", monkeypatch).draw(ITEMS)
    ids = " ".join(i["id"] for i in sample["items"])
    assert hashlib.sha1(ids.encode()).hexdigest() == "1ed2553dc32dd3360686f6c3064180982ebc90d6"


@pytest.mark.parametrize("path", sorted(p for p in POSTHOC.iterdir() if p.is_file()), ids=lambda p: p.name)
def test_posthoc_files_name_no_machine(path: Path) -> None:
    text = path.read_text()
    assert not re.search(r"/(mnt|home|Users|private|tmp)/", text)
    if path.suffix == ".py":
        assert ast.get_docstring(ast.parse(text))


@pytest.mark.parametrize("name", sorted(p.stem for p in POSTHOC.glob("*.py")))
def test_import_runs_nothing(name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Importing a script neither needs the pipeline outputs nor writes anything."""
    if "import cv2" in (POSTHOC / f"{name}.py").read_text():
        pytest.importorskip("cv2")  # the crop renderers; OpenCV is only in the container image
    for variable in ("SGC_OUTPUTS", "SGC_DATA", "SGC_POSTHOC"):
        monkeypatch.setenv(variable, str(tmp_path / variable))
    before = set(sys.modules)
    load(name, monkeypatch)
    assert not list(tmp_path.iterdir())
    for new in set(sys.modules) - before:  # do not leave modules that hold the temporary paths
        if str(POSTHOC) in str(getattr(sys.modules[new], "__file__", "") or ""):
            del sys.modules[new]
