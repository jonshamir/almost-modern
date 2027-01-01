"""The variable font build (tools/build/variable.py)."""

import json
import shutil
import time
import warnings

import numpy as np
import pytest
import ufoLib2
from fontTools.designspaceLib import processRules
from fontTools.ttLib import TTFont
from fontTools.varLib.models import normalizeLocation

from tests.shapes import squares_font
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space.branches import BRANCHES, DEFAULT_SIDE, rule_side, switch_rule
from tools.space.masters import Master, font_plan, master_glyphs, masters_at
from tools.build.variable import (
    AXIS_NAMES,
    INSTANCE_NAMES,
    build_variable,
    FIXED_EPOCH,
    check_glyph_sets,
    check_tolerances,
    committed_tolerances,
    check_ligatures,
    compile_designspace,
    designspace_rules,
    head_created,
    location_text,
    NO_PAINT,
    REFIT_UNITS,
    master_deviations,
    uncovered_axis_ends,
)
from tools.build.kerning import font_kerning
from tools.check.shaper_rounding import committed_ttf
from tools.check.shaping import hb_setting
from tools.space.measure import instance

needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def tex(f):
    return pytest.mark.tex(needs_tex(f))


# --- no TeX ----------------------------------------------------------------


def test_instance_names():
    assert INSTANCE_NAMES.keys() == ANCHORS.keys()
    assert INSTANCE_NAMES["cmr10"] == "Regular 10"
    assert INSTANCE_NAMES["cmbx12"] == "Bold Extended 12"
    assert INSTANCE_NAMES["cmsl10"] == "Slanted 10"
    assert INSTANCE_NAMES["cmb10"] == "Bold 10"
    assert INSTANCE_NAMES["cmbxsl10"] == "Bold Extended Slanted 10"
    assert INSTANCE_NAMES["cmr17"] == "Regular 17"
    assert len(set(INSTANCE_NAMES.values())) == 21
    assert not any("cm" in n.lower() for n in INSTANCE_NAMES.values())


def test_location_text():
    assert location_text(ANCHORS["cmb10"]) == "wght=700 wdth=100 opsz=10 slnt=0"
    assert location_text(ANCHORS["cmr17"]) == "wght=400 wdth=100 opsz=17.28 slnt=0"


def test_designspace_rules_are_the_switch_rule():
    rules = designspace_rules()
    assert [r.subs for r in rules] == [[(g, f"{g}.alt")] for g in BRANCHES]
    for rule, g in zip(rules, BRANCHES):
        assert len(rule.conditionSets) == len(switch_rule(g))
        for cs in rule.conditionSets:
            assert cs, "a condition set needs a condition"
            for c in cs:
                lo, hi = AXES[{n: t for t, n in AXIS_NAMES.items()}[c["name"]]]
                assert c.get("minimum", lo) >= lo and c.get("maximum", hi) <= hi
    # the designspace's own evaluation agrees with the rule on a grid
    for wght in range(300, 801, 50):
        for wdth in (80, 90, 100, 110, 115, 120, 125, 135):  # the ends (80, 135) too
            for opsz in (5, 6, 7.5, 9, 10, 11.5, 12, 14, 17.28, 24):
                for slnt in (0, -9.46, -12):
                    loc = Location(wght, wdth, opsz, slnt)
                    named = {AXIS_NAMES[t]: v for t, v in vars(loc).items()}
                    got = processRules(rules, named, list(BRANCHES))
                    want = [f"{g}.alt" if rule_side(g, loc) else g for g in BRANCHES]
                    assert got == want, loc


class _C:
    def __init__(self, code):
        self.code, self.name = code, f"The letter {chr(code)}"


def _stand_in(loc, codes):
    return Master(loc, {c: _C(c) for c in codes}, {c: _C(c) for c in codes})


def test_check_glyph_sets_names_glyph_and_location():
    m0 = _stand_in(DEFAULT, (ord("P"), ord("Q")))
    m1 = _stand_in(ANCHORS["cmb10"], (ord("P"),))
    with pytest.raises(ValueError, match="Q missing at wght=700 wdth=100 opsz=10 slnt=0"):
        check_glyph_sets([m0, m1])
    # the default missing one: named at the default's location
    with pytest.raises(ValueError, match="Q missing at wght=400 wdth=100 opsz=10 slnt=0"):
        check_glyph_sets([_stand_in(DEFAULT, (ord("P"),)), _stand_in(ANCHORS["cmb10"], (ord("P"), ord("Q")))])
    check_glyph_sets([m0, _stand_in(ANCHORS["cmb10"], (ord("Q"), ord("P")))])


def test_build_refuses_bad_master_lists(tmp_path):
    with pytest.raises(ValueError, match="DEFAULT"):
        build_variable([_stand_in(ANCHORS["cmb10"], (ord("P"),))], tmp_path)
    with pytest.raises(ValueError, match="twice"):
        build_variable([_stand_in(DEFAULT, (ord("P"),)), _stand_in(DEFAULT, (ord("P"),))], tmp_path)


