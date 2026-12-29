"""The structure plan (tools/geom/plan.py): decisions made once across masters."""

import dataclasses
import itertools
import tempfile
from pathlib import Path

import numpy as np
import pytest

from tests.shapes import char_of, square_item
from tests.test_engine import line_knots, ribbon, round_pen, synthetic
from tools.check.compare import TIGHT_UNITS, tight_distance
from tools.check.point_budget import plan_glyph, points, zero_length
from tools.check.raster import units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.engine import build_outline
from tools.geom.outline import Contour, Element
from tools.geom.plan import (
    K_ERROR,
    SNAP_WINDOW,
    GlyphPlan,
    PlanError,
    make_plan,
    plan_k,
)
from tools.geom.stroke import crossing_segments
from tools.mfrun.spy import Item

# the default, cmb10, and the optical size axis' ends (controller, 2026-12-27)
FOUR = [(400, 100, 10, 0), (700, 100, 10, 0), (400, 100, 5, 0), (400, 100, 24, 0)]
# the box's corners, where Task 6's scan saw structures change (wdth 80-135
# since Jon widened it, 2026-12-29)
CORNERS = list(itertools.product((300, 800), (80, 135), (5, 24), (0, -12)))
# glyphs whose structure changes between locations (notes/evidence/phase2/branches.md,
# the 6b register), and a spread of others
CHANGING = {"Q": "Q", "q": "q", "5": "5", "fl": 0o15, "ffl": 0o17, "fi": 0o14,
            "ffi": 0o16, "d": "d", "u": "u"}  # fmt: skip
OTHERS = "aAHnoegy7&6Kkxhr"
# in Knuth's design o# goes negative past wght ~730 at opsz 24, so the sloped
# serifs that drop by min(oo, serif_drop) (romanl.mf:138, 634; romlig.mf:66,
# 126) skip their erase there and these glyphs lose a paint item, which no plan
# can make up. The shipped design holds o# at 1 unit (the overshoot-floor
# deviation, tools/space/axes.py), which keeps the erase
NO_ERASE = {0o14, 0o16, ord("d"), ord("u")}


def code_of(c):
    return ord(c) if isinstance(c, str) else c


def location(t):
    from tools.space.axes import Location

    return Location(*map(float, t))


# the a and the 7 switch construction (rules.json): the font has each glyph
# and its alternate, every master on one side. forced_for() puts each master
# on its rule's side, so these are planned once per side
SIDED = {ord("a"), ord("7")}


def chars(code, locs, side=None, omit=frozenset()):
    from tools.space.branches import BRANCHES, forced_for
    from tools.space.generate import chars_at

    hooks = {c: hook for hook, c in BRANCHES.values()}

    def forced(loc):
        f = forced_for(loc)
        return f if side is None or code not in hooks else {**f, hooks[code]: side}

    return [chars_at(loc, forced=forced(loc), omit=omit)[code] for loc in map(location, locs)]


def _sides(code):
    return (0, 1) if code in SIDED else (None,)


@pytest.fixture(scope="module")
def four_master_chars():
    codes = [code_of(c) for c in [*CHANGING.values(), *OTHERS]]
    return {(code, side): chars(code, FOUR, side) for code in codes for side in _sides(code)}


@pytest.fixture(scope="module")
def planned_glyphs():
    """plan_glyph() for every glyph of the fixture (both sides of the a and
    the 7), built in parallel: the masters' signatures, directions, tight
    distances and point counts."""
    from tools.space.pool import run_parallel

    keys = [(code_of(c), side) for c in [*CHANGING.values(), *OTHERS]
            for side in _sides(code_of(c))]  # fmt: skip
    jobs = [(plan_glyph, (code, tuple(FOUR), side), {}) for code, side in keys]
    results = run_parallel(jobs, quiet=True)
    assert all(r.ok and "error" not in r.value for r in results), [
        r.error or r.value.get("error") for r in results]  # fmt: skip
    return {key: r.value for key, r in zip(keys, results)}


@pytest.fixture(scope="module")
def planned_corners():
    """plan_glyph() for each changing glyph at the four masters and the box's
    16 corners: 20 masters."""
    from tools.space.pool import run_parallel

    jobs = [(plan_glyph, (code, tuple(FOUR + CORNERS)), {})
            for code in map(code_of, CHANGING.values())]  # fmt: skip
    results = run_parallel(jobs, quiet=True)
    assert all(r.ok and "error" not in r.value for r in results), [
        r.error or r.value.get("error") for r in results]  # fmt: skip
    return {name: r.value for name, r in zip(CHANGING, results)}


