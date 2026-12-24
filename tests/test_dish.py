import numpy as np
import pytest

from tests.shapes import (
    char_of,
    dish_curve,
    lens_area_between,
    polygon_segs,
    rect_segs,
    square_item,
    square_segs,
)
from tools.check.compare import tight_distance
from tools.check.raster import units_per_px
from tools.geom.bezier import flatten, knots_to_segs, point
from tools.geom.dish import Lens, as_dish, dish_cut
from tools.geom.engine import EngineConfig, build_outline
from tools.geom.negative import CutError
from tools.geom.stroke import fill_piece
from tools.mfrun.spy import Item

tex = pytest.mark.tex


def chained(contour):
    """The contour, after checking that each cubic starts where the last one ends."""
    s = contour.segs()
    assert np.isfinite(s).all()
    np.testing.assert_allclose(s[:, 3], np.roll(s[:, 0], -1, axis=0), atol=1e-6)
    return contour


def item_of(segs, op, sign):
    """A logged fill item whose path is the closed cubics `segs`."""
    knots = [
        (tuple(s[0]), tuple(segs[i - 1][2]), tuple(s[1])) for i, s in enumerate(segs)
    ]
    return Item(kind="fill", sign=sign, cyclic=True, knots=knots, op=op)


def lens_segs(x0, x1, depth, reverse=False, chord_y=0.0, below=True):
    """A dish as METAFONT paints it: the straight chord at chord_y from x0 to
    x1, then back over the curve. `reverse`: the same cycle the other way,
    from another knot (bottom lenses are logged so)."""
    curve = dish_curve(x0, x1, depth, chord_y, below)[::-1, ::-1]  # x1 back to x0
    p, q = np.array([x0, chord_y]), np.array([x1, chord_y])
    chord = np.array([p, p + (q - p) / 3, p + 2 * (q - p) / 3, q])
    segs = np.concatenate([chord[None], curve])
    if reverse:
        segs = np.roll(segs[::-1, ::-1], 1, axis=0).copy()
    return segs


def flat_lens(xa, xb, depth, chord_y=0.0, below=True):
    return Lens(
        tip_a=np.array([xa, chord_y]),
        tip_b=np.array([xb, chord_y]),
        curve=dish_curve(xa, xb, depth, chord_y, below),
        chord_y=chord_y,
        below=below,
    )


def distance_to_curve(pts, curve):
    """How far each point lies above or below the curve (a graph over x)."""
    t = np.linspace(0, 1, 20001)
    dense = np.vstack([point(s, t) for s in curve])
    return np.abs(np.interp(pts[:, 0], dense[:, 0], dense[:, 1]) - pts[:, 1])


def cut_elements(contour):
    return [e for e in contour.elements if e.kind == "cut"]


# --- the brief's tests -------------------------------------------------------


@tex
def test_dish_detection_either_knot_order(cmr10):
    I = cmr10[ord("I")]
    lenses = [as_dish(knots_to_segs(i.knots, True, units_per_px(I))) for i in I.items if i.sign < 0]
    assert all(lenses) and sorted(l.below for l in lenses) == [False, True]


def test_dish_cut_on_flat_base():
    c = fill_piece(rect_segs(0, 0, 100, 30), 0, "fill").contours[0]
    lens = Lens(tip_a=np.array([-10., 0]), tip_b=np.array([110., 0]),
                curve=dish_curve(-10, 110, depth=2.0), chord_y=0.0, below=True)
    out = dish_cut(c, lens, n=4)
    assert abs(out.area()) == pytest.approx(100*30 - lens_area_between(lens, 0, 100), rel=1e-3)


def test_dish_cut_touching_tip_counts_as_crossing():
    c = fill_piece(rect_segs(0, 0, 50, 10), 0, "fill").contours[0]   # piece starts at the tip
    lens = Lens(np.array([0., 0]), np.array([120., 0]), dish_curve(0, 120, 2.0), 0.0, True)
    assert dish_cut(c, lens, 4) is not None


@tex
@pytest.mark.parametrize("c", list("HIilnm"))
def test_dished_glyphs_meet_tight_tolerance(cmr10, c):
    ch = cmr10[ord(c)]; out = build_outline(ch)
    assert not out.unresolved
    assert tight_distance(ch, out) <= 2.0


