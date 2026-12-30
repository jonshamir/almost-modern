"""The variable font: masters to UFOs, a designspace, and one TTF and WOFF2.

    build_variable(masters, out_dir)

writes one UFO per master (tools.build.ufo.write_ufo, the a's and the 7's
other branch as `a.alt` and `seven.alt`), `ComputerPostmodern.designspace` and
`ComputerPostmodern[wght,wdth,opsz,slnt].ttf` and `.woff2` into `out_dir`.

- Axes: wght, wdth, opsz, slnt, their ranges from tools.space.axes.AXES and
  their defaults from DEFAULT (cmr10's location).
- Rules: one designspace rule per branch glyph, one condition set per box of
  tools.space.branches.switch_rule (ORed), substituting `a` -> `a.alt` and
  `seven` -> `seven.alt`. varLib turns them into GSUB FeatureVariations; with
  `rulesProcessingLast` left off (the default) under the feature `rvrn`.
- Named instances: the 21 anchors, by INSTANCE_NAMES.
- Kerns: each master's (Master.kerning), every pair in every UFO
  (kerning_union, 0 where a master has none); ufo2ft's kern feature writer
  makes GPOS of them, and exact_kerning makes each master's kerns exact.
- Ligatures: the masters' f-ligatures (the same in every master,
  check_ligatures) as `liga` in every UFO's features.fea
  (tools.build.liga.liga_fea); add_liga_off empties `liga` in the ligs=1
  region, through GSUB FeatureVariations beside the rules' `rvrn`.
- Coordinates: tools.build.quantize.quantize_masters converts every master
  to quadratic together (interpolatable), within CUBIC_ERROR_UNITS, and
  rounds it (to integers, or, at a master that takes fractions of others'
  deltas, to those fractions plus whole numbers), repairing what rounding
  breaks (a pinhole at a cusp, a slit at a crotch), so that each master's
  outline keeps the engine's ink. ufo2ft.compileVariableTTF then compiles those
  coordinates as they are, every point with its own delta (no IUP), so that
  the font at a master's location is that master's coordinates exactly.
- Overlaps stay: OVERLAP_SIMPLE (0x40) is set on every simple glyph's first
  flag.
- Reproducible: head.created is SOURCE_DATE_EPOCH if set, else FIXED_EPOCH,
  and head.modified the same, so equal sources give equal bytes.
- A shipping build needs a master at every axis end: between the masters
  and the axis' end, varLib's regions fall back to the default (with masters
  at wght 400 and 700 only, wght 800 draws the 400). build_variable warns
  naming each axis end that no master reaches.

    python -m tools.build.variable [--out build/variable] [--anchors cmr10 cmb10 ...]

builds the font from masters at the named anchors (the first cmr10, the
default) and prints the report.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import ufoLib2
from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    InstanceDescriptor,
    RuleDescriptor,
    SourceDescriptor,
)
from fontTools.ttLib import TTFont

from tools.build.glyphs import alternate_name
from tools.build.kerning import Pair, kerning_union, pair_subtables
from tools.build.liga import add_liga_off, liga_fea
from tools.build.quantize import advance_deltas, master_model, quantize_masters, variation_model
from tools.build.ufo import write_ufo
from tools.check.raster import UPM
from tools.geom.plan import GlyphPlan
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space.branches import BRANCHES, switch_rule
from tools.space.masters import Master, font_plan, master_glyphs, master_outlines

ROOT = Path(__file__).resolve().parents[2]
FAMILY = "Computer Postmodern"
FILE_STEM = "ComputerPostmodern"
TAGS = ("wght", "wdth", "opsz", "slnt")
AXIS_NAMES = {"wght": "Weight", "wdth": "Width", "opsz": "Optical size", "slnt": "Slant"}
VF_NAME = f"{FILE_STEM}[{','.join(TAGS)}]"
# font units, at any UPM. At 1 unit, five cmb10 glyphs (# + 3 = m) passed
# the tight check in float and failed it as integers, 2.06 to 2.55 units
# (notes/evidence/phase2/rounding.md); at 0.25 none does
CUBIC_ERROR_UNITS = 0.25
# compile_designspace's and master_deviations' `chars` for glyphs that have
# no paint (synthetic test fonts): rounding is then held to the masters' own
# outlines only, a weaker guarantee than the tight check of the paint
NO_PAINT = ("no paint",)
OVERLAP_SIMPLE = 0x40
FIXED_EPOCH = 1767225600  # 2026-01-01 00:00:00 UTC, without SOURCE_DATE_EPOCH

_SERIES = {"r": "Regular", "b": "Bold", "bx": "Bold Extended", "sl": "Slanted", "bxsl": "Bold Extended Slanted"}


def _instance_name(font: str) -> str:
    series, size = re.fullmatch(r"cm([a-z]+)(\d+)", font).groups()
    return f"{_SERIES[series]} {size}"


# anchor -> style name, e.g. cmbx12 -> "Bold Extended 12"
INSTANCE_NAMES: dict[str, str] = {font: _instance_name(font) for font in ANCHORS}


@dataclass
class BuildReport:
    ttf: Path
    woff2: Path
    glyphs: int
    glyf: int  # bytes
    gvar: int  # bytes
    woff2_bytes: int
    masters: int
    compile_seconds: float = 0.0  # quantize_masters and ufo2ft.compileVariableTTF
    # defect pixels quantize_masters could not repair, by (master index, glyph)
    quantize_left: dict = field(default_factory=dict)


def location_text(loc: Location) -> str:
    """"wght=700 wdth=100 opsz=10 slnt=0"."""
    return " ".join(f"{t}={getattr(loc, t) + 0:g}" for t in TAGS)


def _anchor_at(loc: Location) -> str | None:
    return next((f for f, a in ANCHORS.items() if a == loc), None)


def _named(loc: Location) -> dict[str, float]:
    return {AXIS_NAMES[t]: getattr(loc, t) for t in TAGS}


def head_created() -> str:
    """The UFO's openTypeHeadCreated: SOURCE_DATE_EPOCH if set, else FIXED_EPOCH."""
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", FIXED_EPOCH))
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y/%m/%d %H:%M:%S")


