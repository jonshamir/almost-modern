"""The per-glyph verdict: distances, topology and vanished features."""

import math
import shutil

import numpy as np
import pytest
from shapes import char_of, outline_without_negatives, square_item

from tools.check import compare
from tools.check.compare import (
    LOOSE_EXCEPTIONS,
    LOOSE_RES,
    LOOSE_UNITS,
    TIGHT_RES,
    TIGHT_UNITS,
    check_glyph,
    reference_gf,
    reference_widths,
    topology,
    vanished,
)
from tools.check.gf import GFChar, read_gf
from tools.check.make_reference import run_mf
from tools.geom.engine import build_outline

tex = pytest.mark.tex


def test_tolerances():
    assert (TIGHT_UNITS, LOOSE_UNITS, TIGHT_RES, LOOSE_RES) == (2.0, 6.0, 2.0, 1.0)


def test_topology_counts_holes():
    img = np.zeros((20, 20), bool)
    img[2:18, 2:18] = True
    img[6:14, 6:14] = False
    assert topology(img) == (1, 1)


def test_topology_joins_ink_diagonally_but_not_holes():
    img = np.zeros((8, 8), bool)
    # a diamond: its four pixels touch only at corners, and close a hole
    img[2, 3] = img[3, 2] = img[3, 4] = img[4, 3] = True
    assert topology(img, min_area=1) == (1, 1)
    assert topology(np.zeros((5, 5), bool)) == (0, 0)


def test_topology_ignores_sub_tolerance_specks():
    img = np.zeros((40, 40), bool)
    img[2:30, 2:30] = True
    img[5, 5] = False  # a 1 px hole
    img[35, 35] = True  # a 1 px component
    assert topology(img, res=2.0) == (1, 0)
    img[10:14, 10:15] = False  # 20 px
    assert topology(img, res=2.0) == (1, 1)
    # the threshold is ceil(TIGHT_UNITS * res) ** 2: 16 px at res 2, 4 at res 1
    img[20:23, 20:25] = False  # 15 px
    assert topology(img, res=2.0) == (1, 1)
    assert topology(img, res=1.0) == (1, 2)


def gf_rect(x0, y0, x1, y1) -> GFChar:
    """A GF character that is the rectangle [x0, x1] x [y0, y1] in pixels."""
    bitmap = np.ones((y1 - y0, x1 - x0), bool)
    return GFChar(0, x0, x1 - 1, y0, y1 - 1, bitmap)


def test_loose_is_measured_in_the_gf_pixel_frame():
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    out = build_outline(ch)
    same = check_glyph(ch, out, gf_rect(10, 20, 50, 90))
    assert (same.tight, same.loose, same.topo_ok, same.ok) == (0.0, 0.0, True, True)
    moved = check_glyph(ch, out, gf_rect(10, 30, 50, 100))  # 10 units up
    assert moved.loose == moved.ref_loose == pytest.approx(10.0) and not moved.ok


def test_no_gf_skips_loose_and_is_not_ok():
    ch = char_of([square_item(10, 0, 50, "fill")])
    g = check_glyph(ch, build_outline(ch), None)
    assert math.isnan(g.loose) and math.isnan(g.ref_loose) and g.tight == 0.0 and g.topo_ok and not g.ok


def test_topology_must_match_both_references():
    ch = char_of([square_item(0, 0, 40, "fill", y1=40)])
    out = build_outline(ch)
    holed = gf_rect(0, 0, 40, 40)
    holed.bitmap[19:21, 19:21] = False
    g = check_glyph(ch, out, holed)
    assert g.loose <= 40 and not g.topo_ok and not g.ok


def test_unresolved_is_not_ok():
    ch = char_of([square_item(0, 0, 40, "fill", y1=40)])
    out = build_outline(ch)
    out.unresolved.append((1, 0, "test"))
    g = check_glyph(ch, out, gf_rect(0, 0, 40, 40))
    assert g.unresolved == [(1, 0, "test")] and not g.ok


