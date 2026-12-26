"""The zero overlay: Knuth's roman programs with the pixel constants at zero
and two branch hooks, as generated copies in sources/overlay/."""

import re
import shutil
from pathlib import Path

import pytest

from tools.check.pixel_variants import PATCHES
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.overlay import OVERLAY, OVERLAY_FILES, render_overlay
from tools.space.params import driver_text, read_params

needs_mpost = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def chars_of(text: str, d: Path) -> dict[int, Char]:
    """Run the driver `text` (written as almtest.mf in `d`) under MetaPost."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "almtest.mf").write_text(text, encoding="latin-1")
    res = run_mp("almtest", d, search=[d])
    assert res.errors == []
    return {c.code: c for c in parse_spy(res.spy.read_text())}


def _signature(ch: Char) -> tuple:
    return build_outline(ch).signature()


def test_overlay_is_regenerated_exactly():
    for name, text in render_overlay().items():
        assert (OVERLAY / name).read_text(encoding="latin-1") == text, name


def test_overlay_names_and_inputs():
    files = render_overlay()
    assert all(n.startswith("alm") and not n.startswith(("cm", "am")) for n in files)
    for text in files.values():  # no renamed part is still input under Knuth's name
        for knuth, ours in OVERLAY_FILES.items():
            assert not re.search(rf"\binput {knuth.removesuffix('.mf')}\b", text)


def test_every_patch_is_zero_in_overlay():
    files = render_overlay()
    for name, line, old, new in PATCHES:
        assert new.replace("F", "0.000000") in files[OVERLAY_FILES[name]].split("\n")[line - 1]


def test_overlay_keeps_knuth_line_numbers():
    from tools.check.make_reference import KNUTH

    # a site at Knuth's line n is at line n of our copy (almbase adds a tail)
    files = render_overlay()
    for knuth, ours in OVERLAY_FILES.items():
        n = len((KNUTH / knuth).read_text(encoding="latin-1").split("\n"))
        m = len(files[ours].split("\n"))
        assert m >= n if ours == "almbase.mf" else m == n, ours


def test_hooks_are_in_place():
    files = render_overlay()
    a = files["almromanl.mf"].split("\n")[37]
    assert "if if known alm_a_foot: alm_a_foot>0 else: hair#+.5stem#>1.5u# fi:" in a
    seven = files["almromand.mf"].split("\n")
    assert "alm_seven_:=1; arm(2',3,b,beak_darkness,x3r-x.a0); alm_seven_:=0;" in seven[229]
    assert "alm_seven_" not in "".join(seven[:229] + seven[230:])
    base = files["almbase.mf"].split("\n")
    assert base[5].startswith("almbase:=1; alm_seven_:=0;")
    assert base[109].lstrip().startswith(
        "if if (known alm_arm_flip) and (alm_seven_=1): alm_arm_flip>0 else: (y$$>y$) <>"
    )


@pytest.mark.tex
@needs_mpost
def test_overlay_keeps_spy_hooks(tmp_path):
    # almspy.mp loads cmbase and then hooks cmchar (names) and font_setup
    # (shrink_fit := 0); almbase, loaded after it, must not undo either.
    # Same check as tests/test_mfrun.py: with shrink_fit 0 the o's z1l is
    # at .5w of the logged w.
    chars = chars_of(driver_text(read_params("cmr10"), "overlay"), tmp_path)
    o = chars[ord("o")]
    assert o.name == "The letter o"
    assert o.items[0].knots[0][0][0] == pytest.approx(0.5 * o.w, abs=1e-4)


@pytest.mark.tex
@needs_mpost
def test_unforced_hooks_match_knuth(tmp_path):
    # with no hook set, a and 7 have the same structure as Knuth's own branch
    for font in ["cmr10", "cmb10"]:
        ours = chars_of(driver_text(read_params(font), "overlay"), tmp_path / font)
        knuth = chars_of(driver_text(read_params(font), "knuth"), tmp_path / f"k{font}")
        for code in (ord("a"), ord("7")):
            assert _signature(ours[code]) == _signature(knuth[code])


@pytest.mark.tex
@needs_mpost
def test_forcing_arm_flip_touches_only_seven(tmp_path):
    p = read_params("cmr10")
    a = chars_of(driver_text(p, "overlay", {"alm_arm_flip": 0}), tmp_path / "a")
    b = chars_of(driver_text(p, "overlay", {"alm_arm_flip": 1}), tmp_path / "b")
    assert a.keys() == b.keys()
    changed = {c for c in a if a[c] != b[c] and _signature(a[c]) != _signature(b[c])}
    assert changed == {ord("7")}


@pytest.mark.tex
@needs_mpost
def test_forcing_a_foot_touches_only_a(tmp_path):
    p = read_params("cmr10")
    a = chars_of(driver_text(p, "overlay", {"alm_a_foot": 0}), tmp_path / "a")
    b = chars_of(driver_text(p, "overlay", {"alm_a_foot": 1}), tmp_path / "b")
    assert a.keys() == b.keys()
    changed = {c for c in a if a[c] != b[c] and _signature(a[c]) != _signature(b[c])}
    assert changed == {ord("a")}


@pytest.mark.tex
@needs_mpost
@pytest.mark.parametrize("font, knuth_side", [("cmr10", 0), ("cmbx5", 1)])
def test_arm_flip_on_knuths_side_gives_knuths_seven(tmp_path, font, knuth_side):
    # Knuth's test at romand.mf:230 is false at cmr10 and true at cmbx5
    p = read_params(font)
    ours = chars_of(driver_text(p, "overlay", {"alm_arm_flip": knuth_side}), tmp_path / "o")
    knuth = chars_of(driver_text(p, "knuth"), tmp_path / "k")
    assert _signature(ours[ord("7")]) == _signature(knuth[ord("7")])
