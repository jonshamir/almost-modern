"""Outlines as pieces of elements, each element a fixed number of cubics.

The structure (pieces, contours, element kinds, the source segment or knot
each element follows, and cubic counts) is what signature() reports; font
masters must agree on it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from tools.geom.bezier import Segs, flatten


@dataclass
class Element:
    kind: str  # "seg" | "join" | "cap" | "cut"
    src: int  # source segment or knot index; -1 for cuts
    segs: Segs
    line: bool = False  # one straight cubic, written as a line (tools/geom/plan.py)


@dataclass
class Contour:
    elements: list[Element]
    reversed: bool = False  # turned round from the source's direction

    def segs(self) -> Segs:
        return np.concatenate([e.segs for e in self.elements])

    def area(self) -> float:
        """Signed area, positive when counter-clockwise."""
        x, y = flatten(self.segs()).T
        return float(x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2

    def source_order(self) -> list[Element]:
        """The elements in the source's direction: as travelled, or, on a
        turned contour, turned back (element 0 first, the rest backwards)."""
        if self.reversed:
            return self.elements[:1] + self.elements[:0:-1]
        return list(self.elements)

    def turned(self) -> Contour:
        """The same closed curve travelled the other way, from the same element.

        Element 0 stays first and the rest run backwards, so position i is no
        longer source element i; `reversed` flips.
        """
        order = self.elements[:1] + self.elements[:0:-1]
        return Contour(
            [Element(e.kind, e.src, e.segs[::-1, ::-1].copy(), e.line) for e in order],
            reversed=not self.reversed,
        )


@dataclass
class Piece:
    ordinal: float  # paint order: a logged ordinal, or between two (engine.py)
    op: str
    contours: list[Contour]


@dataclass
class Outline:
    code: int
    name: str
    advance: float  # font units: the TFM width (engine.build_outline)
    pieces: list[Piece]
    # negative paint left unapplied: (negative ordinal, piece ordinal, reason)
    unresolved: list[tuple[int, int, str]] = field(default_factory=list)
    # filldraws given crossing strokes: (filldraw ordinal, segment indices)
    crossing_strokes: list[tuple[int, list[int]]] = field(default_factory=list)

    def signature(self) -> tuple:
        """Per piece, (ordinal, per contour (kind, src, cubic count) of every
        element).

        The elements are read in the source's direction (a turned contour is
        turned back first), so the signature does not depend on the direction
        of the source path, and `src` says which source segment or knot each
        element follows: a cut that keeps a different run of elements changes
        it even when the kinds and counts stay the same.
        """
        return tuple(
            (
                p.ordinal,
                tuple(
                    tuple((e.kind, e.src, len(e.segs)) for e in c.source_order())
                    for c in p.contours
                ),
            )
            for p in self.pieces
        )

    def polygons(self, steps: int = 64) -> list[np.ndarray]:
        """One closed polyline per contour, `steps` chords per cubic (as the
        rasterised reference: tools.check.raster.FLATTEN_STEPS)."""
        return [flatten(c.segs(), steps) for p in self.pieces for c in p.contours]
