"""Geometric test helpers."""

from __future__ import annotations

import numpy as np

from tools.check.raster import NEG_OPS
from tools.mfrun.spy import Char, Item


def square_item(x0: float, y0: float, x1: float, op: str, y1: float = 10) -> Item:
    """A counter-clockwise rectangle with straight cubic sides."""
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def third(p, q):
        return (p[0] + (q[0] - p[0]) / 3, p[1] + (q[1] - p[1]) / 3)

    knots = [
        (p, third(p, corners[i - 1]), third(p, corners[(i + 1) % 4]))
        for i, p in enumerate(corners)
    ]
    sign = -1 if op in NEG_OPS else 1
    return Item(kind="fill", sign=sign, cyclic=True, knots=knots, op=op)


def char_of(items: list[Item]) -> Char:
    """A character in which one logged pixel is one font unit."""
    for i, it in enumerate(items):
        it.ordinal = i
    return Char(
        code=0, wd=0, ht=0, dp=0, ic=0, w=0,
        pt=200.0, design_size=10.0, items=items,
    )  # fmt: skip


def line(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    """A straight cubic (4, 2) with its controls at thirds."""
    p, q = np.array([x0, y0], float), np.array([x1, y1], float)
    return np.array([p, p + (q - p) / 3, p + 2 * (q - p) / 3, q])


def quarter_circle(r: float) -> np.ndarray:
    """The standard cubic for a quarter circle, clockwise from (0, r) to (r, 0)."""
    k = 4 / 3 * np.tan(np.pi / 8) * r
    return np.array([(0, r), (k, r), (r, k), (r, 0)], float)
