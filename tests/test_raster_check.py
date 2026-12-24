"""Logged geometry against METAFONT's bitmaps, at more than one resolution."""

import shutil

import pytest

from tools.mfrun.raster_check import classify_persistence, compare

tex = pytest.mark.tex
needs_mp = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def test_classify_persistence():
    assert classify_persistence(0, 100, 0, 1600) == "none"
    assert classify_persistence(40, 10000, 30, 160000) == "rounding"
    assert classify_persistence(200, 10000, 3000, 160000) == "persistent"


@tex
@needs_mp
def test_compare_at_2000_ppe_matches_cmr10(cmr10, cmr10_gf_mp_fit):
    # Phase 0's bounds, at 2000 px/em. cmbase's shrink_fit is one pixel of
    # the run (cmbase.mf:594): one MetaPost pixel is 4 METAFONT pixels here,
    # so the reference gets MetaPost's value.
    for code in map(ord, "AMHo&"):
        d = compare(cmr10[code], cmr10_gf_mp_fit.chars[code], res=1.0)
        assert d.far <= 0.002 * d.ink and d.flipped < 0.06 * d.ink, (chr(code), d)
    # g has its own bound: its loop bottom is `bot y13r=-d-oo-1`
    # (romanl.mf:226), a literal one-pixel constant, so it sits 3 units
    # lower in MetaPost than at 2000 px/em (measured 1763 / 375785 = 0.47%;
    # notes/phase1-resolution.md).
    d = compare(cmr10[ord("g")], cmr10_gf_mp_fit.chars[ord("g")], res=1.0)
    assert d.far <= 0.006 * d.ink and d.flipped < 0.06 * d.ink, ("g", d)


@tex
@needs_mp
def test_shrink_fit_is_one_pixel_of_the_run(cmr10, cmr10_gf):
    # Against the plain reference, shrink_fit alone moves o's right side by
    # 3 px (4.016 - 1) at 2000 px/em: far from every edge.
    d = compare(cmr10[ord("o")], cmr10_gf.chars[ord("o")], res=1.0)
    assert d.far > 0.005 * d.ink, d
