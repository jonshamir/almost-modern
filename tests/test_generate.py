import dataclasses
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from tools.check.compare import reference_widths
from tools.check.phase1 import load_chars
from tools.check.raster import UPM
from tools.geom.engine import build_outline
from tools.space import generate
from tools.space.axes import ANCHORS, DEFAULT, Location, params_at
from tools.space.generate import (
    OVERLAY,
    GenerationError,
    cache_key,
    chars_at,
    reference_at,
    tfm_at,
)


@pytest.fixture(autouse=True)
def fresh_cache(tmp_path, monkeypatch):
    """Every test runs TeX itself: nothing comes from build/cache."""
    cache = tmp_path / "cache"
    monkeypatch.setattr(generate, "CACHE", cache)
    return cache


def forbid_runs(monkeypatch):
    def run(*args, **kwargs):
        raise AssertionError("TeX was rerun")

    monkeypatch.setattr(generate, "run_mp", run)
    monkeypatch.setattr(generate, "run_mf", run)


def _signature(char):
    return build_outline(char).signature()


@pytest.mark.tex
def test_cmr10_anchor_equals_phase1_overlay_run(tmp_path):
    a = chars_at(ANCHORS["cmr10"])
    b = {c.code: c for c in load_chars("cmr10", tmp_path)}  # Task 3's path
    with ProcessPoolExecutor() as pool:  # build_outline takes a while
        assert dict(zip(a, pool.map(_signature, a.values()))) == \
               dict(zip(b, pool.map(_signature, b.values())))


@pytest.mark.tex
def test_reference_at_anchor_matches_knuth_tfm():
    # Knuth's codes, and the straight quotes (0o200, 0o201) merged in
    _, widths = reference_at(ANCHORS["cmr10"])
    assert {0o200, 0o201} <= widths.keys()
    roman = {c: w for c, w in widths.items() if c < 128}
    assert roman == pytest.approx(reference_widths("cmr10", Path(tempfile.mkdtemp())))


@pytest.mark.tex
def test_second_call_is_served_from_the_cache(monkeypatch):
    chars = chars_at(DEFAULT)
    gf, widths = reference_at(DEFAULT)
    forbid_runs(monkeypatch)
    assert chars_at(DEFAULT) == chars
    again, widths_again = reference_at(DEFAULT)
    assert again.chars.keys() == gf.chars.keys()
    assert widths_again == widths


def test_cache_key_dispatches_quotes_to_their_driver():
    p = params_at(DEFAULT)
    assert cache_key(p, "quotes", {}) not in (cache_key(p, "knuth", {}), cache_key(p, "overlay", {}))
    with pytest.raises(ValueError):
        cache_key(p, "quotes", {"cpm_a_foot": 1})


def test_cache_key_changes_with_overlay(tmp_path, monkeypatch):
    p = params_at(DEFAULT)
    k1 = cache_key(p, "overlay", {})
    assert len(k1) == 16 and int(k1, 16) >= 0
    fake = tmp_path / "overlay"
    shutil.copytree(OVERLAY, fake)
    (fake / "cpmbase.mf").write_text((fake / "cpmbase.mf").read_text() + "\n% changed\n")
    monkeypatch.setattr(generate, "OVERLAY", fake)
    assert cache_key(p, "overlay", {}) != k1


def test_cache_key_changes_with_base_and_forced():
    p = params_at(DEFAULT)
    keys = {
        cache_key(p, "overlay", {}),
        cache_key(p, "knuth", {}),
        cache_key(p, "overlay", {"cpm_a_foot": 0}),
    }
    assert len(keys) == 3


@pytest.mark.tex
def test_generation_error_names_location():
    bad = Location(4000, 100, 10, 0)
    with pytest.raises(GenerationError, match="wght=4000"):
        chars_at(bad)


@pytest.mark.tex
@pytest.mark.parametrize("generator", [chars_at, reference_at])
def test_failed_run_is_not_cached(generator, fresh_cache):
    bad = Location(4000, 100, 10, 0)
    for _ in range(2):  # the second call must run and fail again
        with pytest.raises(GenerationError, match="wght=4000"):
            generator(bad)
    assert not list(fresh_cache.glob("*/chars.pkl"))
    assert not list(fresh_cache.glob("*/ref.gf"))


