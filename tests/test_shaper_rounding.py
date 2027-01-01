"""HarfBuzz against fontTools at the anchors (tools/check/shaper_rounding.py)."""

import pytest
from fontTools.ttLib import TTFont

from tools.check.shaper_rounding import Explanation, committed_ttf, round_half_away, spec_normalized
from tools.space.axes import ANCHORS
from tools.space.measure import TAGS, fvar_location

def test_spec_normalization_known_values():
    assert spec_normalized(115, (90, 100, 125)) == 9831   # HarfBuzz on fixed-73.ttf (planning)
    assert spec_normalized(100, (80, 100, 135)) == 0
    assert spec_normalized(5, (5, 10, 24)) == -16384 and spec_normalized(24, (5, 10, 24)) == 16384


def test_spec_normalization_at_opsz_8():
    """(8 - 10) / 5 = -0.4 is -26214.4 in 16.16, -26214, and (n + 2) >> 2
    gives -6553; round(-0.4 * 16384) would be -6554."""
    assert spec_normalized(8, (5, 10, 24)) == -6553


def test_round_half_away():
    assert [round_half_away(x) for x in (-2.5, -1.5, -0.5, 0.5, 1.5, -0.4, 0.6)] == [-3, -2, -1, 1, 2, 0, 1]


@pytest.mark.tex
def test_spec_normalization_is_harfbuzzs():
    hb = pytest.importorskip("uharfbuzz")
    ttf = committed_ttf()
    if ttf is None:
        pytest.skip("needs the committed font: python -m tools.space.place --build-only")
    face = hb.Face(hb.Blob.from_file_path(str(ttf)))
    axes = [(a.minValue, a.defaultValue, a.maxValue) for a in TTFont(ttf)["fvar"].axes]
    for loc in ANCHORS.values():
        at = fvar_location(loc)
        font = hb.Font(face)
        font.set_variations(vars(at))
        got = [round(c * 16384) for c in font.get_var_coords_normalized()]
        assert got == [spec_normalized(getattr(at, t), ax) for t, ax in zip(TAGS, axes)], loc


def test_cause_from_the_numbers():
    """cmbx8's Sigma: HarfBuzz's coordinates put the delta sum below the
    half, fontTools' above (normalization). A sum on a negative half rounds
    apart however the coordinates are (tie)."""
    from fractions import Fraction

    norm = Explanation("Sigma", 1444, [Fraction(3244927, 10000)], [Fraction(3245107, 10000)])
    assert (norm.harfbuzz, norm.fonttools, norm.cause()) == (1768, 1769, "normalization")
    tie = Explanation("x", 100, [Fraction(-5, 2)], [Fraction(-5, 2)])
    assert (tie.harfbuzz, tie.fonttools, tie.cause()) == (97, 98, "tie")
    assert Explanation("x", 100, [Fraction(5, 2)], [Fraction(5, 2)]).cause() == "none"
    per = Explanation("x", 100, [Fraction(1, 2), Fraction(1, 2)], [])
    assert (per.harfbuzz, per.harfbuzz_per_delta) == (101, 102)