# --- as_dish -----------------------------------------------------------------


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("below", [True, False])
def test_as_dish_in_either_knot_order(reverse, below):
    lens = as_dish(lens_segs(-10, 110, 3, reverse, chord_y=50, below=below))
    assert lens is not None
    assert lens.below is below and lens.chord_y == 50
    np.testing.assert_allclose([lens.tip_a, lens.tip_b], [(-10, 50), (110, 50)])
    assert lens.curve.shape == (2, 4, 2)
    # the curve runs tip_a -> tip_b, chained, off the chord on its own side
    np.testing.assert_allclose(lens.curve[0, 0], lens.tip_a)
    np.testing.assert_allclose(lens.curve[0, 3], lens.curve[1, 0])
    np.testing.assert_allclose(lens.curve[1, 3], lens.tip_b)
    assert (lens.curve[0, 3, 1] - 50) * (1 if below else -1) == pytest.approx(3)


@pytest.mark.parametrize(
    "segs",
    [
        square_segs(100),
        polygon_segs([(0, 0), (100, 1), (50, 50)]),  # no two knots share a y
        polygon_segs([(0, 0), (100, 0), (50, 80)]),  # straight sides: Δ's counter
        np.array(  # the two knots at y = 0 are joined by a curve
            [
                [(0, 0), (30, -5), (70, -5), (100, 0)],
                [(100, 0), (90, 10), (60, 20), (50, 20)],
                [(50, 20), (40, 20), (10, 10), (0, 0)],
            ],
            float,
        ),
    ],
)
def test_other_paths_are_not_dishes(segs):
    assert as_dish(segs) is None


@tex
def test_delta_counter_is_not_a_dish(cmr10):
    delta = cmr10[1]
    (unfill,) = [i for i in delta.items if i.sign < 0]
    assert as_dish(knots_to_segs(unfill.knots, True, units_per_px(delta))) is None


@tex
def test_every_dish_in_cmr10_is_detected(cmr10):
    """Every 3-knot negative in cmr10 but Δ's counter is a dish: 92 of them."""
    found, missed = 0, []
    for code, ch in cmr10.items():
        for it in ch.items:
            if it.sign > 0 or len(it.knots) != 3 or code == 1:
                continue
            if as_dish(knots_to_segs(it.knots, True, units_per_px(ch))) is None:
                missed.append((code, it.ordinal))
            else:
                found += 1
    assert not missed and found == 92


# --- dish_cut ----------------------------------------------------------------


def test_dish_cut_follows_the_curve_never_the_chord():
    c = fill_piece(rect_segs(0, 0, 100, 30), 0, "fill").contours[0]
    lens = flat_lens(-10, 110, 2.0)
    out = chained(dish_cut(c, lens, n=4))
    # the base goes, the two sides are truncated, one cut element of n cubics
    assert [(e.kind, e.src, len(e.segs)) for e in out.elements] == [
        ("seg", 1, 1),
        ("seg", 2, 1),
        ("seg", 3, 1),
        ("cut", -1, 4),
    ]
    (knife,) = cut_elements(out)
    assert distance_to_curve(flatten(knife.segs, 32), lens.curve).max() < 1e-3
    np.testing.assert_allclose(knife.segs[0, 0, 0], 0, atol=1e-9)  # runs with the contour
    np.testing.assert_allclose(knife.segs[-1, 3, 0], 100, atol=1e-9)
    assert out.area() > 0


def test_dish_cut_on_a_top_serif():
    c = fill_piece(rect_segs(0, 70, 100, 100), 0, "fill").contours[0]
    lens = flat_lens(-10, 110, 2.0, chord_y=100, below=False)
    out = chained(dish_cut(c, lens, n=4))
    assert out.area() == pytest.approx(3000 - lens_area_between(lens, 0, 100), rel=1e-4)
    (knife,) = cut_elements(out)
    assert distance_to_curve(flatten(knife.segs, 32), lens.curve).max() < 1e-3


def test_dish_cut_drops_a_base_slightly_past_the_chord():
    # cmr10's serif bases lie 0.002 units below the chord: the cut takes the
    # curve, and the sliver below the chord goes with the base
    c = fill_piece(rect_segs(0, -0.002, 100, 30), 0, "fill").contours[0]
    lens = flat_lens(-10, 110, 2.0)
    out = dish_cut(c, lens, n=4)
    assert out.area() == pytest.approx(3000 - lens_area_between(lens, 0, 100), rel=1e-4)


def test_dish_cut_of_a_reversed_contour_goes_by_element_geometry():
    clockwise = polygon_segs([(0, 0), (0, 30), (100, 30), (100, 0)])
    c = fill_piece(clockwise, 0, "fill").contours[0].turned()
    assert c.reversed and c.area() > 0
    lens = flat_lens(-10, 110, 2.0)
    out = chained(dish_cut(c, lens, n=4))
    assert out.reversed
    assert [e.src for e in out.elements] == [0, -1, 2, 1]  # the base (src 3) goes
    assert out.area() == pytest.approx(3000 - lens_area_between(lens, 0, 100), rel=1e-4)
    (knife,) = cut_elements(out)
    assert knife.segs[0, 0, 0] < knife.segs[-1, 3, 0]  # counter-clockwise: left to right