def uncovered_axis_ends(masters: list[Master]) -> list[str]:
    """Each axis end (min, max) no master sits at, as "wght=300 (min)"."""
    out = []
    for t in TAGS:
        for end, value in zip(("min", "max"), AXES[t]):
            if not any(getattr(m.loc, t) == value for m in masters):
                out.append(f"{t}={value + 0:g} ({end})")
    return out


def check_glyph_sets(masters: list[Master]) -> None:
    """ValueError naming each glyph that some master has and another lacks,
    with the location of the master that lacks it."""
    names = [set(master_glyphs(m)) for m in masters]
    every = set().union(*names)
    missing = [
        f"{g} missing at {location_text(m.loc)}"
        for m, have in zip(masters, names)
        for g in sorted(every - have)
    ]
    if missing:
        raise ValueError("masters have different glyphs: " + "; ".join(missing))


def check_ligatures(masters: list[Master]) -> dict[tuple[str, ...], str]:
    """The masters' ligatures, masters[0]'s; ValueError naming the first
    master whose ligatures differ (the font has one `liga` for all)."""
    first = masters[0].ligatures
    for m in masters[1:]:
        if m.ligatures != first:
            odd = sorted(m.ligatures.items() ^ first.items())
            raise ValueError(
                f"master at {location_text(m.loc)}: other ligatures than the default's: {odd}"
            )
    return first


def designspace_rules() -> list[RuleDescriptor]:
    """One rule per branch glyph: its switch_rule boxes as condition sets
    (ORed), a box's edge at an axis' end written as that end, an axis a box
    spans whole left out."""
    rules = []
    for glyph in BRANCHES:
        sets = []
        for box in switch_rule(glyph):
            conditions = []
            for t in TAGS:
                lo, hi = AXES[t]
                bmin, bmax = max(getattr(box.lo, t), lo), min(getattr(box.hi, t), hi)
                if bmin > bmax:
                    raise ValueError(f"{glyph}: a box outside the {t} axis: {box}")
                if (bmin, bmax) != (lo, hi):
                    conditions.append({"name": AXIS_NAMES[t], "minimum": bmin, "maximum": bmax})
            if not conditions:
                raise ValueError(f"{glyph}: a box spans the whole design space: {box}")
            sets.append(conditions)
        rules.append(
            RuleDescriptor(
                name=f"{glyph} other branch",
                conditionSets=sets,
                subs=[(glyph, alternate_name(glyph))],
            )
        )
    return rules


def _master_style(loc: Location) -> str:
    if loc == DEFAULT:
        return "Regular"
    anchor = _anchor_at(loc)
    return INSTANCE_NAMES[anchor] if anchor else location_text(loc).replace("=", " ")