def test_uncovered_axis_ends():
    ends = uncovered_axis_ends([_stand_in(DEFAULT, ()), _stand_in(ANCHORS["cmb10"], ())])
    assert ends == [
        "wght=300 (min)", "wght=800 (max)", "wdth=80 (min)", "wdth=135 (max)",
        "opsz=5 (min)", "opsz=24 (max)", "slnt=-12 (min)",
    ]
    corners = [DEFAULT, Location(300, 80, 5, -12), Location(800, 135, 24, 0)]
    assert uncovered_axis_ends([_stand_in(loc, ()) for loc in corners]) == []


def test_build_warns_of_axis_ends_no_master_reaches(tmp_path):
    m0 = _stand_in(DEFAULT, (ord("P"), ord("Q")))
    m1 = _stand_in(ANCHORS["cmb10"], (ord("P"),))
    with pytest.warns(UserWarning, match=r"wght=300 \(min\).*slnt=-12 \(min\)"):
        with pytest.raises(ValueError, match="Q missing"):
            build_variable([m0, m1], tmp_path)


def test_head_created_from_source_date_epoch(monkeypatch):
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    fixed = head_created()
    assert fixed == time.strftime("%Y/%m/%d %H:%M:%S", time.gmtime(FIXED_EPOCH))
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "86400")
    assert head_created() == "1970/01/02 00:00:00"


# --- the two-master font ---------------------------------------------------


@pytest.fixture(scope="module")
def two_masters():
    return masters_at([DEFAULT, ANCHORS["cmb10"]])


@pytest.fixture(scope="module")
def two_plans(two_masters):
    return font_plan(two_masters)


@pytest.fixture(scope="module")
def two_master_font(two_masters, two_plans, tmp_path_factory):
    with pytest.warns(UserWarning, match="no master"):
        return build_variable(two_masters, tmp_path_factory.mktemp("variable"), plans=two_plans)


def _substitutions(font: TTFont, loc: Location) -> dict[str, str]:
    """What the FeatureVariations substitute at `loc`: the first matching
    record's single substitutions."""
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes}
    tags = list(axes)
    norm = normalizeLocation(vars(loc), axes)
    gsub = font["GSUB"].table
    for rec in gsub.FeatureVariations.FeatureVariationRecord:
        conds = rec.ConditionSet.ConditionTable
        if all(
            c.FilterRangeMinValue <= norm[tags[c.AxisIndex]] <= c.FilterRangeMaxValue
            for c in conds
        ):
            out = {}
            for sub in rec.FeatureTableSubstitution.SubstitutionRecord:
                for li in sub.Feature.LookupListIndex:
                    for st in gsub.LookupList.Lookup[li].SubTable:
                        out.update(st.mapping)
            return out
    return {}


@tex
def test_build_two_master_font(two_master_font):
    rep = two_master_font
    f = TTFont(rep.ttf)
    assert [a.axisTag for a in f["fvar"].axes] == ["wght", "wdth", "opsz", "slnt"]
    assert [(a.minValue, a.defaultValue, a.maxValue) for a in f["fvar"].axes] == [
        (*AXES[t][:1], getattr(DEFAULT, t), AXES[t][1]) for t in ("wght", "wdth", "opsz", "slnt")
    ]
    assert len(f["fvar"].instances) == 21
    assert "a.alt" in f.getGlyphOrder() and "GSUB" in f  # feature variations
    assert "seven.alt" in f.getGlyphOrder()
    glyf = f["glyf"]
    assert all(glyf[g].flags[0] & 0x40 for g in f.getGlyphOrder() if glyf[g].numberOfContours > 0)
    assert rep.ttf.name == "ComputerPostmodern[wght,wdth,opsz,slnt].ttf"
    assert rep.woff2.name == "ComputerPostmodern[wght,wdth,opsz,slnt].woff2"
    assert rep.woff2_bytes == rep.woff2.stat().st_size and TTFont(rep.woff2).flavor == "woff2"
    assert rep.masters == 2 and rep.glyphs == len(f.getGlyphOrder())
    assert rep.glyf == len(f.getTableData("glyf")) and rep.gvar == len(f.getTableData("gvar"))
    assert f["head"].unitsPerEm == 2000
    assert (rep.ttf.parent / "ComputerPostmodern.designspace").exists()


@tex
def test_spaces(two_master_font):
    from fontTools.varLib.instancer import instantiateVariableFont

    cmap = TTFont(two_master_font.ttf).getBestCmap()
    assert (cmap[0x20], cmap[0xA0]) == ("space", "uni00A0")
    for loc in (DEFAULT, ANCHORS["cmb10"], Location(550, 100, 10, 0), Location(800, 135, 24, -12)):  # a corner
        f = instantiateVariableFont(TTFont(two_master_font.ttf), vars(loc))
        for name in ("space", "uni00A0"):
            assert f["glyf"][name].numberOfContours == 0, (name, loc)
            assert f["hmtx"][name][0] == 500, (name, loc)


