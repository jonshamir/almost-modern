import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from shapes import polygon_segs, rect_segs

from tools.build.glyphs import PHASE1_SCOPE
from tools.check import compare, phase1
from tools.check.compare import LOOSE_UNITS, GlyphCheck
from tools.check.make_reference import ROOT
from tools.check.phase1 import (
    FONTS,
    Compatibility,
    FontReport,
    check_font,
    choose_defaults,
    flip_kinds,
    metrics_mismatches,
    outline_stats,
    report_markdown,
    signature_flips,
    signature_hash,
    sweep,
)
from tools.geom.engine import EngineConfig
from tools.geom.negative import cut_piece
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.space.masters import compat_signature
from tools.space.params import driver_text, read_params

DATA = ROOT / "notes" / "phase1-data.md"
needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def tex(f):
    return pytest.mark.tex(needs_tex(f))


# stored signatures: (Outline.signature(), per-contour reversed flags)
SIG_A = (((0, ((("seg", 1),),)),), ((False,),))
SIG_B = (((0, ((("seg", 1), ("join", 2)),)),), ((False,),))
SIG_A_TURNED = (SIG_A[0], ((True,),))


def fake_report(font, signatures, checks=None) -> FontReport:
    return FontReport(
        font=font,
        checks=checks or {},
        signatures=signatures,
        zero_length=0,
        overlapping_contours=0,
        ufo=Path("/nowhere"),
    )


def no_compat(fonts, tmp):
    return Compatibility(["cmr10", *(f for f in fonts if f != "cmr10")])


@pytest.fixture
def compat_ok(monkeypatch):
    """main() without the planned compatibility check (it runs TeX and builds)."""
    monkeypatch.setattr(phase1, "planned_compatibility", no_compat)


def test_fonts_and_no_allowed_flips():
    # the a's flip is carried by a.alt, fl's and ffl's by the plan
    assert FONTS == ["cmr10", "cmb10", "cmr5", "cmr17"]
    assert not hasattr(phase1, "ALLOWED_FLIPS")


def test_signature_flips_skip_missing():
    # planned signatures by font, then by glyph name
    sigs = {
        "cmr10": {"f_f": SIG_A, "a": SIG_A},
        "cmr5": {"arrowup": SIG_B},  # no ff in cmr5
        "cmb10": {"f_f": SIG_A},
    }
    assert signature_flips(sigs) == []
    assert signature_flips({}) == []


def test_signature_flips_find_structure_direction_and_lines():
    lines_a = (*SIG_A, (((True,),),))
    lines_b = (*SIG_A, (((False,),),))
    sigs = {
        "cmr10": {"b": SIG_A, "c": SIG_A, "d": SIG_A, "e": lines_a},
        "cmr17": {"b": SIG_B, "c": SIG_A_TURNED, "d": SIG_A, "e": lines_b},
    }
    assert signature_flips(sigs) == [("cmr17", "b"), ("cmr17", "c"), ("cmr17", "e")]
    assert flip_kinds(sigs) == {
        ("cmr17", "b"): "structure",
        ("cmr17", "c"): "direction",
        ("cmr17", "e"): "lines",
    }


def test_signature_flips_cover_every_glyph():
    # no scope: a glyph outside Phase 1's 91 names flips like any other
    assert "The ligature ff" not in PHASE1_SCOPE
    sigs = {"cmr10": {"f_f": SIG_A}, "cmr17": {"f_f": SIG_B}}
    assert signature_flips(sigs) == [("cmr17", "f_f")]


def test_signature_flips_compare_with_cmr10_wherever_it_is_listed():
    sigs = {"cmr17": {"b": SIG_B}, "cmr5": {"b": SIG_B}, "cmr10": {"b": SIG_A}}
    assert signature_flips(sigs) == [("cmr17", "b"), ("cmr5", "b")]