def _ufo_name(loc: Location) -> str:
    return f"{FILE_STEM}-" + "-".join(f"{t}{getattr(loc, t) + 0:g}" for t in TAGS) + ".ufo"


def _check_masters(masters: list[Master]) -> None:
    if not masters:
        raise ValueError("no masters")
    if masters[0].loc != DEFAULT:
        raise ValueError(f"masters[0] is at {location_text(masters[0].loc)}, not at DEFAULT")
    seen = set()
    for m in masters:
        if m.loc in seen:
            raise ValueError(f"two masters at {location_text(m.loc)}: a location twice")
        seen.add(m.loc)
        for t in TAGS:
            lo, hi = AXES[t]
            if not lo <= getattr(m.loc, t) <= hi:
                raise ValueError(f"master at {location_text(m.loc)}: {t} outside {lo}..{hi}")


def designspace(sources: list[tuple[Master, Path]]) -> DesignSpaceDocument:
    """The designspace over the UFOs at their paths (masters[0] the default)."""
    doc = DesignSpaceDocument()
    for t in TAGS:
        lo, hi = AXES[t]
        doc.addAxis(
            AxisDescriptor(
                tag=t,
                name=AXIS_NAMES[t],
                minimum=lo,
                default=getattr(DEFAULT, t),
                maximum=hi,
                labelNames={"en": AXIS_NAMES[t]},
            )
        )
    for m, path in sources:
        doc.addSource(
            SourceDescriptor(
                name=path.stem,
                filename=path.name,
                path=str(path),
                familyName=FAMILY,
                styleName=_master_style(m.loc),
                designLocation=_named(m.loc),
            )
        )
    doc.rules = designspace_rules()
    for font, loc in ANCHORS.items():
        style = INSTANCE_NAMES[font]
        doc.addInstance(
            InstanceDescriptor(
                familyName=FAMILY,
                styleName=style,
                postScriptFontName=f"{FILE_STEM}-{style.replace(' ', '')}",
                designLocation=_named(loc),
            )
        )
    return doc


def set_overlap_flags(font: TTFont) -> None:
    """OVERLAP_SIMPLE on the first flag of every simple glyph with contours."""
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours > 0:
            g.flags[0] |= OVERLAP_SIMPLE


def compile_designspace(
    path: Path,
    ttf: Path,
    woff2: Path,
    upm: int = UPM,
    workers: int | None = None,
    *,
    chars: list[dict] | tuple,
) -> tuple[float, dict]:
    """Compile the designspace at `path` (UFOs beside it) to `ttf` and
    `woff2`: the masters quantized (quantize_masters, CUBIC_ERROR_UNITS
    font units, at the UFOs' units per em, else `upm`), its outlines,
    advances (exact_variations) and kerns (exact_kerning) each master's
    exactly, `liga` off in the ligs=1 region (add_liga_off), with fixed
    timestamps and the overlap flags. Returns the
    seconds that took and quantize_masters' report (defects left, by
    master and glyph; a UserWarning names them).

    `chars` is required: each source's characters by glyph name
    (tools.space.masters.master_glyphs, as build_variable passes them), whose
    logged paint rounding is held to the tight check of; or NO_PAINT, for
    glyphs that have none, held to their own outlines only. The UFOs and
    the designspace alone are not the whole input: the same chars give the
    same bytes."""
    import ufo2ft

    doc = DesignSpaceDocument.fromfile(path)
    for s in doc.sources:
        s.font = ufoLib2.Font.open(s.path)
        s.font.info.openTypeHeadCreated = head_created()
    start = time.perf_counter()
    fonts = [s.font for s in doc.sources]
    model = master_model(doc)
    left = quantize_masters(fonts, CUBIC_ERROR_UNITS, workers, model, _upm(fonts, upm), _paint(chars, fonts))
    if left:
        warnings.warn(
            "rounding left defects: "
            + ", ".join(f"{g} at {doc.sources[m].styleName} ({n} px)" for (m, g), n in sorted(left.items())),
            UserWarning,
            stacklevel=2,
        )
    # the outlines are quadratic, in TrueType's direction, and integers
    # already. Every point keeps its delta: gvar's IUP would infer some within
    # half a unit, and a master would no longer be its own coordinates
    vf = ufo2ft.compileVariableTTF(
        doc, convertCubics=False, reverseDirection=False, optimizeGvar=False
    )
    supports = variation_model(doc).supports
    exact_variations(vf, fonts, model, supports)
    if "GPOS" in vf:
        exact_kerning(vf, [dict(f.kerning) for f in fonts], model, supports)
    add_liga_off(vf)
    seconds = time.perf_counter() - start
    set_overlap_flags(vf)
    vf.recalcTimestamp = False
    vf["head"].modified = vf["head"].created
    vf.save(ttf)
    vf.flavor = "woff2"
    vf.save(woff2)
    return seconds, left