@pytest.mark.parametrize("height", [1, 2, 4, 6])
def test_vanished_flags_thin_removals(height):
    # a slot thinner than 2 * TIGHT_UNITS: all of it lies within TIGHT_UNITS
    # of the remaining ink, so only the share of it that is inked can tell
    thin = char_of(
        [
            square_item(0, 0, 40, "fill", y1=40),
            square_item(10, 10, 30, "unfill", y1=10 + height),
        ]
    )
    assert vanished(thin, outline_without_negatives(thin)) == [1]
    assert vanished(thin, build_outline(thin)) == []


def test_vanished_flags_a_thick_removal_filled_on_its_far_side():
    # an erase that trims 10 units off the top of a square: ink left on the
    # far side of the removal, more than TIGHT_UNITS from the remaining ink,
    # flags it even though most of the removal is clear
    ch = char_of(
        [square_item(0, 0, 40, "fill", y1=40), square_item(-5, 30, 45, "erase", y1=45)]
    )
    assert vanished(ch, build_outline(ch)) == []
    assert vanished(ch, outline_without_negatives(ch)) == [1]
    lip = build_outline(
        char_of(
            [
                square_item(0, 0, 40, "fill", y1=30),
                square_item(0, 37, 40, "fill", y1=40),
            ]
        )
    )
    assert vanished(ch, lip) == [1]


def test_vanished_flags_a_missing_hole():
    wide = char_of(
        [square_item(0, 0, 40, "fill", y1=40), square_item(10, 10, 30, "unfill", y1=30)]
    )
    assert vanished(wide, outline_without_negatives(wide)) == [1]
    assert vanished(wide, build_outline(wide)) == []


def test_an_outline_off_by_10_units_still_fails_loose():
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    off = build_outline(char_of([square_item(20, 20, 60, "fill", y1=90)]))
    g = check_glyph(ch, off, gf_rect(10, 20, 50, 90))
    assert (g.ref_loose, g.loose) == (0.0, 10.0)
    assert not g.loose_ok and not g.ok


def test_a_reference_gap_on_an_unlisted_glyph_fails_loose():
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    # METAFONT's glyph reaches 9 units higher than the logged paint
    g = check_glyph(ch, build_outline(ch), gf_rect(10, 20, 50, 99), font="cmr10")
    assert (g.ref_loose, g.loose) == (9.0, 9.0) and not g.loose_ok and not g.ok


def test_an_unlisted_reference_gap_fails_even_if_the_outline_is_near_the_gf():
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    out = build_outline(char_of([square_item(10, 20, 50, "fill", y1=94)]))
    g = check_glyph(ch, out, gf_rect(10, 20, 50, 97))
    assert (g.ref_loose, g.loose) == (7.0, 3.0) and not g.loose_ok


def test_a_listed_glyph_may_be_as_far_as_its_entry_says(monkeypatch):
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    monkeypatch.setitem(LOOSE_EXCEPTIONS, "test", {ch.code: (9.0, "test")})
    out = build_outline(ch)
    assert check_glyph(ch, out, gf_rect(10, 20, 50, 99), font="test").ok
    assert not check_glyph(ch, out, gf_rect(10, 20, 50, 100), font="test").loose_ok
    assert not check_glyph(ch, out, gf_rect(10, 20, 50, 99), font="other").loose_ok


def test_a_vanished_feature_alone_is_not_ok(monkeypatch):
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    out = build_outline(ch)
    assert check_glyph(ch, out, gf_rect(10, 20, 50, 90)).ok
    monkeypatch.setattr(compare, "vanished", lambda *args: [1])
    g = check_glyph(ch, out, gf_rect(10, 20, 50, 90))
    assert g.vanished == [1] and not g.ok


def test_an_empty_gf_character_is_not_excused_by_its_infinite_gap():
    ch = char_of([square_item(10, 20, 50, "fill", y1=90)])
    blank = GFChar(0, 10, 49, 20, 89, np.zeros((70, 40), bool))
    g = check_glyph(ch, build_outline(ch), blank)
    assert g.loose == np.inf and not g.loose_ok and not g.ok


