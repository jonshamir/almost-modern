"""Outlines written as a UFO, one per font.

Pieces stay separate, overlapping contours: nothing is merged or removed.
Contours are turned to PostScript direction, a piece's first contour (its
outer one) counter-clockwise and the rest (its holes) clockwise, each from the
on-curve point it already started at. Every segment is a `curve`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import ufoLib2
from ufoLib2.objects import Contour, Point

from tools.build.glyphs import glyph_identity
from tools.check.raster import UPM
from tools.geom import outline
from tools.geom.outline import Outline

CLOSED = 1e-6  # units; how far apart consecutive cubics' ends may be


def _contour(source: outline.Contour, hole: bool, identifier: str) -> Contour:
    segs = source.segs()
    if np.abs(segs[:, 3] - np.roll(segs[:, 0], -1, axis=0)).max() > CLOSED:
        raise ValueError(f"contour {identifier} is open between two cubics")
    if (source.area() > 0) == hole:
        segs = segs[::-1, ::-1]  # backwards, from the same start point
    # a closed contour's last two off-curves lead back to its first point
    points = []
    for on, off1, off2, _ in segs.tolist():
        points += [Point(*on, type="curve"), Point(*off1), Point(*off2)]
    return Contour(points=points, identifier=identifier)


def _ordinal_id(ordinal: float) -> str:
    """A piece's ordinal as text: 3 for a logged one, 3.007 for one between."""
    return f"{ordinal:.3f}".rstrip("0").rstrip(".")


def write_ufo(font: str, outlines: list[Outline], path: Path, upm: int = UPM) -> None:
    """Write the outlines, all of them, as the UFO at `path` (replacing it).

    ValueError if two outlines share a glyph name.
    """
    ufo = ufoLib2.Font()
    ufo.info.unitsPerEm = upm
    ufo.info.familyName = "Almost Modern"
    ufo.info.styleName = font
    for o in outlines:
        name, code_point = glyph_identity(o.name)
        if name in ufo:
            raise ValueError(f"{font}: two characters for glyph {name!r}: {o.name!r}")
        glyph = ufo.newGlyph(name)
        glyph.width = round(o.advance)
        glyph.unicodes = [] if code_point is None else [code_point]
        glyph.contours = [
            _contour(c, j > 0, f"p{_ordinal_id(piece.ordinal)}c{j}")
            for piece in o.pieces
            for j, c in enumerate(piece.contours)
        ]
    ufo.save(path, overwrite=True)
