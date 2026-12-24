"""The per-glyph verdict: distances, topology and vanished features."""

import math
import shutil

import numpy as np
import pytest
from shapes import char_of, outline_without_negatives, square_item

from tools.check import compare
from tools.check.compare import (
    LOOSE_RES,
    LOOSE_UNITS,
    TIGHT_RES,
    TIGHT_UNITS,
    check_glyph,
    reference_gf,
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
    assert topology(img) == (1, 1)
    assert topology(np.zeros((5, 5), bool)) == (0, 0)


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
    assert moved.loose == pytest.approx(10.0) and not moved.ok


def test_no_gf_skips_loose_and_is_not_ok():
    ch = char_of([square_item(10, 0, 50, "fill")])
    g = check_glyph(ch, build_outline(ch), None)
    assert math.isnan(g.loose) and g.tight == 0.0 and g.topo_ok and not g.ok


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


def test_vanished_skips_removals_too_thin_to_judge():
    # a 6 unit slot: no core is left after eroding 2 units from each side
    thin = char_of(
        [square_item(0, 0, 40, "fill", y1=40), square_item(10, 10, 30, "unfill", y1=14)]
    )
    assert vanished(thin, outline_without_negatives(thin)) == []
    wide = char_of(
        [square_item(0, 0, 40, "fill", y1=40), square_item(10, 10, 30, "unfill", y1=30)]
    )
    assert vanished(wide, outline_without_negatives(wide)) == [1]
    assert vanished(wide, build_outline(wide)) == []


@tex
def test_vanished_flags_missing_dish(cmr10):
    ch = cmr10[ord("I")]
    out = build_outline(ch)
    assert vanished(ch, out) == []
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
