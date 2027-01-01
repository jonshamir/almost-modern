"""The k/m sweep after the point reduction: a measurement for Jon.

    python -m tools.check.km_sweep [--src build/place/current] [--workers N]

The engine writes at most K_MAX cubics per offset segment
(tools.geom.plan.K_MAX) and `m` arc cubics per join or cap
(tools.geom.engine.EngineConfig.m). Both were set in Phase 1 against the
tight tolerance alone; since then the refit, the per-glyph cu2qu tolerance
and the redundant-point drop have come in. This sweeps SETTINGS, every
(m, K_MAX) of m in (1, 2) and K_MAX in 2..5, over the spike's sample
(tools.check.point_reduction.SAMPLE), each glyph through the build as it
stands, one job per setting and glyph (sweep_job):

1. the plan across the build's masters, under with_k_max (a mock.patch of
   plan.K_MAX, the size report's precedent: the engine's code is not edited,
   so the plan and outline caches, keyed by it, stay valid; neither is read
   or written here, since neither key holds K_MAX or m);
2. the glyph's outline in every master (build_outline with EngineConfig(m=m));
3. written as the build writes it (tools.build.ufo._write_glyph) into a
   scratch UFO, saved and read back, so the cubic points are the ones the
   build reads from its UFOs;
4. the refit and the tolerance search, the build's own (choose over
   try_tolerance, at the committed caps), its try read from or written to
   the quantize cache, and judged at the anchors that are masters;
5. the redundant points dropped (drop_glyph).

`run` then counts each setting's TrueType points over the sample, names the
glyphs failing an anchor check and the rounding defects left (judged,
at the tolerance used: at the floor, which the search keeps unjudged, they
are judged here; the font ships with some defects, so only more than the
current setting's count against a setting), and splices the sample
into the step 3 font (`src`'s TTF) for the whole-font WOFF2, against that
font's own compiled the same way. CURRENT's row is the check that the sweep
reproduces the font: its points must be steps/drop.json's for the sample,
its cubic points the build's UFOs', its spliced coordinates and deltas the
font's, and so its spliced bytes the font's (RuntimeError otherwise).

Nothing here is adopted: the table, the figure and the JSON go to EVIDENCE
for Jon.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import numpy as np

from tools.geom import plan
from tools.geom.engine import EngineConfig

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "km-sweep"
WORK = ROOT / "build" / "km-sweep"
DROP_RECORD = ROOT / "notes" / "evidence" / "phase3" / "point-reduction" / "steps" / "drop.json"
SRC = ROOT / "build" / "place" / "current"
COMMAND = "python -m tools.check.km_sweep"

SETTINGS = [(m, k_max) for m in (1, 2) for k_max in (2, 3, 4, 5)]
CURRENT = (EngineConfig().m, plan.K_MAX)
M_VALUES = (1, 2)


def settings_for(ms) -> list[tuple[int, int]]:
    """The SETTINGS whose m is one of `ms`, in SETTINGS' order. ValueError
    if that leaves out CURRENT (the row that checks the sweep)."""
    out = [s for s in SETTINGS if s[0] in set(ms)]
    if CURRENT not in out:
        raise ValueError(f"m {sorted(set(ms))}: the current setting {CURRENT} must be swept")
    return out


def command(ms) -> str:
    """The command that sweeps the m values `ms`: what the evidence cites."""
    return f"{COMMAND} --m {' '.join(map(str, sorted(set(ms))))}"


@contextmanager
def with_k_max(k: int):
    """plan.K_MAX at `k` within the block (in this process only: a pool's
    workers are fresh interpreters, so the job patches it itself)."""
    with mock.patch.object(plan, "K_MAX", k):
        yield


def _digest(cubic) -> str:
    return hashlib.sha256(repr(cubic).encode()).hexdigest()[:24]


def _count(cubic) -> int:
    return sum(len(c) for c in cubic)


def sweep_job(
    name: str,
    chars: list,
    m: int,
    k_max: int,
    model,
    upm: int,
    paints,
    checks,
    cache,
    refs=None,
    cap: float | None = None,
) -> dict:
    """One glyph at one setting through the build (the module's steps 1-5).
    `chars`: its Char in every master, the sources' order (chars[0] the
    default); `paints`, `checks`, `refs`: as tools.space.tolerance.search
    passes try_tolerance; `cap`: the committed cap, if any.

    Returns {"plan_error": text} if it cannot be planned or built, else
    tolerance, failures (at it), cubic_points and cubic_digest (the default
    master's cubic points, and a digest of every master's), points ([on,
    off], TrueType, after the drop), masters (every master's coordinates),
    on, ends and seconds."""
    import ufoLib2

    from tools.build.convert import apply_points, glyph_points
    from tools.build.redundant import drop_glyph
    from tools.build.ufo import _write_glyph
    from tools.check.raster import UPM
    from tools.geom.engine import build_outline
    from tools.geom.plan import PlanError, make_plan
    from tools.space.tolerance import FLOOR, choose, try_tolerance

    start = time.perf_counter()
    cfg = EngineConfig(m=m)
    try:
        with with_k_max(k_max):
            p = make_plan(chars, default=0, cfg=cfg)
            outlines = [build_outline(ch, cfg, p) for ch in chars]
    except PlanError as e:
        return {"plan_error": f"PlanError: {e}", "seconds": time.perf_counter() - start}
    with tempfile.TemporaryDirectory(prefix=f"km-{name}-") as tmp:
        cubic = []
        for i, o in enumerate(outlines):
            ufo = ufoLib2.Font()
            ufo.info.unitsPerEm = upm
            _write_glyph(ufo, name, None, o, upm / UPM)
            path = Path(tmp) / f"{i}.ufo"
            ufo.save(path, overwrite=True)
            cubic.append(glyph_points(ufoLib2.Font.open(path)[name]))
    tries: dict[float, tuple] = {}

    def attempt(tol: float) -> list[str]:
        tries[tol] = try_tolerance(name, cubic, model, upm, paints, tol, checks, cache, refs)
        return tries[tol][1]

    choice = choose(name, attempt, cap)
    if choice.tolerance not in tries:
        attempt(FLOOR)  # the build's, unjudged by the search: judged here
    result, failures = tries[choice.tolerance]
    glyphs = []
    for pts in result.masters:
        g = ufoLib2.objects.Glyph(name)
        apply_points(g, pts)
        glyphs.append(g)
    drop_glyph(glyphs, model)
    final = [glyph_points(g) for g in glyphs]
    on = [t is not None for c in final[0] for _, _, t, _ in c]
    ends = [int(e) for e in np.cumsum([len(c) for c in final[0]]) - 1]
    # fractional where a master's base is (quantize_across): never truncated here
    masters = [[[float(x), float(y)] for c in gp for x, y, _, _ in c] for gp in final]
    return {
        "tolerance": choice.tolerance,
        "failures": list(failures),
        "cubic_points": _count(cubic[0]),
        "cubic_digest": _digest(cubic),
        "points": [sum(on), len(on) - sum(on)],
        "masters": masters,
        "on": on,
        "ends": ends,
        "seconds": time.perf_counter() - start,
    }


def splice_job(ttf: str, src_dir: str, glyphs: dict) -> dict:
    """font_bytes of the font at `ttf` with each of `glyphs` (name ->
    sweep_job's result) spliced in; and, by glyph, whether the spliced
    glyph's coordinates, flags, contours and deltas (every master) are the
    font's own."""
    from tools.check import point_reduction as pr

    src = pr.Source(Path(src_dir))
    tt = pr._load(ttf)
    same = {}
    def state(n):
        g = tt["glyf"][n]
        tvs = [(sorted(tv.axes.items()), list(tv.coordinates)) for tv in tt["gvar"].variations.get(n, [])]
        return list(g.coordinates), [f & 1 for f in g.flags], list(g.endPtsOfContours), tvs

    for n, r in glyphs.items():
        old = state(n)
        pr.splice(tt, n, np.array(r["masters"], dtype=float), r["on"], r["ends"], src)
        same[n] = old == state(n)
    return {"bytes": pr.font_bytes(tt), "same": same}


def font_job(ttf: str) -> dict:
    """font_bytes of the font at `ttf` as it is (compiled afresh, as splice_job's)."""
    from tools.check import point_reduction as pr

    return pr.font_bytes(pr._load(ttf))


def _pool(jobs, workers, quiet=False):
    from tools.space.pool import run_parallel

    return run_parallel(jobs, workers, quiet=quiet)


def run(
    src: Path = SRC, workers: int | None = None, ms=M_VALUES, say=lambda line: print(line, flush=True)
) -> dict:
    """Every setting (of settings_for(ms)) x sample glyph in one pool, then
    the sample spliced per setting into the step 3 font (see the module's doc)."""
    from tools.build.quantize import PaintInk
    from tools.check.point_reduction import SAMPLE, counts
    from tools.space.axes import DEFAULT
    from tools.space.masters import master_glyphs, masters_at
    from tools.space.place import QUANTIZE_CACHE
    from tools.space.tolerance import anchor_checks, anchor_refs, committed_caps, read_src

    start = time.perf_counter()
    settings = settings_for(ms)
    src = Path(src)
    source = read_src(src)
    if source.locs[0] != DEFAULT:
        raise ValueError(f"{src}: the first source is not the default")
    masters = masters_at(source.locs, workers)
    by_master = [master_glyphs(mm) for mm in masters]
    caps = committed_caps()
    per_glyph = {}
    for n in SAMPLE:
        checks = anchor_checks(n, source.locs)
        per_glyph[n] = dict(
            chars=[g[n] for g in by_master],
            paints=[PaintInk(g[n]) if n in g else None for g in by_master],
            checks=checks,
            refs=anchor_refs(n, checks, source.locs),
            cap=caps.get(n, (None, ""))[0],
        )
    # the new settings first, the largest glyphs first: the pool's tail is short
    order = sorted(
        ((s, n) for s in settings for n in SAMPLE),
        key=lambda sn: (sn[0] == CURRENT, -_count(source.cubic[sn[1]][0])),
    )
    jobs = [
        (sweep_job, (n, g["chars"], m, k, source.model, source.upm, g["paints"], g["checks"], QUANTIZE_CACHE),
         {"refs": g["refs"], "cap": g["cap"]})
        for (m, k), n in order
        for g in [per_glyph[n]]
    ]  # fmt: skip
    say(f"{len(jobs)} jobs: {len(settings)} settings x {len(SAMPLE)} glyphs, workers {workers or 'default'}")
    results = _pool(jobs, workers)
    pool_seconds = time.perf_counter() - start
    by = {}
    for (s, n), r in zip(order, results):
        by[(s, n)] = r.value if r.ok else {"plan_error": r.error, "seconds": 0.0}
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "results.pkl").write_bytes(pickle.dumps(by, protocol=4))
    say(f"pool: {pool_seconds / 60:.1f} min wall; results in {WORK / 'results.pkl'}")
    return summarize(by, src, source, workers, start, settings)


def summarize(by: dict, src: Path, source, workers, start: float, settings=SETTINGS) -> dict:
    """The sweep's data from the jobs' results (`by`: (setting, glyph) ->
    sweep_job's dict): the splices, the current row's checks, the rows."""
    from tools.check.point_reduction import SAMPLE
    from tools.space.tolerance import FLOOR, TOLERANCE_CHOICES

    ttf = src / "ComputerPostmodern[wght,wdth,opsz,slnt].ttf"
    ok = [s for s in settings if not any("plan_error" in by[(s, n)] for n in SAMPLE)]
    jobs = [(font_job, (str(ttf),), {})] + [
        (splice_job, (str(ttf), str(src), {n: by[(s, n)] for n in SAMPLE}), {}) for s in ok
    ]
    res = _pool(jobs, workers, quiet=True)
    bad = [r.error for r in res if not r.ok]
    if bad:
        raise RuntimeError(f"splicing: {bad[0]}")
    font, spliced = res[0].value, dict(zip(ok, (r.value for r in res[1:])))

    drop = json.loads(DROP_RECORD.read_text())
    cur = {n: by[(CURRENT, n)] for n in SAMPLE}
    if any("plan_error" in r for r in cur.values()):
        raise RuntimeError(f"the current setting fails: {[r['plan_error'] for r in cur.values() if 'plan_error' in r]}")
    wrong_points = {n: (r["points"], drop["per_glyph"][n]) for n, r in cur.items() if r["points"] != drop["per_glyph"][n]}
    wrong_cubic = [n for n, r in cur.items() if r["cubic_digest"] != _digest(source.cubic[n])]
    wrong_coords = [n for n, same in spliced[CURRENT]["same"].items() if not same]
    wrong_bytes = spliced[CURRENT]["bytes"] != font
    if wrong_points or wrong_cubic or wrong_coords or wrong_bytes:
        raise RuntimeError(
            f"the current setting does not reproduce the font: points {wrong_points}, "
            f"cubic {wrong_cubic}, coordinates {wrong_coords}, "
            f"bytes {spliced[CURRENT]['bytes']} against {font}"
        )

    rows = []
    for m, k in settings:
        glyphs = {n: {key: v for key, v in by[((m, k), n)].items() if key not in ("masters", "on", "ends")}
                  for n in SAMPLE}  # fmt: skip
        errors = {n: g["plan_error"] for n, g in glyphs.items() if "plan_error" in g}
        good = [g for g in glyphs.values() if "plan_error" not in g]
        rows.append({
            "m": m,
            "k_max": k,
            "points": [sum(g["points"][0] for g in good), sum(g["points"][1] for g in good)],
            "cubic_points": sum(g["cubic_points"] for g in good),
            "tolerances": {f"{t:g}": sum(1 for g in good if g["tolerance"] == t) for t in TOLERANCE_CHOICES},
            **judged(glyphs),
            "plan_errors": errors,
            "woff2": spliced[(m, k)]["bytes"]["woff2"] if (m, k) in spliced else None,
            "bytes": spliced[(m, k)]["bytes"] if (m, k) in spliced else None,
            "seconds": sum(g["seconds"] for g in glyphs.values()),
            "glyphs": glyphs,
        })
    return {
        "generated_by": command(m for m, _ in settings),
        "src": str(src.relative_to(ROOT) if src.is_relative_to(ROOT) else src),
        "sample": list(SAMPLE),
        "current": list(CURRENT),
        "floor": FLOOR,
        "font": font,
        "settings": rows,
        "m_not_run": sorted({m for m, _ in SETTINGS} - {m for m, _ in settings}),
        "current_check": {"points": True, "cubic": True, "coordinates": True, "bytes": True,
                          "drop_record": str(DROP_RECORD.relative_to(ROOT))},  # fmt: skip
        "workers": workers,
        "seconds": time.perf_counter() - start,
    }


def _total(row: dict) -> int:
    return sum(row["points"])


DEFECTS = "defects left: "  # judge's failure for rounding's defects, the others are anchor checks


def judged(glyphs: dict) -> dict:
    """A row's verdicts from its glyphs (sweep_job's results): `failing`,
    the glyphs failing a check of measure.anchor_check, and `defects`, the
    defect pixels rounding left, by glyph (summed over the masters). The
    build ships with rounding's defects (a warning, not a failure): they
    count against a setting only where they exceed the current setting's."""
    failing, defects = [], {}
    for n, g in glyphs.items():
        fs = g.get("failures", [])
        if any(not f.startswith(DEFECTS) for f in fs):
            failing.append(n)
        px = sum(int(f[len(DEFECTS):].split()[0]) for f in fs if f.startswith(DEFECTS))
        if px:
            defects[n] = px
    return {"failing": sorted(failing), "defects": defects}


def _more_defects(row: dict, cur: dict) -> list[str]:
    """The glyphs with more rounding defects in `row` than in `cur`."""
    d, c = row.get("defects", {}), cur.get("defects", {})
    return sorted(n for n in d if d[n] > c.get(n, 0))


def _passes(row: dict, cur: dict) -> bool:
    """Planned, no glyph failing an anchor check, and no glyph with more
    rounding defects than at the current setting."""
    return not row["plan_errors"] and not row["failing"] and not _more_defects(row, cur)


def _row(data: dict, setting) -> dict:
    return next(r for r in data["settings"] if (r["m"], r["k_max"]) == tuple(setting))


def best(data: dict) -> dict | None:
    """The setting with the fewest sample points among those that pass
    (_passes: planned, every anchor check passing, no more rounding defects
    than the current setting's), if it has fewer than the current setting;
    else None."""
    cur = _row(data, data["current"])
    passing = [r for r in data["settings"] if _passes(r, cur) and _total(r) < _total(cur)]
    return min(passing, key=_total) if passing else None


def _pct(a: float, b: float) -> str:
    return f"{100 * (a - b) / b:+.2f}%"


def markdown(data: dict) -> str:
    cur = _row(data, data["current"])
    font = data["font"]["woff2"]
    out = [
        "# The k/m sweep after the point reduction",
        "",
        f"Generated by `{data['generated_by']}` (tools/check/km_sweep.py), from the step 3 "
        f"font's build (`{data.get('src', 'build/place/current')}`).",
        "",
        "This is a measurement only: nothing is adopted without Jon's approval; adopting a k "
        "or m changes every master and means a second full rebuild and verification.",
        "",
        f"`K_MAX` is the most cubics per offset segment (tools/geom/plan.py), `m` the arc "
        f"cubics per join or cap (EngineConfig). Each setting builds the sample "
        f"({', '.join(data['sample'])}) through the build as it stands: the plan across the "
        "masters, the outlines, the refit, the per-glyph cu2qu search (1, 0.5, then 0.25 "
        "units), judged at the anchors that are masters, and the redundant-point drop. Points "
        "are TrueType points of the default master, over the sample. Each glyph is judged at "
        "the tolerance it gets (at 0.25, kept unjudged by the build's search, it is judged "
        "here): it fails when a check of `measure.anchor_check` fails at an anchor. Rounding's "
        "defects left (pixels, summed over the masters) are shown apart: the font ships with "
        "some (a build warning, not a failure), so a setting fails on them only where a glyph "
        "has more than at the current setting. A setting passes when it is planned, no glyph "
        "fails an anchor check and no glyph has more defects. Interior points are not measured.",
        "",
        *([f"m = {', '.join(map(str, data['m_not_run']))} was not run, at Jon's call: the extra arc "
           "cubics per join or cap add points, so it would only cost time (about 35 minutes).", ""]
          if data.get("m_not_run") else []),
        "| m | K_MAX | points (on + off) | vs current | cubic points | tolerances 1 / 0.5 / 0.25 "
        "| failing an anchor check | rounding defects left (px) | passes | whole-font WOFF2 (B) "
        "| vs the font | job minutes |",
        "|---|---|---:|---:|---:|---|---|---|---|---:|---:|---:|",
    ]
    for r in data["settings"]:
        mark = " **(current)**" if [r["m"], r["k_max"]] == list(data["current"]) else ""
        tol = " / ".join(str(r["tolerances"].get(t, 0)) for t in ("1", "0.5", "0.25"))
        if r["plan_errors"]:
            fails = "cannot be planned: " + ", ".join(sorted(r["plan_errors"]))
        else:
            fails = ", ".join(r["failing"]) or "none"
        more = _more_defects(r, cur)
        defects = ", ".join(f"{n} {px}" + (" (more)" if n in more else "")
                            for n, px in sorted(r.get("defects", {}).items())) or "none"  # fmt: skip
        verdict = "yes" if _passes(r, cur) else "no"
        on, off = r["points"]
        vs = _pct(_total(r), _total(cur)) if not r["plan_errors"] else "—"
        w = f"{r['woff2']}" if r["woff2"] is not None else "—"
        wv = _pct(r["woff2"], font) if r["woff2"] is not None else "—"
        out.append(
            f"| {r['m']} | {r['k_max']}{mark} | {on} + {off} = {on + off} | {vs} | {r['cubic_points']} | {tol} "
            f"| {fails} | {defects} | {verdict} | {w} | {wv} | {r['seconds'] / 60:.1f} |"
        )
    b = best(data)
    out += [""]
    if b is None:
        out.append("No setting that passes has fewer sample points than the current one.")
    else:
        out.append(
            f"The setting with the fewest sample points that passes: m = {b['m']}, "
            f"K_MAX = {b['k_max']}, {_total(b)} points against {_total(cur)} "
            f"({_pct(_total(b), _total(cur))}), whole-font WOFF2 {b['woff2']} B against the "
            f"font's {font} B ({_pct(b['woff2'], font)})."
        )
    out += [
        "",
        f"The font's own WOFF2, compiled afresh the same way: {font} B. The whole-font column "
        "splices only the sample into it. Brotli's caveat (the spike's): only whole-font "
        "numbers count, and a sample splice can move WOFF2 either way (brotli shares bytes "
        "between glyphs that draw one serif; changing a few glyphs breaks that sharing), so "
        "the column is indicative: a whole-font rebuild would settle it.",
        "",
        "The current row reproduces the font: its sample points equal "
        f"`{data['current_check'].get('drop_record', 'steps/drop.json')}`'s, its cubic points "
        "the build's UFOs', and its spliced coordinates and deltas (every master) the font's own (checked by the sweep, "
        "which stops otherwise): spliced, it gives the font's own bytes, so the whole-font "
        "column compares like with like.",
    ]
    if "seconds" in data:
        out += ["", f"The sweep took {data['seconds'] / 60:.0f} min wall with {data.get('workers') or 'the default'} workers."]
    out += ["", "## By glyph", "", "Points (on + off) and the tolerance each glyph gets, by setting.", ""]
    names = data["sample"]
    out += ["| glyph | " + " | ".join(f"m {r['m']}, K {r['k_max']}" for r in data["settings"]) + " |",
            "|---|" + "---:|" * len(data["settings"])]  # fmt: skip
    for n in names:
        cells = []
        for r in data["settings"]:
            g = r["glyphs"].get(n)
            if g is None:
                cells.append("—")
            elif "plan_error" in g:
                cells.append("plan error")
            else:
                cells.append(f"{sum(g['points'])} @{g['tolerance']:g}" + (" ✗" if g.get("failures") else ""))
        out.append(f"| {n} | " + " | ".join(cells) + " |")
    failures = [(r, n, g) for r in data["settings"] for n, g in r["glyphs"].items() if g.get("failures")]
    errors = [(r, n, e) for r in data["settings"] for n, e in r["plan_errors"].items()]
    if failures or errors:
        out += ["", "## Failures", ""]
        out += [f"- m {r['m']}, K_MAX {r['k_max']}, {n}: {g['failures'][0]}"
                + (f" (and {len(g['failures']) - 1} more)" if len(g["failures"]) > 1 else "")
                for r, n, g in failures]  # fmt: skip
        out += [f"- m {r['m']}, K_MAX {r['k_max']}, {n}: {e}" for r, n, e in errors]
    return "\n".join(out) + "\n"


def figure(data: dict, path: Path) -> None:
    """Sample points and whole-font WOFF2 against K_MAX, one line per m; a
    setting failing at an anchor hollow, the current one ringed."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {1: "#1f5fbf", 2: "#d0542c"}
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    cur = _row(data, data["current"])
    for ax, key, title in (
        (axes[0], "points", "sample TrueType points (default master)"),
        (axes[1], "woff2", "whole-font WOFF2, sample spliced (change vs the font)"),
    ):
        for m in sorted({r["m"] for r in data["settings"]}):
            rows = [r for r in data["settings"] if r["m"] == m and not r["plan_errors"]]
            if key == "points":
                ys = [_total(r) for r in rows]
            else:
                rows = [r for r in rows if r["woff2"] is not None]
                ys = [100 * (r["woff2"] - data["font"]["woff2"]) / data["font"]["woff2"] for r in rows]
            xs = [r["k_max"] for r in rows]
            ax.plot(xs, ys, color=colors.get(m, "#333"), lw=1.2, label=f"m = {m}")
            for r, x, y in zip(rows, xs, ys):
                ok = _passes(r, cur)
                ax.scatter([x], [y], s=36, zorder=3, color=colors.get(m, "#333") if ok else "white",
                           edgecolors=colors.get(m, "#333"), lw=1.2)  # fmt: skip
                if r is cur or (r["m"], r["k_max"]) == tuple(data["current"]):
                    ax.scatter([x], [y], s=150, zorder=2, facecolors="none", edgecolors="#333", lw=0.8)
        for r in data["settings"]:
            if r["plan_errors"]:
                ax.annotate(f"m {r['m']}: no plan", (r["k_max"], ax.get_ylim()[0]), fontsize=7, color="#888",
                            ha="center", va="bottom")  # fmt: skip
        ax.set_xticks(sorted({r["k_max"] for r in data["settings"]}))
        ax.set_xlabel("K_MAX (most cubics per offset segment)")
        ax.set_title(title, fontsize=9)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8, title="filled: passes; ringed: current", title_fontsize=7)
    axes[1].axhline(0, color="#888", lw=0.6)
    axes[1].set_ylabel("%")
    fig.suptitle("k/m sweep after the point reduction: a measurement only, nothing adopted", fontsize=10)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def write(data: dict, out: Path = EVIDENCE) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / "km-sweep.json", out / "km-sweep.md", out / "km-sweep.png"]
    paths[0].write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    paths[1].write_text(markdown(data))
    figure(data, paths[2])
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", type=Path, default=SRC, help="the step 3 font's build directory")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--m", type=int, nargs="+", default=list(M_VALUES), metavar="M",
                    help="sweep only the settings with these m (default: %(default)s)")
    ap.add_argument("--report-only", action="store_true",
                    help=f"rewrite the markdown and figure from {EVIDENCE / 'km-sweep.json'}")  # fmt: skip
    args = ap.parse_args(argv)
    if args.report_only:
        data = json.loads((EVIDENCE / "km-sweep.json").read_text())
        data["generated_by"] = command(r["m"] for r in data["settings"])
        for r in data["settings"]:
            if r["glyphs"]:
                r.update(judged(r["glyphs"]))
    else:
        data = run(args.src.resolve(), args.workers, args.m)
    paths = write(data)
    b = best(data)
    print("written: " + ", ".join(str(p.relative_to(ROOT)) for p in paths))
    print("best that passes: " + ("none" if b is None else f"m {b['m']}, K_MAX {b['k_max']}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
