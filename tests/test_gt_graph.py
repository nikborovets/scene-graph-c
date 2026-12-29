"""Tests of the D-32 on/in rule and the GT graph builder on synthetic boxes (no data, no open3d)."""

from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c.graph import validate_graph
from scene_graph_c.gt_graph import (
    OnInParams,
    assign_things,
    build_gt_graph_from_arrays,
    choose_anchor,
    footprint_overlap,
    gravity_align,
    has_support,
    relation_for,
    rotation_to_z,
    stacked_on_thing,
    support_planes,
    touches_floor,
    vertex_normals,
    vertex_owners,
)


def grid(x0: float, x1: float, y0: float, y1: float, z: float, n: int = 12) -> np.ndarray:
    """Horizontal grid of n x n points at height z."""
    xs, ys = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    return np.stack([xs.ravel(), ys.ravel(), np.full(n * n, z)], axis=1)


def box_points(lo, hi, n: int = 6) -> np.ndarray:
    """Points on the 12 edges and the two horizontal faces of a box (enough for a tight AABB and a mean inside it)."""
    pts = [grid(lo[0], hi[0], lo[1], hi[1], lo[2], n), grid(lo[0], hi[0], lo[1], hi[1], hi[2], n)]
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            pts.append(np.stack([np.full(n, x), np.full(n, y), np.linspace(lo[2], hi[2], n)], axis=1))
    return np.concatenate(pts)


def scene(objects: list[tuple[str, np.ndarray]]):
    """Vertices, segment indices and segGroups for (label, points) objects; object i has objectId 10 + i, segment i."""
    verts = np.concatenate([p for _, p in objects])
    seg = np.concatenate([np.full(len(p), i) for i, (_, p) in enumerate(objects)])
    groups = [{"objectId": 10 + i, "label": label, "segments": [i]} for i, (label, _) in enumerate(objects)]
    return verts, seg, groups


def up_normals(nz: np.ndarray) -> np.ndarray:
    """Unit normals (N, 3) from their z components: pointing along +z (nz > 0), -z (nz < 0), else along +y."""
    n = np.zeros((len(nz), 3))
    n[:, 2], n[:, 1] = np.sign(nz), (nz == 0).astype(float)
    return n


def edges_of(graph: dict) -> set[tuple[str, str, str]]:
    return {(e["source"], e["target"], e["type"]) for e in graph["edges"] if e["type"] != "hierarchy"}


FLOOR = ("floor", grid(-1, 6, -1, 3, 0.0, 100))
DESK_TOP = 0.75


def desk() -> tuple[str, np.ndarray]:
    """1.2 x 0.6 desk at x in [0, 1.2]: a dense top plane at 0.75 plus four legs."""
    legs = [
        np.stack([np.full(30, x), np.full(30, y), np.linspace(0, DESK_TOP, 30)], 1) for x in (0, 1.2) for y in (0, 0.6)
    ]
    return "desk", np.concatenate([grid(0, 1.2, 0, 0.6, DESK_TOP, 20), *legs])


def shelf() -> tuple[str, np.ndarray]:
    """0.8 x 0.3 x 1.5 bookshelf at x in [3, 3.8] with boards at 0.0, 0.5, 1.0 and the top at 1.5."""
    boards = [grid(3, 3.8, 0, 0.3, z, 20) for z in (0.0, 0.5, 1.0, 1.5)]
    posts = [np.stack([np.full(40, x), np.full(40, y), np.linspace(0, 1.5, 40)], 1) for x in (3, 3.8) for y in (0, 0.3)]
    return "bookshelf", np.concatenate([*boards, *posts])


# ---- pure functions -----------------------------------------------------------------------------------------------


def test_support_planes_find_boards_and_ignore_posts() -> None:
    planes = support_planes(shelf()[1][:, 2])
    np.testing.assert_allclose(planes, [0.0, 0.5, 1.0, 1.5], atol=0.011)


def test_support_planes_uniform_z_has_only_the_top_plane() -> None:
    z = np.linspace(0.0, 1.0, 101)  # a cabinet side: no horizontal surface, no bin stands out
    np.testing.assert_allclose(support_planes(z), [1.0])


