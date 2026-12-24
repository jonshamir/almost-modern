"""Rasterise logged MetaPost geometry, with METAFONT's paint semantics.

Geometry is in font units (UPM per design size). A `Box` is (x0, y0, x1, y1)
in whole pixels at `res` pixels per unit; bitmaps have rows top to bottom, so
pixel [j, i] is centred at ((x0 + i + .5) / res, (y1 - j - .5) / res).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tools.mfrun.analysis import _dist_to_polyline, flatten, pen_radius
from tools.mfrun.spy import Char, Item

UPM = 2000
# chords per cubic when a logged path is rasterised. At 16 the sagitta on CM's
# long curves reached ~2 units, the whole tight tolerance (Ruling 20)
FLATTEN_STEPS = 64

Box = tuple[int, int, int, int]

# negative paint that lowers the pixel count by one; `erase` instead culls
SUBTRACT_OPS = {"unfill", "undraw", "unfilldraw", "undrawdot"}
NEG_OPS = SUBTRACT_OPS | {"erase"}
POS_OPS = {"fill", "filldraw", "draw", "penstroke", "drawdot", "cutdraw", "also"}


def units_per_px(ch: Char) -> float:
    """Font units per logged MetaPost pixel."""
    return UPM / ch.px_per_em


def item_polyline(it: Item, ch: Char) -> np.ndarray:
    """The item's flattened path, FLATTEN_STEPS chords per cubic, in units."""
    return flatten(it.knots, it.cyclic, FLATTEN_STEPS) * units_per_px(ch)


def winding(polys: list[np.ndarray], res: float, box: Box) -> np.ndarray:
    """Winding number at each pixel centre; every polygon is closed."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    # steps[j, i]: change of the winding number on entering column i of row j
    steps = np.zeros((height, width + 1), dtype=int)
    if polys:
        a = np.vstack(polys) * res
        b = np.vstack([np.roll(p, -1, axis=0) for p in polys]) * res
        ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
        # an edge crosses the row lines y with min(ay, by) <= y < max(ay, by)
        first = np.floor(y1 - 0.5 - np.maximum(ay, by)).astype(int) + 1
        last = np.floor(y1 - 0.5 - np.minimum(ay, by)).astype(int)
        first = np.clip(first, 0, height)
        count = np.maximum(np.clip(last, -1, height - 1) - first + 1, 0)
        edge = np.repeat(np.arange(len(a)), count)
        row = first[edge] + np.arange(len(edge)) - (np.cumsum(count) - count)[edge]
        t = (y1 - row - 0.5 - ay[edge]) / (by[edge] - ay[edge])
        cross = ax[edge] + t * (bx[edge] - ax[edge])
        # a crossing counts for the pixel centres left of it
        col = np.clip(np.ceil(cross - x0 - 0.5), 0, width).astype(int)
        sign = np.where(by[edge] > ay[edge], 1, -1)
        np.add.at(steps, (row, 0), sign)
        np.add.at(steps, (row, col), -sign)
    return np.cumsum(steps, axis=1)[:, :width]


def pen_cover(
    poly: np.ndarray, closed: bool, r: float, res: float, box: Box
) -> np.ndarray:
    """Pixels whose centre lies within r units of the polyline."""
    x0, y0, x1, y1 = box
    cover = np.zeros((y1 - y0, x1 - x0), dtype=bool)
    if len(poly) == 1:
        segments = [(poly[0], poly[0])]
    else:
        ends = np.roll(poly, -1, axis=0)
        segments = list(zip(poly, ends))[: len(poly) if closed else -1]
    grow = r + 1 / res
    for a, b in segments:
        lo = (np.minimum(a, b) - grow) * res
        hi = (np.maximum(a, b) + grow) * res
        i0 = max(int(np.floor(lo[0])) - x0, 0)
        i1 = min(int(np.ceil(hi[0])) - x0, x1 - x0)
        j0 = max(y1 - int(np.ceil(hi[1])), 0)
        j1 = min(y1 - int(np.floor(lo[1])), y1 - y0)
        if i0 >= i1 or j0 >= j1:
            continue
        xs = (x0 + np.arange(i0, i1) + 0.5) / res
        ys = (y1 - np.arange(j0, j1) - 0.5) / res
        gx, gy = np.meshgrid(xs, ys)
        pts = np.column_stack([gx.ravel(), gy.ravel()])
        near = _dist_to_polyline(np.array([a, b]), pts, closed=False) <= r
        cover[j0:j1, i0:i1] |= near.reshape(gx.shape)
    return cover


def item_cover(it: Item, ch: Char, res: float, box: Box) -> np.ndarray:
    """Pixels the item paints: its filled region, plus its pen."""
    cover = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=bool)
    if not it.knots:
        return cover
    poly = item_polyline(it, ch)
    if it.kind == "fill" and len(poly) > 2:
        cover |= winding([poly], res, box) != 0
    r = pen_radius(it) * units_per_px(ch)
    if r > 0:
        cover |= pen_cover(poly, it.cyclic, r, res, box)
    return cover


def glyph_box(ch: Char, res: float, margin: int = 2) -> Box:
    """Pixel box around everything the character paints, plus `margin` pixels."""
    boxes = []
    for it in ch.items:
        if it.knots:
            x0, y0, x1, y1 = it.bbox()
            r = pen_radius(it)
            boxes.append((x0 - r, y0 - r, x1 + r, y1 + r))
    if not boxes:
        return (-margin, -margin, margin, margin)
    b = np.array(boxes) * units_per_px(ch) * res
    lo = np.floor(b[:, :2].min(axis=0)).astype(int) - margin
    hi = np.ceil(b[:, 2:].max(axis=0)).astype(int) + margin
    return (int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1]))


@dataclass
class Painted:
    ink: np.ndarray  # bool
    # for each negative item (by ordinal), the ink it took away for good
    removed: dict[int, np.ndarray]


def paint(ch: Char, res: float, box: Box) -> Painted:
    """Replay the items in paint order on a METAFONT-style count per pixel.

    Ink is a positive count. `unfill` and `undraw` lower the count by one;
    `erase` (also assumed for a negative item with no op) culls to 0/1 and
    then clears what it covers.
    """
    counts = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=int)
    negatives = []  # (key, ink the item covered just before it was painted)
    for index, it in enumerate(ch.items):
        op = it.op or ("erase" if it.sign < 0 else "")
        if op and op not in NEG_OPS | POS_OPS:
            raise ValueError(f"unknown paint op: {op!r}")
        cover = item_cover(it, ch, res, box)
        if op in NEG_OPS:
            key = it.ordinal if it.ordinal >= 0 else index
            negatives.append((key, cover & (counts > 0)))
        if op == "erase":
            counts = (counts >= 1).astype(int)
            counts[cover] = 0
        elif op in SUBTRACT_OPS:
            counts[cover] -= 1
        else:
            counts[cover] += 1
    ink = counts > 0
    return Painted(ink, {key: covered & ~ink for key, covered in negatives})