# exact_variations uses varLib's private _add_VHVAR and HVAR_FIELDS and rewrites
# the gvar ufo2ft compiled; the build's bytes also depend on these, on numpy
# (the outline engine) and on scipy (quantize's ndimage, and the Sobol test
# points). Pinned in pyproject.toml; check_pinned() refuses others (bump both
# together, after a --from-committed run).
PINNED = {"fontTools": "4.69.1", "ufo2ft": "3.11.0", "ufoLib2": "0.19.1", "brotli": "1.2.1",
          "numpy": "2.5.5", "scipy": "1.18.1"}


def installed_versions() -> dict[str, str]:
    import brotli
    import fontTools
    import scipy
    import ufo2ft

    return {"fontTools": fontTools.version, "ufo2ft": ufo2ft.__version__,
            "ufoLib2": ufoLib2.__version__, "brotli": brotli.__version__,
            "numpy": np.__version__, "scipy": scipy.__version__}


def check_pinned(found: dict[str, str] | None = None) -> None:
    """RuntimeError unless the installed packages are PINNED's versions."""
    found = installed_versions() if found is None else found
    bad = [f"{k} {found.get(k)} (pinned {v})" for k, v in PINNED.items() if found.get(k) != v]
    if bad:
        raise RuntimeError("not the pinned build packages: " + ", ".join(bad))


def _region_key(support) -> tuple:
    return tuple(sorted((t, tuple(v)) for t, v in support.items()))


def varlib_by_support(variations, supports, length: int) -> list[list[tuple]]:
    """One glyph's gvar deltas as varLib wrote them, by position of
    `supports` (the default's, first, is zeros): each TupleVariation's
    coordinates, None read as (0, 0), and zeros for a support with none
    (varLib leaves out a region whose deltas are all zero). ValueError if a
    variation's region is none of `supports`, or two share one, or one has
    other than `length` coordinates: the regions and supports disagree, and
    zeros would be wrong."""
    keys = [_region_key(sup) for sup in supports]
    old: dict[tuple, list] = {}
    for tv in variations:
        k = _region_key(tv.axes)
        if k not in keys:
            raise ValueError(f"gvar region {dict(tv.axes)} is none of the model's supports")
        if k in old:
            raise ValueError(f"gvar region {dict(tv.axes)} twice")
        if len(tv.coordinates) != length:
            raise ValueError(f"gvar region {dict(tv.axes)}: {len(tv.coordinates)} coordinates, not {length}")
        old[k] = [c if c is not None else (0, 0) for c in tv.coordinates]
    return [old.get(k, [(0, 0)] * length) for k in keys]