def test_support_planes_inner_planes_need_min_up_count_the_top_only_min_top_count() -> None:
    z = np.concatenate([np.full(100, 0.5), np.full(300, 0.9), np.full(100, 0.2), np.full(80, 1.5)])
    np.testing.assert_allclose(support_planes(z), [0.9, 1.5])  # 0.2 and 0.5 (100 each) are below min_up_count
    np.testing.assert_allclose(support_planes(z, params=OnInParams(min_up_count=90)), [0.2, 0.5, 0.9, 1.5])
    np.testing.assert_allclose(support_planes(z, params=OnInParams(min_top_count=90)), [0.9])  # 1.5 is too weak


def test_support_planes_count_a_tilted_board_split_over_two_bins() -> None:
    z = np.concatenate([np.full(150, 0.500), np.full(150, 0.511), np.full(400, 1.0)])
    planes = support_planes(z)
    assert len(planes) == 2 and planes[0] == pytest.approx(0.505, abs=0.006)


def test_support_planes_use_up_facing_vertices_only() -> None:
    """A cabinet underside (many vertices, normal down) is no plane; a board among sideways vertices is one."""
    z = np.concatenate([np.full(300, 1.38), np.full(300, 0.5), np.linspace(0.0, 1.5, 200)])
    nz = np.concatenate([np.full(300, -1.0), np.full(300, 1.0), np.zeros(200)])
    np.testing.assert_allclose(support_planes(z, nz), [0.5], atol=0.011)  # only the board, which is also the top
    # the same heights without normals: every vertex counts, the underside becomes a plane
    assert len(support_planes(z)) == 2


def test_support_planes_peaks_merge_within_3_cm() -> None:
    z = np.concatenate([np.full(400, 0.50), np.full(300, 0.52), np.full(300, 0.80)])
    planes = support_planes(z)
    assert len(planes) == 2 and planes[0] == pytest.approx(0.50, abs=0.011)  # the stronger of 0.50 / 0.52 is kept


def test_support_planes_top_is_the_highest_up_peak_not_a_stray_vertex() -> None:
    """A single stray up-facing vertex (a protrusion) neither becomes the top plane nor hides the real one."""
    z = np.concatenate([np.full(200, 2.296), np.full(300, 0.128), [1.484]])
    np.testing.assert_allclose(support_planes(z, np.ones(len(z))), [0.128, 2.296], atol=0.011)
    z = np.concatenate([np.full(200, 0.9), [1.0]])  # a stray vertex above the top board
    np.testing.assert_allclose(support_planes(z, np.ones(len(z))), [0.9], atol=0.011)


def test_support_planes_without_a_peak_fall_back_to_max_z() -> None:
    z = np.array([0.0, 0.5, 0.9, 1.0])  # a thin top (few up-facing vertices) is no peak: max z of all vertices
    np.testing.assert_allclose(support_planes(z, np.array([1.0, 1.0, 0.9, 0.0])), [1.0])
    np.testing.assert_allclose(support_planes(z, np.zeros(4)), [1.0])  # nothing faces up: max z of all vertices


def test_footprint_overlap_is_share_of_the_thing() -> None:
    a_lo, a_hi = np.array([[0.0, 0, 0]]), np.array([[1.0, 1, 1]])
    lo, hi = np.array([0.8, 0.0, 0.0]), np.array([1.2, 0.5, 0.1])  # half of the thing sticks out in x
    assert footprint_overlap(lo, hi, a_lo, a_hi)[0] == pytest.approx(0.5)
    assert footprint_overlap(lo, np.array([1.2, 0.0, 0.1]), a_lo, a_hi)[0] == 0.0  # zero-area footprint