def _cut_square(cutter) -> Outline:
    """An 8-element square, cut by `cutter`: which elements survive depends on
    where the cutter crosses, the element kinds and counts do not."""
    corners = [(0, 0), (40, 0), (80, 0), (80, 40), (80, 80), (40, 80), (0, 80), (0, 40)]
    segs = polygon_segs(corners)
    piece = Piece(0, "fill", [Contour([Element("seg", i, s[None]) for i, s in enumerate(segs)])])
    piece.contours = cut_piece(piece, cutter, 2)
    return Outline(0, "The letter b", 100.0, [piece])


def test_signature_flips_see_which_source_elements_a_cut_keeps():
    # cutter A takes elements 7 and 0, cutter B elements 0 and 1: both leave
    # six segs and a cut, but not the same six
    a = _cut_square(rect_segs(-10, -10, 50, 50))
    b = _cut_square(rect_segs(-10, -10, 90, 20))
    assert [e.src for e in a.pieces[0].contours[0].elements] == [1, 2, 3, 4, 5, 6, -1]
    assert [e.src for e in b.pieces[0].contours[0].elements] == [2, 3, 4, 5, 6, 7, -1]
    sigs = {"cmr10": {"b": compat_signature(a)}, "cmr17": {"b": compat_signature(b)}}
    assert flip_kinds(sigs) == {("cmr17", "b"): "structure"}


def test_a_turned_contour_is_a_direction_flip_not_a_structure_flip():
    square = _cut_square(rect_segs(-10, -10, 50, 50))
    turned = Outline(0, "The letter b", 100.0, [Piece(0, "fill", [_square(0, 10).turned()])])
    plain = Outline(0, "The letter b", 100.0, [Piece(0, "fill", [_square(0, 10)])])
    assert plain.signature() == turned.signature()
    sigs = {"cmr10": {"b": compat_signature(plain)}, "cmr17": {"b": compat_signature(turned)}}
    assert flip_kinds(sigs) == {("cmr17", "b"): "direction"}
    assert square.signature() != plain.signature()


def _line(a, b) -> np.ndarray:
    a, b = np.array(a, float), np.array(b, float)
    return np.array([a, a + (b - a) / 3, b - (b - a) / 3, b])


def _square(x0, size, extra=None) -> Contour:
    pts = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float) * size + (x0, 0)
    elements = [
        Element("seg", i, _line(pts[i], pts[(i + 1) % 4])[None]) for i in range(4)
    ]
    if extra is not None:  # a zero-length cubic at the first corner
        elements.insert(1, Element("join", 1, np.repeat(pts[1][None], 4, 0)[None]))
    return Contour(elements)


def test_outline_stats_count_points_zero_length_and_overlaps():
    out = Outline(
        0,
        "The letter b",
        100.0,
        [
            Piece(0, "fill", [_square(0, 10, extra=True)]),
            Piece(1, "fill", [_square(5, 10)]),  # overlaps piece 0
            Piece(2, "fill", [_square(50, 10)]),  # alone
        ],
    )
    stats = outline_stats(out)
    assert stats.points == 3 * 13
    assert stats.zero_length == 1
    assert stats.overlapping_contours == 2


def test_outline_stats_touching_is_not_overlapping():
    out = Outline(
        0,
        "x",
        100.0,
        [Piece(0, "fill", [_square(0, 10)]), Piece(1, "fill", [_square(10, 10)])],
    )
    assert outline_stats(out).overlapping_contours == 0


def test_choose_defaults_smallest_point_count_meeting_tight():
    rows = [
        (1, 1, 2.5, 100),  # too far
        (2, 1, 1.5, 300),
        (1, 2, 2.0, 200),  # meets (<= 2.0), fewest points
        (3, 3, 0.5, 900),
    ]
    assert choose_defaults(rows) == (1, 2)
    assert choose_defaults([(1, 1, 2.5, 100)]) is None


def _check(name, ok=True, tight=0.5, loose=1.0, unresolved=()) -> GlyphCheck:
    return GlyphCheck(
        name=name,
        tight=tight,
        loose=loose,
        ref_loose=1.0,
        loose_ok=ok,
        topo_ok=True,
        vanished=[],
        unresolved=list(unresolved),
        ok=ok,
    )


