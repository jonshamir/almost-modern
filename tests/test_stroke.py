import numpy as np
import pytest

from tests.shapes import (
    l_shape_segs,
    line_segs,
    polygon_segs,
    sig,
    square_segs,
)
from tools.check.raster import pen_cover, winding
from tools.geom.bezier import arc, flatten
from tools.geom.outline import Outline
from tools.geom.stroke import (
    concave_knots,
    crossing_segments,
    draw_piece,
    fill_piece,
    filldraw_piece,
)

# a cubic with a cusp at t = 0.5, where k = 2 splits it
CUSP = np.array([[(0, 0), (100, 100), (0, 100), (100, 0)]], float)


def chained(piece):
    """The piece, after checking that each cubic starts where the last one ends."""
    for c in piece.contours:
        s = c.segs()
        assert np.isfinite(s).all()
        np.testing.assert_allclose(s[:, 3], np.roll(s[:, 0], -1, axis=0), atol=1e-6)
    return piece


def ink(piece, box):
    return winding(Outline(0, "", 0, [piece]).polygons(), 1.0, box) != 0


def test_fill_is_one_element_per_segment():
    p = chained(fill_piece(square_segs(100), 3, "fill"))
    assert (p.ordinal, p.op) == (3, "fill")
    assert sig(p) == [(("seg", 1),) * 4]
    assert [e.src for e in p.contours[0].elements] == [0, 1, 2, 3]
    assert p.contours[0].area() == pytest.approx(100 * 100)


def test_filldraw_square_area_is_minkowski_sum():
    p = chained(
        filldraw_piece(square_segs(100), r=5.0, k=2, m=2, ordinal=0, op="filldraw")
    )
    assert abs(p.contours[0].area()) == pytest.approx(
        100 * 100 + 4 * 100 * 5 + np.pi * 25, rel=1e-3
    )
    assert sig(p) == [(("seg", 2), ("join", 2)) * 4]
    assert [e.src for e in p.contours[0].elements] == [0, 1, 1, 2, 2, 3, 3, 0]


def test_clockwise_source_is_offset_outward_too():
    segs = square_segs(100)[::-1, ::-1]
    p = chained(filldraw_piece(segs, 5.0, 2, 2, 0, "filldraw"))
    assert p.contours[0].area() == pytest.approx(
        -(100 * 100 + 4 * 100 * 5 + np.pi * 25), rel=1e-3
    )


def test_null_pen_keeps_structure():
    a = chained(filldraw_piece(square_segs(100), 5.0, 2, 2, 0, "filldraw"))
    b = chained(filldraw_piece(square_segs(100), 0.0, 2, 2, 0, "filldraw"))
    assert sig(a) == sig(b)  # same elements and counts, joins zero length in b
    for e in b.contours[0].elements:
        if e.kind == "join":
            assert np.ptp(e.segs.reshape(-1, 2), axis=0).max() == 0


def test_draw_open_line_is_stadium():
    p = chained(
        draw_piece(line_segs(0, 0, 50, 0), r=4.0, k=1, m=2, ordinal=0, op="draw")
    )
    assert p.contours[0].area() == pytest.approx(50 * 8 + np.pi * 16, rel=1e-3)
    assert sig(p) == [(("seg", 1), ("cap", 2), ("seg", 1), ("cap", 2))]


def test_draw_has_joins_on_both_sides():
    segs = polygon_segs([(0, 0), (60, 0), (60, 60)])[:2]
    p = chained(draw_piece(segs, 5.0, 2, 2, 0, "draw"))
    kinds = [(e.kind, e.src) for e in p.contours[0].elements]
    assert kinds == [
        ("seg", 0), ("join", 1), ("seg", 1), ("cap", 2),
        ("seg", 1), ("join", 1), ("seg", 0), ("cap", 0),
    ]  # fmt: skip
    box = (-10, -10, 70, 70)
    true = pen_cover(flatten(segs), False, 5.0, 1.0, box)
    assert not (true & ~ink(p, box)).any()


def test_cyclic_draw_is_not_implemented():
    with pytest.raises(NotImplementedError, match="cyclic draw"):
        draw_piece(square_segs(100), 4.0, 1, 2, 0, "draw")


@pytest.mark.parametrize("at", range(4))
def test_zero_length_source_segment_is_finite(at):
    segs = square_segs(100, with_zero_length_at=at)
    p = chained(filldraw_piece(segs, 5.0, 2, 2, 0, "filldraw"))
    assert sig(p) == [(("seg", 2), ("join", 2)) * 5]
    assert p.contours[0].area() == pytest.approx(
        100 * 100 + 4 * 100 * 5 + np.pi * 25, rel=1e-3
    )


def test_zero_length_segment_in_a_draw():
    segs = np.concatenate([line_segs(0, 0, 0, 0), line_segs(0, 0, 0, 50)])
    p = chained(draw_piece(segs, 4.0, 1, 2, 0, "draw"))
    assert p.contours[0].area() == pytest.approx(50 * 8 + np.pi * 16, rel=1e-3)


def test_draw_of_a_point_is_a_disc():
    p = chained(draw_piece(line_segs(7, 7, 7, 7), 4.0, 1, 2, 0, "draw"))
    # 64 chords to the circle: the flattened area is 0.16% short
    assert p.contours[0].area() == pytest.approx(np.pi * 16, rel=2e-3)


def test_split_on_a_cusp_leaves_no_gap():
    p = chained(draw_piece(CUSP, 6.0, 2, 2, 0, "draw"))
    assert sig(p) == [(("seg", 2), ("cap", 2), ("seg", 2), ("cap", 2))]


