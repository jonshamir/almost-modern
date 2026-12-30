import dataclasses

import numpy as np
import pytest

from tools.check.compare import TIGHT_UNITS, boundary_distance, tight_distance
from tools.check.raster import UPM, units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.engine import build_outline
from tools.geom.outline import Contour, Element
from tools.geom.stroke import fill_piece, filldraw_piece
from tools.mfrun.spy import Char, Item

GLYPHS = "oHlI!-"


def positive_only(ch):
    """The glyph without its negative paint (Task 7), for both sides."""
    if any(i.sign < 0 for i in ch.items):
        ch = dataclasses.replace(ch, items=[i for i in ch.items if i.sign > 0])
    return ch


def source_area(item, ch):
    segs = knots_to_segs(item.knots, item.cyclic, units_per_px(ch))
    return Contour([Element("seg", 0, segs)]).area()


def line_knots(points, cyclic=True):
    """Knots of a polygon or polyline, controls at the thirds of each side."""
    pts = np.array(points, dtype=float)
    n = len(pts)
    knots = []
    for i, p in enumerate(pts):
        before = pts[i - 1] if (cyclic or i) else p
        after = pts[(i + 1) % n] if (cyclic or i < n - 1) else p
        knots.append(
            (tuple(p), tuple(p + (before - p) / 3), tuple(p + (after - p) / 3))
        )
    return knots


def round_pen(r):
    """Knots of a circular pen of radius r, as makepath gives them."""
    angles = np.arange(8) * np.pi / 4
    return [(p, p, p) for p in (tuple(r * np.array([np.cos(a), np.sin(a)])) for a in angles)]


def synthetic(*items):
    # 2000 px/em, so a pixel is a unit
    return Char(0, 0, 0, 0, 0, w=500, pt=200, design_size=10, items=list(items))


def square(x0, x1, clockwise, ordinal):
    pts = [(x0, 0), (x1, 0), (x1, 100), (x0, 100)]
    if clockwise:
        pts = pts[::-1]
    return Item("fill", 1, True, line_knots(pts), op="fill", ordinal=ordinal)


def test_boundary_distance_of_shifted_squares():
    a = np.zeros((40, 40), bool)
    a[10:30, 10:30] = True
    b = np.zeros_like(a)
    b[10:30, 13:33] = True
    assert boundary_distance(a, b, res=1.0) == pytest.approx(3.0, abs=0.5)


def test_boundary_distance_scales_by_res_and_handles_empty_images():
    a = np.zeros((40, 40), bool)
    a[10:30, 10:30] = True
    empty = np.zeros_like(a)
    assert boundary_distance(a, np.roll(a, 4, axis=1), res=2.0) == 2.0
    assert boundary_distance(empty, empty, res=2.0) == 0.0
    assert boundary_distance(a, empty, res=2.0) == np.inf


def test_tight_distance_sees_outline_ink_outside_the_reference_box():
    ch = synthetic(square(0, 100, False, 0))
    spike = knots_to_segs(line_knots([(0, 0), (160, 0), (0, 2)]), True, 1.0)
    out = build_outline(ch)
    out.pieces.append(fill_piece(spike, 1, "fill"))
    assert tight_distance(ch, out) > 30


@pytest.mark.tex
@pytest.mark.parametrize("c", list(GLYPHS))
def test_positive_only_glyphs_meet_tight_tolerance(cmr10, c):
    ch = positive_only(cmr10[ord(c)])
    assert tight_distance(ch, build_outline(ch)) <= 2.0


@pytest.mark.tex
@pytest.mark.parametrize("code", [ord("i"), ord("l"), 16])  # 16: dotless i
def test_advance_is_the_tfm_width_not_the_drawn_w(cmr10, code):
    # change_width (cmbase.mf:502) narrows w by one MetaPost pixel in i, l
    # and dotless i; the TFM width (charwd, 5.5555pt) is what TeX sets
    ch = cmr10[code]
    assert round(ch.w * units_per_px(ch)) == 552
    assert round(build_outline(ch).advance) == 556