@pytest.mark.parametrize("dx", [-5e-4, 0.0, 5e-4])
@pytest.mark.parametrize("which", ["a", "b"])
def test_dish_tip_within_tolerance_of_an_edge_is_a_crossing(dx, which):
    # the serif's outer edge passes the lens tip (zero depth there) at dx
    if which == "a":
        c = fill_piece(rect_segs(dx, 0, 60, 30), 0, "fill").contours[0]
    else:
        c = fill_piece(rect_segs(60, 0, 120 + dx, 30), 0, "fill").contours[0]
    lens = flat_lens(0, 120, 2.0)
    out = chained(dish_cut(c, lens, n=4))
    span = (max(dx, 0), 60) if which == "a" else (60, min(120 + dx, 120))
    expected = abs(c.area()) - lens_area_between(lens, *span)
    assert out.area() == pytest.approx(expected, abs=0.05)
    (knife,) = cut_elements(out)
    assert len(knife.segs) == 4


def test_dish_tip_on_the_base_is_a_crossing():
    c = fill_piece(rect_segs(0, 0, 100, 30), 0, "fill").contours[0]
    lens = flat_lens(20, 140, 2.0)
    out = chained(dish_cut(c, lens, 4))
    assert out.area() == pytest.approx(3000 - lens_area_between(lens, 20, 100), rel=1e-4)


def test_dish_tip_well_inside_the_piece_is_an_error():
    c = fill_piece(rect_segs(0, -10, 100, 30), 0, "fill").contours[0]
    with pytest.raises(CutError):
        dish_cut(c, flat_lens(20, 140, 2.0), 4)  # tip_a 10 units above the base


def test_dish_touch_is_not_a_crossing():
    c = fill_piece(rect_segs(0, 2, 120, 30), 0, "fill").contours[0]  # sits on the apex
    with pytest.raises(CutError, match="0"):
        dish_cut(c, flat_lens(0, 120, 2.0), 4)


def test_dish_cut_of_a_piece_reaching_past_the_chord_is_an_error():
    # a bar through the dish and on below its chord: METAFONT keeps the ink
    # below the chord, which no cut along the curve can do
    c = fill_piece(rect_segs(40, -20, 60, 30), 0, "fill").contours[0]
    with pytest.raises(CutError, match="chord"):
        dish_cut(c, flat_lens(0, 120, 2.0), 4)


# --- the engine --------------------------------------------------------------


def test_engine_cuts_earlier_pieces_along_the_dish():
    lens = flat_lens(-10, 110, 3.0)
    ch = char_of([square_item(0, 0, 100, "fill", y1=50),
                  item_of(lens_segs(-10, 110, 3, reverse=True), "erase", -1)])  # fmt: skip
    out = build_outline(ch, EngineConfig(n_dish=4))
    (contour,) = out.pieces[0].contours
    assert out.pieces[0].contours[0].area() == pytest.approx(
        5000 - lens_area_between(lens, 0, 100), rel=1e-4
    )
    assert [len(e.segs) for e in cut_elements(contour)] == [4]
    assert not out.unresolved
    assert tight_distance(ch, out) <= 2.0


def test_engine_falls_back_to_cut_when_the_dish_cut_fails():
    # the piece reaches below the chord at its left edge: the lens cuts a notch
    ch = char_of([square_item(0, -20, 100, "fill", y1=30),
                  item_of(lens_segs(-10, 50, 3), "erase", -1)])  # fmt: skip
    out = build_outline(ch)
    assert out.unresolved == [(1, 0, "dish→cut")]
    assert len(cut_elements(out.pieces[0].contours[0])) == 1
    assert tight_distance(ch, out) <= 2.0


def test_engine_records_both_failures():
    ch = char_of([square_item(40, -20, 60, "fill", y1=30),
                  item_of(lens_segs(0, 120, 3), "erase", -1)])  # fmt: skip
    out = build_outline(ch)
    assert out.unresolved == [(1, 0, "dish→cut"), (1, 0, "needs exactly 2 crossings, found 4")]
    assert out.pieces[0].contours[0].area() == pytest.approx(20 * 50)  # left uncut


@tex
def test_dish_cut_elements_in_cmr10_I(cmr10):
    out = build_outline(cmr10[ord("I")])
    cuts = [len(e.segs) for p in out.pieces for c in p.contours for e in c.elements
            if e.kind == "cut"]  # fmt: skip
    # the stem is dished at both ends, each of the four serif halves once
    assert cuts == [4] * 6


