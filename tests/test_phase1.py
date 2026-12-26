import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from shapes import polygon_segs, rect_segs

from tools.build.glyphs import PHASE1_SCOPE
from tools.check import compare, phase1
from tools.check.compare import GlyphCheck
from tools.check.make_reference import ROOT
from tools.check.phase1 import (
    ALLOWED_FLIPS,
    FONTS,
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


def test_fonts_and_allowed_flips():
    assert FONTS == ["cmr10", "cmb10", "cmr5", "cmr17"]
    assert ALLOWED_FLIPS == {
        ("cmb10", "The letter a"),
        ("cmb10", "The ligature fl"),
        ("cmb10", "The ligature ffl"),
    }


def test_signature_flips_skip_missing_and_allowed():
    # fake_report(font, {name: signature}) builds a FontReport with only signatures
    r10 = fake_report("cmr10", {"The ligature ff": SIG_A, "The letter a": SIG_A})
    r5 = fake_report("cmr5", {"Upward arrow": SIG_B})  # no ff in cmr5
    rb = fake_report("cmb10", {"The ligature ff": SIG_A, "The letter a": SIG_B})
    assert signature_flips([r10, r5, rb]) == []


def test_signature_flips_find_structure_and_direction():
    r10 = fake_report(
        "cmr10", {"The letter b": SIG_A, "The letter c": SIG_A, "The letter d": SIG_A}
    )
    r17 = fake_report(
        "cmr17",
        {"The letter b": SIG_B, "The letter c": SIG_A_TURNED, "The letter d": SIG_A},
    )
    assert signature_flips([r10, r17]) == [
        ("cmr17", "The letter b"),
        ("cmr17", "The letter c"),
    ]
    assert flip_kinds([r10, r17]) == {
        ("cmr17", "The letter b"): "structure",
        ("cmr17", "The letter c"): "direction",
    }


def test_signature_flips_cover_every_glyph():
    # no scope: a glyph outside Phase 1's 91 names flips like any other
    assert "The ligature ff" not in PHASE1_SCOPE
    r10 = fake_report("cmr10", {"The ligature ff": SIG_A})
    r17 = fake_report("cmr17", {"The ligature ff": SIG_B})
    assert signature_flips([r10, r17]) == [("cmr17", "The ligature ff")]


def test_signature_flips_compare_with_cmr10_wherever_it_is_listed():
    r17 = fake_report("cmr17", {"The letter b": SIG_B})
    r5 = fake_report("cmr5", {"The letter b": SIG_B})
    r10 = fake_report("cmr10", {"The letter b": SIG_A})
    assert signature_flips([r17, r5, r10]) == [
        ("cmr17", "The letter b"),
        ("cmr5", "The letter b"),
    ]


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
    r10 = fake_report("cmr10", {"The letter b": phase1._signature(a)})
    r17 = fake_report("cmr17", {"The letter b": phase1._signature(b)})
    assert flip_kinds([r10, r17]) == {("cmr17", "The letter b"): "structure"}


def test_a_turned_contour_is_a_direction_flip_not_a_structure_flip():
    square = _cut_square(rect_segs(-10, -10, 50, 50))
    turned = Outline(0, "The letter b", 100.0, [Piece(0, "fill", [_square(0, 10).turned()])])
    plain = Outline(0, "The letter b", 100.0, [Piece(0, "fill", [_square(0, 10)])])
    assert plain.signature() == turned.signature()
    r10 = fake_report("cmr10", {"The letter b": phase1._signature(plain)})
    r17 = fake_report("cmr17", {"The letter b": phase1._signature(turned)})
    assert flip_kinds([r10, r17]) == {("cmr17", "The letter b"): "direction"}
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
    r17 = fake_report("cmr17", {"The letter b": SIG_A_TURNED}, checks)
    text = report_markdown([r10, r17], sweep_rows=[(2, 2, 3.54, 1000)], chosen=None)
    assert "The letter Q" in text
    assert "3.54" in text
    assert "dish→cut" in text
    assert "direction" in text
    assert "No (k, m) meets" in text


def test_report_lists_loose_only_failures_and_crossing_strokes():
    b = _check("The letter B", ok=False, tight=0.5, loose=24.02)
    b.ref_loose = 24.02
    rep = fake_report("cmr5", {}, {"The letter B": b})
    rep.gap_spots = {"The letter B": (24.02, (1200.5, 714.5), "GF edge far from paint")}
    rep.crossing = {"The letter Q": [(1, [2, 6])]}
    text = report_markdown([rep])
    loose = text.split("### Failing glyphs: loose only")[1].split("###")[0]
    assert "| cmr5 | The letter B | 24.02 | 24.02 | = ref_loose | (1200.5, 714.5)" in loose
    other = text.split("tight, topology, vanished, unresolved")[1].split("###")[0]
    assert "The letter B" not in other
    assert "cmr5 The letter Q: filldraw 1, segments [2, 6]" in text


def test_loose_only_requires_engine_loose_equal_to_ref_loose():
    same = _check("The letter B", ok=False, loose=24.02)
    same.ref_loose = 24.02
    differs = _check("The letter c", ok=False, loose=8.0)
    differs.ref_loose = 7.0
    no_gf = _check("The letter e", ok=False, loose=float("nan"))
    no_gf.ref_loose = float("nan")
    checks = {c.name: c for c in (same, differs, no_gf)}
    text = report_markdown([fake_report("cmr5", {}, checks)])
    loose = text.split("### Failing glyphs: loose only")[1].split("###")[0]
    other = text.split("tight, topology, vanished, unresolved")[1].split("###")[0]
    assert "The letter B" in loose and "The letter B" not in other
    for name in ("The letter c", "The letter e"):
        assert name in other and name not in loose


def test_report_and_main_need_no_scope(tmp_path, monkeypatch):
    # a font of one glyph, all ok, passes: no scope name is required
    def one_glyph(font, cfg, tmp, out_dir, pool=None):
        return fake_report(font, {}, {"The letter b": _check("The letter b")})

    monkeypatch.setattr(phase1, "check_font", one_glyph)
    out = tmp_path / "data.md"
    assert phase1.main(["--fonts", "cmr10", "--out", str(out)]) == 0
    assert "Missing" not in out.read_text()


def test_main_fails_on_a_code_metafont_has_and_metapost_did_not_build(tmp_path, monkeypatch):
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


def test_main_fails_on_an_advance_off_the_tfm_width(tmp_path, monkeypatch):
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
    assert rep.errors == {} and rep.missing == []
    assert len(rep.checks) == rep.glyphs == 128


@tex
def test_build_error_fails_font(tmp_path, monkeypatch, cmr10):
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


def test_sweep_run_writes_the_sweep_record(tmp_path, monkeypatch):
    monkeypatch.setattr(phase1, "check_font", _all_ok)
    monkeypatch.setattr(phase1, "sweep_table", _fake_table)
    record, out = tmp_path / "sweep.md", tmp_path / "data.md"
    args = ["--sweep", "--fonts", "cmr10", "--out", str(out), "--sweep-file", str(record)]
    assert phase1.main(args) == 0
    assert "| 3 | 1 **(chosen)** | 1.50 | 130 | – |" in record.read_text()
    assert record.read_text() in out.read_text()


def test_plain_run_keeps_the_last_sweep(tmp_path, monkeypatch):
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


def test_plain_run_fails_on_a_sweep_record_for_other_defaults(tmp_path, monkeypatch):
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
