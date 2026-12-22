import numpy as np
import pytest

from tools.mfrun.analysis import classify_negative, flatten, inside
from tools.mfrun.spy import Item


def square(x0, y0, x1, y1, sign=+1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return Item("fill", sign, True, [(p, p, p) for p in pts], [((0, 0),) * 3] * 8)


def test_flatten_straight_square_has_its_corners():
    poly = flatten(square(0, 0, 2, 1).knots, cyclic=True, steps=4)
    assert poly.shape[1] == 2
    for corner in [(0, 0), (2, 0), (2, 1), (0, 1)]:
        assert np.any(np.all(np.isclose(poly, corner), axis=1))


def test_inside_uses_nonzero_winding():
    item = square(0, 0, 2, 2)
    pts = np.array([[1, 1], [3, 1], [-0.5, 0.5]])
    assert inside(item, pts).tolist() == [True, False, False]


def test_inside_stroke_counts_pen_radius():
    pen = []
    for k in range(8):  # circle of diameter 1
        t = k * np.pi / 4
        p = (0.5 * np.cos(t), 0.5 * np.sin(t))
        pen.append((p, p, p))
    line = Item("stroke", +1, False, [((0, 0),) * 3, ((4, 0),) * 3], pen)
    pts = np.array([[2, 0.4], [2, 0.6], [4.3, 0]])
    assert inside(line, pts).tolist() == [True, False, True]


def test_negative_hole_inside_one_piece():
    items = [square(0, 0, 10, 10), square(4, 4, 6, 6, sign=-1)]
    assert classify_negative(items, 1) == ("hole", 1)


def test_negative_trimming_one_piece():
    items = [square(0, 0, 10, 10), square(8, 4, 12, 6, sign=-1)]
    assert classify_negative(items, 1) == ("trim", 1)


def test_negative_across_two_pieces():
    items = [square(0, 0, 5, 10), square(5, 0, 10, 10), square(4, 4, 6, 6, sign=-1)]
    assert classify_negative(items, 2) == ("multi", 2)


def test_negative_that_erases_nothing():
    items = [square(0, 0, 5, 5), square(7, 7, 8, 8, sign=-1)]
    assert classify_negative(items, 1) == ("none", 0)


def test_later_ink_is_not_counted():
    items = [square(4, 4, 6, 6, sign=-1), square(0, 0, 10, 10)]
    assert classify_negative(items, 0) == ("none", 0)