def test_relation_in_needs_container_inside_xy_and_an_inner_board() -> None:
    lo, hi = np.zeros(3), np.array([1.0, 1.0, 1.0])
    c = np.array([0.5, 0.5, 0.5])
    assert relation_for(c, 0.5, 1.0, lo, hi, True) == "in"
    assert relation_for(c, 0.5, 1.0, lo, hi, False) == "on"  # not a container
    assert relation_for(c, 0.98, 1.0, lo, hi, True) == "on"  # the top plane (within 3 cm of it)
    assert relation_for(c, 0.96, 1.0, lo, hi, True) == "in"  # more than 3 cm below the top plane
    assert relation_for(np.array([1.2, 0.5, 0.5]), 0.5, 1.0, lo, hi, True) == "on"  # centroid outside in x
    assert relation_for(np.array([0.5, 0.5, 1.2]), 0.5, 1.0, lo, hi, True) == "in"  # z of the centroid is not used


def test_touches_floor() -> None:
    floor = grid(0, 1, 0, 1, 0.0, 20)
    lo, hi = np.array([0.2, 0.2, 0.02]), np.array([0.6, 0.6, 0.2])
    assert touches_floor(floor, lo, hi)  # 2 cm above the floor
    assert not touches_floor(floor, np.array([0.2, 0.2, 0.05]), hi)  # 5 cm above
    assert touches_floor(floor, np.array([0.2, 0.2, -0.01]), hi)  # sunk 1 cm into a noisy floor
    assert not touches_floor(floor, np.array([2.0, 2.0, 0.0]), np.array([2.4, 2.4, 0.2]))  # no floor under it


def test_choose_anchor_prefers_smallest_gap_then_overlap() -> None:
    planes = [np.array([0.70]), np.array([0.74])]
    assert choose_anchor(0.75, [(0, 1.0), (1, 0.6)], planes) == (1, 0.74, "near_plane")
    assert choose_anchor(0.75, [(0, 0.9), (1, 0.6)], [np.array([0.74])] * 2)[0] == 0  # equal gaps: larger overlap


def test_choose_anchor_branches() -> None:
    planes = [np.array([0.0, 0.5])]
    assert choose_anchor(0.505, [(0, 1.0)], planes) == (0, 0.5, "near_plane")
    assert choose_anchor(0.495, [(0, 1.0)], planes) == (0, 0.5, "near_plane")  # 5 mm sunk into the plane: tolerance
    assert choose_anchor(0.9, [(0, 1.0)], planes) == (0, 0.5, "highest_below")  # a stack on the shelf
    assert choose_anchor(0.95, [(0, 1.0)], planes) == (0, 0.5, "highest_below")  # 45 cm: still a stack
    assert choose_anchor(1.2, [(0, 1.0)], planes) == (None, None, "gap_too_large")  # 70 cm above the top plane
    assert choose_anchor(-0.5, [(0, 1.0)], planes) == (None, None, "no_plane_below")
    assert choose_anchor(0.5, [], planes) == (None, None, "no_candidate")


def test_choose_anchor_unsupported_stack_gets_no_anchor() -> None:
    planes = [np.array([0.0, 0.5])]
    assert choose_anchor(0.9, [(0, 1.0)], planes, supported=False) == (None, None, "unsupported")
    assert choose_anchor(0.505, [(0, 1.0)], planes, supported=False) == (0, 0.5, "near_plane")  # near_plane: unchanged
    assert choose_anchor(1.2, [(0, 1.0)], planes, supported=False)[2] == "gap_too_large"


def test_has_support_needs_an_up_vertex_of_another_instance_just_below() -> None:
    lo, hi = np.array([0.0, 0.0, 1.0]), np.array([1.0, 1.0, 1.2])
    pts = np.array([[0.5, 0.5, 0.98], [0.5, 0.5, 0.9], [0.02, 0.5, 0.99], [0.5, 0.5, 1.1]])
    owners = np.array([-1, -1, -1, -1])
    assert has_support(pts[:1], owners[:1], 0, lo, hi)  # 2 cm below, inside
    assert not has_support(pts[1:2], owners[1:2], 0, lo, hi)  # 10 cm below
    assert not has_support(pts[2:3], owners[2:3], 0, lo, hi)  # outside the footprint shrunk by 10 %
    assert not has_support(pts[3:4], owners[3:4], 0, lo, hi)  # 10 cm above z_min: not below
    assert not has_support(pts[:1], np.array([0]), 0, lo, hi)  # the thing's own vertex does not count
    assert has_support(pts[:1], np.array([1]), 0, lo, hi)  # another thing's does