@tex
def test_vertical_metrics(two_master_font):
    f = TTFont(two_master_font.ttf)
    hhea, os2 = f["hhea"], f["OS/2"]
    assert (hhea.ascent, hhea.descent, hhea.lineGap) == (1700, -700, 0)
    assert (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) == (1700, -700, 0)
    assert (os2.usWinAscent, os2.usWinDescent) == (1700, 700)
    assert os2.fsSelection & 1 << 7  # USE_TYPO_METRICS
    # xHeight and capHeight follow Knuth's parameters; the strikeout position
    # (ufo2ft's default, from xHeight) with them, and no line metric varies
    assert {r.ValueTag for r in f["MVAR"].table.ValueRecord} == {"xhgt", "cpht", "stro"}
    assert (os2.sxHeight, os2.sCapHeight) == (861, 1367)


@tex
def test_no_glyph_leaves_the_line_at_the_masters(two_master_font):
    from fontTools.varLib.instancer import instantiateVariableFont

    for loc in (DEFAULT, ANCHORS["cmb10"]):
        glyf = instantiateVariableFont(TTFont(two_master_font.ttf), vars(loc))["glyf"]
        for name in glyf.keys():
            g = glyf[name]
            if g.numberOfContours:
                g.recalcBounds(glyf)
                assert -700 <= g.yMin and g.yMax <= 1700, (name, loc, g.yMin, g.yMax)


@tex
def test_names_have_no_cm(two_master_font):
    f = TTFont(two_master_font.ttf)
    names = [r.toUnicode() for r in f["name"].names]
    assert "Computer Postmodern" in names
    assert not any("cm" in n.lower() for n in names), [n for n in names if "cm" in n.lower()]
    styles = {f["name"].getDebugName(i.subfamilyNameID) for i in f["fvar"].instances}
    assert styles == set(INSTANCE_NAMES.values())
    assert not any("cm" in p.name.lower() for p in two_master_font.ttf.parent.iterdir())


@tex
def test_rules_reach_gsub(two_master_font):
    f = TTFont(two_master_font.ttf)
    gsub = f["GSUB"].table
    tags = {fr.FeatureTag for fr in gsub.FeatureList.FeatureRecord}
    assert tags == {"rvrn", "liga"}
    for loc in (DEFAULT, *ANCHORS.values(), Location(600, 100, 8, 0), Location(800, 135, 5, -12)):  # a corner
        subs = _substitutions(f, loc)
        want = {g: f"{g}.alt" for g in BRANCHES if rule_side(g, loc)}
        assert subs == want, loc


@tex
def test_build_is_reproducible(two_masters, two_master_font, tmp_path):
    """The same designspace and the same masters' characters (their paint,
    which rounding is held to) compiled twice, a second or more apart, give
    the build's bytes: no timestamp gets in."""
    ds = two_master_font.ttf.parent / "ComputerPostmodern.designspace"
    chars = [master_glyphs(m) for m in two_masters]
    outs = []
    for run in ("one", "two"):
        if outs:
            time.sleep(1.1)
        ttf, woff2 = tmp_path / f"{run}.ttf", tmp_path / f"{run}.woff2"
        compile_designspace(ds, ttf, woff2, chars=chars)
        outs.append((ttf.read_bytes(), woff2.read_bytes()))
    assert outs[0][0] == outs[1][0] == two_master_font.ttf.read_bytes()
    assert outs[0][1] == outs[1][1] == two_master_font.woff2.read_bytes()
    head = TTFont(two_master_font.ttf)["head"]
    assert head.modified == head.created


@tex
def test_build_fails_on_missing_glyph(two_masters, tmp_path):
    a, b = (Master(m.loc, dict(m.chars), dict(m.alt_chars)) for m in two_masters)
    del b.chars[ord("Q")]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # the axis ends; tested above
        with pytest.raises(ValueError, match=r"Q.*cmb10|cmb10.*Q|wght=700"):
            build_variable([a, b], tmp_path)


@tex
def test_specimen_shapes_with_the_rules(two_master_font, tmp_path):
    uharfbuzz = pytest.importorskip("uharfbuzz")
    from tools.build.specimen import render, shaped_line

    font = uharfbuzz.Font(uharfbuzz.Face(uharfbuzz.Blob.from_file_path(str(two_master_font.ttf))))
    for wght, a in ((400, "a"), (700, "a.alt")):
        font.set_variations({"wght": wght, "wdth": 100, "opsz": 10, "slnt": 0})
        assert a in shaped_line(font, "Hamburg a7", 600)[2]
    render(two_master_font.ttf, tmp_path / "s.png", "Hamburgefonstiv", [400, 700])
    assert (tmp_path / "s.png").stat().st_size > 0


@tex
def test_rounding_left_no_defect(two_master_font):
    assert two_master_font.quantize_left == {}


@tex
def test_masters_exact_in_the_ttf(two_masters, two_master_font):
    """At a master's location the font's instance has that master's quantized
    coordinates, point for point: nothing (gvar's IUP, delta rounding) moves
    them."""
    ds = two_master_font.ttf.parent / "ComputerPostmodern.designspace"
    chars = [master_glyphs(m) for m in two_masters]
    assert master_deviations(two_master_font.ttf, ds, chars=chars) == {}


