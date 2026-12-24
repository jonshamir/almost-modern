import dataclasses

import numpy as np
import pytest

from tools.check.compare import boundary_distance, tight_distance
from tools.check.raster import units_per_px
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
@pytest.mark.parametrize("c", list(GLYPHS))
def test_pieces_keep_paint_order_and_advance(cmr10, c):
    ch = positive_only(cmr10[ord(c)])
    out = build_outline(ch)
    assert (out.code, out.name) == (ch.code, ch.name)
    assert out.advance == pytest.approx(ch.w * units_per_px(ch))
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


def test_reversal_keeps_element_kinds_and_counts():
    pts = [(0, 0), (0, 100), (100, 100), (100, 0)]  # clockwise
    item = Item("fill", 1, True, line_knots(pts), round_pen(20), "filldraw", 0)
    segs = knots_to_segs(item.knots, True, 1.0)
    source = filldraw_piece(segs, 20.0, 2, 2, 0, "filldraw").contours[0]
    turned = build_outline(synthetic(item)).pieces[0].contours[0]
    assert source.area() < 0 < turned.area()
    assert turned.area() == pytest.approx(-source.area())
    assert [(e.kind, e.src, len(e.segs)) for e in turned.elements] == [
        (e.kind, e.src, len(e.segs)) for e in reversed(source.elements)
    ]
    joined = turned.segs()
    assert np.allclose(joined[:, 3], np.roll(joined[:, 0], -1, axis=0))


def test_draw_takes_the_logged_cyclic_flag_not_coincident_ends():
    loop = line_knots([(0, 0), (100, 0), (100, 100), (0, 0)], cyclic=False)
    item = Item("stroke", 1, False, loop, round_pen(10), "draw", 0)
    assert len(build_outline(synthetic(item)).pieces) == 1


@pytest.mark.parametrize("op", ["erase", "unfill"])
def test_negative_paint_is_not_implemented_yet(op):
    item = square(0, 100, False, 0)
    item.sign, item.op = -1, op
    with pytest.raises(NotImplementedError):
        build_outline(synthetic(item))