def test_assign_things_without_anchors() -> None:
    out = assign_things(
        np.zeros((1, 3)), np.zeros((1, 3)), np.ones((1, 3)), np.empty((0, 3)), np.empty((0, 3)), np.empty(0), []
    )
    assert out[0].anchor is None and out[0].branch == "no_candidate"


def test_rotation_to_z_and_gravity_align() -> None:
    n = np.array([0.0, np.sin(0.3), np.cos(0.3)])
    np.testing.assert_allclose(rotation_to_z(n) @ n, [0, 0, 1], atol=1e-12)
    np.testing.assert_allclose(rotation_to_z(np.array([0.0, 0, -1])) @ [0, 0, -1], [0, 0, 1], atol=1e-12)
    floor = grid(0, 2, 0, 2, 0.0, 10)
    mesh = np.concatenate([floor, np.array([[1.0, 1.0, 1.0]])])
    out, info = gravity_align(mesh, np.arange(len(mesh)) < len(floor))
    assert not info["rotated"] and info["tilt_deg"] < 1e-6 and out is mesh
    R = np.linalg.inv(rotation_to_z(n))  # tilt the whole scene by 17 degrees
    tilted = mesh @ R.T
    out, info = gravity_align(tilted, np.arange(len(mesh)) < len(floor))
    assert info["rotated"] and info["tilt_deg"] == pytest.approx(17.19, abs=0.01)
    np.testing.assert_allclose(np.array(info["rotation"]), rotation_to_z(n), atol=1e-6)
    slight = mesh @ np.linalg.inv(rotation_to_z(np.array([0.0, np.sin(0.0087), np.cos(0.0087)]))).T  # 0.5 degrees
    assert gravity_align(slight, np.arange(len(mesh)) < len(floor))[1]["rotated"]
    np.testing.assert_allclose(out[: len(floor), 2], 0.0, atol=1e-9)


def test_vertex_owners() -> None:
    groups = [{"segments": [5, 7]}, {"segments": [1]}]
    assert vertex_owners(np.array([7, 1, 9, 5]), groups).tolist() == [0, 1, -1, 0]


# ---- whole graph on synthetic boxes -------------------------------------------------------------------------------


def build(objects):
    graph, diag = build_gt_graph_from_arrays("synthetic", *scene(objects))
    validate_graph(graph)
    return graph, diag


def thing(label: str, lo, hi) -> tuple[str, np.ndarray]:
    return label, box_points(lo, hi)


def test_book_on_desk_and_graph_structure() -> None:
    graph, diag = build([FLOOR, desk(), thing("book", [0.3, 0.2, DESK_TOP], [0.5, 0.35, DESK_TOP + 0.03])])
    assert edges_of(graph) == {("obj_11", "obj_12", "on")}
    assert diag["obj_12"]["branch"] == "near_plane" and abs(diag["obj_12"]["gap"]) < 0.011
    nodes = {n["id"]: n for n in graph["nodes"]}
    assert [nodes[i]["level"] for i in ("place", "room_0", "obj_11", "obj_12")] == ["place", "room", "anchor", "thing"]
    assert "obj_10" not in nodes  # the floor is structure: no node
    assert {(e["source"], e["target"]) for e in graph["edges"] if e["type"] == "hierarchy"} == {
        ("place", "room_0"),
        ("room_0", "obj_11"),
    }
    assert nodes["obj_12"]["confidence"] == 1.0 and nodes["obj_12"]["last_seen"] is None
    np.testing.assert_allclose(nodes["obj_12"]["bbox_3d"]["size"], [0.2, 0.15, 0.03], atol=1e-9)
    assert nodes["obj_11"]["anchor_class"] == "desk" and nodes["obj_11"]["label"] == "desk"


def test_folder_on_second_board_is_in_shelf() -> None:
    graph, diag = build([FLOOR, shelf(), thing("folder", [3.2, 0.05, 0.5], [3.4, 0.25, 0.8])])
    assert edges_of(graph) == {("obj_11", "obj_12", "in")}
    assert diag["obj_12"]["plane_z"] == pytest.approx(0.5, abs=0.011)


