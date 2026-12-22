"""METAFONT reference generation (needs TeX Live)."""

import shutil
import subprocess

import numpy as np
import pytest

from tools.check.gf import read_gf
from tools.check.make_reference import FONTS_IN_SCOPE, KNUTH, design_size, run_mf

pytestmark = [
    pytest.mark.tex,
    pytest.mark.skipif(shutil.which("mf") is None, reason="needs METAFONT"),
]


def test_every_font_in_scope_has_a_driver_and_size():
    for font in FONTS_IN_SCOPE:
        assert (KNUTH / f"{font}.mf").exists(), font
    assert design_size("cmr10") == 10
    assert design_size("cmr17") == 17.28


def test_gf_pixel_m_n_is_the_square_with_lower_left_corner_m_n(tmp_path):
    # At 10 px/em and 10pt, one pixel is one point. A filled box from
    # (2,1) to (6,4) covers the pixels whose centres lie inside it:
    # columns 2..5, rows 1..3.
    (tmp_path / "amtbox.mf").write_text(
        "font_size 10pt#;\n"
        "mode_setup;\n"
        "beginchar(65, 8pt#, 5pt#, 0);\n"
        "fill (2,1)--(6,1)--(6,4)--(2,4)--cycle;\n"
        "endchar;\nend\n"
    )
    res = run_mf("amtbox", tmp_path / "out", ppe=10, search=[tmp_path])
    ch = read_gf(res.gf).chars[65]
    assert ch.ink_box() == (2, 5, 1, 3)
    assert ch.bitmap.sum() == 4 * 3


def test_cmr10_reference_matches_its_tfm(tmp_path):
    from fontTools.tfmLib import TFM

    res = run_mf("cmr10", tmp_path, ppe=1000)
    gf, tfm = read_gf(res.gf), TFM(str(res.tfm))
    assert len(gf.chars) == 128
    for code, ch in gf.chars.items():
        width = tfm.chars[code]["width"]
        assert ch.tfm_width / 2**20 == width
        # escapement is the TFM width rounded through cmbase's adjust_fit,
        # which rounds up to three terms to whole pixels
        assert abs(ch.dx / 65536 - width * 1000) <= 1.5
    # romanl.mf puts the top of the o at h + vround 1.5oo, with oo = o/2
    # and o# = 8/36pt in cmr10: 430.56 + 16.67 = 447.2 px at 1000 px/em
    o = gf.chars[ord("o")]
    top = tfm.chars[ord("o")]["height"] * 1000 + 1.5 * (8 / 36 / 10 * 1000) / 2
    assert o.max_n + 1 == pytest.approx(top, abs=1)
    assert np.any(o.bitmap)


@pytest.mark.skipif(shutil.which("tftopl") is None, reason="needs tftopl")
def test_cmr10_metrics_equal_tex_live_tfm(tmp_path):
    texlive = subprocess.run(
        ["kpsewhich", "cmr10.tfm"], capture_output=True, text=True
    ).stdout.strip()
    if not texlive:
        pytest.skip("TeX Live cmr10.tfm not found")
    res = run_mf("cmr10", tmp_path, ppe=200)

    def pl(path):
        out = subprocess.run(["tftopl", path], capture_output=True, text=True).stdout
        # TeX Live's file carries FAMILY, FACE and CODINGSCHEME header strings
        # that plain METAFONT does not write; every metric must be equal.
        skip = ("(FAMILY", "(FACE", "(CODINGSCHEME", "(CHECKSUM")
        return [l for l in out.splitlines() if not l.startswith(skip)]

    assert pl(str(res.tfm)) == pl(texlive)
