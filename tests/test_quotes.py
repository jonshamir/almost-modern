"""The straight quotes: Knuth's own programs (romsub.mf:18, sym.mf:406) at
codes 0o200 and 0o201 of every ligs=2 run, held to the shipped glyphs'
tolerances."""

import tempfile
from pathlib import Path

import pytest

from tools.build.glyphs import glyph_identity
from tools.check.compare import TIGHT_UNITS, check_glyph, reference_widths, tight_distance
from tools.check.raster import UPM
from tools.geom.engine import build_outline
from tools.geom.plan import make_plan
from tools.space.axes import ANCHORS, DEFAULT
from tools.space.generate import chars_at, reference_at
from tools.space.masters import sides
from tools.space.params import read_params
from tools.space.place import MASTERS, read_masters
from tools.space.pool import run_parallel


def test_quote_identities():
    assert glyph_identity("Straight single quote") == ("quotesingle", 0x27)
    assert glyph_identity("Straight double quotes") == ("quotedbl", 0x22)


@pytest.mark.tex
def test_quotes_in_the_overlay_run():
    # METAFONT holds u# = 20/36 pt to 1/65536 pt, and the spy log prints
    # 5 decimals: 1e-4 pt is 0.02 units at 10 pt
    chars, u = chars_at(DEFAULT), read_params("cmr10").values["u#"] * 10  # u# in points
    assert len(chars) == 130
    assert chars[0o200].name == "Straight single quote" and chars[0o200].wd == pytest.approx(5 * u, abs=1e-4)
    assert chars[0o201].name == "Straight double quotes" and chars[0o201].wd == pytest.approx(9 * u, abs=1e-4)


@pytest.mark.tex
def test_quote_reference_is_knuths():
    gf, widths = reference_at(DEFAULT)
    assert {0o200, 0o201} <= set(gf.chars)
    # 1000 units; 9 × (20/36 pt to 1/65536 pt) is 1000.004
    assert widths[0o201] == pytest.approx(9 * 20 / 36 / 10 * UPM, abs=1e-2)
    roman = reference_widths("cmr10", Path(tempfile.mkdtemp()))
    assert {c: w for c, w in widths.items() if c < 128} == pytest.approx(roman)


@pytest.mark.tex
@pytest.mark.parametrize("font", ["cmr5", "cmr10", "cmr17", "cmbx5", "cmbx12", "cmsl10", "cmbxsl10"])
def test_quotes_pass_the_anchor_checks(font):
    loc = ANCHORS[font]
    chars, (gf, widths) = chars_at(loc), reference_at(loc)
    for code in (0o200, 0o201):
        out = build_outline(chars[code])
        assert check_glyph(chars[code], out, gf.chars[code]).ok, (font, code)
        assert round(widths[code]) == round(out.advance)


@pytest.mark.tex
def test_quotes_plan_across_the_committed_masters():
    # forced=sides(False), as the masters run, so these runs warm the build's cache
    locs = [loc for loc, _ in read_masters(MASTERS)]
    jobs = [(chars_at, (loc,), {"forced": sides(False)}) for loc in locs]
    chars = run_parallel(jobs, quiet=True)
    assert all(r.ok for r in chars), [r.error for r in chars if not r.ok]
    for code in (0o200, 0o201):
        cs = [r.value[code] for r in chars]
        plan = make_plan(cs)
        assert len({build_outline(c, plan=plan).signature() for c in cs}) == 1
        assert all(tight_distance(c, build_outline(c, plan=plan)) <= TIGHT_UNITS for c in cs)
