"""The loose limit at a reference gap: a logged paint more than LOOSE_UNITS
from METAFONT allows the outline ref_loose + TIGHT_UNITS (Ruling 26)."""

import math

import pytest
from shapes import char_of, square_item
from test_compare import gf_rect

from tools.check.compare import LOOSE_UNITS, check_glyph, loose_limit
from tools.geom.engine import build_outline
from tools.space.measure import _check_failures, anchor_check, anchor_ref


@pytest.mark.parametrize(
    "ref_loose, limit",
    [(0.0, 6.0), (6.0, 6.0), (6.01, 8.01), (8.0, 10.0), (float("inf"), 6.0)],
)
def test_loose_limit(ref_loose, limit):
    assert loose_limit(ref_loose) == pytest.approx(limit)


def test_loose_limit_without_a_gf_admits_nothing():
    assert math.isnan(loose_limit(float("nan")))


def square(top):
    return char_of([square_item(10, 20, 50, "fill", y1=top)])


# METAFONT's glyph reaches 8 units higher than the logged paint (top 90), so
# the limit is 10; an outline with its top at `top` is 98 - top from METAFONT
GF = (10, 20, 50, 98)


def both(top):
    """check_glyph's and anchor_check's verdicts, which must be the same."""
    ch, gf = square(90), gf_rect(*GF)
    out = build_outline(square(top))
    got = check_glyph(ch, out, gf)
    assert anchor_check(ch, out, anchor_ref(ch, gf)) == got
    return got


@pytest.mark.parametrize("top", [90, 89])  # ref_loose, ref_loose + 1
def test_within_the_limit_of_a_reference_gap_passes(top):
    g = both(top)
    assert (g.ref_loose, g.loose) == (8.0, 98.0 - top)
    assert g.loose_ok and g.ok
    assert _check_failures("B", g) == []


def test_past_the_limit_of_a_reference_gap_fails():
    g = both(87)  # ref_loose + 3
    assert (g.ref_loose, g.loose) == (8.0, 11.0)
    assert not g.loose_ok and not g.ok
    assert "B: loose 11.00 > limit 10.00 (reference 8.00)" in _check_failures("B", g)


@pytest.mark.parametrize("top, ok", [(96, True), (97, False)])
def test_without_a_gap_the_limit_is_loose_units(top, ok):
    ch, gf = square(90), gf_rect(10, 20, 50, 90)
    out = build_outline(square(top))
    g = check_glyph(ch, out, gf)
    assert (g.ref_loose, g.loose) == (0.0, top - 90.0)
    assert g.loose_ok == ok
    assert anchor_check(ch, out, anchor_ref(ch, gf)) == g


def test_no_gf_is_not_loose_ok_in_either_verdict():
    ch = square(90)
    out = build_outline(ch)
    for g in (check_glyph(ch, out, None), anchor_check(ch, out, anchor_ref(ch, None))):
        assert math.isnan(g.loose) and math.isnan(g.ref_loose)
        assert not g.loose_ok and not g.ok