def test_report_lists_failures_flips_and_unresolved():
    checks = {
        "The letter Q": _check("The letter Q", ok=False, tight=3.54),
        "The letter b": _check("The letter b", unresolved=[(3, 1, "dish→cut")]),
    }
    r10 = fake_report("cmr10", {"The letter b": SIG_A}, checks)
    r17 = fake_report("cmr17", {"The letter b": SIG_A}, checks)
    compat = Compatibility(
        ["cmr10", "cmr17"],
        {"cmr10": {"b": SIG_A, "Q": SIG_A}, "cmr17": {"b": SIG_A_TURNED}},
        plan_errors={"a.alt": "PlanError: a.alt: the masters' paint items differ"},
        build_errors={("cmr17", "Q"): "PlanError: The letter Q: its paint items are not the plan's"},
    )
    text = report_markdown(
        [r10, r17], sweep_rows=[(2, 2, 3.54, 1000)], chosen=None, compat=compat
    )
    assert "The letter Q" in text
    assert "3.54" in text
    assert "dish→cut" in text
    assert "No (k, m) meets" in text
    section = text.split("### Compatibility: planned against cmr10")[1].split("###")[0]
    assert "Masters: cmr10, cmr17" in section
    assert "- cmr17 b: direction flip" in section
    assert "- a.alt: cannot be planned: PlanError: a.alt: the masters' paint" in section
    assert "- cmr17 Q: planned build failed: PlanError" in section
    assert "Allowed" not in text
    assert phase1.compatibility_failures(compat) == 3


def test_report_lists_loose_only_failures_and_crossing_strokes():
    b = _check("The letter B", ok=False, tight=0.5, loose=30.0)
    b.ref_loose = 24.02
    rep = fake_report("cmr5", {}, {"The letter B": b})
    rep.gap_spots = {"The letter B": (24.02, (1200.5, 714.5), "GF edge far from paint")}
    rep.crossing = {"The letter Q": [(1, [2, 6])]}
    text = report_markdown([rep])
    loose = text.split("### Failing glyphs: loose only")[1].split("###")[0]
    assert "| cmr5 | The letter B | 30.00 | 24.02 | 26.02 | (1200.5, 714.5)" in loose
    other = text.split("tight, topology, vanished, unresolved")[1].split("###")[0]
    assert "The letter B" not in other
    assert "cmr5 The letter Q: filldraw 1, segments [2, 6]" in text


def test_loose_only_requires_every_other_check_to_pass():
    far = _check("The letter B", ok=False, loose=30.0)
    far.ref_loose = 24.02
    tight = _check("The letter c", ok=False, loose=8.0, tight=3.0)
    no_gf = _check("The letter e", ok=False, loose=float("nan"))
    no_gf.ref_loose = float("nan")
    checks = {c.name: c for c in (far, tight, no_gf)}
    text = report_markdown([fake_report("cmr5", {}, checks)])
    loose = text.split("### Failing glyphs: loose only")[1].split("###")[0]
    other = text.split("tight, topology, vanished, unresolved")[1].split("###")[0]
    assert "The letter B" in loose and "The letter B" not in other
    for name in ("The letter c", "The letter e"):
        assert name in other and name not in loose
    assert "loose 8.00 > limit 6.00 (ref_loose 1.00)" in other


def test_report_and_main_need_no_scope(tmp_path, monkeypatch, compat_ok):
    # a font of one glyph, all ok, passes: no scope name is required
    def one_glyph(font, cfg, tmp, out_dir, pool=None):
        return fake_report(font, {}, {"The letter b": _check("The letter b")})

    monkeypatch.setattr(phase1, "check_font", one_glyph)
    out = tmp_path / "data.md"
    assert phase1.main(["--fonts", "cmr10", "--out", str(out)]) == 0
    assert "Missing" not in out.read_text()