@tex
def test_check_glyph_cmr10_B_passes_only_by_its_exception(cmr10, cmr10_gf):
    ch = cmr10[ord("B")]
    out, gf = build_outline(ch), cmr10_gf.chars[ord("B")]
    g = check_glyph(ch, out, gf, font="cmr10")
    assert g.ref_loose > LOOSE_UNITS and g.loose > LOOSE_UNITS
    assert g.loose_ok and g.ok
    unlisted = check_glyph(ch, out, gf)
    assert not unlisted.loose_ok and not unlisted.ok


@tex
def test_vanished_flags_missing_dish(cmr10):
    ch = cmr10[ord("I")]
    out = build_outline(ch)
    assert vanished(ch, out) == []
    assert vanished(ch, outline_without_negatives(ch)) == [
        i.ordinal for i in ch.items if i.sign < 0
    ]


@tex
@pytest.mark.parametrize("c", list("IHn"))
def test_vanished_flags_missing_dishes_at_cmr17(cmr17, c):
    # cmr17's dishes are about 3 units deep: thinner than the 2 * TIGHT_UNITS
    # an erosion from both sides would need
    ch = cmr17[ord(c)]
    assert vanished(ch, build_outline(ch)) == []
    assert vanished(ch, outline_without_negatives(ch)) == [
        i.ordinal for i in ch.items if i.sign < 0
    ]


@tex
@pytest.mark.parametrize("c", list("HIilnm"))
def test_dished_glyphs_keep_their_dish(cmr10, c):
    ch = cmr10[ord(c)]
    assert vanished(ch, build_outline(ch)) == []


@tex
def test_check_glyph_cmr10_H(cmr10, cmr10_gf):
    g = check_glyph(cmr10[ord("H")], build_outline(cmr10[ord("H")]), cmr10_gf.chars[ord("H")])
    assert g.ok and g.loose <= LOOSE_UNITS and g.tight <= TIGHT_UNITS


@tex
@pytest.mark.skipif(shutil.which("mf") is None, reason="needs METAFONT")
def test_reference_gf_uses_the_stored_font_only_at_2000_ppe(tmp_path, monkeypatch):
    monkeypatch.setattr(compare, "REFERENCE", tmp_path / "reference")
    stored = tmp_path / "reference" / "cmr10" / "cmr10.gf"
    stored.parent.mkdir(parents=True)

    def ppe(font):
        return font.hppp / 2**16 * font.design_size / 2**20

    shutil.copy(run_mf("cmr10", tmp_path / "low", ppe=500).gf, stored)
    built = reference_gf("cmr10", tmp_path / "built")  # stored one is 500 px/em
    assert ppe(built) == pytest.approx(2000, abs=0.5)

    shutil.copy(run_mf("cmr10", tmp_path / "high", ppe=2000).gf, stored)
    again = reference_gf("cmr10", tmp_path / "unused")
    assert again.comment == read_gf(stored).comment
    assert not (tmp_path / "unused").exists()


@tex
def test_reference_gap_spot_is_cmr10_Bs_known_gap(cmr10, cmr10_gf):
    b = cmr10[ord("B")]
    out = build_outline(b)
    gap, (x, y), side = compare.reference_gap_spot(b, out, cmr10_gf.chars[ord("B")])
    g = check_glyph(b, out, cmr10_gf.chars[ord("B")])
    assert gap == pytest.approx(g.ref_loose)
    assert (x, y) == (908.5, 714.5) and side == "GF edge far from paint"


@tex
@pytest.mark.skipif(shutil.which("mf") is None, reason="needs METAFONT")
def test_reference_widths_are_the_tfm_widths_in_units(tmp_path):
    widths = reference_widths("cmr10", tmp_path)
    assert widths[ord("o")] == pytest.approx(1000.0, abs=0.01)  # 5pt of 10pt
    assert round(widths[ord("i")]) == 556  # 5.5555pt