def square_with_top_segment(*controls):
    """The 100 square with one more cubic in its top edge, from (50, 100)."""
    short = np.array(controls, float)
    end = tuple(short[-1])
    segs = polygon_segs([(0, 0), (100, 0), (100, 100), (50, 100), end, (0, 100)])
    segs[3] = short
    return segs


def top_line(length):
    return square_with_top_segment(*line_segs(50, 100, 50 - length, 100)[0])


@pytest.mark.parametrize(
    "segs, k",
    [
        (top_line(0.0015), 2),
        (top_line(0.003), 4),
        # under TINY and pointing backwards: it has no direction of its own
        (top_line(-1e-7), 2),
        # under TINY, but its derivative is over it, and points backwards
        (
            square_with_top_segment(
                (50, 100), (50.0009, 100), (50.0009, 100), (49.9999999, 100)
            ),
            2,
        ),
    ],
)
def test_short_segment_is_offset_to_its_own_side(segs, k):
    p = chained(filldraw_piece(segs, 5.0, k, 2, 0, "filldraw"))
    assert sig(p) == sig(filldraw_piece(top_line(10), 5.0, k, 2, 0, "filldraw"))
    assert p.contours[0].area() == pytest.approx(
        100 * 100 + 4 * 100 * 5 + np.pi * 25, rel=1e-3
    )
    top = p.contours[0].elements[6]  # segment 3's offset
    assert (top.kind, top.src) == ("seg", 3)
    np.testing.assert_allclose(top.segs[..., 1], 105, atol=1e-6)


def test_draw_of_a_short_line_keeps_its_dot():
    p = chained(draw_piece(line_segs(7, 7, 7, 7 - 0.0015), 5.0, 2, 2, 0, "draw"))
    assert p.contours[0].area() == pytest.approx(np.pi * 25, rel=1e-2)


def quarter_arc(centre, radius, a0=0.0):
    return arc(centre, radius, a0, np.pi / 2, 1)


@pytest.mark.parametrize("radius, k", [(0.0015, 2), (0.0015, 4), (0.0015, 8), (0.003, 8)])
def test_draw_of_a_tiny_arc_keeps_its_dot(radius, k):
    p = chained(draw_piece(quarter_arc((7, 7), radius), 5.0, k, 2, 0, "draw"))
    assert p.contours[0].area() == pytest.approx(np.pi * 25, rel=1e-2)
    assert sig(p) == sig(draw_piece(quarter_arc((7, 7), 10), 5.0, k, 2, 0, "draw"))


@pytest.mark.parametrize("k", [2, 4, 8])
def test_draw_of_a_line_ending_in_a_tiny_arc(k):
    def path(radius):
        end = quarter_arc((100, radius), radius, -np.pi / 2)
        return np.concatenate([line_segs(0, 0, 100, 0), end])

    p = chained(draw_piece(path(0.0015), 5.0, k, 2, 0, "draw"))
    assert p.contours[0].area() == pytest.approx(100 * 10 + np.pi * 25, rel=1e-3)
    assert sig(p) == sig(draw_piece(path(10), 5.0, k, 2, 0, "draw"))


def test_null_pen_draw_keeps_structure():
    segs = polygon_segs([(0, 0), (60, 0), (60, 60)])[:2]
    a = chained(draw_piece(segs, 5.0, 2, 2, 0, "draw", cyclic=False))
    b = chained(draw_piece(segs, 0.0, 2, 2, 0, "draw", cyclic=False))
    assert sig(a) == sig(b)


def test_concave_corner_does_not_punch_a_hole():
    segs = l_shape_segs()  # one concave knot
    assert concave_knots(segs) == [3]
    assert concave_knots(segs[::-1, ::-1]) == [3]  # the same point, clockwise
    p = chained(filldraw_piece(segs, 6.0, 2, 2, 0, "filldraw"))
    box = (-10, -10, 110, 110)  # the L (0..100) plus the pen
    true = pen_cover(flatten(segs), True, 6.0, 1.0, box) | (
        winding([flatten(segs)], 1.0, box) != 0
    )
    assert not (true & ~ink(p, box)).any()


def test_outline_signature_and_polygons():
    out = Outline(0, "o", 100.0, [chained(fill_piece(square_segs(10), 2, "fill"))])
    assert out.signature() == ((2, (tuple(("seg", i, 1) for i in range(4)),)),)
    (poly,) = out.polygons(steps=4)
    assert poly.shape == (17, 2)
    np.testing.assert_array_equal(poly[0], poly[-1])


def test_crossing_segments_of_a_figure_eight():
    # out along a zigzag, back along its mirror: segments 1 and 4 cross at
    # (150, 0); the shared knots at either end are not crossings
    segs = polygon_segs([(0, 0), (100, 6), (200, -6), (300, 0), (200, 6), (100, -6)])
    assert crossing_segments(segs) == [1, 4]


def test_crossing_segments_of_simple_paths():
    assert crossing_segments(square_segs(100)) == []
    assert crossing_segments(l_shape_segs()) == []
    assert crossing_segments(square_segs(100, with_zero_length_at=2)) == []


def test_a_crossing_at_a_knot_takes_every_segment_there():
    # segment 4 passes through the knots at (100, 50), split by a 0.001-unit
    # segment 1; whichever segment the intersection lands on, all three
    # segments there are in the crossing (cmr10's 6 against cmb10's)
    segs = polygon_segs(
        [(0, 0), (100, 50), (100.001, 50), (200, 0), (150, 100), (50, 0)]
    )
    assert crossing_segments(segs) == [0, 1, 2, 4]