@pytest.mark.parametrize("name", ["spy.py", "run.py", "make_reference.py", "generate.py"])
def test_cache_key_changes_with_code(name, tmp_path, monkeypatch):
    p = params_at(DEFAULT)
    k1 = cache_key(p, "overlay", {})
    copies = [Path(shutil.copy(path, tmp_path)) for path in generate.CODE_FILES]
    monkeypatch.setattr(generate, "CODE_FILES", copies)
    assert cache_key(p, "overlay", {}) == k1  # same bytes, same key
    changed = tmp_path / name
    changed.write_text(changed.read_text() + "\n# changed\n")
    assert cache_key(p, "overlay", {}) != k1


@pytest.mark.tex
def test_killed_metapost_run_is_not_cached(fresh_cache, monkeypatch):
    real = generate.run_mp

    def killed(*args, **kwargs):
        res = real(*args, **kwargs)
        assert res.returncode == 0  # a clean run
        return dataclasses.replace(res, returncode=-9)

    monkeypatch.setattr(generate, "run_mp", killed)
    with pytest.raises(GenerationError, match=r"wght=400,.*exit code -9"):
        chars_at(DEFAULT)
    assert not list(fresh_cache.glob("*/chars.pkl"))


@pytest.mark.tex
@pytest.mark.parametrize("generator", [chars_at, reference_at])
def test_timeout_names_location(generator, fresh_cache, monkeypatch):
    monkeypatch.setattr(generate, "TIMEOUT", 0.001)
    with pytest.raises(GenerationError, match=r"wght=400,.*timed out"):
        generator(DEFAULT)
    assert not list(fresh_cache.glob("*/chars.pkl"))
    assert not list(fresh_cache.glob("*/ref.gf"))


# --- omitting deviations (tools/space/deviations.py) ---

from tools.space.axes import APEX_FLOOR, HAIRLINE_FLOOR, OVERSHOOT_FLOOR  # noqa: E402
from tools.space.generate import DEVIATIONS, overlay_variant  # noqa: E402
from tools.space.overlay import BULB_DEVIATIONS, render_overlay  # noqa: E402

NO_BULB = frozenset(BULB_DEVIATIONS)


def test_cache_key_changes_with_omit():
    p = params_at(DEFAULT)
    keys = {cache_key(p, base, {}, omit) for base in ("overlay", "knuth")
            for omit in (frozenset(), frozenset({"bulb-cut"}), NO_BULB)}  # fmt: skip
    assert len(keys) == 6


def test_overlay_variant_is_the_faithful_cpmbase():
    assert overlay_variant(frozenset()) == {}
    assert overlay_variant(frozenset({HAIRLINE_FLOOR})) == {}
    assert overlay_variant(NO_BULB) == {"cpmbase.mf": render_overlay(NO_BULB)["cpmbase.mf"]}
    with pytest.raises(ValueError):
        overlay_variant(frozenset({"no-such-deviation"}))
    assert overlay_variant(frozenset({OVERSHOOT_FLOOR})) == {}
    assert overlay_variant(frozenset({APEX_FLOOR})) == {}
    assert DEVIATIONS == {HAIRLINE_FLOOR, OVERSHOOT_FLOOR, APEX_FLOOR, *BULB_DEVIATIONS}


HEAVY_BIG = Location(800, 135, 24, 0)  # the heavy, large corner: o# < 0 before the overshoot floor (Task 7)
NO_O_FLOOR = frozenset({OVERSHOOT_FLOOR})


def test_cache_key_changes_with_the_overshoot_floor():
    # the floor is in the parameters, as the hairline floor's is
    for base in ("overlay", "knuth"):
        assert cache_key(params_at(HEAVY_BIG), base, {}) != cache_key(
            params_at(HEAVY_BIG, NO_O_FLOOR), base, {}
        )
        assert cache_key(params_at(DEFAULT), base, {}) == cache_key(
            params_at(DEFAULT, NO_O_FLOOR), base, {}
        )


