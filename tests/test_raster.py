"""Rasteriser and METAFONT paint semantics."""

import numpy as np
import pytest

from tests.shapes import char_of, square_item
from tools.check.raster import NEG_OPS, POS_OPS, paint, pen_cover, winding


def test_winding_square_and_reversed_hole():
    sq = np.array([[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]], float)
    hole = np.array([[3, 3], [3, 7], [7, 7], [7, 3], [3, 3]], float)  # reversed
    w = winding([sq, hole], res=1.0, box=(0, 0, 10, 10))
    assert w.shape == (10, 10)
    assert (w[5, 5], w[0, 0]) == (0, 1)
    assert (w != 0).sum() == 100 - 16


def test_pen_cover_matches_distance():
    line = np.array([[0, 0], [20, 0]], float)
    c = pen_cover(line, closed=False, r=3.0, res=1.0, box=(-5, -5, 25, 5))
    assert c.sum() == pytest.approx(20 * 6 + np.pi * 9, rel=0.05)


def _overlap_and_negative():
    """Two overlapping squares, then a negative covering their overlap."""
    return (
        square_item(0, 0, 10, "fill"),
        square_item(5, 0, 15, "fill"),
        square_item(5, 0, 10, "erase"),
    )


def test_paint_erase_culls_unfill_does_not():
    a, b, neg = _overlap_and_negative()
    p = paint(char_of([a, b, neg]), res=1.0, box=(0, 0, 15, 10))
    assert not p.ink[:, 5:10].any()  # erase: (A u B) - L
    neg.op = "unfill"
    q = paint(char_of([a, b, neg]), res=1.0, box=(0, 0, 15, 10))
    assert q.ink[:, 5:10].all()  # unfill: count 2 - 1 stays ink


def test_paint_removed_mask_is_what_the_negative_cleared():
    a, neg = square_item(0, 0, 10, "fill"), square_item(8, 0, 12, "erase")
    p = paint(char_of([a, neg]), res=1.0, box=(0, 0, 12, 10))
    assert p.removed[1].sum() == 20 and not (p.removed[1] & p.ink).any()


def test_negative_without_op_defaults_to_erase():
    a, b, neg = _overlap_and_negative()
    neg.op = ""
    p = paint(char_of([a, b, neg]), res=1.0, box=(0, 0, 15, 10))
    assert not p.ink[:, 5:10].any()
    assert p.ink[:, :5].all() and p.ink[:, 10:].all()


def test_paint_knows_every_op_the_logger_writes():
    # the ops of sources/overlay/almspy.mp's ITEM records
    logged = "fill filldraw draw unfill undraw unfilldraw erase penstroke drawdot undrawdot cutdraw also"
    assert POS_OPS | NEG_OPS == set(logged.split())