@pytest.mark.tex
@pytest.mark.parametrize("c", list(GLYPHS))
def test_pieces_keep_paint_order_and_advance(cmr10, c):
    ch = positive_only(cmr10[ord(c)])
    out = build_outline(ch)
    assert (out.code, out.name) == (ch.code, ch.name)
    assert out.advance == pytest.approx(ch.wd / ch.design_size * UPM)
    assert [(p.ordinal, p.op) for p in out.pieces] == [
        (i.ordinal, i.op) for i in ch.items
    ]


@pytest.mark.tex
@pytest.mark.parametrize("c", ["H", "o"])
def test_clockwise_source_paint_is_turned_counter_clockwise(cmr10, c):
    ch = positive_only(cmr10[ord(c)])
    assert any(source_area(i, ch) < 0 for i in ch.items)
    out = build_outline(ch)
    assert all(k.area() > 0 for p in out.pieces for k in p.contours)
    assert tight_distance(ch, out) <= 2.0


def test_clockwise_square_adds_to_an_overlapping_counter_clockwise_one():
    ch = synthetic(square(0, 100, False, 0), square(50, 150, True, 1))
    out = build_outline(ch)
    assert [p.contours[0].area() for p in out.pieces] == pytest.approx([1e4, 1e4])
    assert tight_distance(ch, out) <= 2.0


def backwards(knots):
    """The same cyclic path travelled the other way, from the same first knot."""
    return [(p, post, pre) for p, pre, post in knots[:1] + knots[:0:-1]]


@pytest.mark.parametrize("op, pen", [("filldraw", round_pen(20)), ("fill", [])])
def test_source_direction_does_not_change_the_signature(op, pen):
    knots = line_knots([(0, 0), (100, 0), (100, 100), (0, 100)])  # counter-clockwise
    ccw, cw = (
        build_outline(synthetic(Item("fill", 1, True, k, pen, op=op, ordinal=0)))
        for k in (knots, backwards(knots))
    )
    assert cw.signature() == ccw.signature()
    (a,), (b,) = ccw.pieces[0].contours, cw.pieces[0].contours
    assert a.area() > 0
    assert b.area() == pytest.approx(a.area())
    assert (a.reversed, b.reversed) == (False, True)
    assert (b.elements[0].kind, b.elements[0].src) == ("seg", 0)
    joined = b.segs()
    assert np.allclose(joined[:, 3], np.roll(joined[:, 0], -1, axis=0))


@pytest.mark.tex
def test_direction_decided_by_noise_does_not_change_the_signature(cmr10):
    ch = cmr10[ord("5")]
    (item,) = [i for i in ch.items if i.ordinal == 2]
    assert -1 < source_area(item, ch) < 0
    other = dataclasses.replace(item, knots=backwards(item.knots))
    built = [
        build_outline(dataclasses.replace(ch, items=[i])) for i in (item, other)
    ]
    assert built[0].signature() == built[1].signature()
    assert built[0].pieces[0].contours[0].area() > 0
    assert built[0].pieces[0].contours[0].reversed


@pytest.mark.parametrize("radius", [0, 10])
@pytest.mark.parametrize("turn", [1, -1])
def test_draw_pieces_are_never_reversed(radius, turn):
    bend = line_knots([(0, 0), (100, 0), (100, 100 * turn)], cyclic=False)
    item = Item("stroke", 1, False, bend, round_pen(radius), "draw", 0)
    (contour,) = build_outline(synthetic(item)).pieces[0].contours
    assert not contour.reversed
    assert (contour.elements[0].kind, contour.elements[0].src) == ("seg", 0)
    assert contour.area() > -1e-6


@pytest.mark.parametrize("op", ["drawdot", "also"])
def test_drawdot_and_also_are_filled_as_logged(op):
    dot = Item("fill", 1, True, round_pen(30), op=op, ordinal=0)
    (contour,) = build_outline(synthetic(dot)).pieces[0].contours
    assert [e.kind for e in contour.elements] == ["seg"] * 8


def test_cyclic_draw_is_not_implemented():
    loop = line_knots([(0, 0), (100, 0), (100, 100)])
    item = Item("stroke", 1, True, loop, round_pen(10), "draw", 0)
    with pytest.raises(NotImplementedError, match="cyclic draw"):
        build_outline(synthetic(item))


def test_polygonal_pen_is_not_implemented():
    pen = line_knots([(-5, -5), (5, -5), (5, 5), (-5, 5)])
    item = square(0, 100, False, 0)
    item.pen, item.op = pen, "filldraw"
    with pytest.raises(NotImplementedError, match="polygonal pen"):
        build_outline(synthetic(item))


