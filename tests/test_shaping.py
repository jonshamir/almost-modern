"""HarfBuzz's setting of English text against TeX's (tools/check/shaping.py)."""

import pytest
from fontTools.tfmLib import TFM

from tools.build.kerning import kern_units, knuth_tfm
from tools.check import shaping
from tools.space.axes import ANCHORS
from tools.check.shaping import (
    KNOWN,
    OT1,
    TEXT,
    AnchorSetting,
    GlyphMismatch,
    cause_of,
    compare_anchor,
    report,
    tex_setting,
)

NAMES = {**{ord(c): c for c in "ofc"}, 0o13: "f_f", 0o16: "f_f_i", ord(")"): "parenright"}


def test_text_covers_the_ligatures_and_avoids_texs_ascii_ones():
    joined = " ".join(TEXT)
    assert all(s in joined for s in ("ff", "fi", "fl", "ffi", "ffl", "f)", "f]", "f\u2019"))
    assert not any(s in joined for s in ("--", "``", "''", "!`", "?`", "'", '"', "\u2013-"))
    assert set(joined) <= set(OT1) | {" "}
    codes = [OT1.get(c) for c in joined]
    pairs = set(zip(codes, codes[1:]))
    assert not pairs & {(39, 39), (ord("!"), 96), (ord("?"), 96), (96, 96), (ord("-"), ord("-")), (123, ord("-"))}


def test_tex_setting_forms_ff_and_kerns_it():
    tfm = TFM(str(knuth_tfm("cmr10")))
    s = tex_setting("off)", knuth_tfm("cmr10"), NAMES)
    assert [n for n, *_ in s] == ["o", "f_f", "parenright"]
    assert s[1][1] == kern_units(tfm.chars[0o13]["width"]) + kern_units(tfm.kerning[0o13][ord(")")])


def test_tex_setting_takes_texs_first_kern_for_k_a():
    s = tex_setting("ka", knuth_tfm("cmr10"), {ord("k"): "k", ord("a"): "a"})
    assert s[0][:2] == ("k", 945)  # 1056 - 111, not - 56


def test_tex_setting_cmr5_forms_nothing_and_does_not_kern_f():
    s = tex_setting("off)", knuth_tfm("cmr5"), {**NAMES, ord("f"): "f"})
    assert [n for n, *_ in s] == ["o", "f", "f", "parenright"]
    assert s[2][1] == kern_units(TFM(str(knuth_tfm("cmr5"))).chars[ord("f")]["width"])


def test_tex_setting_reexamines_a_ligature_with_the_next_character():
    s = tex_setting("offi of", knuth_tfm("cmr10"), {**NAMES, 0o16: "f_f_i"})
    assert [n for n, *_ in s] == ["o", "f_f_i", "space", "o", "f"]
    assert s[2][1:] == (500, 500)
    w = TFM(str(knuth_tfm("cmr10"))).chars[0o16]["width"]
    assert s[1][2] == pytest.approx(w * 2000)  # no kern ffi-space: spaces end the word


def test_a_listed_normalization_advance_is_known_and_a_tie_is_not():
    m = GlyphMismatch(1, 1, "word", 0, "w", "w", 1768, 1769, 1769.2)
    assert cause_of(m, {"w": (-1, "normalization")}) == KNOWN
    assert cause_of(m, {"w": (-1, "tie")}) == "tie"
    assert cause_of(m, {"w": (-1, "normalization or tie")}) == "tie"
    assert cause_of(m, {}) == "other"
    assert cause_of(m, {"w": (1, "normalization")}) == "other"  # not the advance Task 2 measured
    two = GlyphMismatch(1, 1, "word", 0, "w", "w", 1767, 1769, 1769.2)
    assert cause_of(two, {"w": (-2, "normalization")}) == "other"  # (a) covers one unit only
    named = GlyphMismatch(1, 1, "word", 0, "f_f", "f", 0, 0, 0.0)
    assert cause_of(named, {"f": (0, "normalization")}) == "other"


def test_the_report_states_the_exit_rule_and_labels_each_mismatch():
    m = GlyphMismatch(1, 2, "Wavy", 0, "W", "W", 1768, 1769, 1769.2)
    results = {
        "cmr10": (AnchorSetting("cmr10", 160, [], 0.4, 3.5), []),
        "cmbx8": (AnchorSetting("cmbx8", 160, [m.describe("cmbx8")], 1.2, 3.0), [(m, KNOWN)]),
    }
    text = report("font.ttf", "abc", "0.57.0", results)
    assert "exits 1" in text and KNOWN in text
    assert "| cmbx8 | 160 | 1 | 1.200 | 3.000 |" in text
    assert m.describe("cmbx8") in text


def test_without_a_font_the_cli_says_so(monkeypatch, capsys):
    monkeypatch.setattr(shaping, "committed_ttf", lambda: None)
    assert shaping.main([]) == 2
    assert "--ttf" in capsys.readouterr().err


@pytest.mark.tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_two_master_font_sets_text_as_tex(two_master_font, anchor):
    pytest.importorskip("uharfbuzz")
    r = compare_anchor(two_master_font, anchor)
    assert r.mismatches == [] and r.glyphs > 150


# --- every kern pair ------------------------------------------------------------


def _kerned_font(path):
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    order = [".notdef", "A", "V", "a.alt"]
    fb = FontBuilder(2000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({ord("A"): "A", ord("V"): "V"})
    fb.setupGlyf({n: TTGlyphPen(None).glyph() for n in order})
    fb.setupHorizontalMetrics({n: (1000, 0) for n in order})
    fb.setupHorizontalHeader(ascent=1600, descent=-400)
    fb.setupNameTable({"familyName": "Kerned", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    addOpenTypeFeaturesFromString(fb.font, "feature kern { pos A V -222; } kern;")
    fb.save(str(path))
    return path


def test_kern_pairs_against_the_wanted_kerns(tmp_path):
    pytest.importorskip("uharfbuzz")
    ttf = _kerned_font(tmp_path / "k.ttf")
    texts = {"A": "A", "V": "V"}
    ok = shaping.kern_pairs(ttf, ANCHORS["cmr10"], {("A", "V"): -222, ("V", "A"): 0}, texts)
    assert (ok.pairs, ok.mismatches) == (2, [])
    off = shaping.kern_pairs(ttf, ANCHORS["cmr10"], {("A", "V"): -221, ("A", "Q"): -5}, texts)
    assert off.pairs == 1  # the pair it cannot shape is reported, not counted
    assert off.mismatches == ["A Q: not shaped", "A V: HarfBuzz -222, TFM -221"]


def test_the_note_and_exit_status_carry_the_kern_pairs():
    results = {"cmr10": (AnchorSetting("cmr10", 3, [], 0.0), [])}
    kerns = {"cmr10": shaping.KernCheck(179, [])}
    assert "179 pairs checked at 1 anchors, 0 differ: exit 0." in report("f.ttf", "0" * 64, "0.57", results, kerns)
    kerns = {"cmr10": shaping.KernCheck(179, ["A V: HarfBuzz -222, TFM -221"])}
    note = report("f.ttf", "0" * 64, "0.57", results, kerns)
    assert "1 differ: exit 1." in note and "| cmr10 | A V: HarfBuzz -222, TFM -221 |" in note


def test_the_printed_command_is_quoted_for_the_shell():
    note = report("b/F[wght,slnt].ttf", "0" * 64, "0.57", {})
    assert note.splitlines()[0] == "`python -m tools.check.shaping --ttf 'b/F[wght,slnt].ttf'`"
