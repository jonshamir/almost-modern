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
    from tools.check.gf import read_gf
    from tools.check.make_reference import run_mf
    from tools.mfrun.raster_check import compare

    chars = {c.code: c for c in parse_spy(run_mp("cmr10", tmp_path / "mp").spy.read_text())}
    gf = read_gf(run_mf("cmr10", tmp_path / "mf", ppe=chars[65].px_per_em).gf)
    for code in [ord(c) for c in "AMHgo&"]:
        d = compare(chars[code], gf.chars[code])
        assert d.far <= 0.002 * d.ink, (chr(code), d)
        assert d.flipped < 0.06 * d.ink, (chr(code), d)


def test_metapost_reads_the_vendored_sources(tmp_path):
    """MetaPost finds .mf files through MFINPUTS, not MPINPUTS: every .mf it
    opens must come from sources/knuth (or the overlay), never TeX Live."""
    import re

    from tools.check.make_reference import KNUTH
    from tools.mfrun.run import OVERLAY

    log = run_mp("cmti10", tmp_path).log.read_text(encoding="latin-1").replace("\n", "")
    opened = re.findall(r"\(([^()\s]+?\.mf)", log)
    assert opened
    outside = [p for p in opened if not (p.startswith(str(KNUTH)) or p.startswith(str(OVERLAY)))]
    assert outside == []


def test_sign_detection_does_not_depend_on_the_mode(tmp_path):
    """With no mode, mfplain's proof mode paints ink in proofcolor; ink must
    still log as + (only the background colour means negative)."""
    import os
    import subprocess

    from tools.check.make_reference import KNUTH
    from tools.mfrun.run import OVERLAY

    search = os.pathsep.join([str(OVERLAY), str(KNUTH)]) + os.pathsep
    env = dict(os.environ, MPINPUTS=search, MFINPUTS=search)
    subprocess.run(
        ["mpost", "-mem=mfplain", "-jobname=cmr10", "-interaction=nonstopmode",
         r"\relax input almspy; input cmr10"],
        cwd=tmp_path, env=env, capture_output=True,
    )  # fmt: skip
    chars = parse_spy((tmp_path / "cmr10.spy").read_text())
    # proof mode adds rules and labels (strokes, text); the filled ink and
    # the negatives must be exactly those of the normal run
    items = [it for c in chars for it in c.items]
    assert sum(it.sign < 0 for it in items) == 119
    assert sum(it.sign > 0 and it.kind == "fill" for it in items) == 381 + 251
