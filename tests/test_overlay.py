"""The zero overlay: Knuth's roman programs with the pixel constants at zero
and two branch hooks, as generated copies in sources/overlay/."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.check.make_reference import KNUTH
from tools.check.pixel_variants import PATCHES
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.overlay import OVERLAY, OVERLAY_FILES, QUOTES_FILE, render_overlay
from tools.space.params import driver_text, read_params

needs_mpost = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def chars_of(text: str, d: Path) -> dict[int, Char]:
    """Run the driver `text` (written as cpmtest.mf in `d`) under MetaPost."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "cpmtest.mf").write_text(text, encoding="latin-1")
    res = run_mp("cpmtest", d, search=[d])
    assert res.errors == []
    return {c.code: c for c in parse_spy(res.spy.read_text())}


def _signature(ch: Char) -> tuple:
    return build_outline(ch).signature()


def test_overlay_is_regenerated_exactly():
    for name, text in render_overlay().items():
        assert (OVERLAY / name).read_text(encoding="latin-1") == text, name


def _replaced_originals() -> dict[str, set[str]]:
    """Each overlay file cpmX.mf -> the Knuth files it replaces: cmX.mf and
    X.mf, wherever they exist (sources/knuth/ or the TeX installation)."""
    out = {}
    for f in sorted(OVERLAY.glob("cpm*.mf")):
        x = f.name.removeprefix("cpm")
        names = {f"cm{x}", x}
        found = {n for n in names if (KNUTH / n).exists() or _kpsewhich(n)}
        if found:
            out[f.name] = found
    return out


def _kpsewhich(name: str) -> bool:
    exe = shutil.which("kpsewhich")
    if exe is None:
        return False
    run = subprocess.run([exe, "-format=mf", name], capture_output=True, text=True)
    return bool(run.stdout.strip())


@pytest.mark.tex
@needs_mpost
@pytest.mark.parametrize("forced", [None, {"cpm_a_foot": 1, "cpm_arm_flip": 1}])
def test_build_never_opens_a_replaced_knuth_file(tmp_path, forced):
    """cpm names are one letter from Knuth's cm names, so a typo (`input
    cmromanl` for `input cpmromanl`) would silently load Knuth's unmodified
    file from sources/knuth/ or TeX Live. A build's MetaPost run, as
    MetaPost records it (-recorder), opens every overlay file that replaces
    a Knuth file and none of the files they replace."""
    replaced = _replaced_originals()
    assert replaced.keys() == set(OVERLAY_FILES.values())
    (tmp_path / "cpmtest.mf").write_text(driver_text(read_params("cmr10"), "overlay", forced), encoding="latin-1")
    res = run_mp("cpmtest", tmp_path, search=[tmp_path], recorder=True)
    assert res.errors == []
    fls = (tmp_path / "cpmtest.fls").read_text(errors="replace")
    opened = {Path(line.removeprefix("INPUT ")).name for line in fls.splitlines() if line.startswith("INPUT ")}
    originals = set().union(*replaced.values())
    assert opened & originals == set(), f"Knuth originals opened: {sorted(opened & originals)}"
    assert set(replaced) <= opened, f"overlay files not opened: {sorted(set(replaced) - opened)}"


def test_overlay_names_and_inputs():
    files = render_overlay()
    assert all(n.startswith("cpm") and not n.startswith(("cm", "am")) for n in files)
    for text in files.values():  # no renamed part is still input under Knuth's name
        for knuth, ours in OVERLAY_FILES.items():
            assert not re.search(rf"\binput {knuth.removesuffix('.mf')}\b", text)


def test_quote_file_is_knuths_two_programs():
    text = render_overlay()[QUOTES_FILE].split("\n")
    romsub = (KNUTH / "romsub.mf").read_text(encoding="latin-1").split("\n")[17:27]
    sym = (KNUTH / "sym.mf").read_text(encoding="latin-1").split("\n")[405:422]
    assert text[0].startswith("% cpmquote.mf: GENERATED") and len(text) >= 2 + 10 + 17
    assert text[2:12] == [l.replace('beginchar(oct"015",', 'beginchar(oct"200",') for l in romsub]
    assert 'beginchar(oct"201",' in text[13] and "iff known" not in "\n".join(text)
    assert "x3-x1=spread+0;" in "\n".join(text) and "spread+2" not in "\n".join(text)