@pytest.mark.parametrize("ref_loose, count", [(1.0, 0), (10.0, 1)])
def test_main_summary_counts_reference_gaps(tmp_path, monkeypatch, capsys, compat_ok, ref_loose, count):
    def one_glyph(font, cfg, tmp, out_dir, pool=None):
        b = _check("The letter b")
        b.ref_loose = ref_loose
        return fake_report(font, {}, {b.name: b})

    monkeypatch.setattr(phase1, "check_font", one_glyph)
    # a gap is evidence, not a verdict: the glyph is ok and the run passes
    assert phase1.main(["--fonts", "cmr10", "--out", str(tmp_path / "d.md")]) == 0
    assert f"cmr10: reference gaps (ref_loose > 6): {count}\n" in capsys.readouterr().out


def test_main_fails_on_a_code_metafont_has_and_metapost_did_not_build(tmp_path, monkeypatch, compat_ok):
    def fake_check_font(font, cfg, tmp, out_dir, pool=None):
        rep = _all_ok(font, cfg, tmp, out_dir)
        rep.missing = [81]
        return rep

    monkeypatch.setattr(phase1, "check_font", fake_check_font)
    out = tmp_path / "data.md"
    assert phase1.main(["--fonts", "cmr10", "--out", str(out)]) == 1
    assert "cmr10: Missing from the font: code 81" in out.read_text()


def test_overlay_driver_runs_for_load_chars(tmp_path, monkeypatch):
    seen = {}

    class Done(Exception):
        pass

    def fake_run_mp(job, outdir, knuth=None, overlay=None, search=None):
        assert not job.startswith(("cm", "am"))
        (driver,) = [d / f"{job}.mf" for d in search or [] if (d / f"{job}.mf").exists()]
        seen["text"] = driver.read_text(encoding="latin-1")
        raise Done

    monkeypatch.setattr(phase1, "run_mp", fake_run_mp)
    for font in ["cmr10", "cmr5"]:
        with pytest.raises(Done):
            phase1.load_chars(font, tmp_path)
        assert seen["text"] == driver_text(read_params(font), "overlay")


def test_metrics_mismatches_are_advances_that_round_off_the_tfm_width():
    rep = fake_report("cmr10", {})
    rep.widths = {
        "The letter i": (551.98, 555.56),  # 552 against 556
        "The letter o": (1000.0, 1000.00),
        "The letter m": (1666.4, 1666.67),  # 1666 against 1667
    }
    assert metrics_mismatches(rep) == [
        ("The letter i", 552, 556),
        ("The letter m", 1666, 1667),
    ]


def test_main_fails_on_an_advance_off_the_tfm_width(tmp_path, monkeypatch, compat_ok):
    def fake_check_font(font, cfg, tmp, out_dir, pool=None):
        rep = _all_ok(font, cfg, tmp, out_dir)
        rep.widths = {"The letter i": (551.98, 555.56), "The letter o": (1000.0, 1000.0)}
        return rep

    monkeypatch.setattr(phase1, "check_font", fake_check_font)
    out = tmp_path / "data.md"
    assert phase1.main(["--fonts", "cmr10", "--out", str(out)]) == 1
    text = out.read_text()
    assert "| cmr10 | 1/2 |" in text.split("### Metrics")[1]
    assert "cmr10 The letter i: advance 552, TFM width 556" in text
    monkeypatch.setattr(phase1, "check_font", _all_ok)
    assert phase1.main(["--fonts", "cmr10", "--out", str(out)]) == 0


def test_signature_hash_is_short_and_sees_structure_and_direction():
    h = signature_hash(SIG_A)
    assert re.fullmatch(r"[0-9a-f]{8}", h)
    assert h == signature_hash(SIG_A)
    assert len({h, signature_hash(SIG_B), signature_hash(SIG_A_TURNED)}) == 3


