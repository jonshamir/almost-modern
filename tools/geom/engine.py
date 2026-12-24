"""Outline assembly: from a logged character to pieces in font units.

One piece per logged paint item, in paint order, its origin at the reference
point. Positive pieces are counter-clockwise, so that overlapping pieces add
under non-zero winding. Turning a contour round leaves its first element first,
so signature() does not depend on the direction of the source path.
"""

from __future__ import annotations

from dataclasses import dataclass

from tools.check.raster import NEG_OPS, units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.geom.stroke import draw_piece, fill_piece, filldraw_piece
from tools.mfrun.spy import Char, Item

FILL_OPS = {"fill", "penstroke", "drawdot", "also"}


@dataclass
class EngineConfig:
    k: int = 2  # offset cubics per source segment
    m: int = 2  # arc cubics per join or cap
    n_cut: int = 2
    n_dish: int = 4


def _reversed(c: Contour) -> Contour:
    """The same closed curve travelled the other way, from the same element."""
    order = c.elements[:1] + c.elements[:0:-1]
    return Contour(
        [Element(e.kind, e.src, e.segs[::-1, ::-1].copy()) for e in order],
        reversed=True,
    )


def _piece(item: Item, scale: float, cfg: EngineConfig) -> Piece:
    """The piece of a positive item, contours in the source's direction."""
    segs = knots_to_segs(item.knots, item.cyclic, scale)
    shape, major, _, _ = item.pen_shape()
    if shape == "polygon":
        raise NotImplementedError("polygonal pen")
    r = major / 2 * scale  # 0 for a null pen
    if item.op in FILL_OPS:
        return fill_piece(segs, item.ordinal, item.op)
    if item.op == "filldraw":
        return filldraw_piece(segs, r, cfg.k, cfg.m, item.ordinal, item.op)
    if item.op == "draw":
        return draw_piece(
            segs, r, cfg.k, cfg.m, item.ordinal, item.op, cyclic=item.cyclic
        )
    raise NotImplementedError(f"paint op {item.op!r}")


def build_outline(ch: Char, cfg: EngineConfig = EngineConfig()) -> Outline:
    scale = units_per_px(ch)
    pieces = []
    for item in ch.items:
        if item.sign < 0 or item.op in NEG_OPS:
            raise NotImplementedError(f"negative paint: {item.op!r}")
        piece = _piece(item, scale, cfg)
        # draw_piece's contour is counter-clockwise by construction (its area is
        # 2rL + pi r^2); at r = 0 the sign of its area is only noise
        if item.op != "draw":
            piece.contours = [
                _reversed(c) if c.area() < 0 else c for c in piece.contours
            ]
        pieces.append(piece)
    return Outline(ch.code, ch.name, ch.w * scale, pieces)