def test_draw_takes_the_logged_cyclic_flag_not_coincident_ends():
    loop = line_knots([(0, 0), (100, 0), (100, 100), (0, 0)], cyclic=False)
    item = Item("stroke", 1, False, loop, round_pen(10), "draw", 0)
    assert len(build_outline(synthetic(item)).pieces) == 1


def test_negative_stroke_is_not_implemented():
    bend = line_knots([(0, 0), (100, 0), (100, 100)], cyclic=False)
    item = Item("stroke", -1, False, bend, round_pen(10), "undraw", 1)
    with pytest.raises(NotImplementedError, match="negative stroke"):
        build_outline(synthetic(square(0, 100, False, 0), item))


# A twisted ribbon (Q's tail in miniature): out along a zigzag and back along
# its mirror image. Segments 2 and 3 cross 7 and 6 near x = 271 and x = 320,
# and between the crossings the ribbon runs the other way round, so filldraw's
# outward offset falls inside it (7.5 units short) and only the pen strokes of
# the crossing segments cover the gap.
RIBBON = [
    (0, 0), (100, 20), (200, 10), (300, -4), (350, 6), (400, 0),
    (350, -6), (300, 4), (200, -10), (100, -20),
]  # fmt: skip


def ribbon(ordinal=0):
    return Item("fill", 1, True, line_knots(RIBBON), round_pen(20), "filldraw", ordinal)


def test_self_crossing_filldraw_meets_the_tight_tolerance():
    ch = synthetic(ribbon())
    out = build_outline(ch)
    assert tight_distance(ch, out) <= TIGHT_UNITS
    assert [(p.ordinal, p.op) for p in out.pieces] == [
        (0, "filldraw"),
        (0.003, "draw"),
        (0.004, "draw"),
        (0.007, "draw"),
        (0.008, "draw"),
    ]
    assert out.crossing_strokes == [(0, [2, 3, 6, 7])]
    out.pieces = out.pieces[:1]
    assert tight_distance(ch, out) > 5  # what the strokes are for


def test_crossing_strokes_keep_paint_order():
    later = square(500, 600, False, 1)
    out = build_outline(synthetic(ribbon(0), later))
    assert [p.ordinal for p in out.pieces] == [0, 0.003, 0.004, 0.007, 0.008, 1]


def test_negatives_after_the_filldraw_cut_its_crossing_strokes():
    eraser = Item(
        "fill", -1, True, line_knots([(340, -50), (460, -50), (460, 50), (340, 50)]),
        op="erase", ordinal=1,
    )  # fmt: skip
    ch = synthetic(ribbon(0), eraser)
    out = build_outline(ch)
    assert out.unresolved == []
    assert tight_distance(ch, out) <= TIGHT_UNITS
    cut = {
        p.ordinal
        for p in out.pieces
        if any(e.kind == "cut" for c in p.contours for e in c.elements)
    }
    assert cut == {0, 0.004, 0.007}  # segments 3 and 6 reach past x = 340


def test_simple_filldraw_gets_no_crossing_strokes():
    item = square(0, 100, False, 0)
    item.pen, item.op = round_pen(10), "filldraw"
    out = build_outline(synthetic(item))
    assert len(out.pieces) == 1 and out.crossing_strokes == []


def test_null_pen_crossing_filldraw_gets_no_crossing_strokes_without_a_plan():
    # the r > 0 gate (engine._pieces): without a plan, a null-pen crossing stroke would add
    # zero-area contours, so a null-pen master has one piece where a real-pen
    # master of the same filldraw has five (notes/phase1-carryover.md §4)
    item = ribbon()
    item.pen = []  # a null pen
    out = build_outline(synthetic(item))
    assert [(p.ordinal, p.op) for p in out.pieces] == [(0, "filldraw")]
    assert out.crossing_strokes == []
    assert len(build_outline(synthetic(ribbon())).pieces) == 5


@pytest.mark.tex
def test_cmr10_q_tail_gets_crossing_strokes(cmr10):
    q = cmr10[ord("Q")]
    out = build_outline(q)
    assert out.crossing_strokes == [(1, [2, 6])]  # the tail's out and back
    assert tight_distance(q, out) <= TIGHT_UNITS