# --- the brief's tests -------------------------------------------------------


@pytest.mark.tex
def test_plan_keeps_masters_compatible(four_master_chars):  # fixture: {code: [Char x4]}
    for code, chs in four_master_chars.items():
        plan = make_plan(chs)
        sigs = {build_outline(c, plan=plan).signature() for c in chs}
        assert len(sigs) == 1, code
        assert {tuple(c.reversed for p in build_outline(x, plan=plan).pieces for c in p.contours)
                for x in chs} == {tuple(c.reversed for p in build_outline(chs[0], plan=plan).pieces
                                        for c in p.contours)}, code  # fmt: skip


@pytest.mark.tex
def test_plan_passes_tight_check_in_every_master(planned_glyphs):
    for code, res in planned_glyphs.items():
        assert max(res["tight"]) <= TIGHT_UNITS, code


@pytest.mark.tex
def test_plan_saves_points(planned_glyphs):
    glyphs = [res for (_, side), res in planned_glyphs.items() if side in (None, 0)]
    before = sum(res["before"] for res in glyphs)
    after = sum(res["after"] for res in glyphs)
    assert after <= 0.6 * before  # notes/phase2-points.md: 56% from lines and drops alone


def crossing_filldraw(pen: float):
    """test_engine.py's ribbon, with a pen of that radius (0: null)."""
    item = ribbon()
    item.pen = round_pen(pen) if pen else []
    return synthetic(item)


def segs_of(ch):
    (item,) = ch.items
    return knots_to_segs(item.knots, item.cyclic, units_per_px(ch))


def test_null_pen_filldraw_gets_planned_crossing_strokes():
    real, null = crossing_filldraw(pen=10.0), crossing_filldraw(pen=0.0)  # test_engine.py's shape
    plan = make_plan([real, null])
    a, b = build_outline(real, plan=plan), build_outline(null, plan=plan)
    assert len(a.pieces) == len(b.pieces) == 1 + len(crossing_segments(segs_of(real)))
    assert a.signature() == b.signature()


# --- the glyphs whose structure changes across the box ------------------------


@pytest.mark.tex
@pytest.mark.parametrize("name", list(CHANGING))
def test_changing_glyph_is_compatible_across_the_box(planned_corners, name):
    res = planned_corners[name]
    assert res["compatible"], name
    assert max(res["tight"]) <= TIGHT_UNITS, (name, res["tight"])


@pytest.mark.tex
@pytest.mark.parametrize("code", sorted(NO_ERASE))
def test_a_lost_paint_item_is_reported(code):
    # Knuth's design (the overshoot floor left out): at wght 800 opsz 24 o# < 0,
    # so the sloped serif's erase is skipped
    from tools.space.axes import OVERSHOOT_FLOOR

    knuth = frozenset({OVERSHOOT_FLOOR})
    with pytest.raises(PlanError, match="paint items differ"):
        make_plan(chars(code, [FOUR[0], (800, 90, 24, 0)], omit=knuth))


@pytest.mark.tex
@pytest.mark.parametrize("code", sorted(NO_ERASE))
def test_the_overshoot_floor_keeps_the_erase_glyphs_compatible(planned_corners, code):
    # the shipped design: fi, ffi, d and u across all 20 masters, wght 800 opsz 24 too
    (res,) = [r for r in planned_corners.values() if r["code"] == code]
    assert len(res["tight"]) == len(FOUR + CORNERS) == 20
    assert res["compatible"], code
    assert max(res["tight"]) <= TIGHT_UNITS, (code, res["tight"])


# the glyphs that use apex_o or apex_oo: Delta, Lambda, ring accent, 4, A, V, W,
# v, w (greeku.mf:30, 75, accent.mf:92, romand.mf:124, romanu.mf:19, 575, 605,
# romanl.mf:645, 675)
APEX = (0o1, 0o3, 0o27, *map(ord, "4AVWvw"))


