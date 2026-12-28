"""The size report and UPM comparison (tools/build/size_report.py) and the
designspace figures (tools/space/figures.py)."""

import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools.build.size_report import size_markdown, size_report, upm_markdown
from tools.build.variable import BuildReport
from tools.space.axes import ANCHORS, DEFAULT, Location
from tools.space.figures import (
    error_map,
    grid_rows,
    master_figure,
    panel_keys,
    specimen_grid,
    stand_in_points,
)
from tools.space.measure import PointResult

needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")

PNG = b"\x89PNG"


def fake_report(**kw) -> BuildReport:
    values = dict(
        ttf=Path("x.ttf"), woff2=Path("x.woff2"), glyphs=100, glyf=50_000,
        gvar=30_000, woff2_bytes=40_000, masters=3,
    )
    return BuildReport(**(values | kw))


@dataclass
class FakePlacement:
    masters: list
    results: list
    report: BuildReport


def fake_placement() -> FakePlacement:
    bold = ANCHORS["cmb10"]
    results = [
        PointResult(DEFAULT, "cmr10", 0.5, "a", []),
        PointResult(bold, "cmb10", 0.7, "g", []),
        PointResult(Location(550, 100, 10, 0), None, 41.0, "germandbls", ["germandbls: 41"]),
        PointResult(Location(800, 125, 24, -12), None, 180.0, "m", ["m: 180"]),
        PointResult(Location(300, 90, 5, 0), None, float("inf"), "", ["error"]),
    ]
    return FakePlacement([(DEFAULT, "default"), (bold, "cmb10")], results, fake_report(masters=2))


def test_size_report_keys_and_budget():
    r = size_report(fake_report())
    assert set(r) == {"glyf", "gvar", "woff2", "per_glyph", "budget", "ratio"}
    assert r["glyf"] == 50_000 and r["gvar"] == 30_000 and r["woff2"] == 40_000
    assert r["per_glyph"] == r["woff2"] / 100 == 400
    assert r["budget"] == 2500
    assert r["ratio"] == 400 / 2500


def test_size_markdown_names_the_font():
    text = size_markdown(fake_report(), "two-master test font")
    assert "two-master test font" in text
    assert "400" in text and "2500" in text


def test_upm_markdown_gives_the_saving():
    rows = [
        {"upm": 2000, "woff2": 1000, "per_glyph": 10.0, "worst_glyph": "Sigma"},
        {"upm": 1000, "woff2": 900, "per_glyph": 9.0, "worst_glyph": "m"},
    ]
    text = upm_markdown(rows)
    assert "| woff2" in text and "-10.0%" in text
    assert "| Sigma | m | - |" in text


def test_panels_cover_the_axis_ends_and_the_masters_planes():
    p = fake_placement()
    keys = panel_keys(p)
    for end in [(90, 0), (125, 0), (90, -12.0), (125, -12.0), (100, 0)]:
        assert end in keys
    assert len(keys) == 5


def test_error_map_and_master_figure_write_pngs(tmp_path):
    p = fake_placement()
    error_map(p, tmp_path / "e.png", "two-master test font")
    master_figure(p, tmp_path / "m.png", "two-master test font")
    for name in ["e.png", "m.png"]:
        assert (tmp_path / name).read_bytes()[:4] == PNG


def test_stand_in_points_are_distinct_and_hold_the_anchors():
    points = stand_in_points()
    locs = [loc for loc, _ in points]
    assert len(set(locs)) == len(locs)
    assert (DEFAULT, "cmr10") in points and (ANCHORS["cmb10"], "cmb10") in points
    for loc, anchor in points:
        assert anchor is None or ANCHORS[anchor] == loc


def test_grid_rows():
    rows = grid_rows()
    assert [r[0].wght for r in rows[:5]] == [300, 400, 550, 700, 800]
    assert all([c.opsz for c in r] == [5, 10, 24] for r in rows)
    assert all((c.wdth, c.slnt) == (100, 0) for r in rows[:5] for c in r)
    assert all(c.wdth == 125 for c in rows[5])
    assert all(c.slnt == -12 for c in rows[6])


@pytest.mark.tex
@needs_tex
def test_specimen_grid_writes_a_png(two_master_font, tmp_path):
    specimen_grid(two_master_font, tmp_path / "g.png", "two-master test font")
    assert (tmp_path / "g.png").read_bytes()[:4] == PNG
