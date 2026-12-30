"""The font's kerns: each master's, from its own MetaPost run's TFM.

Knuth's kerns are pairs of character codes; here they are pairs of glyph
names, in font units. In the ligs=1 region (axes.ligs_at) a master has no
kerns after f or ff, as Knuth's cmr5 has none (romlig.mf:10-13).
"""

from __future__ import annotations

from pathlib import Path

from fontTools.tfmLib import TFM

from tools.build.glyphs import alternate_name, glyph_identity
from tools.check.make_reference import REFERENCE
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
    return REFERENCE / font / f"{font}.tfm"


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


def _pair_subtables(gpos):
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
    for _, st in _pair_subtables(font["GPOS"].table):
        if st.Format != 1:
            continue
        for first, ps in zip(st.Coverage.glyphs, st.PairSet):
            for rec in ps.PairValueRecord:
                out.setdefault((first, rec.SecondGlyph), getattr(rec.Value1, "XAdvance", 0) if rec.Value1 else 0)
    return out


def exact_kerning(vf, kerning: list[dict[Pair, int]], model, supports) -> None:
    """GPOS's kern deltas, in place, so that the font at each master kerns
    each pair exactly that master's kern, as exact_variations makes its
    advances (`kerning`: each master's UFO kerning, in the sources' order;
    `model` and `supports`: as exact_variations takes them).

    varLib takes each kern's deltas as advances' are taken, rounded in the
    variation model's arithmetic: where a master's base (its share of the
    others' deltas) sits on a half, the font's kern there rounds a unit off.
    Here every PairPos format-1 record's Value1 gets advance_deltas' deltas:
    XAdvance the default's, XAdvDevice a VariationIndex device into a new
    GDEF VarStore (None where every other delta is 0), optimized.

    ValueError for a format-2 (class) subtable, a pair record not in every
    master's `kerning`, a default kern not the default master's, or a device
    in GPOS or GDEF other than the kerns' XAdvDevice (it would point into
    the store this replaces). RuntimeError unless check_pinned() passes."""
    import copy

    from fontTools.misc.roundTools import noRound
    from fontTools.ttLib import newTable
    from fontTools.ttLib.tables import otTables as ot
    from fontTools.ttLib.tables.otBase import ValueRecord
    from fontTools.varLib.builder import buildVarDevTable
    from fontTools.varLib.varStore import OnlineVarStoreBuilder, _visit

    from tools.build.quantize import advance_deltas
    from tools.build.variable import check_pinned  # variable imports this module

    check_pinned()
    gpos = vf["GPOS"].table
    devices = []  # varLib's: every one must be a kern's XAdvDevice
    _visit(gpos, devices.append)
    if "GDEF" in vf:
        _visit(vf["GDEF"].table, devices.append)
    builder = OnlineVarStoreBuilder([a.axisTag for a in vf["fvar"].axes])
    builder.setSupports(supports)
    replaced, new = set(), []
    for i, st in _pair_subtables(gpos):
        if st.Format != 1:
            raise ValueError(f"GPOS lookup {i}: a PairPos format-{st.Format} subtable")
        for first, ps in zip(st.Coverage.glyphs, st.PairSet):
            for rec in ps.PairValueRecord:
                pair = (first, rec.SecondGlyph)
                try:
                    deltas = advance_deltas([k[pair] for k in kerning], model)
                except KeyError:
                    raise ValueError(f"GPOS lookup {i}: {pair} is not in every master's kerning") from None
                value = copy.copy(rec.Value1) if rec.Value1 is not None else ValueRecord()
                if getattr(value, "XAdvance", 0) != deltas[0]:
                    raise ValueError(f"GPOS lookup {i}: {pair}'s default kern is not the default master's")
                if getattr(value, "XAdvDevice", None) is not None:
                    replaced.add(id(value.XAdvDevice))
                value.XAdvance = deltas[0]
                value.XAdvDevice = None
                if any(deltas[1:]):
                    value.XAdvDevice = buildVarDevTable(builder.storeDeltas(deltas, round=noRound))
                    new.append(value.XAdvDevice)
                    st.ValueFormat1 |= 0x0080
                st.ValueFormat1 |= 0x0004
                rec.Value1 = value
    others = [d for d in devices if id(d) not in replaced]
    if others:
        raise ValueError(f"{len(others)} GPOS or GDEF device(s) other than the kerns' XAdvDevice")
    if not new:
        if "GDEF" in vf:
            vf["GDEF"].table.VarStore = None
        return
    if "GDEF" not in vf:  # as varLib makes one
        vf["GDEF"] = newTable("GDEF")
        gdef = vf["GDEF"].table = ot.GDEF()
        gdef.GlyphClassDef = gdef.AttachList = gdef.LigCaretList = None
        gdef.MarkAttachClassDef = gdef.MarkGlyphSetsDef = None
        gdef.Version = 0x00010003
    gdef = vf["GDEF"].table
    gdef.Version = max(gdef.Version, 0x00010003)
    gdef.VarStore = builder.finish()
    gpos.remap_device_varidxes(gdef.VarStore.optimize())