@pytest.fixture(scope="module")
def planned_apexes():
    from tools.space.pool import run_parallel

    jobs = [(plan_glyph, (code, tuple(FOUR + CORNERS)), {}) for code in APEX]
    results = run_parallel(jobs, quiet=True)
    assert all(r.ok and "error" not in r.value for r in results), [
        r.error or r.value.get("error") for r in results]  # fmt: skip
    return {code: r.value for code, r in zip(APEX, results)}


@pytest.mark.tex
@pytest.mark.parametrize("code", APEX)
def test_the_apex_floor_keeps_the_apex_glyphs_compatible(planned_apexes, code):
    # the 20 masters straddle the clamp (wght 800 opsz 24 is clamped)
    res = planned_apexes[code]
    assert res["compatible"], code
    assert max(res["tight"]) <= TIGHT_UNITS, (code, res["tight"])


# --- the rules one by one ----------------------------------------------------


def test_without_a_plan_nothing_changes():
    ch = crossing_filldraw(pen=10.0)
    assert build_outline(ch).signature() == build_outline(ch, plan=None).signature()


def test_k_is_the_fewest_that_meet_k_error_in_every_master():
    # a straight stroke needs one cubic per offset, a bent one more
    flat = synthetic(Item("stroke", 1, False, line_knots([(0, 0), (200, 0)], cyclic=False),
                          round_pen(30), "draw", 0))  # fmt: skip
    bent = [((0, 0), (0, 0), (0, 300)), ((300, 0), (300, 300), (300, 0))]  # an arch
    curved = synthetic(Item("stroke", 1, False, bent, round_pen(100), "draw", 0))
    assert plan_k([flat], {}) == {(0, 0): 1}
    # the arch's offsets are 1.57 and 1.36 units off with 1 and 2 cubics, 0.25 with 3
    assert plan_k([flat, curved], {}) == plan_k([curved], {}) == {(0, 0): 3}
    plan = make_plan([curved])
    assert tight_distance(curved, build_outline(curved, plan=plan)) <= TIGHT_UNITS
    assert K_ERROR == 0.5 and SNAP_WINDOW == 0.01


def test_direction_comes_from_the_master_with_the_largest_area():
    # a square that is clockwise but tiny in one master, counter-clockwise
    # and large in the other: both are left unturned
    big = square_item(0, 0, 100, "fill", y1=100)
    tiny_cw = square_item(0, 0, 100, "fill", y1=-0.001)
    a, b = char_of([big]), char_of([tiny_cw])
    plan = make_plan([a, b])
    assert plan.turn == set()
    assert [c.reversed for o in (build_outline(a, plan=plan), build_outline(b, plan=plan))
            for p in o.pieces for c in p.contours] == [False, False]  # fmt: skip
    plan = make_plan([b, char_of([square_item(0, 0, 100, "fill", y1=-100)])])
    assert plan.turn == {(0, 0)}


def notched_stem(x0):
    """A stem whose top edge has a knot at x = 25, and an erase over its
    top-right corner whose left edge is at x0: the cut leaves the top edge
    on its right half (x0 > 25) or its left half (x0 < 25)."""
    stem = Item("fill", 1, True, line_knots([(0, 0), (50, 0), (50, 200), (25, 200), (0, 200)]),
                op="fill", ordinal=0)  # fmt: skip
    erase = Item("fill", -1, True, line_knots([(x0, 180), (80, 180), (80, 230), (x0, 230)]),
                 op="erase", ordinal=1)  # fmt: skip
    return synthetic(stem, erase)


def test_a_cut_keeps_every_element_some_master_keeps():
    # at x0 = 30 the cut keeps a stretch of the top edge's right half; at
    # x0 = 20 that half goes. The plan keeps it, at zero length where cut away
    a, b = notched_stem(30), notched_stem(20)
    assert build_outline(a).signature() != build_outline(b).signature()
    plan = make_plan([a, b])
    assert plan.stretches
    oa, ob = build_outline(a, plan=plan), build_outline(b, plan=plan)
    assert oa.signature() == ob.signature()
    for ch, out in ((a, oa), (b, ob)):
        assert tight_distance(ch, out) <= TIGHT_UNITS


def test_a_crossing_near_a_knot_snaps_onto_the_same_element():
    # the cut leaves the top edge within SNAP_WINDOW of its knot, on either
    # side of it: both put the crossing on the knot, on the same element
    a, b = notched_stem(25.004), notched_stem(24.996)
    assert build_outline(a).signature() != build_outline(b).signature()
    plan = make_plan([a, b])
    assert plan.knot_snaps
    oa, ob = build_outline(a, plan=plan), build_outline(b, plan=plan)
    assert oa.signature() == ob.signature()
    # as at the knot itself: nothing padded
    assert oa.signature() == build_outline(notched_stem(25)).signature()


