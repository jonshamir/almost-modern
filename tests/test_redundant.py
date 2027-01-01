"""Points redundant in every master, dropped (tools/build/redundant.py)."""

import numpy as np
import pytest
import ufoLib2
from ufoLib2.objects import Contour, Point

from tools.build.redundant import deltas_by_position, drop_glyph, redundant_points

TWO = ([0, 1], [{}, {0: 1.0}])  # two masters, the second's delta taken from the first


def contour_rows():
    """One contour: on, off, IMPLIED, off, on, COLLINEAR, on; its rows the
    default and two tuples (x only, then y only), each condition exact in
    all three."""
    default = np.array([(0, 0), (0, 100), (50, 150), (100, 200), (200, 200), (200, 100), (200, 0)])
    A = np.stack([default, default * (1, 0) // 5, default * (0, 1) // 10]).astype(np.int64)
    on = [True, False, True, False, True, True, True]
    return A, on, [6]


def rows_with_first_point_implied():
    """contour_rows with the implied point rotated to index 0."""
    A, on, ends = contour_rows()
    return np.roll(A, -2, axis=1), on[2:] + on[:2], ends


def rows_with_four_points_two_redundant():
    """A 4-point contour whose points 1 and 2 are both collinear."""
    default = np.array([(0, 0), (100, 0), (200, 0), (300, 0)])
    return np.stack([default, 2 * default]).astype(np.int64), [True] * 4, [3]


def rows_with_three_collinear_points():
    """A 3-point contour whose point 1 is collinear."""
    default = np.array([(0, 0), (100, 0), (200, 0)])
    return np.stack([default, 2 * default]).astype(np.int64), [True] * 3, [2]


def test_redundant_points_rules():
    A, on, ends = contour_rows()
    assert redundant_points(A, on, ends) == {2: "implied", 5: "collinear"}


def test_redundant_points_guards():
    A, on, ends = contour_rows()
    A2 = A.copy()
    A2[2, 5] += (0, 1)  # collinear in default and tuple 1, not tuple 2
    assert 5 not in redundant_points(A2, on, ends)
    first = rows_with_first_point_implied()
    assert 0 not in redundant_points(*first)
    tri = rows_with_four_points_two_redundant()
    assert len(redundant_points(*tri)) == 1  # never two neighbours
    assert redundant_points(*rows_with_three_collinear_points()) == {}  # never under 3


def test_redundant_points_coincident_rules():
    # on, on, AT-NEXT (on), on, on; on, on, OFF AT NEXT, on; on, on, OFF AT PREVIOUS, on
    pts = [(0, 0), (100, 0), (200, 100), (200, 100), (0, 200)]
    pts += [(0, 0), (200, 0), (200, 200), (200, 200)]
    pts += [(0, 0), (200, 0), (200, 0), (200, 200)]
    default = np.array(pts)
    A = np.stack([default, 3 * default]).astype(np.int64)
    on = [True] * 5 + [True, True, False, True] + [True, True, False, True]
    assert redundant_points(A, on, [4, 8, 12]) == {2: "coincident-on", 7: "coincident-end", 11: "coincident-start"}


def test_redundant_points_keeps_a_contours_last_on_curve_point():
    # off, off, ON (implied), off: the only on-curve point stays
    default = np.array([(0, 0), (100, 0), (100, 50), (100, 100), (0, 100)])
    on = [False, False, True, False, False]
    assert redundant_points(default[None].astype(np.int64), on, [4]) == {}


def _glyph(contours, scale: float = 1.0) -> ufoLib2.objects.Glyph:
    g = ufoLib2.objects.Glyph("g")
    for c in contours:
        g.contours.append(Contour(points=[Point(x * scale, y * scale, type=t) for x, y, t in c]))
    return g


EACH_CASE = [
    # implied: the qcurve at 2 is the middle of the off-curve points 1 and 3
    [(0, 0, "line"), (0, 100, None), (100, 200, "qcurve"), (200, 300, None), (400, 300, "qcurve"), (400, 0, "line")],
    # collinear: 1 on the segment 0-2
    [(0, 0, "line"), (100, 0, "line"), (200, 0, "line"), (100, 200, "line")],
    # coincident-on: the qcurve at 2 at the line point 3
    [(0, 0, "line"), (100, 200, None), (200, 0, "qcurve"), (200, 0, "line"), (200, -100, "line")],
    # coincident-end: the off-curve point 2 at its end 3
    [(0, 0, "line"), (200, 0, "line"), (200, 200, None), (200, 200, "qcurve")],
]


def quadratic_glyphs_with_each_case():
    """Two masters, the second the first scaled by 1.5 (every condition
    holds in both), one quadratic contour per case."""
    return [_glyph(EACH_CASE), _glyph(EACH_CASE, 1.5)]


def test_drop_glyph_fixes_types():
    gs = quadratic_glyphs_with_each_case()
    assert drop_glyph(gs, TWO) == 4
    assert [[p.type for p in c.points] for c in gs[0].contours] == [
        ["line", None, None, "qcurve", "line"],  # implied gone, next on-curve still qcurve
        ["line", "line", "line"],  # collinear gone, next still line
        ["line", None, "qcurve", "line"],  # coincident-on gone, successor took its type
        ["line", "line", "line"],  # coincident-end gone, its on-curve now a line
    ]
    assert [[p.type for p in c.points] for c in gs[1].contours] == [
        [p.type for p in c.points] for c in gs[0].contours
    ]
    assert [(p.x, p.y) for p in gs[1].contours[2].points] == [(0, 0), (150, 300), (300, 0), (300, -150)]


def test_drop_glyph_coincident_start():
    c = [(0, 0, "line"), (200, 0, "line"), (200, 0, None), (200, 200, "qcurve")]
    gs = [_glyph([c]), _glyph([c], 1.5)]
    assert drop_glyph(gs, TWO) == 1
    assert [p.type for p in gs[0].contours[0].points] == ["line", "line", "line"]


def test_drop_glyph_leaves_a_glyph_without_redundant_points_alone():
    c = [(0, 0, "line"), (200, 0, "line"), (200, 200, "line"), (0, 200, "line")]
    gs = [_glyph([c]), _glyph([c], 1.5)]
    assert drop_glyph(gs, TWO) == 0
    assert len(gs[0].contours[0].points) == 4


def test_drop_glyph_checks_each_master_again():
    # the second master's collinear point is 0.3 units off its side: its
    # delta rounds to one on the line, its own coordinates do not lie there
    c = [(0, 0, "line"), (100, 0, "line"), (200, 0, "line"), (100, 200, "line")]
    gs = [_glyph([c]), _glyph([c], 1.5)]
    gs[1].contours[0].points[1].y = 0.3
    with pytest.raises(RuntimeError, match="collinear"):
        drop_glyph(gs, TWO)


def test_deltas_by_position_are_the_model_deltas():
    m = np.array([[(10, 20)], [(15, 26)], [(13.5, 24)]], dtype=float)
    model = ([0, 1, 2], [{}, {0: 1.0}, {0: 1.0, 1: 0.5}])
    assert deltas_by_position(m, model).tolist() == [[[10, 20]], [[5, 6]], [[1, 1]]]
    assert deltas_by_position(m, model).dtype == np.int64
