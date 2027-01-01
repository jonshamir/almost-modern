"""Whether two fonts hold the same outline and variation data, glyph by
glyph (by name): the browser-text work adds glyphs and layout data and
must leave every existing glyph's glyf, gvar, hmtx and HVAR unchanged.

    python -m tools.check.same_glyphs OLD NEW

writes notes/evidence/phase3/browser-text/same-glyphs.md and exits 1 if any
glyph of OLD changed or is missing from NEW (added glyphs pass), else 0.

Compared per glyph:
- glyf: contour end points, coordinates and flags (a composite's components
  too);
- gvar: each TupleVariation's axes and coordinates, in order;
- hmtx: advance and left side bearing;
- HVAR: the advance deltas as (region axes, delta) pairs without zeros,
  through AdvWidthMap if present.

Not compared: tables that are not per glyph (fvar's axis ranges, avar).
"""

from __future__ import annotations

import argparse
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from fontTools.ttLib import TTFont

from tools.check.shaper_rounding import _sha256, _shown

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "browser-text" / "same-glyphs.md"
COMMAND = "python -m tools.check.same_glyphs"
NO_VARIATION = 0xFFFFFFFF  # an AdvWidthMap entry without deltas
# sha256 to what that font is, said in the note (build/ is not committed)
KNOWN_FONTS = {
    "bd1d2ce1289c6da214cef043593df43ef700ca78519519a49e0a298e8b3687ad": (
        "`before.ttf` is main 38b57cb's committed font (sha256 `bd1d2ce1…`), copied from\n"
        "the main checkout's `build/place/committed-font/`."
    ),
}


@dataclass
class GlyphChanges:
    changed: list[str]
    added: list[str]
    removed: list[str]


def _outline(font: TTFont, name: str) -> tuple:
    glyf = font["glyf"]
    glyph = glyf[name]  # expands it
    if glyph.isComposite():
        return tuple(
            (
                c.glyphName,
                getattr(c, "x", None),
                getattr(c, "y", None),
                getattr(c, "firstPt", None),
                getattr(c, "secondPt", None),
                getattr(c, "transform", None),
                c.flags,
            )
            for c in glyph.components
        )
    coordinates, ends, flags = glyph.getCoordinates(glyf)
    return list(ends), list(coordinates), list(flags)


def _gvar(font: TTFont, name: str) -> list[tuple]:
    if "gvar" not in font:
        return []
    return [(v.axes, list(v.coordinates)) for v in font["gvar"].variations.get(name, [])]


def _hvar(font: TTFont, name: str) -> list[tuple]:
    """The glyph's advance deltas, sorted: (((tag, start, peak, end), ...),
    delta), axes that do not take part (peak 0) and zero deltas left out."""
    if "HVAR" not in font:
        return []
    hvar = font["HVAR"].table
    if hvar.AdvWidthMap:
        index = hvar.AdvWidthMap.mapping[name]
    else:
        index = font.getGlyphID(name)
    if index == NO_VARIATION:
        return []
    store = hvar.VarStore
    data = store.VarData[index >> 16]
    tags = [a.axisTag for a in font["fvar"].axes]
    out = []
    for r, delta in zip(data.VarRegionIndex, data.Item[index & 0xFFFF]):
        if delta:
            region = store.VarRegionList.Region[r].VarRegionAxis
            axes = tuple(
                (tag, a.StartCoord, a.PeakCoord, a.EndCoord)
                for tag, a in zip(tags, region)
                if a.PeakCoord != 0
            )
            out.append((axes, delta))
    return sorted(out)


def _glyph(font: TTFont, name: str) -> tuple:
    return _outline(font, name), _gvar(font, name), font["hmtx"][name], _hvar(font, name)


def glyph_changes(old: Path, new: Path) -> GlyphChanges:
    """The glyphs of `new` against `old`, by name (each list sorted)."""
    a, b = TTFont(old), TTFont(new)
    before, after = set(a.getGlyphOrder()), set(b.getGlyphOrder())
    return GlyphChanges(
        [n for n in sorted(before & after) if _glyph(a, n) != _glyph(b, n)],
        sorted(after - before),
        sorted(before - after),
    )


def report(old: Path, new: Path, changes: GlyphChanges) -> str:
    """The evidence note."""
    count = {p: len(TTFont(p).getGlyphOrder()) for p in (old, new)}
    failed = bool(changes.changed or changes.removed)
    lines = [
        f"`{COMMAND} {shlex.quote(_shown(old))} {shlex.quote(_shown(new))}`",
        "",
        "# Existing glyphs' outline and variation data",
        "",
        f"Old: `{_shown(old)}`, {count[old]} glyphs, sha256 `{_sha256(old)}`.",
        f"New: `{_shown(new)}`, {count[new]} glyphs, sha256 `{_sha256(new)}`.",
        "",
        *(x for p in (old, new) if (note := KNOWN_FONTS.get(_sha256(p))) for x in (note, "")),
        "Compared by glyph name: glyf (contour end points, coordinates, flags),",
        "gvar (each variation's axes and coordinates), hmtx (advance, left side",
        "bearing) and HVAR (advance deltas by region, zeros left out).",
        "",
        f"{len(changes.changed)} changed, {len(changes.added)} added, "
        f"{len(changes.removed)} removed: exit {int(failed)}.",
        "",
    ]
    for title, names in (("Changed", changes.changed), ("Added", changes.added), ("Removed", changes.removed)):
        if names:
            lines += [f"## {title}", "", *(f"- {n}" for n in names), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old", type=Path, help="the font before")
    ap.add_argument("new", type=Path, help="the font after")
    args = ap.parse_args(argv)
    changes = glyph_changes(args.old, args.new)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(report(args.old, args.new, changes))
    print(
        f"{len(changes.changed)} changed, {len(changes.added)} added, "
        f"{len(changes.removed)} removed; wrote {EVIDENCE}"
    )
    return 1 if changes.changed or changes.removed else 0


if __name__ == "__main__":
    sys.exit(main())
