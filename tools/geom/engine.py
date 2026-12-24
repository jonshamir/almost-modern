"""Outline assembly: from a logged character to pieces in font units.

One piece per logged positive paint item, in paint order, its origin at the
reference point. The advance is the character's TFM width (Ruling 28). Positive pieces are counter-clockwise, so that overlapping
pieces add under non-zero winding. Turning a contour round leaves its first
element first, so signature() does not depend on the direction of the source
path.

Each negative item is then applied, in paint order, to every earlier piece it
overlaps: as a hole in a piece that contains it, else as a cut. An unfill
inside one piece that overlaps others is left unresolved ("unfill-multi"): it
subtracts one, so ink would remain where pieces overlap. (A ∪ B) − N =
(A − N) ∪ (B − N) for pieces painted before N; pieces painted after it are left
alone. A negative is taken as contained in a piece only if it crosses none of
the piece's contours, since overlap()'s grid can miss a sliver past an edge.

A dish serif's lens (dish.as_dish) cuts each earlier piece it overlaps along
its curve (dish.dish_cut, n_dish cubics). Where that fails, the lens is applied
as an ordinary cut and (neg, piece, "dish→cut") is listed in
Outline.unresolved. Cuts that fail are listed there too, with their reason, and
leave their piece uncut.

A filldraw whose path crosses itself has lobes that run against the path's
overall direction, where its outward offset falls inside the ink (Q's tail).
Right after its piece comes one draw piece per segment in a crossing: the pen
stroke of that segment alone, which lies inside the filldraw's ink and covers
what the offset misses. Its ordinal is the filldraw's plus (segment index + 1)
/ CROSSING_SLOTS: between the filldraw's and the next logged item's, so
negatives painted later apply to it too, and never a logged ordinal.
Outline.crossing_strokes lists them as (filldraw ordinal, segment indices).
"""

from __future__ import annotations

from dataclasses import dataclass

from tools.check.raster import NEG_OPS, SUBTRACT_OPS, UPM, units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.dish import Lens, as_dish, dish_cut
from tools.geom.negative import CutError, add_hole, crossings, cut_piece, overlap
from tools.geom.outline import Contour, Outline, Piece
from tools.geom.stroke import crossing_segments, draw_piece, fill_piece, filldraw_piece
from tools.mfrun.spy import Char, Item

FILL_OPS = {"fill", "penstroke", "drawdot", "also"}
CROSSING_SLOTS = 1000  # more than any path's segment count


@dataclass
class EngineConfig:
    # k and m: the fewest points meeting the tight tolerance in every glyph
    # of the Phase 1 scope at cmr10, cmb10, cmr5 and cmr17 (Task 11 sweep,
    # notes/phase1-data.md); k = 2 leaves cmb10's 6 and 9 at 2.5 units
    k: int = 3  # offset cubics per source segment
    m: int = 1  # arc cubics per join or cap
    n_cut: int = 2
    n_dish: int = 4


def _pieces(
    item: Item, scale: float, cfg: EngineConfig
) -> tuple[list[Piece], list[int]]:
    """The pieces of a positive item, contours in the source's direction, and
    the segments given crossing strokes (filldraw only)."""
    segs = knots_to_segs(item.knots, item.cyclic, scale)
    shape, major, _, _ = item.pen_shape()
    if shape == "polygon":
        raise NotImplementedError("polygonal pen")
    r = major / 2 * scale  # 0 for a null pen
    if item.op in FILL_OPS:
        return [fill_piece(segs, item.ordinal, item.op)], []
    if item.op == "filldraw":
        pieces = [filldraw_piece(segs, r, cfg.k, cfg.m, item.ordinal, item.op)]
        crossing = crossing_segments(segs) if r > 0 else []
        if len(segs) >= CROSSING_SLOTS:
            raise NotImplementedError("a path with CROSSING_SLOTS segments or more")
        for i in crossing:
            ordinal = item.ordinal + (i + 1) / CROSSING_SLOTS
            pieces.append(draw_piece(segs[i : i + 1], r, cfg.k, cfg.m, ordinal, "draw"))
        return pieces, crossing
    if item.op == "draw":
        piece = draw_piece(
            segs, r, cfg.k, cfg.m, item.ordinal, item.op, cyclic=item.cyclic
        )
        return [piece], []
    raise NotImplementedError(f"paint op {item.op!r}")


def _dish_cut(piece: Piece, lens: Lens, n: int) -> list[Contour]:
    if len(piece.contours) != 1:
        raise CutError("a dish over a piece with holes")
    return [dish_cut(piece.contours[0], lens, n)]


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
    lens = as_dish(segs)
    # ordinals are the paint order (Ruling 5); an item not from the log
    # (ordinal -1) falls back to log order: every piece built so far came first
    earlier = [p for p in pieces if item.ordinal < 0 or p.ordinal < item.ordinal]
    touched = []
    for p in earlier:
        overlaps, contained = overlap(p, segs)
        if contained and any(crossings(c, segs) for c in p.contours):
            contained = False  # the grid missed a sliver past the piece's edge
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
        if lens is not None:
            try:
                p.contours = _dish_cut(p, lens, cfg.n_dish)
                continue
            except CutError:
                unresolved.append((item.ordinal, p.ordinal, "dish→cut"))
        try:
            p.contours = cut_piece(p, segs, cfg.n_cut)
        except CutError as e:
            unresolved.append((item.ordinal, p.ordinal, str(e)))


def build_outline(ch: Char, cfg: EngineConfig = EngineConfig()) -> Outline:
    scale = units_per_px(ch)
    pieces: list[Piece] = []
    unresolved: list[tuple[int, int, str]] = []
    crossing_strokes: list[tuple[int, list[int]]] = []
    for item in ch.items:
        if item.sign < 0 or item.op in NEG_OPS:
            _apply_negative(item, pieces, scale, cfg, unresolved)
            continue
        new, crossing = _pieces(item, scale, cfg)
        if crossing:
            crossing_strokes.append((item.ordinal, crossing))
        for piece in new:
            # draw_piece's contour is counter-clockwise by construction (its
            # area is 2rL + pi r^2); at r = 0 the sign of its area is only noise
            if piece.op != "draw":
                piece.contours = [
                    c.turned() if c.area() < 0 else c for c in piece.contours
                ]
            pieces.append(piece)
    # the advance is the TFM width (charwd), not the drawn w: change_width
    # (cmbase.mf:502) narrows w by a MetaPost pixel in i, l and dotless i
    advance = ch.wd / ch.design_size * UPM
    return Outline(ch.code, ch.name, advance, pieces, unresolved, crossing_strokes)
