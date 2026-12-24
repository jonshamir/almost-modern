import numpy as np
import pytest

from tests.shapes import char_of, polygon_segs, sig, square_item, square_segs
from tools.check.compare import tight_distance
from tools.check.raster import winding
from tools.geom.bezier import flatten, intersect
from tools.geom.engine import EngineConfig, build_outline
from tools.geom.negative import (
    CutError,
    add_hole,
    cut,
    cut_piece,
    looks_like_dish,
    overlap,
)
from tools.geom.stroke import fill_piece, filldraw_piece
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


def lens_segs(x0, x1, depth, reverse=False):
    """A dish: the straight chord y = 0 from x0 to x1, back over a bump of `depth`."""
    mid = (x0 + x1) / 2
    h = (x1 - x0) / 6
    segs = np.array(
        [
            [(x0, 0), (x0 + (x1 - x0) / 3, 0), (x0 + 2 * (x1 - x0) / 3, 0), (x1, 0)],
            [(x1, 0), (x1 - h, depth * 0.66), (mid + h, depth), (mid, depth)],
            [(mid, depth), (mid - h, depth), (x0 + h, depth * 0.66), (x0, 0)],
        ],
        float,
    )
    if reverse:  # the same cycle the other way, from another knot
        segs = segs[::-1, ::-1].copy()
        segs = np.roll(segs, 1, axis=0)
    return segs


# --- overlap ---------------------------------------------------------------


@pytest.mark.parametrize(
    "neg, expected",
    [
        (square_segs(20, at=(40, 40)), (True, True)),
        (square_segs(40, at=(80, 80)), (True, False)),
        (square_segs(10, at=(200, 200)), (False, False)),
    ],
)
def test_overlap_samples_the_negative_against_the_piece(neg, expected):
    p = fill_piece(square_segs(100), 0, "fill")
    assert overlap(p, neg) == expected


def test_overlap_counts_a_hole_as_no_ink():
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(40, at=(30, 30)))
    assert overlap(p, square_segs(10, at=(45, 45))) == (False, False)


# --- holes -----------------------------------------------------------------


def test_hole_is_reversed_contour():
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(20, at=(40, 40)))
    assert len(p.contours) == 2 and p.contours[0].area() * p.contours[1].area() < 0


def test_hole_has_one_cut_element_per_segment():
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(20, at=(40, 40))[::-1, ::-1].copy())  # clockwise already
    hole = chained(p.contours[1])
    assert [(e.kind, len(e.segs)) for e in hole.elements] == [("cut", 1)] * 4
    assert hole.area() == pytest.approx(-400)


# --- cuts ------------------------------------------------------------------


def test_cut_corner_off_square():
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    out = cut(c, square_segs(40, at=(80, 80)), n=2)  # cutter covers the top-right corner
    assert abs(out.area()) == pytest.approx(100 * 100 - 20 * 20, rel=1e-3)


def test_cut_keeps_element_order_and_inserts_one_cut_element():
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    out = chained(cut(c, square_segs(40, at=(80, 80)), n=3))
    assert [(e.kind, e.src, len(e.segs)) for e in out.elements] == [
        ("seg", 0, 1),
        ("seg", 1, 1),
        ("cut", -1, 3),
        ("seg", 2, 1),
        ("seg", 3, 1),
    ]
    assert out.area() > 0
    joints = out.elements[2].segs[:, 0]
    assert np.hypot(*(joints - (80, 80)).T).min() < 1e-6  # the corner is a joint


def test_cut_needs_two_crossings():
    with pytest.raises(CutError):
        cut(fill_piece(square_segs(100), 0, "fill").contours[0], square_segs(10, at=(200, 200)), 2)


def test_cut_through_the_middle_needs_two_crossings():
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    stripe = polygon_segs([(40, -10), (60, -10), (60, 110), (40, 110)])
    with pytest.raises(CutError, match="4"):
        cut(c, stripe, 2)


def test_cut_of_a_contour_wholly_inside_the_cutter_is_an_error():
    c = fill_piece(square_segs(10, at=(40, 40)), 0, "fill").contours[0]
    with pytest.raises(CutError):
        cut(c, square_segs(100), 2)