def test_lines_and_drops():
    ch = char_of([square_item(0, 0, 100, "fill", y1=100)])
    plan = make_plan([ch])
    out = build_outline(ch, plan=plan)
    assert len(plan.lines) == 4 and plan.drop == set()
    assert all(e.line and len(e.segs) == 1 for c in out.pieces[0].contours for e in c.elements)
    assert points(out) == 4


def test_zero_length_elements_in_every_master_are_dropped():
    # a square filldrawn with a round pen, its bottom edge in two collinear
    # segments: the join between them does not turn, so it has no length
    path = line_knots([(0, 0), (50, 0), (100, 0), (100, 100), (0, 100)])
    ch = synthetic(Item("fill", 1, True, path, round_pen(10), "filldraw", 0))
    plan = make_plan([ch])
    out = build_outline(ch, plan=plan)
    assert len(plan.drop) == 1
    assert [e.kind for c in out.pieces[0].contours for e in c.elements].count("join") == 4
    assert tight_distance(ch, out) <= TIGHT_UNITS
    assert points(out) < points(build_outline(ch))


def test_a_contour_keeps_an_element_when_all_would_go():
    dot = Item("fill", 1, True, [((5, 5), (5, 5), (5, 5))] * 3, [], "filldraw", 0)
    ch = synthetic(dot)  # a point drawn with a null pen (a bulb's nick, say)
    plan = make_plan([ch])
    out = build_outline(ch, plan=plan)
    assert len(out.pieces) == 1 and out.pieces[0].contours[0].elements


# --- never delete: a serif jut that goes to zero --------------------------------


def _chars_with(code, **params):
    """The character at cmr10 through the overlay, with parameters changed
    (in em)."""
    from tools.mfrun.run import OVERLAY, run_mp
    from tools.mfrun.spy import parse_spy
    from tools.space.axes import params_at
    from tools.space.params import Params, driver_text

    p = params_at(location(FOUR[0]))
    p = Params({**p.values, **params}, p.design_size)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "almtest.mf").write_text(driver_text(p, "overlay"), encoding="latin-1")
        res = run_mp("almtest", work, overlay=OVERLAY, search=[work])
        return {c.code: c for c in parse_spy(res.spy.read_text())}[code]


@pytest.mark.tex
def test_a_serif_jut_going_to_zero_keeps_the_signature():
    # the serif-axis spike's n (notes/phase2-shared-designspace.md): with
    # (nearly) no jut the sloped serif's cut crosses the stem's side below
    # its top-left corner arc, which goes; the plan keeps the arc at zero
    # length. As in the spike, jut, tiny and dish stop at 1e-4 em (0.2
    # units): at jut 0 the dish lenses' tips fall on the stems' corners and
    # the dish cut fails; at dish 0 Knuth skips the erase (cmbase.mf:54)
    full = chars(ord("n"), FOUR[:1])[0]
    nojut = _chars_with(ord("n"), **{"jut#": 1e-4, "tiny#": 1e-4, "dish#": 1e-4})
    assert build_outline(full).signature() != build_outline(nojut).signature()
    plan = make_plan([full, nojut])
    a, b = build_outline(full, plan=plan), build_outline(nojut, plan=plan)
    assert a.signature() == b.signature()
    assert tight_distance(full, a) <= TIGHT_UNITS
    assert tight_distance(nojut, b) <= TIGHT_UNITS


# --- never delete: a dish that cuts a piece in some masters only ----------------

# fl and ffl at wght 800, wdth 80 opsz 10 and wdth 90 opsz 12: the f's and the
# l's foot serifs run into one, and the l's dish erase (fl item 13, ffl item
# 18) also cuts the f's right foot serif, which it misses at the default (Jon,
# 2026-12-29: plan it, at zero length where it misses)
NARROW_HEAVY = [FOUR[0], (800, 80, 10, 0), (800, 90, 12, 0)]
SERIF_DISH = {0o15: 13, 0o17: 18}


