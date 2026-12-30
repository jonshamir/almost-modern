"""The font's kerns: each master's, from its own MetaPost run's TFM.

Knuth's kerns are pairs of character codes; here they are pairs of glyph
names, in font units. In the ligs=1 region (axes.ligs_at) a master has no
kerns after f or ff, as Knuth's cmr5 has none (romlig.mf:10-13).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fontTools.tfmLib import TFM

from tools.build.glyphs import alternate_name, glyph_identity
from tools.check.compare import reference_tfm
from tools.check.raster import UPM
from tools.mfrun.spy import Char
from tools.space.axes import Location, ligs_at
from tools.space.branches import BRANCHES
from tools.space.params import read_params

Pair = tuple[str, str]  # (left, right) glyph names

ROMLIG_LEFT = ("f", "f_f")  # the glyphs whose kerns are absent with ligs=1
# with ligs=1, romsub.mf puts other glyphs at these codes
ROMSUB_CODES = frozenset({0o13, 0o14, 0o15, 0o16, 0o17, 0o74, 0o76})


def kern_units(em: float) -> int:
    """A TFM length in em, in font units."""
    return round(em * UPM)


def font_names(chars: dict[int, Char]) -> dict[int, str]:
    """Glyph names by code, without the glyphs that have no code point."""
    identities = {code: glyph_identity(ch.name) for code, ch in chars.items()}
    return {code: name for code, (name, u) in identities.items() if u is not None}


def tfm_kerning(tfm: Path, names: dict[int, str]) -> dict[Pair, int]:
    """The TFM's kerns between codes in `names`."""
    return {
        (names[left], names[right]): kern_units(em)
        for left, row in TFM(str(tfm)).kerning.items()
        if left in names
        for right, em in row.items()
        if right in names
    }


def ligs1(kerning: dict[Pair, int]) -> dict[Pair, int]:
    """`kerning` without the pairs after f and ff."""
    return {pair: v for pair, v in kerning.items() if pair[0] not in ROMLIG_LEFT}


def with_alternates(kerning: dict[Pair, int]) -> dict[Pair, int]:
    """`kerning`, the a's and 7's pairs also under their alternates' names."""

    def forms(name: str) -> tuple[str, ...]:
        return (name, alternate_name(name)) if name in BRANCHES else (name,)

    return {
        (left, right): v
        for (a, b), v in kerning.items()
        for left in forms(a)
        for right in forms(b)
    }


def master_kerning(loc: Location, chars: dict[int, Char], tfm: Path) -> dict[Pair, int]:
    """The kerns of the master at `loc`: `chars` and `tfm` are one run's."""
    kerning = tfm_kerning(tfm, font_names(chars))
    if ligs_at(loc) == 1:
        kerning = ligs1(kerning)
    return with_alternates(kerning)


def knuth_tfm(font: str) -> Path:
    """Knuth's TFM of `font` (compare.reference_tfm): the stored reference's,
    else a METAFONT run's in a directory of this process's (reused)."""
    return reference_tfm(font, Path(tempfile.gettempdir()) / f"cpm-knuth-tfm-{os.getpid()}")


def knuth_kerning(font: str, names: dict[int, str]) -> dict[Pair, int]:
    """Knuth's kerns in `font`, by `names` (a ligs=2 font's, so a ligs=1 font
    must not kern the codes romsub reuses)."""
    path = knuth_tfm(font)
    if read_params(font).values["ligs"] == 1:
        kerns = TFM(str(path)).kerning
        used = {*kerns, *(right for row in kerns.values() for right in row)}
        if used & ROMSUB_CODES:
            raise ValueError(f"{font}: kerns on reused codes {sorted(used & ROMSUB_CODES)}")
    return tfm_kerning(path, names)


def kerning_union(kernings: list[dict[Pair, int]]) -> list[dict[Pair, int]]:
    """Every dict with the union of their pairs, 0 where one had none."""
    pairs = dict.fromkeys(pair for kerning in kernings for pair in kerning)
    return [{pair: kerning.get(pair, 0) for pair in pairs} for kerning in kernings]


# --- the font's kerns ---------------------------------------------------------


def pair_subtables(gpos):
    """(lookup index, subtable) of every PairPos subtable of `gpos` (the
    table), through extension lookups (type 9)."""
    for i, lookup in enumerate(gpos.LookupList.Lookup):
        for st in lookup.SubTable:
            if lookup.LookupType == 9:
                if st.ExtensionLookupType != 2:
                    continue
                st = st.ExtSubTable
            elif lookup.LookupType != 2:
                continue
            yield i, st


def font_kerning(font) -> dict[Pair, int]:
    """Value1.XAdvance of every PairPos format-1 record of `font` (a
    TTFont), as it stands: the default's, or after instancing. The first
    lookup that holds a pair wins."""
    out: dict[Pair, int] = {}
    if "GPOS" not in font:
        return out
    for _, st in pair_subtables(font["GPOS"].table):
        if st.Format != 1:
            continue
        for first, ps in zip(st.Coverage.glyphs, st.PairSet):
            for rec in ps.PairValueRecord:
                out.setdefault((first, rec.SecondGlyph), getattr(rec.Value1, "XAdvance", 0) if rec.Value1 else 0)
    return out
