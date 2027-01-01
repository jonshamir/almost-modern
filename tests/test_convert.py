"""The per-glyph quantize job and its cache (tools/build/convert.py)."""

import pickle

import numpy as np
from fontTools.cu2qu.ufo import fonts_to_quadratic

import tools.build.convert as convert
from tests.test_quantize import SIGMA, font_with, scaled
from tests.test_refit import glyph_from, square_with_split_arc
from tools.build.convert import (
    apply_points,
    cached_convert,
    convert_glyph,
    glyph_key,
    glyph_points,
    quantize_code_files,
    read_cached,
)
from tools.build.quantize import PolygonInk, _contours, glyph_polygons, quantize_across

MODEL = ([0, 1], [{}, {0: 1.0}])


def test_convert_glyph_is_the_old_path():
    """One glyph's job gives what quantize_masters gave before it went glyph
    by glyph: fonts_to_quadratic over the fonts, then quantize_across."""
    fonts = [font_with("Sigma", SIGMA), font_with("Sigma", scaled(SIGMA, 1.2, 7.3))]
    cubic = [glyph_points(f["Sigma"]) for f in fonts]
    r = convert_glyph("Sigma", cubic, MODEL, 2000, None, 0.25, None)
    refs = [glyph_polygons(f["Sigma"]) for f in fonts]
    fonts_to_quadratic(fonts, max_err=0.25, reverse_direction=True, remember_curve_type=False)
    floats, on = zip(*(_contours(f["Sigma"]) for f in fonts))
    coords, left = quantize_across(refs, list(floats), on[0], MODEL)
    assert [[[(x, y) for x, y, _, _ in c] for c in m] for m in r.masters] == coords
    assert r.left == left and r.merged_knots == 0
    types = [[[(t, s) for _, _, t, s in c] for c in m] for m in r.masters]
    assert types == [[[(p.type, p.smooth) for p in c.points] for c in f["Sigma"].contours] for f in fonts]
    assert r.seconds > 0


def test_convert_glyph_refits_before_converting():
    """With `refit`, the split arc merges in both masters (two knots), and
    the quadratic outline has fewer points than without."""
    cubic = [glyph_points(glyph_from(square_with_split_arc(k))) for k in (1.0, 1.3)]
    plain = convert_glyph("g", cubic, MODEL, 2000, None, 0.25, None)
    refit = convert_glyph("g", cubic, MODEL, 2000, None, 0.25, 0.25)
    assert (plain.merged_knots, refit.merged_knots) == (0, 2)
    assert refit.left == plain.left == [0, 0]
    n = [sum(map(len, r.masters[0])) for r in (plain, refit)]
    assert n[1] < n[0], n


def test_apply_points_writes_whole_floats_as_ints():
    g = font_with("Sigma", SIGMA)["Sigma"]
    apply_points(g, [[(1.0, 2.5, "line", False), (3.0, 4.0, None, False), (5, 6, "qcurve", True)]])
    (c,) = g.contours
    assert [(p.x, p.y, p.type, p.smooth) for p in c.points] == [
        (1, 2.5, "line", False), (3, 4, None, False), (5, 6, "qcurve", True)
    ]  # fmt: skip
    assert isinstance(c.points[0].x, int) and isinstance(c.points[0].y, float)


def test_glyph_key_changes_with_each_input(monkeypatch):
    cubic = [glyph_points(font_with("Sigma", SIGMA)["Sigma"])] * 2
    moved = [glyph_points(font_with("Sigma", [(x + 1e-9, y, t) for x, y, t in SIGMA])["Sigma"])] * 2
    half = ([0, 1], [{}, {0: 0.5}])
    k = glyph_key("Sigma", cubic, MODEL, 2000, None, 0.25, None)
    assert len(k) == 24 and int(k, 16) >= 0
    assert glyph_key("Sigma", cubic, MODEL, 2000, None, 0.25, None) == k
    for other in (
        ("Sigma2", cubic, MODEL, 2000, None, 0.25, None),
        ("Sigma", moved, MODEL, 2000, None, 0.25, None),
        ("Sigma", cubic, half, 2000, None, 0.25, None),
        ("Sigma", cubic, MODEL, 1000, None, 0.25, None),
        ("Sigma", cubic, MODEL, 2000, None, 0.5, None),
        ("Sigma", cubic, MODEL, 2000, None, 0.25, 0.25),
        ("Sigma", cubic, MODEL, 2000, [PolygonInk([np.zeros((3, 2))])] * 2, 0.25, None),
    ):
        assert glyph_key(*other) != k
    monkeypatch.setattr(convert, "quantize_code_digest", lambda: "other")
    assert glyph_key("Sigma", cubic, MODEL, 2000, None, 0.25, None) != k


def test_quantize_code_leaves_out_the_engine_and_generate():
    """The cache key follows the quantize code only: convert.py's own bytes,
    quantize.py, refit.py and what they import, not tools.space.masters
    (which convert.py imports write_atomic and code_closure from) and what
    it brings in, which the engine and the browser-text work edit."""
    names = {p.relative_to(p.parents[2]).as_posix() for p in quantize_code_files()}
    assert {"tools/build/convert.py", "tools/build/quantize.py", "tools/build/refit.py"} <= names
    assert "tools/space/masters.py" not in names and "tools/space/generate.py" not in names
    assert "tools/build/variable.py" not in names and not any(n.startswith("tools/geom/engine") for n in names)


def test_cached_convert_reads_what_it_wrote(tmp_path):
    cubic = [glyph_points(f["Sigma"]) for f in (font_with("Sigma", SIGMA), font_with("Sigma", scaled(SIGMA, 1.2, 7.3)))]
    args = ("Sigma", cubic, MODEL, 2000, None, 0.25, None)
    first, hit = cached_convert(*args, cache=tmp_path)
    assert not hit and (tmp_path / f"{glyph_key(*args)}.pkl").exists()
    again, hit = cached_convert(*args, cache=tmp_path)
    assert hit and again == first
    plain, hit = cached_convert(*args, cache=None)
    assert not hit and plain.masters == first.masters and plain.left == first.left


def test_a_broken_cache_entry_is_a_miss(tmp_path):
    """Whatever an entry holds that does not load, it is computed again."""
    cubic = [glyph_points(font_with("Sigma", SIGMA)["Sigma"])] * 2
    args = ("Sigma", cubic, MODEL, 2000, None, 0.25, None)
    path = tmp_path / f"{glyph_key(*args)}.pkl"
    for junk in (b"", b"not a pickle", b"\x80\x04K", pickle.dumps(ValueError) + b"junk", b"\x80\x04cno_such_module\nX\n."):
        path.write_bytes(junk)
        assert read_cached(tmp_path, glyph_key(*args)) is None
    result, hit = cached_convert(*args, cache=tmp_path)
    assert not hit and read_cached(tmp_path, glyph_key(*args)) == result