def test_report_has_a_per_glyph_table_per_font():
    name = "The letter b"
    rep = fake_report("cmr10", {name: SIG_A}, {name: _check(name, tight=0.5, loose=1.25)})
    rep.codes = {name: 98}
    rep.stats = {name: phase1.OutlineStats(points=39, zero_length=1, overlapping_contours=2)}
    rep.widths = {name: (1111.1, 1111.11), "The letter b with extras": (5.0, 5.0)}
    other = fake_report("cmr17", {}, {})
    text = report_markdown([rep, other])
    table = text.split("### Per glyph: cmr10")[1].split("###")[0]
    assert (
        "| code | glyph | tight | loose | ref_loose | signature | zero-length "
        "| overlapping | points | advance / TFM |"
    ) in table
    row = f"| 98 | {name} | 0.50 | 1.25 | 1.00 | {signature_hash(SIG_A)} | 1 | 2 | 39 | 1111 / 1111 |"
    assert row in table
    assert "with extras" not in table  # checked glyphs only
    assert "### Per glyph: cmr17" in text


def test_report_lists_reference_gaps_with_no_exceptions():
    b = _check("The letter B", ok=False, loose=24.02)
    b.ref_loose = 24.02
    rep = fake_report("cmr5", {}, {"The letter B": b})
    rep.codes = {"The letter B": 66}
    text = report_markdown([rep])
    gaps = text.split("### Reference gaps")[1].split("###")[0]
    assert "| cmr5 | 66 | The letter B | 24.02 | 24.02 |" in gaps
    assert "LOOSE_EXCEPTIONS" not in text and "exceptions in force" not in text


def test_no_loose_exceptions_remain():
    assert not hasattr(compare, "LOOSE_EXCEPTIONS")
    assert not hasattr(phase1, "LOOSE_EXCEPTIONS")


@tex
def test_sweep_rows_are_k_m_worst_points(tmp_path):
    rows = sweep(["cmr5"], [1, 2], [1], tmp_path)
    assert [(k, m) for k, m, _, _ in rows] == [(1, 1), (2, 1)]
    assert all(worst > 0 and points > 0 for _, _, worst, points in rows)
    assert rows[1][3] > rows[0][3]  # more cubics per segment, more points


@tex
@pytest.mark.parametrize("font", FONTS)
def test_every_glyph_passes_through_the_overlay(font, tmp_path):
    # pixel constants at zero (Ruling 26): every glyph, no exceptions
    rep = check_font(font, EngineConfig(), tmp_path, tmp_path / "ufo")
    bad = {n: phase1._why(c) for n, c in rep.checks.items() if not c.ok}
    assert bad == {}
    # a gap would loosen the loose limit, so ok alone no longer rules it out
    assert all(c.ref_loose <= LOOSE_UNITS for c in rep.checks.values())
    assert rep.errors == {} and rep.missing == []
    assert len(rep.checks) == rep.glyphs == (128 if font == "cmr5" else 130)


@tex
def test_build_error_fails_font(tmp_path, monkeypatch, cmr10, compat_ok):
    # a glyph outside Phase 1's scope that cannot be built fails the font
    ff, b = cmr10[0o13], cmr10[ord("b")]
    assert ff.name == "The ligature ff" and ff.name not in PHASE1_SCOPE
    real = phase1.build_outline

    def build(ch, cfg):
        if ch.code == ff.code:
            raise ValueError("no outline")
        return real(ch, cfg)

    monkeypatch.setattr(phase1, "load_chars", lambda font, tmp: [b, ff])
    monkeypatch.setattr(phase1, "build_outline", build)
    monkeypatch.setattr(phase1, "ProcessPoolExecutor", ThreadPoolExecutor)
    rep = check_font("cmr10", EngineConfig(), tmp_path, tmp_path / "ufo")
    assert rep.checks["The letter b"].ok and not rep.checks["The ligature ff"].ok
    assert rep.errors == {"The ligature ff": "ValueError: no outline"}
    out = tmp_path / "data.md"
    args = ["--fonts", "cmr10", "--out", str(out), "--ufo-dir", str(tmp_path / "u")]
    assert phase1.main(args) == 1
    text = out.read_text()
    assert "cmr10 The ligature ff: build failed: ValueError: no outline" in text
    assert "cmr10 The ligature ff: ValueError: no outline" in text