def exact_variations(vf: TTFont, fonts, model, supports) -> None:
    """gvar's deltas and HVAR, in place, so that the font at each master is
    that master exactly (`fonts`: the quantized ufoLib2 masters in the
    sources' order; `model`: master_model, the font's arithmetic, as the
    masters were quantized with; `supports`: the regions by position,
    variation_model(doc).supports, as varLib wrote them).

    Outlines: varLib's _add_gvar reads each master through
    glyf._getCoordinatesAndControls, which rounds it (otRound) before the
    deltas are taken, and weighs the earlier deltas in the model's
    arithmetic. A master whose base (its share of the others' deltas) is
    fractional has fractional coordinates, the base plus whole numbers
    (quantize_across); where the base sits on a half, the rounded master
    gives a delta of round(n + 0.5) for its n, a unit off half of the time
    (cmr8's 3: 505.5 read as 506, the font 506.5). Here each delta is the
    master's coordinates less the earlier deltas weighed as `model` weighs
    them, rounded: quantize_across's whole numbers exactly.

    Advances: the phantom points' deltas and HVAR's are advance_deltas', so
    that the advance the font rounds to at each master is its width (varLib
    rounds them in the model's arithmetic, and a base on a half leaves no
    right whole delta there). HVAR is built again by varLib's own
    _add_VHVAR from them. RuntimeError unless check_pinned() passes.

    Composites, empty glyphs and ufo2ft's own (.notdef) keep varLib's
    outline deltas (and .notdef its advances). ValueError if a glyph's
    default outline or advance is not the default master's."""
    check_pinned()
    from fontTools import varLib
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    order, weights = model
    gvar, glyf, hmtx = vf["gvar"], vf["glyf"], vf["hmtx"]
    advances = {}
    for name in vf.getGlyphOrder():
        g = glyf[name]
        n = 0 if g.numberOfContours == 0 else len(g.components) if g.isComposite() else len(g.coordinates)
        try:
            was = varlib_by_support(gvar.variations.get(name, []), supports, n + 4)  # varLib's, by position
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from e
        if name not in fonts[0]:
            # varLib's: the right phantom point's x less the left's
            advances[name] = ([hmtx[name][0]] + [w[n + 1][0] - w[n][0] for w in was[1:]], supports)
            continue
        adv = advance_deltas([font[name].width for font in fonts], model)
        if adv[0] != hmtx[name][0]:
            raise ValueError(f"{name}: the default advance is not the default master's")
        advances[name] = (adv, supports)
        points = [w[:n] for w in was]
        if n and not g.isComposite():
            masters = [
                np.array([(p.x, p.y) for c in f[name].contours for p in c.points], dtype=float).reshape(-1, 2)
                for f in fonts
            ]
            deltas: list[np.ndarray] = []
            for k, i in enumerate(order):
                base = sum((w * deltas[j] for j, w in weights[k].items()), np.zeros_like(masters[i]))
                deltas.append(np.round(masters[i] - base))
            points = [[(int(x), int(y)) for x, y in d] for d in deltas]
            if points[0] != [tuple(p) for p in g.coordinates]:
                raise ValueError(f"{name}: the default outline is not the default master's")
        out = []
        for j in range(1, len(supports)):
            left, right, top, bottom = was[j][n:]
            coords = points[j] + [left, (left[0] + adv[j], right[1]), top, bottom]
            if any(v for p in coords for v in p):
                out.append(TupleVariation(supports[j], coords))
        gvar.variations[name] = out
    del vf["HVAR"]
    varLib._add_VHVAR(vf, [a.axisTag for a in vf["fvar"].axes], varLib.HVAR_FIELDS, lambda: (advances, {}))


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


    check_pinned()
    gpos = vf["GPOS"].table
    devices = []  # varLib's: every one must be a kern's XAdvDevice
    _visit(gpos, devices.append)
    if "GDEF" in vf:
        _visit(vf["GDEF"].table, devices.append)
    builder = OnlineVarStoreBuilder([a.axisTag for a in vf["fvar"].axes])
    builder.setSupports(supports)
    replaced, new = set(), []
    for i, st in pair_subtables(gpos):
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


def _upm(fonts, default: int) -> int:
    """The masters' units per em (their UFOs'), else `default`: quantize's
    pixels and distances follow it."""
    return int(fonts[0].info.unitsPerEm or default)


def _paint(chars, fonts) -> list[dict] | None:
    """quantize_masters' `chars` from compile_designspace's: None for
    NO_PAINT; ValueError unless there is one dict per source."""
    if chars is NO_PAINT:
        return None
    if not isinstance(chars, list) or len(chars) != len(fonts) or not all(isinstance(c, dict) for c in chars):
        raise ValueError(f"chars: one dict of characters per source ({len(fonts)}), or NO_PAINT")
    return chars


