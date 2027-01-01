"""The `liga` feature: the f-ligatures of the ligtable, off where Knuth's ligs
is 1 (axes.ligs_at).

The ligature glyphs are in the font at every size; the ligs=1 region only
takes their lookups out of `liga`, through GSUB FeatureVariations. A
FeatureVariations list applies its first matching record only, so the records
already there (the alternates' `rvrn`) are also split for the region.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.featureVars import (
    buildConditionTable,
    buildFeatureTableSubstitutionRecord,
    buildFeatureVariationRecord,
    buildFeatureVariations,
)
from fontTools.varLib.models import normalizeValue

from tools.build.kerning import lig_kern
from tools.space.axes import AXES, LIGS1_OPSZ, LIGS1_WGHT

F_LIGATURES = ("f_f", "f_i", "f_l", "f_f_i", "f_f_l")
# the left glyphs of romlig.mf:10-13; with ligs=1 the codes of f_f_i and f_f_l
# hold other glyphs, which !` and ?` ligate to
LEFT = ("f", "f_f")

Region = dict[str, tuple[float, float]]  # axis tag -> (min, max), inclusive

LIGS1_BOX: Region = {  # in user coordinates; add_liga_off leaves out its maxima
    "opsz": (AXES["opsz"][0], LIGS1_OPSZ),
    "wght": (AXES["wght"][0], LIGS1_WGHT),
}

F2DOT14 = 1 << 14


def tfm_ligatures(tfm: Path, names: dict[int, str]) -> dict[tuple[str, ...], str]:
    """The TFM's f-ligatures (`=:` only) by glyph names, each as the sequence
    of characters that forms it: (f_f, i) is (f, f, i)."""
    pairs = {
        (names[left], names[right]): names[result]
        for left, row in lig_kern(tfm).ligatures.items()
        if left in names
        for right, (op, result) in row.items()
        if op == "LIG" and right in names and result in names
    }
    pairs = {
        pair: result
        for pair, result in pairs.items()
        if pair[0] in LEFT and result in F_LIGATURES
    }
    parts = {result: pair for pair, result in pairs.items()}

    def expand(name: str) -> tuple[str, ...]:
        return sum(map(expand, parts[name]), ()) if name in parts else (name,)

    return {expand(a) + expand(b): result for (a, b), result in pairs.items()}


def liga_fea(ligatures: dict[tuple[str, ...], str]) -> str:
    """Feature file text for `ligatures`, longer sequences first."""
    subs = [
        f"    sub {' '.join(sequence)} by {glyph};"
        for sequence, glyph in sorted(ligatures.items(), key=lambda kv: (-len(kv[0]), kv[0]))
    ]
    lines = ["languagesystem DFLT dflt;", "languagesystem latn dflt;", ""]
    return "\n".join([*lines, "feature liga {", *subs, "} liga;", ""])


def _intersection(a: Region, b: Region) -> Region | None:
    """Where both hold; None if nowhere."""
    out = dict(a)
    for tag, (low, high) in b.items():
        if tag in out:
            low, high = max(low, out[tag][0]), min(high, out[tag][1])
        if low > high:
            return None
        out[tag] = (low, high)
    return out


def split_for_box(
    records: list[tuple[Region, object]], box: Region
) -> list[tuple[Region, object, bool]]:
    """First-match `records` as a list that matches the same payload everywhere
    and flags exactly the locations in `box`: (region, payload, in the box).
    `box` alone, payload None, is where no record matched."""
    inside = [
        (both, payload, True)
        for region, payload in records
        if (both := _intersection(region, box)) is not None
    ]
    outside = [(region, payload, False) for region, payload in records]
    return [*inside, *outside, (box, None, True)]


def _normalized(box: Region, axes: dict[str, tuple[float, float, float]]) -> Region:
    """`box` in normalized F2Dot14 coordinates, its maxima left out: conditions
    include both ends, and ligatures are on at the thresholds themselves."""

    def units(tag: str, value: float) -> int:
        return round(normalizeValue(value, axes[tag]) * F2DOT14)

    return {
        tag: (units(tag, low) / F2DOT14, (units(tag, high) - 1) / F2DOT14)
        for tag, (low, high) in box.items()
    }


def _liga_indices(gsub) -> list[int]:
    return [i for i, r in enumerate(gsub.FeatureList.FeatureRecord) if r.FeatureTag == "liga"]


def add_liga_off(vf: TTFont, box: Region = LIGS1_BOX) -> None:
    """Empty `liga` in `box` (user coordinates, maxima excluded), whatever
    else the FeatureVariations substitute there."""
    if "GSUB" not in vf:
        return
    gsub = vf["GSUB"].table
    liga = _liga_indices(gsub)
    if not liga:
        return
    tags = [a.axisTag for a in vf["fvar"].axes]
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in vf["fvar"].axes}
    variations = getattr(gsub, "FeatureVariations", None)
    records = []
    for record in variations.FeatureVariationRecord if variations else []:
        conditions = record.ConditionSet.ConditionTable if record.ConditionSet else []
        region = {
            tags[c.AxisIndex]: (c.FilterRangeMinValue, c.FilterRangeMaxValue)
            for c in conditions
        }
        substitutions = record.FeatureTableSubstitution
        records.append((region, substitutions.SubstitutionRecord if substitutions else []))

    out = []
    for region, substitutions, off in split_for_box(records, _normalized(box, axes)):
        substitutions = deepcopy(substitutions or [])
        if off:
            substitutions = [s for s in substitutions if s.FeatureIndex not in liga]
            substitutions += [buildFeatureTableSubstitutionRecord(i, []) for i in liga]
            substitutions.sort(key=lambda s: s.FeatureIndex)  # the spec's order
        for s in substitutions:
            s.Feature.FeatureParams = None  # unset on new Features; instancer reads it
        conditions = [
            buildConditionTable(tags.index(tag), *region[tag])
            for tag in sorted(region, key=tags.index)
        ]
        out.append(buildFeatureVariationRecord(conditions, substitutions))
    gsub.FeatureVariations = buildFeatureVariations(out)
    gsub.Version = max(gsub.Version, 0x00010001)


def font_ligatures(font: TTFont) -> dict[tuple[str, ...], str]:
    """The ligatures the `liga` lookups of `font` form, as they stand: in an
    instance, those of the record that matched."""
    gsub = font["GSUB"].table
    lookups = {
        index
        for i in _liga_indices(gsub)
        for index in gsub.FeatureList.FeatureRecord[i].Feature.LookupListIndex
    }
    return {
        (first, *ligature.Component): ligature.LigGlyph
        for index in sorted(lookups)
        for subtable in gsub.LookupList.Lookup[index].SubTable
        for first, ligatures in getattr(subtable, "ExtSubTable", subtable).ligatures.items()
        for ligature in ligatures
    }
