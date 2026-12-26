import numpy as np
import pytest
from fontTools.tfmLib import TFM

from tools.check.gf import read_gf
from tools.check.make_reference import run_mf
from tools.mfrun.run import run_mp
from tools.space.overlay import BULB_DEVIATIONS, bulb_lines
from tools.space.params import Params, driver_text, read_params

ANCHOR_FONTS = [
    "cmr5", "cmr6", "cmr7", "cmr8", "cmr9", "cmr10", "cmr12", "cmr17", "cmb10",
    "cmbx5", "cmbx6", "cmbx7", "cmbx8", "cmbx9", "cmbx10", "cmbx12",
    "cmsl8", "cmsl9", "cmsl10", "cmsl12", "cmbxsl10",
]  # fmt: skip


def test_read_params_cmr10():
    p = read_params("cmr10")
    assert p.design_size == 10
    assert p.values["u#"] == pytest.approx(20 / 36 / 10)  # per em
    assert p.values["superness"] == pytest.approx(2**-0.5)
    assert p.values["serifs"] is True and p.values["ligs"] == 2
    # cmr10.mf has 63 `name:=value;` assignments; all but font_identifier
    # are parameters (ligs is one of them).
    assert len(p.values) == 62
    assert "font_identifier" not in p.values and "font_size" not in p.values


def test_read_params_units():
    p = read_params("cmr17")
    assert p.design_size == 17.28
    assert p.values["notch_cut#"] == pytest.approx(17 / 17.28)  # plain `17pt#`
    assert any(v < 0 for v in p.values.values() if type(v) is float)


def test_anchor_fonts_share_names_and_booleans():
    ps = [read_params(f) for f in ANCHOR_FONTS]
    for p in ps:
        assert list(p.values) == list(ps[0].values)
    for k, v in ps[0].values.items():
        if isinstance(v, bool):
            assert all(p.values[k] is v for p in ps), k


P = Params(
    {"u#": 0.05, "slant": 0.0, "ligs": 2.0, "superness": 2**-0.5, "serifs": True},
    12.0,
)


KNUTH_ONLY = frozenset(BULB_DEVIATIONS)  # Knuth's own bulb


def test_driver_text_knuth():
    assert driver_text(P, "knuth", omit=KNUTH_ONLY).splitlines() == [
        "if unknown cmbase: input cmbase fi",
        'font_identifier:="ALM"; font_size 12pt#;',
        "u#:=21.6/36pt#;",
        "slant:=0;",
        "ligs:=2;",
        "superness:=0.7071067812;",
        "serifs:=true;",
        "generate roman",
    ]


def test_driver_text_sharp_forms():
    # x/36 as Knuth writes it; an interpolated length stays a decimal
    p = Params({"vair_corr#": 1.1 / 36 / 6, "o#": -3 / 36 / 6, "u#": 0.1 / 7}, 6.0)
    assert driver_text(p, "knuth", omit=KNUTH_ONLY).splitlines()[2:-1] == [
        "vair_corr#:=1.1/36pt#;",
        "o#:=-3/36pt#;",
        "u#:=0.0857142857pt#;",
    ]


def test_driver_text_knuth_redefines_bulb_after_cmbase():
    # the shipped design under METAFONT: Knuth's cmbase, then the overlay's
    # own bulb lines, before any parameter
    lines = driver_text(P, "knuth").splitlines()
    assert lines[0] == "if unknown cmbase: input cmbase fi"
    assert lines[1:9] == bulb_lines()
    assert lines[9].startswith("font_identifier:=")
    cut_only = driver_text(P, "knuth", omit=frozenset({"bulb-nick"})).splitlines()
    assert cut_only[1:9] == bulb_lines(frozenset({"bulb-nick"}))


def test_driver_text_overlay_takes_no_omit():
    with pytest.raises(ValueError):
        driver_text(P, "overlay", omit=frozenset({"bulb-cut"}))


def test_driver_text_overlay_forced():
    lines = driver_text(P, "overlay", {"alm_arm_flip": 1}).splitlines()
    assert lines[0] == "if unknown almbase: input almbase fi"
    assert lines[-2:] == ["alm_arm_flip:=1;", "generate almroman"]


@pytest.mark.tex
def test_run_mp_search_comes_first(tmp_path):
    # A cmr10.mf in a search directory must shadow Knuth's.
    (tmp_path / "cmr10.mf").write_text(driver_text(read_params("cmbx10"), "knuth"))
    ours = run_mp("cmr10", tmp_path / "a", search=[tmp_path])
    theirs = run_mp("cmr10", tmp_path / "b")
    assert ours.tfm.read_bytes() != theirs.tfm.read_bytes()


def tfm_widths(path):
    return {code: c["width"] for code, c in TFM(str(path)).chars.items()}


@pytest.mark.tex
@pytest.mark.parametrize("font", ANCHOR_FONTS)
def test_knuth_driver_reproduces_font(tmp_path, font):
    # Raw GF bytes differ (the specials name the job), so compare the
    # characters and the TFM widths.
    job = "almk"
    text = driver_text(read_params(font), "knuth", omit=KNUTH_ONLY)
    (tmp_path / f"{job}.mf").write_text(text)
    ours = run_mf(job, tmp_path / "a", ppe=2000, search=[tmp_path])
    theirs = run_mf(font, tmp_path / "b", ppe=2000)
    a, b = read_gf(ours.gf).chars, read_gf(theirs.gf).chars
    assert sorted(a) == sorted(b)
    differ = [
        c
        for c in a
        if (a[c].min_m, a[c].max_n) != (b[c].min_m, b[c].max_n)
        or not np.array_equal(a[c].bitmap, b[c].bitmap)
    ]
    assert differ == []
    assert tfm_widths(ours.tfm) == tfm_widths(theirs.tfm)


def test_driver_text_interpolated_design_size():
    size = 41 / 3
    line = driver_text(Params({"u#": 0.05}, size), "overlay").splitlines()[1]
    assert line == 'font_identifier:="ALM"; font_size 13.66666667pt#;'
