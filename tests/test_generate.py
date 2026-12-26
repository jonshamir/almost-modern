import dataclasses
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from tools.check.compare import reference_widths
from tools.check.phase1 import load_chars
from tools.geom.engine import build_outline
from tools.space import generate
from tools.space.axes import ANCHORS, DEFAULT, Location, params_at
from tools.space.generate import (
    OVERLAY,
    GenerationError,
    cache_key,
    chars_at,
    reference_at,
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
    _, widths = reference_at(ANCHORS["cmr10"])
    assert widths == pytest.approx(reference_widths("cmr10", Path(tempfile.mkdtemp())))


@pytest.mark.tex
def test_second_call_is_served_from_the_cache(monkeypatch):
    chars = chars_at(DEFAULT)
    gf, widths = reference_at(DEFAULT)
    forbid_runs(monkeypatch)
    assert chars_at(DEFAULT) == chars
    again, widths_again = reference_at(DEFAULT)
    assert again.chars.keys() == gf.chars.keys()
    assert widths_again == widths


def test_cache_key_changes_with_overlay(tmp_path, monkeypatch):
    p = params_at(DEFAULT)
    k1 = cache_key(p, "overlay", {})
    assert len(k1) == 16 and int(k1, 16) >= 0
    fake = tmp_path / "overlay"
    shutil.copytree(OVERLAY, fake)
    (fake / "almbase.mf").write_text((fake / "almbase.mf").read_text() + "\n% changed\n")
    monkeypatch.setattr(generate, "OVERLAY", fake)
    assert cache_key(p, "overlay", {}) != k1


def test_cache_key_changes_with_base_and_forced():
    p = params_at(DEFAULT)
    keys = {
        cache_key(p, "overlay", {}),
        cache_key(p, "knuth", {}),
        cache_key(p, "overlay", {"alm_a_foot": 0}),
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