def test_master_deviations_finds_a_moved_point(tmp_path):
    """A one-glyph, two-master font whose second master's instance is moved
    by a unit after compiling: master_deviations names it. Synthetic squares
    have no paint (NO_PAINT): rounding is held to their outlines only."""
    from tools.build.variable import compile_designspace, designspace
    from tools.space.masters import Master

    masters = [Master(DEFAULT, {}, {}), Master(ANCHORS["cmb10"], {}, {})]
    sources = []
    for m, size in zip(masters, (100, 140)):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        g = font.newGlyph("square")
        g.width = 200
        pen = g.getPen()
        pen.moveTo((0, 0))
        for p in ((0, size), (size, size), (size, 0)):
            pen.lineTo(p)
        pen.closePath()
        path = tmp_path / f"m{size}.ufo"
        font.save(path)
        sources.append((m, path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    ttf = tmp_path / "t.ttf"
    compile_designspace(ds, ttf, tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    assert master_deviations(ttf, ds, workers=1, chars=NO_PAINT) == {}
    f = TTFont(ttf)
    var = f["gvar"].variations["square"][0]
    var.coordinates[0] = (var.coordinates[0][0] + 1, var.coordinates[0][1])
    f.save(ttf)
    assert master_deviations(ttf, ds, workers=1, chars=NO_PAINT) == {(doc.sources[1].name, "square"): 1.0}


def test_an_interior_master_is_exact(tmp_path):
    """A master inside the others' regions (wght 550, opsz 12, between
    masters at wght 700 and opsz 17.28) gets fractions of their deltas
    there: its coordinates are those fractions plus whole deltas, so that
    the font at its location is exactly them, in the font's own arithmetic
    (F2Dot14 locations and regions: master_model), not up to half a unit
    off (rounded deltas) or a thousandth (the model's unrounded weights)."""
    locs = [
        Location(400, 100, 10, 0),
        Location(700, 100, 10, 0),
        Location(400, 100, 17.28, 0),
        Location(550, 100, 12, 0),
    ]
    ttf, ds = squares_font(tmp_path, locs, [(101, 99), (147, 133), (111, 121), (131, 117)])
    dev = master_deviations(ttf, ds, workers=1, chars=NO_PAINT)
    assert max(dev.values(), default=0.0) < 1e-9, dev


def test_cached_compile_is_byte_identical(tmp_path):
    """The same bytes with no quantize cache, a cold one, a warm one, and a
    fresh one filled by a pool of two workers."""
    _, ds = squares_font(tmp_path, [DEFAULT, ANCHORS["cmb10"]], [(101, 99), (147, 133)])
    out, reps = {}, {}
    for run, kw in (
        ("plain", {}),
        ("cold", {"quantize_cache": tmp_path / "q"}),
        ("warm", {"quantize_cache": tmp_path / "q"}),
        ("pool", {"quantize_cache": tmp_path / "q2"}),
    ):
        reps[run] = compile_designspace(
            ds, tmp_path / f"{run}.ttf", tmp_path / f"{run}.woff2",
            workers=2 if run == "pool" else 1, chars=NO_PAINT, **kw,
        )  # fmt: skip
        out[run] = (tmp_path / f"{run}.ttf").read_bytes(), (tmp_path / f"{run}.woff2").read_bytes()
    assert out["plain"] == out["cold"] == out["warm"] == out["pool"]
    assert (reps["cold"].quantize.computed, reps["cold"].quantize.cached) == (12, 0)
    assert (reps["warm"].quantize.computed, reps["warm"].quantize.cached) == (0, 12)
    assert reps["pool"].quantize.computed == 12 and reps["pool"].quantize.cached == 0
    assert reps["warm"].quantize.cpu_seconds == reps["cold"].quantize.cpu_seconds
    assert reps["plain"].dropped_points == 0 and reps["plain"].seconds > 0


def _split_arc_font(tmp_path):
    """One glyph, two masters (DEFAULT and cmb10): three sides of a square
    and an arc split in three cubics (tests.test_refit.square_with_split_arc,
    at scales 1 and 1.3), which the refit merges into one in both."""
    from tests.test_refit import square_with_split_arc
    from tools.build.variable import designspace

    sources = []
    for m, k in ((Master(DEFAULT, {}, {}), 1.0), (Master(ANCHORS["cmb10"], {}, {}), 1.3)):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        g = font.newGlyph("g")
        g.width = 800
        segments = [[tuple(map(float, p)) for p in s] for s in square_with_split_arc(k)]
        pen = g.getPen()
        pen.moveTo(segments[0][0])
        for s in segments:
            (pen.lineTo if len(s) == 2 else pen.curveTo)(*s[1:])
        pen.closePath()
        path = tmp_path / f"m{k}.ufo"
        font.save(path)
        sources.append((m, path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    return ds


def test_compile_refits_and_stays_exact(tmp_path):
    ds = _split_arc_font(tmp_path)
    rep = compile_designspace(ds, tmp_path / "t.ttf", tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    assert REFIT_UNITS == 0.25 and rep.quantize.merged_knots == 2
    assert master_deviations(tmp_path / "t.ttf", ds, workers=1, chars=NO_PAINT) == {}


def _squares_with_side_midpoints(tmp_path):
    """Two masters (DEFAULT and cmb10) of two glyphs, "square" and "wide":
    a rectangle with a point at the middle of its top side (collinear in
    both masters)."""
    from tools.build.variable import designspace

    sizes = {"square": ((400, 400), (600, 600)), "wide": ((800, 400), (1000, 500))}
    sources = []
    for i, m in enumerate((Master(DEFAULT, {}, {}), Master(ANCHORS["cmb10"], {}, {}))):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        for name, whs in sizes.items():
            w, h = whs[i]
            g = font.newGlyph(name)
            g.width = w + 100
            pen = g.getPen()
            pen.moveTo((0, 0))
            for p in ((0, h), (w // 2, h), (w, h), (w, 0)):
                pen.lineTo(p)
            pen.closePath()
        path = tmp_path / f"m{i}.ufo"
        font.save(path)
        sources.append((m, path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    return ds


def test_drop_keeps_masters_exact(tmp_path):
    ds = _squares_with_side_midpoints(tmp_path)
    rep = compile_designspace(ds, tmp_path / "t.ttf", tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    assert rep.dropped_points == 2
    assert rep.dropped_by_glyph == {"square": {"collinear": 1}, "wide": {"collinear": 1}}
    assert len(TTFont(tmp_path / "t.ttf")["glyf"]["square"].coordinates) == 4
    assert master_deviations(tmp_path / "t.ttf", ds, workers=1, chars=NO_PAINT) == {}


def test_tolerances_are_checked(tmp_path):
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps({"glyphs": {"o": 2.0}}))
    with pytest.raises(ValueError, match="o"):
        committed_tolerances(bad)
    with pytest.raises(ValueError, match="nosuch"):
        check_tolerances({"nosuch": 1.0, "g0": 0.5}, ["g0", "g1"])
    check_tolerances({"g0": 0.5}, ["g0", "g1"])
    _, ds = squares_font(tmp_path, [DEFAULT, ANCHORS["cmb10"]], [(101, 99), (147, 133)], glyphs=2)
    rep = compile_designspace(ds, tmp_path / "t.ttf", tmp_path / "t.woff2", workers=1, chars=NO_PAINT, tolerances={})
    assert rep.quantize.tolerances == {"g0": 0.25, "g1": 0.25}   # unnamed glyphs: the floor


def test_committed_tolerances_reads_floats_and_a_missing_table(tmp_path):
    assert committed_tolerances(tmp_path / "missing.json") == {}
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"glyphs": {"o": 1, "g": 0.5}}))
    got = committed_tolerances(path)
    assert got == {"o": 1.0, "g": 0.5} and all(type(v) is float for v in got.values())  # repr: the cache key


def test_none_reads_the_committed_table(tmp_path, monkeypatch):
    from tools.build import variable

    table = tmp_path / "t.json"
    table.write_text(json.dumps({"glyphs": {"g1": 1.0}}))
    monkeypatch.setattr(variable, "TOLERANCES", table)
    _, ds = squares_font(tmp_path, [DEFAULT, ANCHORS["cmb10"]], [(101, 99), (147, 133)], glyphs=2)
    rep = compile_designspace(ds, tmp_path / "t.ttf", tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    assert rep.quantize.tolerances == {"g0": 0.25, "g1": 1.0}


def test_compile_and_deviations_require_the_paint_or_no_paint(tmp_path):
    """Leaving the characters out is not possible: rounding held to the
    paint and rounding held to the outline only give different fonts."""
    with pytest.raises(TypeError, match="chars"):
        compile_designspace(tmp_path / "t.designspace", tmp_path / "t.ttf", tmp_path / "t.woff2")
    with pytest.raises(TypeError, match="chars"):
        master_deviations(tmp_path / "t.ttf", tmp_path / "t.designspace")


def _edge_font(tmp_path):
    """Two masters of one glyph whose right edge, at x = 100.4 and 120.4, is
    1.9 units inside its reference ink: plain rounding (to 100, 120) takes
    it 2.3 units off, past the tight check."""
    from tools.build.variable import designspace

    sources = []
    for m, x in ((Master(DEFAULT, {}, {}), 100.4), (Master(ANCHORS["cmb10"], {}, {}), 120.4)):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        g = font.newGlyph("edge")
        g.width = 200
        pen = g.getPen()
        pen.moveTo((0, 0))
        for p in ((0, 100), (x, 100), (x, 0)):
            pen.lineTo(p)
        pen.closePath()
        path = tmp_path / f"m{x}.ufo"
        font.save(path)
        sources.append((m, path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    ink = [
        {"edge": [np.array([(0, 0), (x, 0), (x, 100), (0, 100)], dtype=float)]}
        for x in (102.3, 122.3)
    ]
    return ds, ink


def test_reproducing_without_the_paint_changes_the_bytes(tmp_path, monkeypatch):
    """Where the paint pass changes the outline, a compile without it gives
    other bytes: the reproducibility check (the same chars, the same bytes)
    would catch a build that dropped it. The reference ink here is a
    polygon (PolygonInk stands in for PaintInk)."""
    import tools.build.quantize as quantize

    monkeypatch.setattr(quantize, "PaintInk", quantize.PolygonInk)
    ds, ink = _edge_font(tmp_path)
    out = {}
    for run, chars in (("paint", ink), ("again", ink), ("none", NO_PAINT)):
        ttf = tmp_path / f"{run}.ttf"
        compile_designspace(ds, ttf, tmp_path / f"{run}.woff2", workers=1, chars=chars)
        out[run] = ttf.read_bytes()
    assert out["paint"] == out["again"]
    assert out["none"] != out["paint"]
    xs = sorted({x for x, _ in TTFont(tmp_path / "paint.ttf")["glyf"]["edge"].coordinates})
    assert xs == [0, 101]


# DEFAULT, wght 700 (normalized 0.75), opsz 17.28 and an interior master at
# wght 550 (0.375) opsz 12: there the wght master's delta weighs exactly 0.5
HALF_LOCS = [
    Location(400, 100, 10, 0),
    Location(700, 100, 10, 0),
    Location(400, 100, 17.28, 0),
    Location(550, 100, 12, 0),
]


def _half_font(tmp_path, rights, widths, instances):
    """One square glyph `g`, its right edge at `rights` and its advance
    `widths` per HALF_LOCS master, with named instances at the masters
    `instances` (indexes), compiled without paint."""
    from fontTools.designspaceLib import InstanceDescriptor
    from tools.build.variable import _named, designspace

    sources = []
    for i, (loc, right, width) in enumerate(zip(HALF_LOCS, rights, widths)):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        g = font.newGlyph("g")
        g.width = width
        pen = g.getPen()
        pen.moveTo((10, 0))
        for p in ((10, 100), (right, 100), (right, 0)):
            pen.lineTo(p)
        pen.closePath()
        path = tmp_path / f"m{i}.ufo"
        font.save(path)
        sources.append((Master(loc, {}, {}), path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = [
        InstanceDescriptor(familyName="T", styleName=f"i{i}", designLocation=_named(HALF_LOCS[i]))
        for i in instances
    ]
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    ttf = tmp_path / "t.ttf"
    compile_designspace(ds, ttf, tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    return ttf, ds, doc


def _instance_glyph(ttf, loc):
    from fontTools.varLib.instancer import instantiateVariableFont

    f = instantiateVariableFont(TTFont(ttf), {t: getattr(loc, t) for t in ("wght", "wdth", "opsz", "slnt")})
    return f["glyf"]["g"].getCoordinates(f["glyf"])[0], f["hmtx"]["g"][0]


def test_an_interior_master_on_a_half_is_exact(tmp_path):
    """The interior master's base is 100.5 in x (the wght master's delta
    of 1, weighed 0.5), so its right edge is 100.5 plus whole numbers:
    103.5. varLib reads each master rounded (otRound: 104) before taking
    deltas, which would make that delta round(3.5) = 4 and the font 104.5
    there; the font is the master's coordinates exactly."""
    ttf, ds, _ = _half_font(tmp_path, [100, 101, 100, 103.2], [300] * 4, [0, 3])
    coords, _ = _instance_glyph(ttf, HALF_LOCS[3])
    assert sorted({x for x, _ in coords}) == [10, 103.5]
    dev = master_deviations(ttf, ds, workers=1, chars=NO_PAINT)
    assert max(dev.values(), default=0.0) < 1e-9, dev


def test_an_interior_master_advance_is_exact_on_a_half(tmp_path):
    """Advances are whole: at the interior master the base is 200.5 (the
    wght master's 201, weighed 0.5), and varLib's delta, round(200 - 200.5)
    = 0, leaves its advance at 200.5, which rounds to 201. The delta is
    chosen in the font's arithmetic instead (-1: 199.5, which rounds to
    200), and every master's advance is its own."""
    ttf, ds, doc = _half_font(tmp_path, [100, 110, 100, 105], [200, 201, 200, 200], [0, 3])
    assert [_instance_glyph(ttf, loc)[1] for loc in HALF_LOCS] == [200, 201, 200, 200]
    dev = master_deviations(ttf, ds, workers=1, chars=NO_PAINT)
    assert max(dev.values(), default=0.0) < 1e-9, dev


def test_hvar_is_the_phantom_points(tmp_path):
    """HVAR (what shapers read) gives the advances gvar's phantom points
    give (what the instancer reads), at the masters and between them."""
    from fontTools.misc.fixedTools import floatToFixedToFloat
    from fontTools.misc.roundTools import otRound
    from fontTools.varLib.varStore import VarStoreInstancer

    ttf, _, _ = _half_font(tmp_path, [100, 110, 100, 105], [200, 201, 200, 200], [0, 3])
    font = TTFont(ttf)
    hvar = font["HVAR"].table
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes}
    gid = font.getGlyphID("g")
    index = hvar.AdvWidthMap.mapping["g"] if hvar.AdvWidthMap else gid
    for loc in HALF_LOCS + [Location(500, 100, 14, 0), Location(650, 100, 20, 0)]:
        at = {t: getattr(loc, t) for t in ("wght", "wdth", "opsz", "slnt")}
        n = {t: floatToFixedToFloat(v, 14) for t, v in normalizeLocation(at, axes).items()}
        shaped = otRound(font["hmtx"]["g"][0] + VarStoreInstancer(hvar.VarStore, font["fvar"].axes, n)[index])
        assert shaped == _instance_glyph(ttf, loc)[1], loc


def _kern_font(tmp_path, kerns):
    """Two square glyphs `g` and `h` per HALF_LOCS master, the pair (g, h)
    kerned `kerns` (by master), compiled without paint."""
    from tools.build.variable import designspace

    sources = []
    for i, loc in enumerate(HALF_LOCS):
        font = ufoLib2.Font()
        font.info.unitsPerEm = 2000
        for name, code in (("g", 0x67), ("h", 0x68)):
            g = font.newGlyph(name)
            g.unicodes = [code]
            g.width = 200
            pen = g.getPen()
            pen.moveTo((10, 0))
            for p in ((10, 100), (100, 100), (100, 0)):
                pen.lineTo(p)
            pen.closePath()
        font.kerning[("g", "h")] = kerns[i]
        path = tmp_path / f"m{i}.ufo"
        font.save(path)
        sources.append((Master(loc, {}, {}), path))
    doc = designspace(sources)
    doc.rules = []
    doc.instances = []
    ds = tmp_path / "t.designspace"
    doc.write(ds)
    ttf = tmp_path / "t.ttf"
    compile_designspace(ds, ttf, tmp_path / "t.woff2", workers=1, chars=NO_PAINT)
    return ttf, ds, doc


def test_an_interior_master_kern_is_exact_on_a_half(tmp_path):
    """At the interior master the base is -19.5 (the wght master's delta
    of 1, weighed 0.5): varLib's delta there, round(-20 - -19.5) = 0, leaves
    -19.5, which rounds (otRound) to -19. The delta is chosen in the font's
    arithmetic instead (-1: -20.5, which rounds to -20)."""
    from fontTools.varLib.instancer import instantiateVariableFont

    from tools.build.kerning import font_kerning

    ttf, _, _ = _kern_font(tmp_path, [-20, -19, -20, -20])
    got = [font_kerning(instantiateVariableFont(TTFont(ttf), vars(loc)))[("g", "h")] for loc in HALF_LOCS]
    assert got == [-20, -19, -20, -20]


def test_without_exact_kerning_the_half_misses(tmp_path, monkeypatch):
    from fontTools.varLib.instancer import instantiateVariableFont

    from tools.build import variable
    from tools.build.kerning import font_kerning

    monkeypatch.setattr(variable, "exact_kerning", lambda *a, **k: None)
    ttf, _, _ = _kern_font(tmp_path, [-20, -19, -20, -20])
    assert font_kerning(instantiateVariableFont(TTFont(ttf), vars(HALF_LOCS[3])))[("g", "h")] != -20


def test_exact_kerning_refuses_a_pair_it_has_no_kerns_for(tmp_path):
    """A pair record that is in no master's kerning is an error, not a
    kern left as varLib made it."""
    from tools.build.variable import exact_kerning
    from tools.build.quantize import master_model, variation_model

    ttf, _, doc = _kern_font(tmp_path, [-20, -19, -20, -20])
    with pytest.raises(ValueError, match="'g', 'h'"):
        exact_kerning(TTFont(ttf), [{}] * 4, master_model(doc), variation_model(doc).supports)


def test_build_packages_are_pinned():
    import tomllib

    from tools.build.variable import PINNED, ROOT, check_pinned, installed_versions

    assert installed_versions() == PINNED
    # the bytes also follow the engine's arithmetic and quantize's ndimage
    assert {"numpy", "scipy"} <= set(PINNED)
    check_pinned()
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    for name, v in PINNED.items():
        assert f"{name.lower()}=={v}" in [d.lower() for d in deps]
    with pytest.raises(RuntimeError, match="ufo2ft 9.9"):
        check_pinned({**PINNED, "ufo2ft": "9.9"})


def test_varlib_deltas_are_read_by_support():
    """exact_variations reads varLib's deltas by region: a region varLib left
    out (all its deltas zero) is zeros; a region that is none of the model's
    supports, or a delta list of the wrong length, is an error, not zeros."""
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    from tools.build.variable import varlib_by_support

    supports = [{}, {"wght": (0.0, 1.0, 1.0)}, {"opsz": (0.0, 1.0, 1.0)}]
    tv = TupleVariation({"opsz": (0.0, 1.0, 1.0)}, [(1, 2), None, (3, 4)])
    assert varlib_by_support([tv], supports, 3) == [[(0, 0)] * 3, [(0, 0)] * 3, [(1, 2), (0, 0), (3, 4)]]
    other = TupleVariation({"wdth": (0.0, 1.0, 1.0)}, [(1, 2), (0, 0), (3, 4)])
    with pytest.raises(ValueError, match="wdth"):
        varlib_by_support([tv, other], supports, 3)
    with pytest.raises(ValueError, match="coordinates"):
        varlib_by_support([tv], supports, 4)


@tex
def test_named_instance_advances_are_the_tfm_widths():
    """At every fvar named instance of the committed font, each glyph's
    advance (rvrn applied, as a shaper sees it) is round(TFM width) of the
    Knuth font the instance is named for, from METAFONT running the shipped
    design (review focus 5). Needs the build."""
    from tools.build.glyphs import glyph_identity
    from tools.space.generate import chars_at, reference_at
    from tools.space.measure import fvar_location, instance

    ttf = committed_ttf()
    if ttf is None:
        pytest.skip("needs the committed font: python -m tools.space.place --build-only")
    font = TTFont(ttf)
    tags = [a.axisTag for a in font["fvar"].axes]
    by_style = {v: k for k, v in INSTANCE_NAMES.items()}
    seen = set()
    for inst in font["fvar"].instances:
        style = font["name"].getDebugName(inst.subfamilyNameID)
        anchor = by_style[style]
        loc = Location(*(inst.coordinates[t] for t in ("wght", "wdth", "opsz", "slnt")))
        assert tags == ["wght", "wdth", "opsz", "slnt"]
        assert loc == fvar_location(ANCHORS[anchor]), anchor
        glyphs = instance(ttf, loc)
        _, widths = reference_at(ANCHORS[anchor])
        chars = chars_at(ANCHORS[anchor])
        bad = []
        for code, ch in sorted(chars.items()):
            name = glyph_identity(ch.name)[0]
            if glyphs[name].advance != round(widths[code]):
                bad.append(f"{name} {glyphs[name].advance} != {round(widths[code])}")
        assert not bad, f"{anchor}: " + ", ".join(bad)
        seen.add(anchor)
    assert seen == set(ANCHORS)


# --- kerning and liga ------------------------------------------------------


@tex
def test_kerning_reaches_gpos(two_masters, two_master_font):
    from fontTools.varLib.instancer import instantiateVariableFont

    for m in two_masters:
        inst = instantiateVariableFont(TTFont(two_master_font.ttf), vars(m.loc))
        got = font_kerning(inst)
        assert {p: v for p, v in got.items() if v} == {p: v for p, v in m.kerning.items() if v}


@tex
def test_office_forms_ffi(two_master_font):
    pytest.importorskip("uharfbuzz")
    s = hb_setting(two_master_font.ttf, DEFAULT, "office (off)")
    assert [n for n, _ in s] == ["o", "f_f_i", "c", "e", "space", "parenleft", "o", "f_f", "parenright"]


@tex
@pytest.mark.parametrize("loc, formed", [
    (Location(400, 100, 5, 0), False), (Location(400, 100, 5.6, 0), True),
    (ANCHORS["cmbx5"], True), (Location(560, 100, 5, 0), True),
    # the region's bounds themselves form them (ruling B7)
    (Location(400, 100, 5.5, 0), True), (Location(550, 100, 5, 0), True)])
def test_ligatures_off_only_in_the_ligs1_region(two_master_font, loc, formed):
    pytest.importorskip("uharfbuzz")
    names = [n for n, _ in hb_setting(two_master_font.ttf, loc, "office")]
    assert ("f_f_i" in names) == formed and len(names) == (4 if formed else 6)


@tex
def test_alt_a_and_no_ligatures_together(two_master_font):
    pytest.importorskip("uharfbuzz")
    assert rule_side("a", Location(520, 100, 5, 0)) != DEFAULT_SIDE["a"]
    names = [n for n, _ in hb_setting(two_master_font.ttf, Location(520, 100, 5, 0), "affable")]
    assert names == ["a.alt", "f", "f", "a.alt", "b", "l", "e"]
    names = [n for n, _ in hb_setting(two_master_font.ttf, Location(520, 100, 6, 0), "affable")]
    assert names == ["a.alt", "f_f", "a.alt", "b", "l", "e"]


@tex
def test_k_a_is_texs_first_kern(two_master_font):
    """TeX takes the first lig/kern instruction for a pair: k a is -u#
    (-111 at cmr10, the default), not w's -56 after it in roman.mf:38."""
    k = font_kerning(TTFont(two_master_font.ttf))
    assert (k[("k", "a")], k[("v", "a")], k[("w", "a")]) == (-111, -111, -56)


@tex
def test_alt_a_keeps_the_kerns_of_a(two_masters, two_master_font):
    pytest.importorskip("uharfbuzz")
    cmb10 = two_masters[1]
    (a, adv), _ = hb_setting(two_master_font.ttf, cmb10.loc, "av")
    width = instance(two_master_font.ttf, cmb10.loc)["a"].advance   # a.alt's outline and advance
    assert a == "a.alt" and adv == width + cmb10.kerning[("a", "v")] != width


def test_check_ligatures_names_the_odd_master():
    ms = [Master(DEFAULT, {}, {}, ligatures={("f", "i"): "f_i"}),
          Master(ANCHORS["cmb10"], {}, {}, ligatures={})]
    with pytest.raises(ValueError, match="wght=700"):
        check_ligatures(ms)
