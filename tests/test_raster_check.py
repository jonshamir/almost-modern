"""Logged geometry against METAFONT's bitmaps, at more than one resolution."""

import shutil

import numpy as np
import pytest

from tools.mfrun.raster_check import classify_persistence, compare, rasterize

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
    # the run (cmbase.mf:594); the overlay draws MetaPost with 0 (Ruling 5),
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
def test_shrink_fit_is_one_pixel_of_the_run(cmr10, cmr10_gf, cmr10_gf_mp_fit):
    # cmbase's shrink_fit is one pixel of the run in METAFONT (cmbase.mf:594;
    # letter_fit is 0 in cmr10); the overlay draws MetaPost with 0. At 2000
    # px/em charwd*hppp = 9u#*hppp is 1000.002, so the drawn w is 999 in the
    # plain reference and 1000 with shrink_fit 0, and do_expansion scales u
    # (111.111) by w / 1000.002. o's x2r = hround max(.5u, 1.25u - .5curve)
    # (romanl.mf:443) is then hround 55.4999 = 55 against hround 55.556 = 56,
    # and x4r = w - x2r is 944 both ways: the plain o has one more column on
    # the left, ink columns 55..943 against 56..943.
    plain = cmr10_gf.chars[ord("o")].ink_box()
    fit = cmr10_gf_mp_fit.chars[ord("o")].ink_box()
    assert (plain[0], plain[1]) == (55, 943) and (fit[0], fit[1]) == (56, 943), (plain, fit)
    # MetaPost's o is the matched one, not the plain one: its ink columns are
    # the matched run's. (This compared flipped-pixel totals until Ruling 20;
    # they differed by 4 of 259k pixels at 16 chords per cubic and swapped
    # order at 64, so the columns themselves are the evidence.)
    o = cmr10[ord("o")]
    g = cmr10_gf_mp_fit.chars[ord("o")]
    img, _ = rasterize(o, g, res=1.0)
    cols = np.nonzero(img.any(axis=0))[0] + g.min_m - 2  # rasterize's margin
    assert (cols[0], cols[-1]) == (fit[0], fit[1]) != (plain[0], plain[1]), cols
    assert compare(o, g, res=1.0).far == 0