def _all_ok(font, cfg, tmp, out_dir, pool=None):
    return fake_report(font, {}, {n: _check(n) for n in sorted(PHASE1_SCOPE)})


def _fake_table(fonts, ks, ms, tmp, pool=None):
    # (k, m) -> (font, name) -> (tight, points); only k = 3, m = 1 meets 2.0
    return {
        (2, 1): {("cmr10", "The letter b"): (2.5, 100)},
        (3, 1): {("cmr10", "The letter b"): (1.5, 130)},
        (3, 2): {("cmr10", "The letter b"): (1.5, 160)},
    }


def test_sweep_run_writes_the_sweep_record(tmp_path, monkeypatch, compat_ok):
    monkeypatch.setattr(phase1, "check_font", _all_ok)
    monkeypatch.setattr(phase1, "sweep_table", _fake_table)
    record, out = tmp_path / "sweep.md", tmp_path / "data.md"
    args = ["--sweep", "--fonts", "cmr10", "--out", str(out), "--sweep-file", str(record)]
    assert phase1.main(args) == 0
    assert "| 3 | 1 **(chosen)** | 1.50 | 130 | – |" in record.read_text()
    assert record.read_text() in out.read_text()


def test_plain_run_keeps_the_last_sweep(tmp_path, monkeypatch, compat_ok):
    monkeypatch.setattr(phase1, "check_font", _all_ok)
    monkeypatch.setattr(phase1, "sweep_table", _fake_table)
    record, out = tmp_path / "sweep.md", tmp_path / "data.md"
    common = ["--fonts", "cmr10", "--out", str(out), "--sweep-file", str(record)]
    assert phase1.main(["--sweep", *common]) == 0
    monkeypatch.setattr(phase1, "sweep_table", None)  # a plain run never sweeps
    assert phase1.main(common) == 0
    text = out.read_text()
    assert record.read_text() in text
    assert "Chosen: k = 3, m = 1" in text


def test_plain_run_fails_on_a_sweep_record_for_other_defaults(tmp_path, monkeypatch, compat_ok):
    monkeypatch.setattr(phase1, "check_font", _all_ok)
    record, out = tmp_path / "sweep.md", tmp_path / "data.md"
    record.write_text("## Segment-count sweep\n\nChosen: k = 2, m = 2, the fewest points.\n")
    args = ["--fonts", "cmr10", "--out", str(out), "--sweep-file", str(record)]
    assert phase1.main(args) == 1
    assert "does not match the engine's defaults" in out.read_text()


def test_committed_report_carries_the_sweep_and_chosen_defaults():
    text = DATA.read_text()
    assert "## Segment-count sweep" in text
    cfg = EngineConfig()
    assert f"Chosen: k = {cfg.k}, m = {cfg.m}" in text


@pytest.mark.tex
def test_phase1_reference_is_the_shipped_design(tmp_path):
    # METAFONT with the overlay's bulb: the nick between the y's ball and
    # tail is filled at cmb10, and the widths are still Knuth's
    gf, widths = phase1.shipped_reference("cmb10")
    knuth = compare.reference_gf("cmb10", tmp_path)
    y, o = ord("y"), ord("o")
    assert gf.chars[y].bitmap.sum() > knuth.chars[y].bitmap.sum()
    assert np.array_equal(gf.chars[o].bitmap, knuth.chars[o].bitmap)
    assert widths == pytest.approx(compare.reference_widths("cmb10", tmp_path))


def test_main_fails_on_a_glyph_that_cannot_be_planned(tmp_path, monkeypatch):
    seen = {}

    def unplannable(fonts, tmp):
        seen["fonts"] = fonts
        return Compatibility(
            ["cmr10", "cmb10"],
            {"cmr10": {}, "cmb10": {}},
            plan_errors={"f_l": "PlanError: The ligature fl: item 5 cuts differently"},
        )

    monkeypatch.setattr(phase1, "check_font", _all_ok)
    monkeypatch.setattr(phase1, "planned_compatibility", unplannable)
    out = tmp_path / "data.md"
    assert phase1.main(["--fonts", "cmb10", "--out", str(out)]) == 1
    assert seen["fonts"] == ["cmb10"]
    assert "- f_l: cannot be planned: PlanError" in out.read_text()