def test_roman_inputs_the_quotes_only_with_the_f_ligatures():
    line = render_overlay()["cpmroman.mf"].split("\n")[24]
    assert line.startswith("if ligs<=1: input romsub; fi if ligs>1: input cpmquote; fi")


def test_every_patch_is_zero_in_overlay():
    files = render_overlay()
    for name, line, old, new in PATCHES:
        assert new.replace("F", "0.000000") in files[OVERLAY_FILES[name]].split("\n")[line - 1]


def test_overlay_keeps_knuth_line_numbers():
    from tools.check.make_reference import KNUTH

    # a site at Knuth's line n is at line n of our copy (cpmbase adds a tail)
    files = render_overlay()
    for knuth, ours in OVERLAY_FILES.items():
        n = len((KNUTH / knuth).read_text(encoding="latin-1").split("\n"))
        m = len(files[ours].split("\n"))
        assert m >= n if ours == "cpmbase.mf" else m == n, ours


def test_hooks_are_in_place():
    files = render_overlay()
    a = files["cpmromanl.mf"].split("\n")
    foot = "if if known cpm_a_foot: cpm_a_foot>0 else: hair#+.5stem#>1.5u# fi:"
    assert foot in a[15]  # the advance: adjust_fit's right side bearing
    assert foot in a[37]  # the drawing
    seven = files["cpmromand.mf"].split("\n")
    assert "cpm_seven_:=1; arm(2',3,b,beak_darkness,x3r-x.a0); cpm_seven_:=0;" in seven[229]
    assert "cpm_seven_" not in "".join(seven[:229] + seven[230:])
    base = files["cpmbase.mf"].split("\n")
    assert base[5].startswith("cpmbase:=1; cpm_seven_:=0;")
    assert base[109].lstrip().startswith(
        "if if (known cpm_arm_flip) and (cpm_seven_=1): cpm_arm_flip>0 else: (y$$>y$) <>"
    )


def test_a_has_no_unhooked_foot_test():
    text = render_overlay()["cpmromanl.mf"]
    a = text.split('cmchar "The letter a";')[1].split("cmchar ")[0]
    assert a.count("cpm_a_foot>0") == 2
    hooked = "if known cpm_a_foot: cpm_a_foot>0 else: hair#+.5stem#>1.5u# fi"
    assert "hair#+.5stem#>1.5u#" not in a.replace(hooked, "")


@pytest.mark.tex
@needs_mpost
def test_overlay_keeps_spy_hooks(tmp_path):
    # cpmspy.mp loads cmbase and then hooks cmchar (names) and font_setup
    # (shrink_fit := 0); cpmbase, loaded after it, must not undo either.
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
    a = chars_of(driver_text(p, "overlay", {"cpm_arm_flip": 0}), tmp_path / "a")
    b = chars_of(driver_text(p, "overlay", {"cpm_arm_flip": 1}), tmp_path / "b")
    assert a.keys() == b.keys()
    changed = {c for c in a if a[c] != b[c] and _signature(a[c]) != _signature(b[c])}
    assert changed == {ord("7")}


@pytest.mark.tex
@needs_mpost
def test_forcing_a_foot_touches_only_a(tmp_path):
    p = read_params("cmr10")
    a = chars_of(driver_text(p, "overlay", {"cpm_a_foot": 0}), tmp_path / "a")
    b = chars_of(driver_text(p, "overlay", {"cpm_a_foot": 1}), tmp_path / "b")
    assert a.keys() == b.keys()
    changed = {c for c in a if a[c] != b[c] and _signature(a[c]) != _signature(b[c])}
    assert changed == {ord("a")}


