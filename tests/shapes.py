"""Geometric test helpers."""

from __future__ import annotations

import dataclasses

import numpy as np

from tools.check.raster import NEG_OPS
from tools.geom.engine import build_outline
from tools.geom.outline import Outline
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


def line_segs(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    """One open straight segment, (1, 4, 2)."""
    return line(x0, y0, x1, y1)[None]


def polygon_segs(corners: list[tuple[float, float]]) -> np.ndarray:
    """A closed path of straight cubics through the corners."""
    ends = corners[1:] + corners[:1]
    return np.array([line(*p, *q) for p, q in zip(corners, ends)])


def square_segs(
    size: float,
    with_zero_length_at: int | None = None,
    at: tuple[float, float] = (0, 0),
) -> np.ndarray:
    """A counter-clockwise square with its lower left corner `at`; optionally a
    zero-length segment inserted at knot `with_zero_length_at`."""
    x, y = at
    corners = [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]
    if with_zero_length_at is not None:
        corners.insert(with_zero_length_at, corners[with_zero_length_at])
    return polygon_segs(corners)


def l_shape_segs() -> np.ndarray:
    """A counter-clockwise L inside 0..100; its only concave knot is index 3."""
    return polygon_segs(
        [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)]
    )


def sig(piece) -> list[tuple[tuple[str, int], ...]]:
    """(kind, cubic count) of every element, one tuple per contour."""
    return [tuple((e.kind, len(e.segs)) for e in c.elements) for c in piece.contours]


def rect_segs(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    """A counter-clockwise rectangle of straight cubics, from (x0, y0)."""
    return polygon_segs([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def dish_curve(
    xa: float, xb: float, depth: float, chord_y: float = 0.0, below: bool = True
) -> np.ndarray:
    """A dish serif's curve as CM draws it: 2 cubics from (xa, chord_y) to
    (xb, chord_y), symmetric, reaching chord_y ± depth at the middle with a
    horizontal tangent there (+ when `below`: a bottom serif's curve lies
    above its chord)."""
    mid, third = (xa + xb) / 2, (xb - xa) / 6
    top = chord_y + (depth if below else -depth)
    lift = chord_y + 2 / 3 * (top - chord_y)
    return np.array(
        [
            [(xa, chord_y), (xa + third, lift), (mid - third, top), (mid, top)],
            [(mid, top), (mid + third, top), (xb - third, lift), (xb, chord_y)],
        ],
        float,
    )


def lens_area_between(lens, x0: float, x1: float, samples: int = 20001) -> float:
    """The area between a lens's curve and its chord over x0..x1."""
    t = np.linspace(0, 1, 4001)[:, None]
    pts = np.vstack(
        [
            ((1 - t) ** 3) * s[0] + 3 * t * (1 - t) ** 2 * s[1]
            + 3 * t**2 * (1 - t) * s[2] + t**3 * s[3]
            for s in lens.curve
        ]
    )
    order = np.argsort(pts[:, 0])
    xs = np.linspace(x0, x1, samples)
    ys = np.interp(xs, pts[order, 0], pts[order, 1])
    return float(np.trapezoid(np.abs(ys - lens.chord_y), xs))


def outline_without_negatives(ch: Char) -> Outline:
    """The engine's outline of `ch` with its negative paint dropped: the
    anti-goal case, small distances and the feature gone."""
    keep = [i for i in ch.items if i.sign > 0 and i.op not in NEG_OPS]
    return build_outline(dataclasses.replace(ch, items=keep))


def squares_font(tmp_path, locs, sizes, glyphs=12):
    """A designspace of square glyphs, one master per location, compiled
    without paint (NO_PAINT: synthetic glyphs have none, so rounding is held
    to their own outlines only)."""
    import ufoLib2

    from tools.build.variable import NO_PAINT, compile_designspace, designspace
    from tools.space.masters import Master

    sources = []
    for i, (loc, (w, h)) in enumerate(zip(locs, sizes)):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        for k in range(glyphs):
            g = font.newGlyph(f"g{k}")
            g.width = 300
            pen = g.getPen()
            x0, top, right = k * 0.37 * (i + 1), h + k, w + 3 * k + k * 0.37 * (i + 1)
            pen.moveTo((x0, 0))
            for p in ((x0, top), (right, top), (right, 0)):
                pen.lineTo(p)
            pen.closePath()
        path = tmp_path / f"m{i}.ufo"
        font.save(path)
        sources.append((Master(loc, {}, {}), path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    ttf = tmp_path / "t.ttf"
    compile_designspace(ds, ttf, tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    return ttf, ds
