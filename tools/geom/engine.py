"""Outline assembly: from a logged character to pieces in font units.

One piece per logged positive paint item, in paint order, its origin at the
reference point. Positive pieces are counter-clockwise, so that overlapping
pieces add under non-zero winding. Turning a contour round leaves its first
element first, so signature() does not depend on the direction of the source
path.

Each negative item is then applied, in paint order, to every earlier piece it
overlaps: as a hole in a piece that contains it, else as a cut. An unfill
inside one piece that overlaps others is left unresolved ("unfill-multi"): it
subtracts one, so ink would remain where pieces overlap. (A ∪ B) − N =
(A − N) ∪ (B − N) for pieces painted before N; pieces painted after it are left
alone. Cuts that fail are listed in Outline.unresolved and leave their piece
uncut. Dish serifs are not yet applied.
"""

from __future__ import annotations

from dataclasses import dataclass

from tools.check.raster import NEG_OPS, SUBTRACT_OPS, units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.negative import CutError, add_hole, cut_piece, looks_like_dish, overlap
from tools.geom.outline import Outline, Piece
from tools.geom.stroke import draw_piece, fill_piece, filldraw_piece
from tools.mfrun.spy import Char, Item

FILL_OPS = {"fill", "penstroke", "drawdot", "also"}


@dataclass
class EngineConfig:
    k: int = 2  # offset cubics per source segment
    m: int = 2  # arc cubics per join or cap
    n_cut: int = 2
    n_dish: int = 4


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


def _apply_negative(
    item: Item,
    pieces: list[Piece],
    scale: float,
    cfg: EngineConfig,
    unresolved: list[tuple[int, int, str]],
) -> None:
    if item.kind != "fill" or not item.cyclic or item.pen_shape()[0] != "null":
        raise NotImplementedError(f"negative stroke: {item.op!r}")
    segs = knots_to_segs(item.knots, True, scale)
    if looks_like_dish(segs):
        return  # Task 8
    # ordinals are the paint order (Ruling 5); an item logged without one (-1)
    # falls back to log order: every piece built so far came before it
    earlier = [p for p in pieces if item.ordinal < 0 or p.ordinal < item.ordinal]
    touched = []
    for p in earlier:
        overlaps, contained = overlap(p, segs)
        if overlaps:
            touched.append((p, contained))
    holes = [p for p, contained in touched if contained]
    if holes and len(touched) > 1 and item.op in SUBTRACT_OPS:
        # unfill subtracts one: where pieces overlap, ink would remain
        unresolved += [(item.ordinal, p.ordinal, "unfill-multi") for p in holes]
        return
    for p, contained in touched:
        if contained:  # erase clears all ink under it: a hole here, cuts elsewhere
            add_hole(p, segs)
            continue
        try:
            p.contours = cut_piece(p, segs, cfg.n_cut)
        except CutError as e:
            unresolved.append((item.ordinal, p.ordinal, str(e)))


def build_outline(ch: Char, cfg: EngineConfig = EngineConfig()) -> Outline:
    scale = units_per_px(ch)
    pieces: list[Piece] = []
    unresolved: list[tuple[int, int, str]] = []
    for item in ch.items:
        if item.sign < 0 or item.op in NEG_OPS:
            _apply_negative(item, pieces, scale, cfg, unresolved)
            continue
        piece = _piece(item, scale, cfg)
        # draw_piece's contour is counter-clockwise by construction (its area is
        # 2rL + pi r^2); at r = 0 the sign of its area is only noise
        if item.op != "draw":
            piece.contours = [c.turned() if c.area() < 0 else c for c in piece.contours]
        pieces.append(piece)
    return Outline(ch.code, ch.name, ch.w * scale, pieces, unresolved)
