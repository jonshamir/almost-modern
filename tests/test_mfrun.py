"""MetaPost runs of CM (needs TeX Live)."""

import shutil

import pytest

from tools.mfrun.run import run_mp
from tools.mfrun.spy import parse_spy

pytestmark = [
    pytest.mark.tex,
    pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost"),
]


def test_cmr10_runs_unchanged_under_mfplain(tmp_path):
    res = run_mp("cmr10", tmp_path)
    assert res.errors == []
    chars = parse_spy(res.spy.read_text())
    assert len(chars) == 128
    o = next(c for c in chars if c.code == ord("o"))
    assert o.name == "The letter o"
    # the o is one penstroke: a single positive fill without a pen
    assert [(i.kind, i.sign) for i in o.items] == [("fill", +1)]
    assert o.items[0].pen_shape()[0] == "null"
    # top of the bowl at h + 1.5oo (romanl.mf), in em: 0.43056 + 0.01667;
    # within half a unit per 1000 (bbox includes control points)
    x0, y0, x1, y1 = o.items[0].bbox()
    assert y1 / o.px_per_em == pytest.approx(0.44722, abs=5e-4)


def test_metapost_tfm_metrics_equal_metafont(tmp_path):
    from fontTools.tfmLib import TFM

    from tools.check.make_reference import run_mf

    mp = TFM(str(run_mp("cmr10", tmp_path / "mp").tfm))
    mf = TFM(str(run_mf("cmr10", tmp_path / "mf", ppe=200).tfm))
    assert mp.chars == mf.chars
    assert mp.kerning == mf.kerning
    assert mp.ligatures == mf.ligatures


def test_spy_geometry_matches_metafont_pixels(tmp_path):
    """Rasterize the logged items (in paint order, negatives clearing) and
    compare with METAFONT's bitmap at the same scale: they may differ only
    next to an edge (METAFONT rounds to pixels, mfplain does not)."""
    import numpy as np

    from tools.check.gf import read_gf
    from tools.check.make_reference import run_mf
    from tools.mfrun.analysis import inside

    chars = {c.code: c for c in parse_spy(run_mp("cmr10", tmp_path / "mp").spy.read_text())}
    ppe = chars[65].px_per_em
    gf = read_gf(run_mf("cmr10", tmp_path / "mf", ppe=ppe).gf)
    for code in [ord(c) for c in "AMHgo&"]:
        g, ch = gf.chars[code], chars[code]
        ms = np.arange(g.min_m - 2, g.max_m + 3) + 0.5
        ns = np.arange(g.max_n + 2, g.min_n - 3, -1) + 0.5
        mm, nn = np.meshgrid(ms, ns)
        pts = np.column_stack([mm.ravel(), nn.ravel()])
        img = np.zeros(len(pts), bool)
        for it in ch.items:
            hit = inside(it, pts)
            img = img | hit if it.sign > 0 else img & ~hit
        img = img.reshape(mm.shape)
        ref = np.zeros_like(img)
        ref[2 : 2 + g.bitmap.shape[0], 2 : 2 + g.bitmap.shape[1]] = g.bitmap
        edge = np.zeros_like(ref)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                edge |= np.roll(np.roll(ref, dy, 0), dx, 1) != ref
        far = (img ^ ref) & ~edge
        assert far.sum() <= 0.002 * ref.sum(), (chr(code), int(far.sum()), int(ref.sum()))