@pytest.mark.tex
@needs_mpost
@pytest.mark.parametrize("font, knuth_side", [("cmr10", 0), ("cmbx5", 1)])
def test_arm_flip_on_knuths_side_gives_knuths_seven(tmp_path, font, knuth_side):
    # Knuth's test at romand.mf:230 is false at cmr10 and true at cmbx5
    p = read_params(font)
    ours = chars_of(driver_text(p, "overlay", {"cpm_arm_flip": knuth_side}), tmp_path / "o")
    knuth = chars_of(driver_text(p, "knuth"), tmp_path / "k")
    assert _signature(ours[ord("7")]) == _signature(knuth[ord("7")])


# --- the bulb deviations (tools/space/deviations.py has their register) ---

from tools.check.make_reference import KNUTH  # noqa: E402
from tools.space.overlay import (  # noqa: E402
    BULB_CUT,
    BULB_DEVIATIONS,
    BULB_LINES,
    BULB_NICK,
    bulb_lines,
    knuth_prelude,
)

NO_BULB = frozenset(BULB_DEVIATIONS)
LO, HI = BULB_LINES


def _knuth_bulb() -> list[str]:
    return (KNUTH / "cmbase.mf").read_text(encoding="latin-1").split("\n")[LO - 1 : HI]


def test_bulb_without_deviations_is_knuths():
    assert bulb_lines(NO_BULB) == _knuth_bulb()
    assert render_overlay(NO_BULB)["cpmbase.mf"].split("\n")[LO - 1 : HI] == _knuth_bulb()
    assert knuth_prelude(NO_BULB) == ""


def test_deviations_touch_only_the_bulb_and_the_header():
    shipped, faithful = render_overlay(), render_overlay(NO_BULB)
    assert shipped.keys() == faithful.keys()
    for name in shipped:
        a, b = shipped[name].split("\n"), faithful[name].split("\n")
        assert len(a) == len(b)
        differ = [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]
        assert differ == ([2, 128, 130] if name == "cpmbase.mf" else []), name
    assert "deviations bulb-cut, bulb-nick in bulb" in shipped["cpmbase.mf"].split("\n")[1]
    assert "no deviations" in faithful["cpmbase.mf"].split("\n")[1]


def test_shipped_bulb_text():
    lines = render_overlay()["cpmbase.mf"].split("\n")[LO - 1 : HI]
    assert lines == bulb_lines()
    assert knuth_prelude() == "\n".join(lines) + "\n"
    ball, end = lines[5], lines[7]
    assert ball.startswith(" cpm_t_:=xpart(path_.r intersectiontimes path_.l);")
    assert ("if cpm_t_<0: cpm_t_:=xpart(path_.r intersectiontimes ((z$l-(x$$r-x$r,0))--z$l));"
            ' if cpm_t_<0: errmessage "bulb: no cut"; fi fi') in ball
    assert "filldraw subpath(0,cpm_t_) of path_.r" in ball
    assert end.startswith(" filldraw subpath(cpm_t_,1) of path_.r--z$$$--cycle; enddef;")


def test_no_bulb_piece_is_conditional():
    # never-delete: every location paints the same three pieces
    for omit in (frozenset(), frozenset({BULB_CUT}), frozenset({BULB_NICK})):
        text = " ".join(bulb_lines(omit))
        assert text.count("filldraw") == 3 - (BULB_NICK in omit)
        for branch in re.findall(r"\bif\b(.*?)\bfi\b", text):
            assert "filldraw" not in branch


def test_either_bulb_deviation_alone():
    cut = " ".join(bulb_lines(frozenset({BULB_NICK})))
    nick = " ".join(bulb_lines(frozenset({BULB_CUT})))
    assert "if cpm_t_<0" in cut and "subpath(cpm_t_,1)" not in cut
    assert "if cpm_t_<0" not in nick and "subpath(cpm_t_,1)" in nick


def test_unknown_deviation_is_refused():
    with pytest.raises(ValueError):
        render_overlay(frozenset({"bulb-cutt"}))
    with pytest.raises(ValueError):
        knuth_prelude(frozenset({"hairline-floor"}))