def test_notch_inside_one_element_splits_it():
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    out = chained(cut(c, square_segs(20, at=(40, 90)), n=2))
    assert [(e.kind, e.src) for e in out.elements] == [
        ("seg", 0),
        ("seg", 1),
        ("seg", 2),
        ("cut", -1),
        ("seg", 2),
        ("seg", 3),
    ]
    assert out.area() == pytest.approx(1e4 - 200, rel=1e-4)


# a cutter that crosses the square twice near its top right corner, and whose
# downward spike touches the top edge at (40, 100) from outside
SPIKE = [(90, 40), (130, 40), (130, 150), (20, 150),
         (20, 130), (40, 100), (60, 130), (85, 130)]  # fmt: skip
# a cutter that cuts the top right corner and touches the corner (100, 0) with
# its edge along x - y = 100
EDGE = [(90, -10), (140, -10), (140, 120), (80, 120), (80, 80), (110, 80), (130, 30)]


@pytest.mark.parametrize("corners, removed", [(SPIKE, 700), (EDGE, 400)])
def test_touches_are_not_crossings(corners, removed):
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    cutter = polygon_segs(corners)
    assert len(intersect(c.segs(), cutter)) == 3  # two crossings and a touch
    out = chained(cut(c, cutter, n=2))
    assert out.area() == pytest.approx(1e4 - removed, rel=1e-4)


def test_cut_of_a_reversed_contour_goes_by_element_geometry():
    clockwise = polygon_segs([(0, 0), (0, 100), (100, 100), (100, 0)])
    c = fill_piece(clockwise, 0, "fill").contours[0].turned()
    assert c.reversed and c.area() > 0
    out = chained(cut(c, square_segs(40, at=(80, 80)), n=2))
    assert out.reversed
    assert [e.src for e in out.elements] == [0, 3, 2, -1, 1]
    assert out.area() == pytest.approx(1e4 - 400, rel=1e-3)
    right = out.elements[2].segs[0]
    np.testing.assert_allclose([right[0], right[3]], [(100, 0), (100, 80)], atol=1e-6)


def test_cut_widens_a_hole_contour():
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(20, at=(40, 40)))
    # the cutter's stretch outside the hole has three corners: four cubics
    out = chained(cut(p.contours[1], square_segs(20, at=(50, 50)), n=4))
    assert out.area() == pytest.approx(-(400 + 400 - 100), rel=1e-3)


def test_cut_through_round_joins_keeps_them_round():
    p = filldraw_piece(square_segs(100), 10, 2, 2, 0, "filldraw")
    knots = square_segs(100)[:, 0]
    cutter = polygon_segs([(-20, 105), (120, 105), (120, 130), (-20, 130)])
    out = chained(cut(p.contours[0], cutter, n=2))
    assert sig(type(p)(0, "", [out])) == [
        (("seg", 2), ("join", 2), ("seg", 2), ("join", 2))
        + (("cut", 2), ("join", 2), ("seg", 2), ("join", 2))
    ]
    for e in out.elements:
        if e.kind == "join":
            pts = flatten(e.segs, 32)
            np.testing.assert_allclose(np.hypot(*(pts - knots[e.src]).T), 10, atol=1e-3)
        if e.kind == "cut":
            np.testing.assert_allclose(flatten(e.segs)[:, 1], 105, atol=1e-6)
    cap = 50 * np.pi / 2 - (2.5 * np.sqrt(75) + 50 * np.pi / 6)
    expected = 1e4 + 4 * 100 * 10 + np.pi * 100 - 100 * 5 - 2 * cap
    assert out.area() == pytest.approx(expected, rel=1e-4)


# --- cuts on pieces with holes -------------------------------------------


def ink_area(contours):
    """Ink by non-zero winding, in units squared (one pixel per unit)."""
    polys = [flatten(c.segs()) for c in contours]
    return int((winding(polys, 1.0, (-40, -40, 160, 160)) != 0).sum())


def holed_piece():
    """A 100 square with a 20 square hole from (40, 40)."""
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(20, at=(40, 40)))
    return p


