"""Parser for the .spy geometry logs written by sources/overlay/almspy.mp."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

Point = tuple[float, float]
Knot = tuple[Point, Point, Point]  # point, precontrol, postcontrol


@dataclass
class Item:
    kind: str  # fill | stroke | other
    sign: int  # +1 ink, -1 background colour (unfill, erase, undraw)
    cyclic: bool
    knots: list[Knot] = field(default_factory=list)
    pen: list[Knot] = field(default_factory=list)
    op: str = ""  # the paint macro that added it (almspy.mp), "" if not logged
    ordinal: int = -1  # its index in the character's picture, -1 if not logged

    def bbox(self) -> tuple[float, float, float, float]:
        """Box around all points and control points (contains the curve)."""
        pts = [p for k in self.knots for p in k]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def pen_shape(self) -> tuple[str, float, float, float]:
        return classify_pen(self.pen)


@dataclass
class Char:
    code: int
    wd: float  # sharp values, in points
    ht: float
    dp: float
    ic: float
    w: float  # advance in pixels
    pt: float = 1.0  # pixels per point (fixed by mfplain, not by the mode)
    design_size: float = 10.0  # points
    name: str = ""  # from cmchar, empty if the program gave none
    items: list[Item] = field(default_factory=list)
    culls: int = 0

    @property
    def px_per_em(self) -> float:
        return self.pt * self.design_size


def parse_spy(text: str) -> list[Char]:
    chars: list[Char] = []
    target: list[Knot] | None = None
    for line in text.splitlines():
        tag, *rest = line.split()
        if tag == "CHAR":
            code, *vals = rest
            chars.append(Char(int(float(code)), *map(float, vals)))
        elif tag == "NAME":
            chars[-1].name = line[5:]
        elif tag == "ITEM":
            kind, sign, cyclic, _length, op, ordinal = rest
            sgn = +1 if sign == "+" else -1
            item = Item(kind, sgn, cyclic == "1", op=op, ordinal=int(ordinal))
            chars[-1].items.append(item)
            target = item.knots
        elif tag == "PEN":
            target = chars[-1].items[-1].pen
        elif tag == "K":
            v = list(map(float, rest))
            target.append(((v[0], v[1]), (v[2], v[3]), (v[4], v[5])))
        elif tag == "CULL":
            chars[-1].culls += 1
        elif tag == "END":
            target = None
        else:
            raise ValueError(f"unknown spy record: {line!r}")
    return chars


def classify_pen(knots: list[Knot]) -> tuple[str, float, float, float]:
    """(kind, major, minor, angle) of a pen from its makepath knots.

    MetaPost's makepath of a pencircle transformed by T is T applied to the
    eight points at 45 degree steps on a circle of diameter 1, so knots 0 and
    2 give T's columns. major/minor are the full axis lengths; angle is the
    major axis direction in degrees, in [0, 180).
    """
    pts = np.array([k[0] for k in knots], dtype=float)
    if not pts.size or np.allclose(pts, 0):
        return ("null", 0.0, 0.0, 0.0)
    if len(knots) != 8:
        return ("polygon", 0.0, 0.0, 0.0)
    m = np.column_stack([2 * pts[0], 2 * pts[2]])
    u, s, _ = np.linalg.svd(m)
    angle = float(np.degrees(np.arctan2(u[1, 0], u[0, 0]))) % 180.0
    if np.isclose(s[0], s[1], rtol=1e-6):
        angle = 0.0
    return ("ellipse", float(s[0]), float(s[1]), angle)