# --- fix round 1: tips beside corners, element ends by one rule ---------------


def kinds(contour):
    return [(e.kind, e.src, len(e.segs)) for e in contour.elements]


@pytest.mark.parametrize("base", [-0.002, 0.0, 0.002])
@pytest.mark.parametrize("dx", [-5e-4, 0.0, 5e-4])
@pytest.mark.parametrize("which", ["a", "b"])
def test_tip_near_a_corner_gives_one_element_list(which, dx, base):
    """A tip within 1e-3 of the outer edge, the base on, below or above the
    chord by cmr10's 0.002: always the same elements removed and truncated."""
    if which == "a":
        c = fill_piece(rect_segs(0, base, 60, 30), 0, "fill").contours[0]
        lens = flat_lens(dx, 120, 2.0)
        expected = [("seg", 1, 1), ("seg", 2, 1), ("seg", 3, 1), ("cut", -1, 4)]
        span = (max(dx, 0), 60)
    else:
        c = fill_piece(rect_segs(60, base, 120, 30), 0, "fill").contours[0]
        lens = flat_lens(0, 120 + dx, 2.0)
        expected = [("seg", 1, 1), ("seg", 2, 1), ("seg", 3, 1), ("cut", -1, 4)]
        span = (60, min(120 + dx, 120))
    out = chained(dish_cut(c, lens, 4))
    assert kinds(out) == expected
    under = lens_area_between(lens, *span) - base * (span[1] - span[0])
    assert out.area() == pytest.approx(abs(c.area()) - under, abs=0.2)


def test_tip_beside_a_corner_is_within_tolerance():
    # the base 0.002 past the chord: the tip is 3e-4 from the outer edge but
    # 0.002 from the base, and the nearer edge decides
    c = fill_piece(rect_segs(0, -0.002, 60, 30), 0, "fill").contours[0]
    out = chained(dish_cut(c, flat_lens(3e-4, 120, 2.0), 4))
    assert kinds(out) == [("seg", 1, 1), ("seg", 2, 1), ("seg", 3, 1), ("cut", -1, 4)]


def test_tip_crossings_on_null_pen_joins_take_them_with_the_cut():
    # a serif half as cmr10 builds it: a null pen's zero-length joins at the
    # corners; the joint at the dished corner goes, whichever side the
    # crossing falls
    from tools.geom.stroke import filldraw_piece

    for base in (-0.002, 0.0, 0.002):
        p = filldraw_piece(rect_segs(0, base, 60, 30), 0.0, 2, 2, 0, "filldraw")
        c = p.contours[0] if p.contours[0].area() > 0 else p.contours[0].turned()
        out = chained(dish_cut(c, flat_lens(0, 120, 2.0), 4))
        assert [(e.kind, e.src) for e in out.elements] == [
            ("seg", 1), ("join", 2), ("seg", 2), ("join", 3), ("seg", 3), ("cut", -1)
        ], base


def test_merge_counts_a_hit_and_a_tip_crossing_at_one_point_once():
    from tools.geom.dish import _merge

    pts = {0.0: np.array([0.0, 0.0]), 0.001: np.array([2e-4, 0.0]), 5.0: np.array([9, 9])}
    found = [
        (0.0, 0.0, 0.0, True, "a"),
        (0.001, 0.001, 0.0, False, "b"),  # the same physical point
        (0.002, 0.001, 0.0, True, "b"),
        (5.0, 5.0, 1.0, False, "a"),
    ]
    gap = lambda s0, s1: abs(s1 - s0)  # noqa: E731
    merged = _merge(found, gap, lambda g: pts[g])
    assert [(f[1], f[3]) for f in merged] == [(0.0, True), (5.0, False)]


def shifted(monkeypatch, dy):
    import tools.geom.engine as engine

    real = engine.as_dish

    def moved(segs):
        lens = real(segs)
        if lens is None:
            return None
        c = lens.curve + np.array([0.0, dy])
        return Lens(c[0, 0].copy(), c[-1, 3].copy(), c, lens.chord_y + dy, lens.below)

    monkeypatch.setattr(engine, "as_dish", moved)


def full_sig(out):
    return [[kinds(c) for c in p.contours] for p in out.pieces]


@tex
@pytest.mark.parametrize("dy", [-0.004, 0.004])
@pytest.mark.parametrize("c", list("In"))
def test_lenses_moved_a_hair_keep_the_element_lists(cmr10, monkeypatch, c, dy):
    ch = cmr10[ord(c)]
    base = full_sig(build_outline(ch))
    shifted(monkeypatch, dy)
    out = build_outline(ch)
    assert not out.unresolved
    assert full_sig(out) == base
    assert tight_distance(ch, out) <= 2.0