CROSS_BOTH = polygon_segs([(45, 50), (55, 50), (55, 120), (45, 120)])
SWALLOW_HOLE = square_segs(40, at=(30, 30))
SWALLOW_ALL = square_segs(140, at=(-20, -20))


def test_holed_piece_ink():
    assert ink_area(holed_piece().contours) == 1e4 - 400


def test_cut_piece_crossing_two_contours_is_an_error():
    with pytest.raises(CutError, match="multi-contour"):
        cut_piece(holed_piece(), CROSS_BOTH, 4)


def test_cut_piece_swallowing_a_hole_makes_the_cutter_the_hole():
    contours = cut_piece(holed_piece(), SWALLOW_HOLE, 4)
    assert len(contours) == 2
    outer, hole = contours
    assert [(e.kind, len(e.segs)) for e in hole.elements] == [("cut", 1)] * 4
    assert outer.area() > 0 > chained(hole).area()
    assert ink_area(contours) == 1e4 - 1600


def test_cut_piece_swallowing_the_piece_is_an_error():
    with pytest.raises(CutError, match="swallowed"):
        cut_piece(holed_piece(), SWALLOW_ALL, 4)


def test_cut_piece_crossing_the_outer_contour_drops_a_swallowed_hole():
    bite = polygon_segs([(30, 30), (130, 30), (130, 70), (30, 70)])
    contours = cut_piece(holed_piece(), bite, 4)
    assert len(contours) == 1
    assert ink_area(contours) == 1e4 - 70 * 40


def holed_char(*negatives):
    """The holed piece as logged paint (a fill and an unfill), then `negatives`."""
    return char_of([square_item(0, 0, 100, "fill", y1=100),
                    square_item(40, 40, 60, "unfill", y1=60), *negatives])  # fmt: skip


@pytest.mark.parametrize(
    "erase, reason",
    [
        (square_item(45, 50, 55, "erase", y1=120), "multi-contour"),
        (square_item(-20, -20, 120, "erase", y1=120), "swallowed"),
    ],
)
def test_failed_cuts_on_a_holed_piece_are_unresolved(erase, reason):
    out = build_outline(holed_char(erase))
    ((neg, piece, why),) = out.unresolved
    assert (neg, piece) == (2, 0) and reason in why
    assert ink_area(out.pieces[0].contours) == 1e4 - 400  # left uncut


def test_erase_swallowing_a_hole_through_the_engine():
    ch = holed_char(square_item(30, 30, 70, "erase", y1=70))
    out = build_outline(ch)
    assert not out.unresolved
    assert ink_area(out.pieces[0].contours) == 1e4 - 1600
    assert tight_distance(ch, out) <= 2.0


# --- a negative inside one piece that overlaps others (Ruling 14) ---------


def inside_a_biting_b(op):
    """Piece A, piece B over A's right edge, and a negative inside A that bites
    B's lower left corner."""
    return char_of([square_item(0, 0, 100, "fill", y1=100),
                    square_item(90, 50, 150, "fill", y1=100),
                    square_item(70, 40, 95, op, y1=60)])  # fmt: skip


def test_erase_inside_one_piece_is_a_hole_there_and_cuts_the_others():
    ch = inside_a_biting_b("erase")
    out = build_outline(ch)
    assert not out.unresolved
    a, b = out.pieces
    assert [c.area() for c in a.contours] == pytest.approx([1e4, -25 * 20])
    assert [c.area() for c in b.contours] == pytest.approx([60 * 50 - 5 * 10], rel=1e-4)
    assert tight_distance(ch, out) <= 2.0


def test_unfill_inside_one_piece_over_others_is_unresolved():
    out = build_outline(inside_a_biting_b("unfill"))
    assert out.unresolved == [(2, 0, "unfill-multi")]
    assert [len(p.contours) for p in out.pieces] == [1, 1]
    assert [p.contours[0].area() for p in out.pieces] == pytest.approx([1e4, 3000])


# --- dishes ----------------------------------------------------------------


@pytest.mark.parametrize("reverse", [False, True])
def test_dish_is_recognised_in_either_knot_order(reverse):
    assert looks_like_dish(lens_segs(-10, 110, 3, reverse))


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
    assert not looks_like_dish(segs)


