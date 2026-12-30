"""Outlines written as a UFO, one per font.

Pieces stay separate, overlapping contours: nothing is merged or removed.
Contours are written as the engine made them, in its direction and from its
start point. That direction is PostScript's, a piece's first contour (its
outer one) counter-clockwise and the rest (its holes) clockwise; write_ufo
checks it and raises if a contour runs the other way (Ruling 29). It never
turns a contour round itself: a contour of about zero area (a null-pen
stroke), whose area's sign is noise, would be turned by noise. Every segment
is a `curve`, except those of a straight element (`Element.line`), which are
`line`s: one per cubic, without the cubic's handles.

Outlines are in font units at UPM (tools.check.raster). For another `upm`
(the size report's 1000, a measurement only) coordinates and advances are
scaled by upm / UPM.

A glyph's other branch (a, 7) is written beside it as `<name>.alt`, with no
code point. The space and the no-break space (SPACES) are added, empty.

Vertical metrics are plain TeX's strut on a 10 pt body, 8.5 pt above the
baseline and 3.5 pt below (a 12 pt line, no line gap), the same at every
location, for hhea, OS/2's typo values (USE_TYPO_METRICS set) and its win
values. xHeight and capHeight are Knuth's x_height# and cap_height# at the
UFO's location.

Kerning (glyph-name pairs, in font units at UPM) is scaled the same way and
rounded; feature file text goes in as it is.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import ufoLib2
from ufoLib2.objects import Contour, Point

from tools.build.glyphs import SPACES, alternate_name, glyph_identity
from tools.check.raster import UPM
from tools.geom import outline
from tools.geom.outline import Outline
from tools.space.axes import Location, params_at

CLOSED = 1e-6  # units; how far apart consecutive cubics' ends may be
AREA_NOISE = 1.0  # square units; below it the sign of a contour's area is noise

# in units at UPM
SPACE_ADVANCE = 500  # 1/4 em
ASCENDER = 1700  # 8.5 pt at 10 pt
DESCENDER = -700  # -3.5 pt
USE_TYPO_METRICS = 7  # OS/2 fsSelection's bit


def _contour(source: outline.Contour, hole: bool, identifier: str, scale: float) -> Contour:
    segs = source.segs()
    if np.abs(segs[:, 3] - np.roll(segs[:, 0], -1, axis=0)).max() > CLOSED:
        raise ValueError(f"contour {identifier} is open between two cubics")
    area = source.area()
    if abs(area) > AREA_NOISE and (area > 0) == hole:
        want = "clockwise (a hole)" if hole else "counter-clockwise (outer)"
        raise ValueError(
            f"contour {identifier}: area {area:.2f}, not PostScript direction: "
            f"should run {want}"
        )
    straight = [getattr(e, "line", False) for e in source.elements for _ in e.segs]
    # a point's type is that of the segment ending on it, so the first point's
    # is the last segment's, whose off-curves (if it has any) close the list
    points = []
    for i, (on, off1, off2, _) in enumerate((segs * scale).tolist()):
        points.append(Point(*on, type="line" if straight[i - 1] else "curve"))
        if not straight[i]:
            points += [Point(*off1), Point(*off2)]
    return Contour(points=points, identifier=identifier)


def _ordinal_id(ordinal: float) -> str:
    """A piece's ordinal as text: 3 for a logged one, 3.007 for one between."""
    return f"{ordinal:.3f}".rstrip("0").rstrip(".")


def _write_glyph(
    ufo: ufoLib2.Font, name: str, code_point: int | None, o: Outline, scale: float
) -> None:
    glyph = ufo.newGlyph(name)
    glyph.width = round(o.advance * scale)
    glyph.unicodes = [] if code_point is None else [code_point]
    glyph.contours = [
        _contour(c, j > 0, f"p{_ordinal_id(piece.ordinal)}c{j}", scale)
        for piece in o.pieces
        for j, c in enumerate(piece.contours)
    ]


def _set_vertical_metrics(info, scale: float) -> None:
    up, down = round(ASCENDER * scale), round(DESCENDER * scale)
    info.openTypeHheaAscender = info.openTypeOS2TypoAscender = up
    info.openTypeHheaDescender = info.openTypeOS2TypoDescender = down
    info.openTypeHheaLineGap = info.openTypeOS2TypoLineGap = 0
    info.openTypeOS2WinAscent, info.openTypeOS2WinDescent = up, -down
    info.openTypeOS2Selection = [USE_TYPO_METRICS]


def write_ufo(
    font: str,
    outlines: list[Outline],
    path: Path,
    upm: int = UPM,
    alternates: dict[str, Outline] | None = None,
    loc: Location | None = None,
    kerning: dict[tuple[str, str], int] | None = None,
    features: str | None = None,
) -> None:
    """Write the outlines, all of them, as the UFO at `path` (replacing it).

    `alternates` maps a glyph name ("a", "seven") to the outline of its other
    branch, written as `<name>.alt` with no code point. `loc`: the font's
    location, for xHeight and capHeight (without it they are left unset).
    `kerning`: pairs of glyph names to kerns in units at UPM (scaled by
    upm / UPM and rounded). `features`: the UFO's feature file text.

    ValueError if two outlines share a glyph name.
    """
    ufo = ufoLib2.Font()
    ufo.info.unitsPerEm = upm
    ufo.info.familyName = "Computer Postmodern"
    ufo.info.styleName = font
    _set_vertical_metrics(ufo.info, upm / UPM)
    if loc is not None:
        sharp = params_at(loc).values  # per em
        ufo.info.xHeight = round(sharp["x_height#"] * upm)
        ufo.info.capHeight = round(sharp["cap_height#"] * upm)
    for name, code_point in SPACES.items():
        glyph = ufo.newGlyph(name)
        glyph.width = round(SPACE_ADVANCE * upm / UPM)
        glyph.unicodes = [code_point]
    for o in outlines:
        name, code_point = glyph_identity(o.name)
        if name in ufo:
            raise ValueError(f"{font}: two characters for glyph {name!r}: {o.name!r}")
        _write_glyph(ufo, name, code_point, o, upm / UPM)
    for name, o in (alternates or {}).items():
        _write_glyph(ufo, alternate_name(name), None, o, upm / UPM)
    for pair, value in (kerning or {}).items():
        ufo.kerning[pair] = round(value * upm / UPM)
    if features is not None:
        ufo.features.text = features
    ufo.save(path, overwrite=True)