def _nonzero_cubics(contour):
    """The contour's cubics without those of no length, from its first cubic
    of the lowest point (a start that doesn't depend on the elements)."""
    segs = np.array([s for e in contour.elements for s in e.segs
                     if np.hypot(*(s - s[0]).T).max() > 1e-9])  # fmt: skip
    first = int(np.lexsort((segs[:, 0, 0], segs[:, 0, 1]))[0])
    return np.roll(segs, -first, axis=0)


@pytest.mark.tex
@pytest.mark.parametrize("code", sorted(SERIF_DISH))
def test_a_dish_missing_a_piece_in_some_masters_cuts_it_at_zero_length(code):
    chs = chars(code, NARROW_HEAVY)
    plan = make_plan(chs)  # was PlanError: "item 13 cuts differently"
    keys = [k for k in plan.zero_dishes if k[0] == SERIF_DISH[code]]
    assert len(keys) == 1
    key = keys[0]
    outs = [build_outline(ch, plan=plan) for ch in chs]
    assert len({o.signature() for o in outs}) == 1
    # the default misses the piece: its dish element there has no length, the
    # narrow heavy masters' has
    def dish_elements(out):
        c = out.pieces[key[1]].contours[0]
        return [e for e in c.elements if e.kind == "cut"]

    zero = [zero_length(e.segs) for e in dish_elements(outs[0])]
    cut = [zero_length(e.segs) for e in dish_elements(outs[1])]
    assert zero.count(True) == 1 and cut.count(True) == 0
    for o in outs[1:]:
        assert [zero_length(e.segs) for e in dish_elements(o)] == cut
    # nothing else changes: the default's piece is its uncut contour exactly
    # (lines and drops left out: their keys are the planned structure's), and
    # every master stays within the tight tolerance of its own paint
    raw = dataclasses.replace(plan, lines=set(), drop=set())
    cut0 = build_outline(chs[0], plan=raw)
    bare = build_outline(chs[0], plan=dataclasses.replace(raw, zero_dishes={}))
    a, b = (_nonzero_cubics(o.pieces[key[1]].contours[0]) for o in (cut0, bare))
    assert a.shape == b.shape and np.abs(a - b).max() <= 1e-9
    for ch, out in zip(chs, outs):
        assert tight_distance(ch, out) <= TIGHT_UNITS
        assert not out.unresolved


def test_the_plan_is_a_dataclass_of_the_brief():
    fields = {f.name for f in dataclasses.fields(GlyphPlan)}
    assert {"k", "crossing", "lines", "drop", "turn", "knot_snaps", "cut_corners",
            "dish_tips"} <= fields  # fmt: skip
    assert Element("seg", 0, np.zeros((1, 4, 2))).line is False
    assert Contour([]).elements == []


def test_a_turned_contour_keeps_its_lines():
    # Task 8 writes line elements as UFO line points. Turning keeps element 0
    # first and runs the rest backwards, so the flag must travel with element 1
    line = np.array([[[0, 0], [1, 0], [2, 0], [3, 0]]], float)
    c = Contour([Element("seg", i, line.copy(), line=i == 1) for i in range(3)])
    turned = c.turned().elements
    assert [e.src for e in turned] == [0, 2, 1]
    assert [e.line for e in turned] == [False, False, True]
    assert [e.line for e in c.turned().turned().elements] == [False, True, False]


def test_a_plan_refuses_other_paint():
    one = [square_item(0, 0, 100, "fill", y1=100)]
    plan = make_plan([char_of(one)])
    assert plan.paint
    two = char_of([square_item(0, 0, 100, "fill", y1=100), square_item(200, 0, 300, "fill", y1=100)])
    with pytest.raises(PlanError, match="not the plan's"):
        build_outline(two, plan=plan)


@pytest.mark.tex
def test_the_a_across_its_switch_is_two_glyphs():
    # on its rule's side, cmb10's a has the foot and cmr10's the hook
    with pytest.raises(PlanError, match="paint items differ"):
        make_plan(chars(ord("a"), FOUR))


@pytest.mark.tex
def test_an_a_from_the_other_side_fails_its_plan():
    # Task 9 builds a and a.alt from one plan each: an a from the other side
    # of the switch must not fall back to some unplanned outline
    plan = make_plan(chars(ord("a"), FOUR, side=0))
    other = chars(ord("a"), FOUR[:1], side=1)[0]
    with pytest.raises(PlanError, match="not the plan's"):
        build_outline(other, plan=plan)
