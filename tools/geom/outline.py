"""Outlines as pieces of elements, each element a fixed number of cubics.

The structure (pieces, contours, element kinds and cubic counts) is what
signature() reports; font masters must agree on it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tools.geom.bezier import Segs, flatten


@dataclass
class Element:
    kind: str  # "seg" | "join" | "cap" | "cut"
    src: int  # source segment or knot index; -1 for cuts
    segs: Segs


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


@dataclass
class Piece:
    ordinal: int
    op: str
    contours: list[Contour]


@dataclass
class Outline:
    code: int
    name: str
    advance: float  # font units
    pieces: list[Piece]

    def signature(self) -> tuple:
        return tuple(
            (
                p.ordinal,
                tuple(
                    tuple((e.kind, len(e.segs)) for e in c.elements) for c in p.contours
                ),
            )
            for p in self.pieces
        )

    def polygons(self, steps: int = 16) -> list[np.ndarray]:
        """One closed polyline per contour."""
        return [flatten(c.segs(), steps) for p in self.pieces for c in p.contours]