def test_item_on_top_of_shelf_is_on() -> None:
    graph, _ = build([FLOOR, shelf(), thing("cup", [3.2, 0.05, 1.5], [3.3, 0.15, 1.6])])
    assert edges_of(graph) == {("obj_11", "obj_12", "on")}


def test_cup_on_box_on_desk_goes_to_desk() -> None:
    box = thing("box", [0.3, 0.2, DESK_TOP], [0.6, 0.4, DESK_TOP + 0.2])
    cup = thing("cup", [0.4, 0.25, DESK_TOP + 0.2], [0.5, 0.35, DESK_TOP + 0.3])
    graph, diag = build([FLOOR, desk(), box, cup])
    assert edges_of(graph) == {("obj_11", "obj_12", "on"), ("obj_11", "obj_13", "on")}
    assert diag["obj_13"]["branch"] == "highest_below" and diag["obj_13"]["gap"] == pytest.approx(0.2, abs=0.011)


def test_wall_hung_thing_above_a_desk_is_unsupported() -> None:
    graph, diag = build([FLOOR, desk(), thing("pan", [0.3, 0.2, DESK_TOP + 0.4], [0.5, 0.35, DESK_TOP + 0.6])])
    assert edges_of(graph) == set()
    assert diag["obj_12"]["branch"] == "unsupported" and diag["obj_12"]["candidates"]


def test_sheet_on_a_cabinet_front_is_unsupported() -> None:
    """Without the up-facing filter the vertical front panel under the sheet would count as support."""
    front = np.stack([*np.meshgrid(np.linspace(0, 1, 100), np.linspace(0, 1, 100))], -1).reshape(-1, 2)
    front = np.column_stack([front[:, 0], np.zeros(len(front)), front[:, 1]])  # panel in the plane y = 0, z 0..1
    board = grid(0, 1, 0, 0.4, 0.1, 20)
    top = grid(0, 1, 0, 0.4, 1.0, 20)
    cabinet = np.concatenate([front, board, top])
    cabinet_nz = np.concatenate([np.zeros(len(front)), np.ones(len(board) + len(top))])
    sheet = box_points([0.3, -0.01, 0.4], [0.5, 0.01, 0.6])  # a sheet on the front panel, 30 cm above the board
    verts, seg, groups = scene([FLOOR, ("cabinet", cabinet), ("paper", sheet)])
    normals = up_normals(np.concatenate([np.ones(len(FLOOR[1])), cabinet_nz, np.zeros(len(sheet))]))
    graph, diag = build_gt_graph_from_arrays("s", verts, seg, groups, normals=normals)
    assert edges_of(graph) == set() and diag["obj_12"]["branch"] == "unsupported"
    graph, diag = build_gt_graph_from_arrays("s", verts, seg, groups)  # no normals: the panel counts as support
    assert diag["obj_12"]["branch"] == "highest_below"


def test_thing_on_floor_or_beside_furniture_has_no_edge() -> None:
    far = thing("shoe", [4.5, 1.0, 0.0], [4.7, 1.1, 0.1])
    under = thing("bag", [0.3, 0.2, 0.0], [0.5, 0.35, 0.2])  # on the floor under the desk
    flying = thing("ball", [4.5, 2.0, 0.5], [4.6, 2.1, 0.6])  # no anchor and no floor below
    hidden = thing("ball", [0.3, 0.2, 0.3], [0.5, 0.35, 0.4])  # under the desk, above the floor: only a plane above
    graph, diag = build([FLOOR, desk(), far, under, flying, hidden])
    assert edges_of(graph) == set()
    assert [diag[f"obj_{i}"]["branch"] for i in (12, 13, 14, 15)] == [
        "on_floor", "on_floor", "no_candidate", "no_plane_below",
    ]  # fmt: skip
    assert diag["obj_12"]["anchor"] is None and diag["obj_12"]["relation"] is None
    assert diag["obj_13"]["candidates"]  # the desk was a candidate, the floor test came first


