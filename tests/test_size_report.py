"""The size report and UPM comparison (tools/build/size_report.py) and the
designspace figures (tools/space/figures.py)."""

import pickle
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools.build.size_report import size_markdown, size_report, upm_markdown
from tools.build.variable import CUBIC_ERROR_UNITS, BuildReport
from tools.space.axes import ANCHORS, DEFAULT, Location
from tools.space.figures import (
    error_map,
    grid_rows,
    load_placement,
    master_figure,
    master_rows,
    panel_keys,
    ring,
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


HALF = CUBIC_ERROR_UNITS / 2  # the build's tolerance as the same fraction of a 1000 em


def upm_rows() -> list[dict]:
    def row(upm, error, woff2, worst, glyph, second):
        return {
            "upm": upm, "error": error, "woff2": woff2, "per_glyph": woff2 / 100,
            "worst": worst, "worst_glyph": glyph, "worst_at": "cmr10", "second": second,
        }

    # the builds of BUILDS: the build's tolerance, then half of it at 1000
    return [
        row(2000, CUBIC_ERROR_UNITS, 1000, 14.9, "Sigma", 2.5),
        row(1000, CUBIC_ERROR_UNITS, 900, 5.0, "B", 4.9),
        row(1000, HALF, 950, 4.0, "m", 3.9),
    ]


def test_upm_markdown_gives_the_saving():
    text = upm_markdown(upm_rows()[:2])
    assert "| woff2" in text and "-10.0%" in text
    assert "| Sigma | B | - |" in text


def test_upm_markdown_states_the_conversion_tolerance():
    two = upm_markdown(upm_rows()[:2])
    assert f"{CUBIC_ERROR_UNITS:g} unit of its own UPM" in two
    assert f"{2 * CUBIC_ERROR_UNITS:g} units of UPM 2000" in two
    three = upm_markdown(upm_rows())
    header = three.splitlines()[0]
    assert f"UPM 1000, conversion {HALF:g}" in header
    assert header.count("change") == 2
    assert "-10.0%" in three and "-5.0%" in three


def test_upm_markdown_names_the_outlier_behind_the_worst_row():
    text = upm_markdown(upm_rows())
    assert "cmr10 Sigma at UPM 2000 (14.90 units, next 2.50)" in text
    assert text.count("next ") == 1
    rows = upm_rows()
    rows[2] |= {"worst": 28.7, "worst_glyph": "Sigma", "second": 4.0}
    assert f"cmr10 Sigma at UPM 1000, conversion {HALF:g} (28.70 units, next 4.00)" in upm_markdown(rows)
    rows[0]["second"] = rows[2]["second"] = 14.0
    assert "outlier" not in upm_markdown(rows)


def test_master_rows_stay_aligned():
    rows = master_rows([(DEFAULT, "a"), (ANCHORS["cmb10"], "long reason " * 20)] * 6)
    assert rows[0].startswith(" 1  wght=400")
    assert rows[9].startswith("10  wght=700")
    assert max(map(len, rows)) <= 80 and rows[1].endswith(" ...)")


@dataclass
class Pickled:  # module-level, so that pickle can name it
    masters: list
    results: list


def test_load_placement_reads_a_pickle(tmp_path):
    p = Pickled([(DEFAULT, "default")], [PointResult(DEFAULT, "cmr10", 0.5, "a", [])])
    (tmp_path / "p.pkl").write_bytes(pickle.dumps(p))
    assert load_placement(str(tmp_path / "p.pkl")) == p


def test_load_placement_rejects_what_is_neither(tmp_path):
    with pytest.raises(SystemExit):
        load_placement(str(tmp_path / "missing.pkl"))


def test_panels_cover_the_axis_ends_and_the_masters_planes():
    p = fake_placement()
    keys = panel_keys(p)
    for end in [(80, 0), (135, 0), (80, -12.0), (135, -12.0), (100, 0)]:
        assert end in keys
    assert len(keys) == 5


def test_error_map_and_master_figure_write_pngs(tmp_path):
    p = fake_placement()
    error_map(p, tmp_path / "e.png", "two-master test font")
    master_figure(p, tmp_path / "m.png", "two-master test font")
    for name in ["e.png", "m.png"]:
        assert (tmp_path / name).read_bytes()[:4] == PNG


def test_ring_marks_failures_and_jons_accepted_points_apart():
    loc = Location(800, 80, 5, -6)
    note = "g: 99.77 units, accepted to 100 (ACCEPTED_INTERIOR)"
    assert ring(PointResult(loc, None, 99.77, "g", [], {}, [note])) == "accepted"
    assert ring(PointResult(loc, None, 99.77, "g", ["g: 99.77 units from direct generation > 80"])) == "fail"
    assert ring(PointResult(loc, None, 99.77, "g", [])) == "fail"  # over 80 and not accepted
    assert ring(PointResult(loc, None, 12.0, "g", [])) is None
    assert ring(PointResult(loc, "cmr10", 0.0, "g", ["g: off by 1 unit"])) == "fail"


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
    assert all(c.wdth == 135 for c in rows[5])  # wdth max
    assert all(c.slnt == -12 for c in rows[6])


@pytest.mark.tex
@needs_tex
def test_specimen_grid_writes_a_png(two_master_font, tmp_path):
    specimen_grid(two_master_font, tmp_path / "g.png", "two-master test font")
    assert (tmp_path / "g.png").read_bytes()[:4] == PNG