@pytest.mark.tex
def test_overshoot_floor_restores_the_lower_serif_erase():
    # romanl.mf:138, romanl.mf:634, romlig.mf:66/126: drop = min(oo, serif_drop),
    # and `if drop>0` (cmbase.mf:83) skips the erase when oo <= 0
    shipped, knuth = chars_at(HEAVY_BIG), chars_at(HEAVY_BIG, omit=NO_O_FLOOR)
    for c in ("d", "u", "\x0c", "\x0e"):  # d, u, fi, ffi
        erases = [len([i for i in ch[ord(c)].items if i.op == "erase"]) for ch in (shipped, knuth)]
        assert erases[0] == erases[1] + 1, (c, erases)


@pytest.mark.tex
def test_omit_gives_knuths_bulb_in_both_runs():
    loc = ANCHORS["cmb10"]
    y, o = ord("y"), ord("o")
    shipped, faithful = chars_at(loc), chars_at(loc, omit=NO_BULB)
    assert len(shipped[y].items) == len(faithful[y].items) + 1  # the nick fill
    assert shipped[o] == faithful[o]
    (gf, widths), (gf_k, widths_k) = reference_at(loc), reference_at(loc, omit=NO_BULB)
    assert widths == widths_k
    a, b = gf.chars[y], gf_k.chars[y]
    assert a.bitmap.sum() > b.bitmap.sum()  # METAFONT fills the nick too
    assert np.array_equal(gf.chars[o].bitmap, gf_k.chars[o].bitmap)


# Task 6's failure list (notes/evidence/phase2/branches.md, before the floor):
# Knuth's "bad pos" at every wdth of the grid as it was then (wdth 90-125)
FAILED_BEFORE_FLOOR = [
    Location(w, d, s, 0)
    for d in (90, 97.5, 100, 107.5, 115, 122.5, 125)
    for w, sizes in ((300, (5.5, 6, 6.5, 8)), (325, (6,)))
    for s in sizes
]


@pytest.mark.tex
def test_floor_lets_the_light_end_generate():
    assert len(FAILED_BEFORE_FLOOR) == 35
    with pytest.raises(GenerationError, match="bad pos"):
        chars_at(Location(300, 100, 6, 0), omit=frozenset({HAIRLINE_FLOOR}))
    for loc in FAILED_BEFORE_FLOOR:
        assert ord("J") in chars_at(loc), loc


# --- the a's foot hook reaches its advance (romanl.mf:16) ---


def _a_advance(loc, forced=None) -> float:
    """The a's TFM width from the MetaPost run, in font units."""
    a = chars_at(loc, forced=forced)[ord("a")]
    return a.wd / a.design_size * UPM


@pytest.mark.tex
@pytest.mark.parametrize("font", ["cmr10", "cmb10", "cmbx10"])
def test_unforced_a_advance_is_knuths(font):
    _, widths = reference_at(ANCHORS[font])
    # the spy log and the TFM round differently, by far less than 0.1 unit
    assert _a_advance(ANCHORS[font]) == pytest.approx(widths[ord("a")], abs=0.1)


@pytest.mark.tex
@pytest.mark.parametrize("font, forced, sign", [("cmr10", 1, -1), ("cmbx10", 0, 1)])
def test_forced_a_advance_moves_by_a_quarter_u(font, forced, sign):
    # the foot takes .25u off the right side bearing; cmr10 is Knuth's hook,
    # cmbx10 his foot
    loc = ANCHORS[font]
    quarter_u = 0.25 * params_at(loc).values["u#"] * UPM
    moved = _a_advance(loc, {"cpm_a_foot": forced}) - _a_advance(loc)
    assert moved == pytest.approx(sign * quarter_u, abs=0.1)


@pytest.mark.tex
def test_tfm_at_is_the_overlay_runs_own():
    path = tfm_at(DEFAULT)
    assert path.parent == generate.CACHE / path.stem.removeprefix("cpm_") and path.exists()


@pytest.mark.tex
def test_a_run_without_a_tfm_leaves_no_marker(fresh_cache, monkeypatch):
    real = generate.run_mp

    def no_tfm(*args, **kwargs):
        res = real(*args, **kwargs)
        res.tfm.unlink()
        return res

    monkeypatch.setattr(generate, "run_mp", no_tfm)
    with pytest.raises(GenerationError, match="no TFM"):
        chars_at(DEFAULT)
    assert not list(fresh_cache.glob("*/chars.pkl"))