def table_with_crossbar(floor_z: float) -> tuple[str, np.ndarray]:
    """1.2 x 0.6 table: top at 0.75, a crossbar 3 cm above the floor, legs from the floor up."""
    legs = [
        np.stack([np.full(30, x), np.full(30, y), np.linspace(floor_z, DESK_TOP, 30)], 1)
        for x in (0, 1.2)
        for y in (0, 0.6)
    ]
    top, crossbar = grid(0, 1.2, 0, 0.6, DESK_TOP, 20), grid(0, 1.2, 0.25, 0.35, floor_z + 0.03, 20)
    return "table", np.concatenate([top, crossbar, *legs])


def test_box_on_the_floor_beside_a_low_crossbar_gets_no_anchor() -> None:
    floor = ("floor", grid(-1, 3, -1, 2, 0.10, 100))
    box = thing("box", [0.3, 0.28, 0.115], [0.5, 0.32, 0.3])  # mesh bottom 1.5 cm above the floor, crossbar at 0.13
    graph, diag = build([floor, table_with_crossbar(0.10), box])
    assert any(abs(p - 0.13) < 0.011 for p in graph["nodes"][2]["support_planes"])  # the crossbar is a plane
    assert edges_of(graph) == set() and diag["obj_12"]["branch"] == "on_floor"


def test_uniform_z_anchor_has_only_its_top_plane() -> None:
    posts = [np.stack([np.full(60, x), np.full(60, y), np.linspace(0, 1, 60)], 1) for x in (0, 1) for y in (0, 1)]
    graph, _ = build([FLOOR, ("cabinet", np.concatenate(posts))])
    assert graph["nodes"][2]["support_planes"] == [pytest.approx(1.0)]


@pytest.mark.parametrize("dz", [-0.003, 0.0, 0.003])
def test_book_on_second_board_is_in_and_on_top_is_on_whatever_the_zmax_noise(dz: float) -> None:
    inner = thing("book", [3.2, 0.05, 0.5], [3.4, 0.25, 0.8 + dz])
    top = thing("book", [3.2, 0.05, 1.5], [3.4, 0.25, 1.7 + dz])
    graph, diag = build([FLOOR, shelf(), inner, top])
    assert edges_of(graph) == {("obj_11", "obj_12", "in"), ("obj_11", "obj_13", "on")}
    assert diag["obj_12"]["branch"] == diag["obj_13"]["branch"] == "near_plane"


def test_clock_far_above_a_desk_has_no_anchor() -> None:
    graph, diag = build([FLOOR, desk(), thing("clock", [0.3, 0.2, DESK_TOP + 1.2], [0.5, 0.35, DESK_TOP + 1.4])])
    assert edges_of(graph) == set() and diag["obj_12"]["branch"] == "gap_too_large"


def test_support_planes_of_a_cabinet_ignore_its_underside() -> None:
    underside = grid(0, 1, 0, 0.4, 1.0, 20)  # a wall cabinet: bottom at 1.0, normals down
    top = grid(0, 1, 0, 0.4, 1.8, 20)
    verts, seg, groups = scene([FLOOR, ("cabinet", np.concatenate([underside, top]))])
    normals = up_normals(np.concatenate([np.ones(len(FLOOR[1])), -np.ones(len(underside)), np.ones(len(top))]))
    graph, _ = build_gt_graph_from_arrays("s", verts, seg, groups, normals=normals)
    assert graph["nodes"][2]["support_planes"] == [pytest.approx(1.8, abs=0.011)]


def test_plug_is_not_a_thing() -> None:
    graph, _ = build([FLOOR, desk(), thing("plug", [0.3, 0.2, DESK_TOP], [0.4, 0.3, DESK_TOP + 0.05])])
    assert [n["id"] for n in graph["nodes"]] == ["place", "room_0", "obj_11"]


def test_footprint_below_half_is_not_a_candidate() -> None:
    # a 0.2 m wide book with 0.07 m (35 %) over the desk edge at x = 1.2
    edge = thing("book", [1.13, 0.2, DESK_TOP], [1.33, 0.4, DESK_TOP + 0.03])
    graph, diag = build([FLOOR, desk(), edge])
    assert edges_of(graph) == set() and diag["obj_12"]["candidates"] == []
    # 65 % over the desk: a candidate
    graph, diag = build([FLOOR, desk(), thing("book", [1.07, 0.2, DESK_TOP], [1.27, 0.4, DESK_TOP + 0.03])])
    assert edges_of(graph) == {("obj_11", "obj_12", "on")}
    assert diag["obj_12"]["candidates"][0][1] == pytest.approx(0.65, abs=0.02)


