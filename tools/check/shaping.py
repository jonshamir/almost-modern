"""Text as HarfBuzz sets it in the variable font, as a browser would.

    hb_setting(ttf, loc, text)

shapes `text` with HarfBuzz's default features (among them `liga` and
`kern`) at `loc` as fvar holds it (16.16, measure.fvar_location), the font
at its own scale (units per em): the glyphs set, by name, each with its
x advance (the kerns included) in font units.

uharfbuzz is imported where it is used, so that this module imports
without it (it is in the `evidence` extra).
"""

from __future__ import annotations

from pathlib import Path

from tools.space.axes import Location
from tools.space.measure import fvar_location


def hb_setting(ttf: Path, loc: Location, text: str) -> list[tuple[str, int]]:
    """(glyph name, x advance) of each glyph HarfBuzz sets for `text`."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(ttf))))  # scale: upem
    font.set_variations(vars(fvar_location(loc)))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    return [
        (font.glyph_to_string(info.codepoint), pos.x_advance)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions)
    ]
