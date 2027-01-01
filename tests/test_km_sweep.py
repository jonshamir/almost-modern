"""The k/m sweep after the point reduction (tools/check/km_sweep.py)."""

from tools.check.km_sweep import CURRENT, SETTINGS, best, command, judged, markdown, settings_for, with_k_max
from tools.geom import plan
from tools.geom.engine import EngineConfig


def _setting(m, k_max, on, off, woff2, failing=(), plan_errors=None):
    return {
        "m": m, "k_max": k_max, "points": [on, off], "cubic_points": 3 * (on + off),
        "tolerances": {"1": 2, "0.5": 0, "0.25": 0}, "failing": list(failing),
        "plan_errors": dict(plan_errors or {}), "woff2": woff2, "seconds": 60.0, "glyphs": {},
    }  # fmt: skip


def fake_sweep_data():
    """A sweep of four settings: the current one, a smaller one that passes,
    a still smaller one failing at an anchor, and one that cannot be planned."""
    return {
        "generated_by": "python -m tools.check.km_sweep",
        "sample": ["H", "o"],
        "current": list(CURRENT),
        "font": {"woff2": 1000, "ttf": 4000, "glyf": 100, "gvar": 2000},
        "settings": [
            _setting(1, 4, 100, 200, 1000),
            _setting(1, 3, 90, 180, 990),
            _setting(1, 2, 80, 150, 980, failing=["o"]),
            _setting(2, 2, 0, 0, None, plan_errors={"H": "PlanError: masters differ"}),
        ],
        "current_check": {"points": True, "cubic": True, "coordinates": True},
        "seconds": 3600.0,
    }


def test_settings_hold_the_current_engine():
    assert CURRENT == (EngineConfig().m, plan.K_MAX) == (1, 4) and CURRENT in SETTINGS


def test_with_k_max_reaches_plan_k_and_restores():
    with with_k_max(2):
        assert plan.K_MAX == 2
    assert plan.K_MAX == 4


def test_markdown_marks_current_and_adopts_nothing():
    text = markdown(fake_sweep_data())
    assert "**(current)**" in text and "nothing is adopted without Jon's approval" in text


def test_best_is_the_smallest_setting_passing_every_anchor():
    data = fake_sweep_data()
    assert best(data)["k_max"] == 3  # (1, 2) fails at o, (2, 2) cannot be planned
    data["settings"] = data["settings"][:1] + data["settings"][2:]
    assert best(data) is None  # nothing passing beats the current setting


def test_m_1_restricts_the_sweep_to_the_four_m_1_settings():
    assert settings_for([1]) == [(1, 2), (1, 3), (1, 4), (1, 5)] and CURRENT in settings_for([1])
    assert settings_for([1, 2]) == SETTINGS
    data = fake_sweep_data()
    data["settings"], data["m_not_run"] = data["settings"][:3], [2]
    assert "m = 2 was not run, at Jon's call" in markdown(data)


def test_defects_count_only_beyond_the_current_settings():
    glyphs = {"e": {"failures": ["defects left: 4 px at master 13"]},
              "g": {"failures": ["defects left: 1 px at master 2", "defects left: 3 px at master 5"]},
              "o": {"failures": ["o: tight 2.5 > 2"]}, "H": {"failures": []}}  # fmt: skip
    assert judged(glyphs) == {"failing": ["o"], "defects": {"e": 4, "g": 4}}
    data = fake_sweep_data()
    data["settings"][0]["defects"] = {"e": 4}  # the current setting ships with them
    data["settings"][1]["defects"] = {"e": 4}
    assert best(data)["k_max"] == 3
    data["settings"][1]["defects"] = {"e": 5}
    assert best(data) is None
    assert "e 5 (more)" in markdown(data)


def test_the_cited_command_names_the_m_values_swept():
    assert command(m for m, _ in settings_for([1])) == "python -m tools.check.km_sweep --m 1"
    assert command([2, 1, 1]) == "python -m tools.check.km_sweep --m 1 2"