def test_big_and_excluded_objects_get_no_node() -> None:
    graph, _ = build(
        [
            FLOOR,
            desk(),
            ("chair", box_points([2, 0, 0], [2.3, 0.3, 0.3])),
            ("remove", box_points([4, 0, 0], [4.1, 0.1, 0.1])),
        ]
    )
    assert [n["id"] for n in graph["nodes"]] == ["place", "room_0", "obj_11"]


def test_tilted_scene_keeps_its_world_frame_and_records_the_rotation() -> None:
    objects = [FLOOR, desk(), thing("book", [0.3, 0.2, DESK_TOP], [0.5, 0.35, DESK_TOP + 0.03])]
    verts, seg, groups = scene(objects)
    tilt = np.linalg.inv(rotation_to_z(np.array([0.0, np.sin(0.4), np.cos(0.4)])))
    tilted = verts @ tilt.T
    graph, _ = build_gt_graph_from_arrays("tilted", tilted, seg, groups)
    assert graph["gravity"]["rotated"] and graph["gravity"]["tilt_deg"] == pytest.approx(22.9, abs=0.1)
    np.testing.assert_allclose(np.array(graph["gravity"]["rotation"]) @ tilt, np.eye(3), atol=1e-6)
    assert edges_of(graph) == {("obj_11", "obj_12", "on")}
    book = {n["id"]: n for n in graph["nodes"]}["obj_12"]
    pts = tilted[seg == 2]  # the book's points in the stored (original) frame
    np.testing.assert_allclose(book["centroid"], pts.mean(axis=0), atol=1e-9)
    np.testing.assert_allclose(book["bbox_3d"]["center"], (pts.min(0) + pts.max(0)) / 2, atol=1e-9)


def test_noisy_floor_strip_does_not_rotate_the_scene() -> None:
    floor = grid(0, 4, 0, 4, 0.0, 100)
    strip = grid(0.2, 2.0, 0.2, 1.0, 0.05, 40)  # a mislabelled 5 cm high strip (a rug)
    mesh = np.concatenate([floor, strip, np.array([[2.0, 2.0, 1.0]])])
    mask = np.arange(len(mesh)) < len(floor) + len(strip)
    out, info = gravity_align(mesh, mask)
    assert info["tilt_deg"] < 0.1 and not info["rotated"] and out is mesh


def test_vertex_normals_of_a_triangle() -> None:
    v = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
    np.testing.assert_allclose(vertex_normals(v, np.array([[0, 1, 2]])), [[0, 0, 1]] * 3)


def test_stacked_on_thing_uses_boxes_when_the_support_surface_is_hidden() -> None:
    """A pen standing in a holder: no up-facing holder vertex lies under the pen, but the holder's box carries it."""
    lo = np.array([[0.0, 0.0, 0.80], [0.02, 0.02, 0.85], [0.5, 0.5, 1.2], [0.0, 0.0, 0.5]])
    hi = np.array([[0.1, 0.1, 0.92], [0.04, 0.04, 1.0], [0.6, 0.6, 1.3], [0.1, 0.1, 0.7]])
    assert stacked_on_thing(1, lo, hi)  # pen (1) in holder (0)
    assert not stacked_on_thing(0, lo, hi)  # the holder is not carried by the pen (the pen starts higher)
    assert not stacked_on_thing(2, lo, hi)  # nothing under a wall-hung thing
    lo2, hi2 = lo.copy(), hi.copy()
    lo2[1, 2] = 0.98  # pen 6 cm above the holder's top: out of contact
    assert not stacked_on_thing(1, lo2, hi2)
    lo3, hi3 = lo.copy(), hi.copy()
    lo3[1, :2], hi3[1, :2] = [0.08, 0.08], [0.2, 0.2]  # holder covers under 50 % of the pen's footprint
    assert not stacked_on_thing(1, lo3, hi3)