@tex
def test_planned_compatibility_carries_cmb10s_a_fl_and_ffl(tmp_path):
    # the flips Phase 1 allowed: the a on its own side (a.alt), fl and ffl
    # by the plan; cmr10 is added, first, as the default master
    compat = phase1.planned_compatibility(["cmb10"], tmp_path)
    assert compat.fonts == ["cmr10", "cmb10"]
    assert compat.plan_errors == {} and compat.build_errors == {}
    assert flip_kinds(compat.signatures) == {}
    for name in ("a", "a.alt", "seven", "seven.alt", "f_l", "f_f_l"):
        assert name in compat.signatures["cmb10"]
    assert len(compat.signatures["cmb10"]) == 132


def test_planned_compatibility_matches_glyphs_by_name_not_slot(tmp_path, monkeypatch):
    # Knuth's cmr5 (ligs = 1) has an arrow in the ff's slot: the ff is
    # planned from the fonts that have it, the arrow is listed, not compared
    from tools.space.axes import ANCHORS
    from tools.space.masters import Master

    class C:
        def __init__(self, code, name):
            self.code, self.name = code, name

    def master(font, chars):
        d = {c.code: c for c in chars}
        return Master(ANCHORS[font], d, d)

    ff, b, arrow = (0o13, "The ligature ff"), (98, "The letter b"), (0o13, "Upward arrow")
    masters = [
        master("cmr10", [C(*ff), C(*b)]),
        master("cmb10", [C(*b), C(0o14, ff[1])]),  # ff elsewhere
        master("cmr5", [C(*arrow), C(*b)]),
    ]
    seen = {}

    def plan_chars(by_name):
        seen.update(by_name)
        return {n: "PlanError: stand-in" for n in by_name}

    monkeypatch.setattr(phase1, "font_masters", lambda fonts, tmp: masters)
    monkeypatch.setattr(phase1, "plan_chars", plan_chars)
    compat = phase1.planned_compatibility(["cmb10", "cmr5"], tmp_path)
    assert compat.fonts == ["cmr10", "cmb10", "cmr5"]
    assert [c.code for c in seen["f_f"]] == [0o13, 0o14]
    assert [c.name for c in seen["b"]] == ["The letter b"] * 3
    assert compat.not_in_base == [("cmr5", "arrowup")]
    assert sorted(compat.plan_errors) == ["b", "f_f"]
    assert compat.fonts_of == {"f_f": ["cmr10", "cmb10"], "b": ["cmr10", "cmb10", "cmr5"]}
    assert compat.missing_from() == [("cmr5", "f_f")]
    text = "\n".join(phase1.compatibility_markdown(compat))
    assert "Not in cmr10, not compared: cmr5 arrowup." in text
    assert "In cmr10, not in cmr5: f_f." in text
    assert "- f_f: 2 of 3 (cmr10, cmb10)" in text
    assert "- b:" not in text.split("Planned across fewer")[1].split("In cmr10")[0]


def test_compatibility_section_counts_glyphs_planned_across_every_font():
    compat = Compatibility(
        ["cmr10", "cmr5"],
        {"cmr10": {"b": SIG_A, "f_f": SIG_A}, "cmr5": {"b": SIG_A}},
        fonts_of={"b": ["cmr10", "cmr5"], "f_f": ["cmr10"]},
    )
    text = "\n".join(phase1.compatibility_markdown(compat))
    assert "Planned and built: 2 glyphs, 1 of them across all 2 fonts." in text
    assert "- f_f: 1 of 2 (cmr10)" in text
    assert "In cmr10, not in cmr5: f_f." in text
