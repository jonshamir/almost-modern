"""Session-wide TeX runs shared by the tests (skipped without TeX Live)."""

import shutil

import pytest

from tools.check.gf import read_gf
from tools.check.make_reference import run_mf
from tools.mfrun.run import run_mp
from tools.mfrun.spy import Char, parse_spy


def _mp_chars(font: str, tmp_path_factory) -> dict[int, Char]:
    if shutil.which("mpost") is None:
        pytest.skip("needs MetaPost")
    res = run_mp(font, tmp_path_factory.mktemp(font))
    return {c.code: c for c in parse_spy(res.spy.read_text())}


@pytest.fixture(scope="session")
def cmr10(tmp_path_factory):
    return _mp_chars("cmr10", tmp_path_factory)


@pytest.fixture(scope="session")
def cmr5(tmp_path_factory):
    return _mp_chars("cmr5", tmp_path_factory)


@pytest.fixture(scope="session")
def cmr10_gf(tmp_path_factory):
    if shutil.which("mf") is None:
        pytest.skip("needs METAFONT")
    res = run_mf("cmr10", tmp_path_factory.mktemp("cmr10_gf"), ppe=2000)
    return read_gf(res.gf)


@pytest.fixture(scope="session")
def cmr10_gf_mp_fit(tmp_path_factory, cmr10):
    """cmr10 at 2000 px/em, with shrink_fit set to MetaPost's (one MetaPost pixel)."""
    if shutil.which("mf") is None:
        pytest.skip("needs METAFONT")
    from tools.mfrun.raster_check import shrink_fit_prelude

    out = tmp_path_factory.mktemp("cmr10_gf_mp_fit")
    mp_pixel = 2000 / cmr10[ord("A")].px_per_em  # in METAFONT pixels
    return read_gf(run_mf("cmr10", out, ppe=2000, prelude=shrink_fit_prelude(mp_pixel)).gf)