def master_deviations(
    ttf: Path, designspace: Path, workers: int | None = None, *, chars: list[dict] | tuple
) -> dict[tuple[str, str], float]:
    """At each master's location, how far the font's instance (fontTools'
    instancer, coordinates unrounded) lies from that master's quantized
    coordinates (quantize_masters again, from the UFOs, with the `chars`
    the font was compiled with, required as compile_designspace's): the largest
    coordinate difference, in units, by (source name, glyph), where it is
    not zero, or the instance's advance's difference from the master's own
    width where that is larger. Empty, but for floating-point noise, when
    the font is exact at its masters (compile_designspace makes it so)."""
    from fontTools.varLib.instancer import instantiateVariableFont

    doc = DesignSpaceDocument.fromfile(designspace)
    fonts = [ufoLib2.Font.open(s.path) for s in doc.sources]
    own = [{g.name: g.width for g in font} for font in fonts]  # the masters' own advances
    quantize_masters(
        fonts, CUBIC_ERROR_UNITS, workers, master_model(doc), _upm(fonts, UPM), _paint(chars, fonts)
    )
    tags = {a.name: a.tag for a in doc.axes}
    out = {}
    for src, font, widths in zip(doc.sources, fonts, own):
        at = {tags[name]: v for name, v in src.location.items()}
        inst = instantiateVariableFont(TTFont(ttf), at)
        glyf, hmtx = inst["glyf"], inst["hmtx"]
        for g in font:
            want = [(p.x, p.y) for c in g.contours for p in c.points]
            if not want:
                continue
            got = list(glyf[g.name].getCoordinates(glyf)[0])
            if len(got) != len(want):
                out[(src.name, g.name)] = float("inf")
                continue
            d = max(max(abs(a - c), abs(b - e)) for (a, b), (c, e) in zip(got, want))
            d = max(d, abs(hmtx[g.name][0] - widths[g.name]))
            if d:
                out[(src.name, g.name)] = float(d)
    return out


def build_variable(
    masters: list[Master],
    out_dir: Path,
    upm: int = UPM,
    plans: dict[str, GlyphPlan] | None = None,
    workers: int | None = None,
    outline_cache: Path | None = None,
) -> BuildReport:
    """Write the masters' UFOs and ComputerPostmodern.designspace to `out_dir`, then
    the variable TTF and WOFF2 (compile_designspace, rounding held to the
    tight check of the masters' paint). `plans` defaults to
    font_plan(masters). `outline_cache`: a directory where master_outlines
    keeps outlines by Char, plan and engine code (default: none).

    A shipping build needs masters at the axis ends: past the outermost
    master on an axis the font falls back toward the default. A UserWarning
    names each axis end no master reaches.

    ValueError if masters[0] is not at DEFAULT, two masters share a location,
    a master lies outside AXES, the masters' glyph sets differ (naming the
    glyph and the location of the master that lacks it), or their ligatures
    differ (check_ligatures)."""
    _check_masters(masters)
    ends = uncovered_axis_ends(masters)
    if ends:
        warnings.warn(
            "no master at " + ", ".join(ends) + ": there the font falls back toward the default",
            UserWarning,
            stacklevel=2,
        )
    check_glyph_sets(masters)
    ligatures = check_ligatures(masters)
    features = liga_fea(ligatures) if ligatures else None
    kernings = kerning_union([m.kerning for m in masters])
    if plans is None:
        plans = font_plan(masters, workers)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sources = []
    for m, kerning in zip(masters, kernings):
        outlines, alternates = master_outlines(m, plans, workers, cache=outline_cache)
        path = out_dir / _ufo_name(m.loc)
        write_ufo(
            _master_style(m.loc), outlines, path, upm=upm, alternates=alternates, loc=m.loc,
            kerning=kerning, features=features,
        )
        sources.append((m, path))
    doc = designspace(sources)
    path = out_dir / f"{FILE_STEM}.designspace"
    doc.write(path)
    ttf = out_dir / f"{VF_NAME}.ttf"
    woff2 = out_dir / f"{VF_NAME}.woff2"
    seconds, left = compile_designspace(
        path, ttf, woff2, upm, workers, chars=[master_glyphs(m) for m in masters]
    )

    f = TTFont(ttf)
    return BuildReport(
        ttf=ttf,
        woff2=woff2,
        glyphs=len(f.getGlyphOrder()),
        glyf=len(f.getTableData("glyf")),
        gvar=len(f.getTableData("gvar")),
        woff2_bytes=woff2.stat().st_size,
        masters=len(masters),
        compile_seconds=seconds,
        quantize_left=left,
    )


def main(argv: list[str] | None = None) -> int:
    from tools.space.masters import masters_at

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "variable")
    ap.add_argument("--anchors", nargs="+", default=["cmr10", "cmb10"])
    args = ap.parse_args(argv)
    masters = masters_at([ANCHORS[a] for a in args.anchors])
    rep = build_variable(masters, args.out)
    print(
        f"{rep.ttf}\n{rep.woff2}\n"
        f"masters {rep.masters}  glyphs {rep.glyphs}  glyf {rep.glyf} B  gvar {rep.gvar} B  "
        f"woff2 {rep.woff2_bytes} B ({rep.woff2_bytes / rep.glyphs:.0f} B/glyph)  "
        f"compile {rep.compile_seconds:.1f} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
