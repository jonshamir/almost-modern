"""Geometry helpers for the Phase 0 spike: where does negative paint land?

Approximate by design: curves are flattened, elliptical pens are treated as
circles of their major axis, and regions are compared by sampling. Good
enough to sort negative paint into cases; Phase 1 does the real booleans.
"""

from __future__ import annotations

import numpy as np

from tools.mfrun.spy import Item, Knot

GRID = 64  # samples per side of a negative item's bounding box


def flatten(knots: list[Knot], cyclic: bool, steps: int = 16) -> np.ndarray:
    """Polyline through a MetaPost path: `steps` points per cubic segment."""
    n = len(knots)
    if n == 1:
        return np.array([knots[0][0]], dtype=float)
    segs = n if cyclic else n - 1
    t = np.linspace(0, 1, steps, endpoint=False)[:, None]
    out = []
    for k in range(segs):
        p0, p1 = np.array(knots[k][0]), np.array(knots[k][2])
        p2, p3 = np.array(knots[(k + 1) % n][1]), np.array(knots[(k + 1) % n][0])
        out.append(
            (1 - t) ** 3 * p0
            + 3 * (1 - t) ** 2 * t * p1
            + 3 * (1 - t) * t**2 * p2
            + t**3 * p3
        )
    if not cyclic:
        out.append(np.array([knots[-1][0]], dtype=float))
    return np.vstack(out)


def pen_radius(item: Item) -> float:
    kind, major, _minor, _angle = item.pen_shape()
    return major / 2 if kind == "ellipse" else 0.0


def _winding(poly: np.ndarray, pts: np.ndarray) -> np.ndarray:
    a = poly
    b = np.roll(poly, -1, axis=0)
    px, py = pts[:, 0][:, None], pts[:, 1][:, None]
    ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
    cross = (bx - ax) * (py - ay) - (px - ax) * (by - ay)
    up = (ay <= py) & (by > py) & (cross > 0)
    down = (ay > py) & (by <= py) & (cross < 0)
    return up.sum(axis=1) - down.sum(axis=1)


def _dist_to_polyline(poly: np.ndarray, pts: np.ndarray, closed: bool) -> np.ndarray:
    if len(poly) == 1:
        return np.linalg.norm(pts - poly[0], axis=1)
    a = poly if closed else poly[:-1]
    b = np.roll(poly, -1, axis=0) if closed else poly[1:]
    ab = b - a
    ap = pts[:, None, :] - a[None, :, :]
    denom = np.maximum((ab**2).sum(axis=1), 1e-12)
    t = np.clip((ap * ab[None]).sum(axis=2) / denom, 0, 1)
    nearest = a[None] + t[..., None] * ab[None]
    return np.linalg.norm(pts[:, None, :] - nearest, axis=2).min(axis=1)


def inside(item: Item, pts: np.ndarray) -> np.ndarray:
    """Which points the item paints (fill: nonzero winding, plus pen)."""
    poly = flatten(item.knots, item.cyclic)
    r = pen_radius(item)
    hit = np.zeros(len(pts), dtype=bool)
    if item.kind == "fill" and len(poly) > 2:
        hit |= _winding(poly, pts) != 0
    if r > 0:
        hit |= _dist_to_polyline(poly, pts, item.cyclic) <= r
    return hit


def classify_negative(items: list[Item], idx: int) -> tuple[str, int]:
    """Sort negative item `idx` by the ink painted before it.

    none:  erases no earlier ink
    hole:  lies wholly inside one earlier piece (a reversed contour will do)
    trim:  cuts the edge of one earlier piece (needs a boolean on that piece)
    multi: touches two or more earlier pieces (needs a boolean on their union)
    """
    neg = items[idx]
    r = pen_radius(neg)
    x0, y0, x1, y1 = neg.bbox()
    xs = np.linspace(x0 - r, x1 + r, GRID)
    ys = np.linspace(y0 - r, y1 + r, GRID)
    grid = np.array(np.meshgrid(xs, ys)).reshape(2, -1).T
    samples = grid[inside(neg, grid)]
    if len(samples) == 0:
        return ("none", 0)
    touched = []
    for j in range(idx):
        if items[j].sign > 0:
            cov = inside(items[j], samples)
            if cov.any():
                touched.append(cov)
    if not touched:
        return ("none", 0)
    if len(touched) > 1:
        return ("multi", len(touched))
    return ("hole" if touched[0].all() else "trim", 1)