# --- engine ----------------------------------------------------------------


def test_negative_does_not_cut_later_piece():
    ch = char_of([square_item(0, 0, 50, "fill", y1=50),
                  square_item(40, -10, 60, "erase", y1=60),
                  square_item(45, 0, 100, "fill", y1=50)])  # fmt: skip
    out = build_outline(ch)
    assert abs(out.pieces[0].contours[0].area()) == pytest.approx(40 * 50, rel=1e-3)  # cut
    assert abs(out.pieces[1].contours[0].area()) == pytest.approx(55 * 50, rel=1e-3)  # untouched
    assert not out.unresolved
    assert tight_distance(ch, out) <= 2.0


def test_negative_over_no_earlier_ink_does_nothing():
    ch = char_of([square_item(0, 0, 50, "erase", y1=50),
                  square_item(0, 0, 50, "fill", y1=50)])  # fmt: skip
    out = build_outline(ch)
    assert [p.ordinal for p in out.pieces] == [1]
    assert out.pieces[0].contours[0].area() == pytest.approx(2500)
    assert not out.unresolved


def test_unfill_inside_one_piece_is_a_hole():
    ch = char_of([square_item(0, 0, 100, "fill", y1=100),
                  square_item(30, 30, 60, "unfill", y1=60)])  # fmt: skip
    out = build_outline(ch)
    outer, hole = out.pieces[0].contours
    assert outer.area() > 0 > hole.area()
    assert tight_distance(ch, out) <= 2.0


def test_erase_over_two_pieces_cuts_each():
    ch = char_of([square_item(0, 0, 50, "fill", y1=50),
                  square_item(0, 40, 50, "fill", y1=100),
                  square_item(20, 20, 30, "erase", y1=70)])  # fmt: skip
    out = build_outline(ch, EngineConfig(n_cut=3))  # each notch has two corners
    assert [c.area() for p in out.pieces for c in p.contours] == pytest.approx(
        [2500 - 300, 3000 - 300], rel=1e-3
    )
    assert not out.unresolved
    assert tight_distance(ch, out) <= 2.0


def test_failed_cut_is_recorded_and_leaves_the_piece_uncut():
    ch = char_of([square_item(0, 0, 100, "fill", y1=50),
                  square_item(40, -10, 60, "erase", y1=60)])  # fmt: skip
    out = build_outline(ch)
    assert out.pieces[0].contours[0].area() == pytest.approx(5000)
    ((neg, piece, reason),) = out.unresolved
    assert (neg, piece) == (1, 0) and "4" in reason


def test_dish_items_are_skipped():
    lens = item_of(lens_segs(-10, 110, 3), "erase", -1)
    ch = char_of([square_item(0, 0, 100, "fill", y1=50), lens])
    out = build_outline(ch)
    assert out.pieces[0].contours[0].area() == pytest.approx(5000)
    assert not out.unresolved


# --- glyphs (unfiltered: negatives on both sides) --------------------------


@tex
def test_delta_and_seven(cmr10):
    d = build_outline(cmr10[1]);  assert len(d.pieces[0].contours) == 2 and not d.unresolved  # noqa: E702
    s = build_outline(cmr10[ord("7")]); assert not s.unresolved  # noqa: E702
    assert tight_distance(cmr10[ord("7")], s) <= 2.0


@tex
def test_delta_hole_is_clockwise_in_a_counter_clockwise_piece(cmr10):
    outer, hole = build_outline(cmr10[1]).pieces[0].contours
    assert outer.area() > 0 > hole.area()
    assert tight_distance(cmr10[1], build_outline(cmr10[1])) <= 2.0


TRIMMED = [1, 17, ord("2"), ord("5"), ord("7"), ord("b"), ord("d"), ord("j"), ord("u")]


@tex
@pytest.mark.parametrize("code", TRIMMED)
def test_glyphs_with_holes_and_trims_meet_tight_tolerance(cmr10, code):
    """Every cmr10 glyph whose negatives are all holes or trims (no dishes)."""
    out = build_outline(cmr10[code])
    assert not out.unresolved
    assert tight_distance(cmr10[code], out) <= 2.0