def _cut_times(loc, tmp: Path) -> list[tuple[str, float, float]]:
    """(character, cpm_t_, Knuth's crossing time) for every bulb at `loc`,
    from the shipped overlay with a message added before `enddef`."""
    from tools.space.axes import params_at

    files = render_overlay()
    base = files["cpmbase.mf"].split("\n")
    assert base[HI - 1].count(" enddef;") == 1
    base[HI - 1] = base[HI - 1].replace(" enddef;", ' message "CPMT " & decimal charcode'
                                        ' & " " & decimal cpm_t_ & " " & decimal'
                                        " xpart(path_.r intersectiontimes path_.l); enddef;")  # fmt: skip
    files["cpmbase.mf"] = "\n".join(base)
    tmp.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (tmp / name).write_text(text, encoding="latin-1")
    (tmp / "cpmprobe.mf").write_text(driver_text(params_at(loc), "overlay"))
    res = run_mp("cpmprobe", tmp, search=[tmp])
    assert res.errors == []
    log = (tmp / "cpmprobe.log").read_text(errors="replace")
    found = re.findall(r"CPMT (\d+) (-?[\d.]+) (-?[\d.]+)", log)
    return [(chr(int(c)), float(t), float(k)) for c, t, k in found]


@pytest.mark.tex
@needs_mpost
def test_every_bulb_is_cut_inside_the_circle(tmp_path):
    from tools.space.axes import ANCHORS, Location

    hard = {"cmbx5": ANCHORS["cmbx5"], "cmr5": ANCHORS["cmr5"],
            "witness": Location(700, 100, 6, 0), "800/90/5": Location(800, 90, 5, 0),
            "800/90/24": Location(800, 90, 24, 0), "300/125/5": Location(300, 125, 5, 0)}  # fmt: skip
    for name, loc in hard.items():
        times = _cut_times(loc, tmp_path / name.replace("/", "_"))
        assert len(times) == 29, name  # every bulb call of the roman
        assert all(0 < t < 1 for _, t, _ in times), (name, times)
        fallback = {c for c, _, k in times if k < 0}
        assert fallback == {"witness": {"y"}, "800/90/5": {"y"}, "800/90/24": {"g"}}.get(name, set())


@pytest.mark.tex
@needs_mpost
def test_the_y_keeps_its_knots(tmp_path):
    from tools.space.axes import ANCHORS, Location, params_at

    def y_knots(params, d, omit=frozenset()):
        text = driver_text(params, "overlay")
        if omit:  # the faithful overlay, first on the search path
            d.mkdir(parents=True)
            for name, t in render_overlay(omit).items():
                (d / name).write_text(t, encoding="latin-1")
        y = chars_of(text, d)[ord("y")]
        return [len(it.knots) for it in y.items]

    locs = [Location(700, 100, s, 0) for s in (5, 6, 6.9, 6.95, 8)] + [ANCHORS["cmbx5"]]
    shipped = [y_knots(params_at(loc), tmp_path / f"s{i}") for i, loc in enumerate(locs)]
    assert all(k == shipped[0] for k in shipped)
    knuth = [y_knots(params_at(locs[i]), tmp_path / f"k{i}", NO_BULB) for i in (1, 3)]
    assert knuth[0] != knuth[1]  # Knuth's ball loses a knot at opsz 6


def test_a_bulb_with_no_cut_stops_with_an_error():
    # the fallback's own miss is an error in both runs, never a degenerate ball
    stop = 'if cpm_t_<0: errmessage "bulb: no cut"; fi'
    assert stop in render_overlay()["cpmbase.mf"].split("\n")[LO + 4]
    assert stop in knuth_prelude()
    assert stop in driver_text(read_params("cmr10"), "knuth")
    assert stop not in " ".join(bulb_lines(frozenset({BULB_CUT})))  # only with bulb-cut


@pytest.mark.tex
@needs_mpost
def test_witness_y_generates_with_the_error_check(tmp_path):
    from tools.space.axes import Location, params_at

    loc = Location(700, 100, 6, 0)  # Knuth's y has no crossing here
    chars = chars_of(driver_text(params_at(loc), "overlay"), tmp_path / "mp")
    assert [len(it.knots) for it in chars[ord("y")].items][3] == 3
    from tools.space.generate import reference_at

    gf, _ = reference_at(loc)  # METAFONT, the same prelude
    assert gf.chars[ord("y")].bitmap.any()
