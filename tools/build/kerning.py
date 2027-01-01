"""The font's kerns: each master's, from its own MetaPost run's TFM.

Knuth's kerns are pairs of character codes; here they are pairs of glyph
names, in font units. In the ligs=1 region (axes.ligs_at) a master has no
kerns after f or ff, as Knuth's cmr5 has none (romlig.mf:10-13).
"""

from __future__ import annotations

import os
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path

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


# --- the TFM's lig/kern program, as TeX reads it ------------------------------

# tftopl's names of the ligature ops, by op byte (fontTools.tfmLib's too)
LIG_OPS = {0: "LIG", 1: "LIG/", 2: "/LIG", 3: "/LIG/", 5: "LIG/>", 6: "/LIG>", 7: "/LIG/>", 11: "/LIG/>>"}


@dataclass(frozen=True)
class LigKern:
    """A TFM's lig/kern program, for each left code and next code the first
    instruction that matches, as TeX takes it (fontTools' TFM.kerning and
    .ligatures keep the last: roman.mf:38 gives k a and v a two kerns)."""

    kerns: dict[int, dict[int, float]]  # em
    ligatures: dict[int, dict[int, tuple[str, int]]]  # (op, result code)
    right_boundary: int | None  # the boundary character's code, if any
    left_boundary: bool  # whether there is a left boundary program


def lig_kern(tfm: Path) -> LigKern:
    """The lig/kern program of `tfm` (TFtoPL's reading of the format: a
    program begins at its character's remainder, or where a first
    instruction with skip_byte > 128 points; skip_byte >= 128 stops it)."""
    data = Path(tfm).read_bytes()
    lf, lh, bc, ec, nw, nh, nd, ni, nl, nk, ne, np_ = struct.unpack(">12H", data[:24])
    char_base = 24 + 4 * lh
    lig_base = char_base + 4 * (ec - bc + 1 + nw + nh + nd + ni)
    kern_base = lig_base + 4 * nl

    def step(i: int) -> tuple[int, int, int, int]:
        return struct.unpack_from(">4B", data, lig_base + 4 * i)

    def program(i: int, kerns: dict[int, float], ligs: dict[int, tuple[str, int]]) -> None:
        skip, _, op, rem = step(i)
        if skip > 128:
            i = 256 * op + rem
        while i < nl:
            skip, nxt, op, rem = step(i)
            if skip <= 128 and nxt not in kerns and nxt not in ligs:
                if op >= 128:
                    (fix,) = struct.unpack_from(">i", data, kern_base + 4 * (256 * (op - 128) + rem))
                    kerns[nxt] = fix / 2**20
                else:
                    ligs[nxt] = (LIG_OPS.get(op, str(op)), rem)
            if skip >= 128:
                break
            i += skip + 1

    kerns: dict[int, dict[int, float]] = {}
    ligatures: dict[int, dict[int, tuple[str, int]]] = {}
    starts = {}
    for c in range(bc, ec + 1):
        width_index, _, tag, rem = struct.unpack_from(">4B", data, char_base + 4 * (c - bc))
        if width_index and tag % 4 == 1:
            starts[c] = rem
    right, left = None, False
    if nl:
        skip, nxt, _, _ = step(0)
        right = nxt if skip == 255 else None
        skip, _, op, rem = step(nl - 1)
        if skip == 255:
            left, starts[256] = True, 256 * op + rem
    for c, start in starts.items():
        k, g = {}, {}
        program(start, k, g)
        if k:
            kerns[c] = k
        if g:
            ligatures[c] = g
    return LigKern(kerns, ligatures, right, left)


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
        for left, row in lig_kern(tfm).kerns.items()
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
        kerns = lig_kern(path).kerns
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
