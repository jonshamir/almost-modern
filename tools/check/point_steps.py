"""Phase 3 point reduction: one record per step, and the report across them.

Each step of the point reduction (spec: refit, then cu2qu tolerance per
glyph, then dropping redundant points) is measured on the whole font by one
`place --from-committed --strict` run. `record STEP` then reads the
placement that run saved (tools.space.place.PLACEMENT) and writes
STEP_DIR/STEP.json: the font's sizes and points (font_stats), the run's
timings, the refit's merged knots and the dropped points (by glyph and
reason), the anchors'
failures and each glyph's worst tight distance over the 21 anchors, and the
interior failures and accepted entries (placement_stats). `report` writes
EVIDENCE/steps.md, steps.png (points per glyph by step) and glyphs.png
(FIGURE_GLYPHS at the default master, one column per step) from every
record there.

`record` refuses a placement whose TTF is not the one masters.json records
(`ttf_sha256`): the measured font is then the committed one, and after
`--build-only --record` two builds, one from the caches, gave the same
bytes.

The steps, as commands (each from the worktree's root):

    # Task 4, baseline: the build as on main (REFIT_UNITS None, cu2qu 0.25)
    python -m tools.space.place --from-committed --strict
    python -m tools.check.point_steps record baseline [--note TEXT]
    python -m tools.check.point_steps report

    # Task 5, refit: REFIT_UNITS = 0.25 in tools/build/variable.py
    python -m tools.space.place --from-committed --strict   # FAILs only on the TTF hash
    python -m tools.space.place --build-only --record
    python -m tools.check.point_steps record refit
    python -m tools.check.point_steps report

    # Task 6, tolerance: per-glyph cu2qu tolerances (sources/designspace/cu2qu.json)
    python -m tools.space.tolerance --src build/place/current
    python -m tools.space.place --from-committed --strict
    python -m tools.space.place --build-only --record
    python -m tools.check.point_steps record tolerance      # with the table's histogram
    python -m tools.check.point_steps report

    # Task 7, drop: implied, collinear and coincident points (tools/build/redundant.py)
    python -m tools.space.place --from-committed --strict
    python -m tools.space.place --build-only --record
    python -m tools.check.point_steps record drop
    python -m tools.check.point_steps report

Points are counted in the TTF's glyf (the default master), `.notdef` left
out (ufo2ft adds it: 8 on-curve points); the spike's 22,442 counted it.
`glyphs` is every glyph of the font, `.notdef` included, as masters.json's
bytes per glyph count them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from tools.build.variable import ROOT, TOLERANCES, location_text
from tools.check.point_reduction import counts
from tools.space.place import MASTERS, PLACEMENT, Placement, file_sha256, load_placement

STEPS = ("baseline", "refit", "tolerance", "drop")
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "point-reduction"
STEP_DIR = EVIDENCE / "steps"
FIGURE_GLYPHS = ("H", "o", "s", "g")
COMMAND = "python -m tools.check.point_steps"
NOTDEF = ".notdef"
TOP_CHANGED = 15  # glyphs listed whose points changed most
MINUS = "−"
NOISE_UNITS = 0.005  # a worst tight distance that moves less than this has not moved (float noise)


# --- the measurements --------------------------------------------------------


def font_stats(ttf: Path, woff2: Path) -> dict:
    """Sizes and points of the font: the files' bytes and the glyf and gvar
    tables', the points per glyph of the default (`.notdef` left out), and
    the default's outline of each of FIGURE_GLYPHS the font has."""
    from fontTools.ttLib import TTFont

    tt = TTFont(str(ttf))
    order = tt.getGlyphOrder()
    per_glyph = {}
    for name in order:
        if name == NOTDEF:
            continue
        on, off = counts(tt, name)
        if on + off:
            per_glyph[name] = [on, off]
    on = sum(p[0] for p in per_glyph.values())
    off = sum(p[1] for p in per_glyph.values())
    glyf = tt["glyf"]
    outlines = {}
    for name in FIGURE_GLYPHS:
        if name in per_glyph:
            g = glyf[name]
            outlines[name] = {
                "coords": [list(map(int, c)) for c in g.coordinates],
                "flags": [int(f & 1) for f in g.flags],
                "ends": list(map(int, g.endPtsOfContours)),
            }
    return {
        "sizes": {
            "ttf": Path(ttf).stat().st_size,
            "woff2": Path(woff2).stat().st_size,
            "glyf": len(tt.getTableData("glyf")),
            "gvar": len(tt.getTableData("gvar")),
        },
        "glyphs": len(order),
        "contour_glyphs": len(per_glyph),
        "points": {"on": on, "off": off, "total": on + off},
        "per_glyph": per_glyph,
        "outlines": outlines,
    }


def placement_stats(pl: Placement) -> dict:
    """The run's timings (its first round's: --from-committed has one), the
    refit's merged knots and the dropped points, the anchors (failures, and
    per glyph the worst tight distance over them) and the interior points
    (failures, and the ACCEPTED_INTERIOR entries that applied)."""
    rep = pl.report
    seconds = pl.rounds[0]["seconds"] if pl.rounds else {}
    timings = {k: float(seconds.get(k, 0.0)) for k in ("generate", "plan", "build", "measure")}
    timings.update({
        "compile": float(rep.compile_seconds),
        "quantize_cpu": float(rep.quantize_cpu_seconds),
        "computed": int(rep.quantize_computed),
        "cached": int(rep.quantize_cached),
        "total": float(pl.seconds),
    })
    worst: dict[str, float] = {}
    anchor_failures, interior_failures, accepted = {}, {}, {}
    for r in pl.results:
        if r.anchor:
            for name, d in r.distances.items():
                worst[name] = max(worst.get(name, 0.0), float(d))
            if r.failures:
                anchor_failures[r.anchor] = list(r.failures)
        else:
            where = location_text(r.loc)
            if r.failures:
                interior_failures[where] = list(r.failures)
            if r.accepted:
                accepted[where] = list(r.accepted)
    return {
        "masters": len(pl.masters),
        "timings": timings,
        "merged_knots": int(rep.merged_knots),
        "dropped_points": int(rep.dropped_points),
        # {glyph: {reason: points}}; a report pickled before Task 7 has none
        "dropped_by_glyph": {g: dict(rs) for g, rs in (getattr(rep, "dropped_by_glyph", None) or {}).items()},
        "anchors": {"count": sum(1 for r in pl.results if r.anchor), "failures": anchor_failures,
                    "worst_tight": worst},
        "interior": {"count": sum(1 for r in pl.results if not r.anchor), "failures": interior_failures,
                     "accepted": accepted},
    }


def tolerance_histogram(path: Path | None = None) -> dict[str, int]:
    """How many glyphs the committed cu2qu table (TOLERANCES, read when
    called: only the `tolerance` record reads it) puts at each tolerance."""
    data = json.loads(Path(path or TOLERANCES).read_text())
    hist = Counter(float(v) for v in data["glyphs"].values())
    return {f"{t:g}": hist[t] for t in sorted(hist, reverse=True)}


def record(
    step: str,
    placement: Path = PLACEMENT,
    masters: Path = MASTERS,
    out: Path = STEP_DIR,
    note: str | None = None,
) -> Path:
    """Write `out`/`step`.json from the saved placement (keys sorted), with
    `note` if given (say what the numbers can't, e.g. contended timings).
    ValueError for a step not in STEPS; RuntimeError unless the placement's
    TTF and WOFF2 are the ones masters.json records."""
    if step not in STEPS:
        raise ValueError(f"step {step!r} is not one of {', '.join(STEPS)}")
    pl = load_placement(Path(placement))
    font = json.loads(Path(masters).read_text()).get("font", {})
    got = {}
    for kind, path in (("ttf", pl.report.ttf), ("woff2", pl.report.woff2)):
        want = font.get(f"{kind}_sha256")
        got[kind] = file_sha256(path)
        if got[kind] is None or got[kind] != want:
            raise RuntimeError(
                f"the placement's {kind.upper()} ({path}, sha256 {got[kind]}) is not the one "
                f"masters.json records ({want}): measure the committed font, or run "
                "`python -m tools.space.place --build-only --record` first"
            )
    data = {
        "step": step,
        "generated_by": f"{COMMAND} record {step}" + (" --note TEXT" if note else ""),
        "ttf_sha256": got["ttf"],
        "woff2_sha256": got["woff2"],
        **font_stats(pl.report.ttf, pl.report.woff2),
        **placement_stats(pl),
    }
    if note:
        data["note"] = note
    if step == "tolerance":
        data["tolerances"] = tolerance_histogram()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{step}.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return path


# --- the report ----------------------------------------------------------------


def _signed(v: float, digits: int = 2) -> str:
    s = f"{abs(v):.{digits}f}"
    return (MINUS if v < 0 else "+") + s


def _pct(before: float, after: float) -> str:
    if not before:
        return "n/a"
    return _signed(100 * (after - before) / before, 1) + "%"


def effect_text(before: dict, after: dict) -> str:
    """One sentence of the measured effect of going from record `before` to
    `after`: the largest rise and fall of a glyph's worst tight distance over
    the 21 anchors, how many glyphs rose, the worst tight after, and the
    total points and WOFF2 bytes, before → after."""
    wb, wa = before["anchors"]["worst_tight"], after["anchors"]["worst_tight"]
    delta = {n: wa[n] - wb[n] for n in sorted(set(wb) & set(wa))}
    rose = {n: d for n, d in delta.items() if d > NOISE_UNITS}
    fell = {n: d for n, d in delta.items() if d < -NOISE_UNITS}
    parts = []
    if rose:
        n = max(rose, key=lambda k: (rose[k], k))
        parts.append(f"the largest rise of a glyph's worst tight distance over the 21 anchors is "
                     f"{_signed(rose[n])} units ({n})")
    else:
        parts.append("no glyph's worst tight distance over the 21 anchors rose")
    if fell:
        n = min(fell, key=lambda k: (fell[k], k))
        parts.append(f"the largest fall {_signed(fell[n])} units ({n})")
    else:
        parts.append("none fell")
    if rose:
        parts.append(f"{len(rose)} glyph{'' if len(rose) == 1 else 's'} rose")
    if wa:
        n = max(wa, key=lambda k: (wa[k], k))
        parts.append(f"the worst tight after is {wa[n]:.2f} units ({n})")
    pb, pa = before["points"]["total"], after["points"]["total"]
    bb, ba = before["sizes"]["woff2"], after["sizes"]["woff2"]
    parts.append(f"points {pb:,} → {pa:,} ({_pct(pb, pa)}) and WOFF2 {bb:,} → {ba:,} bytes ({_pct(bb, ba)})")
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."


def load_steps(steps_dir: Path = STEP_DIR) -> dict[str, dict]:
    """The records in `steps_dir`, in STEPS order."""
    out = {}
    for step in STEPS:
        path = Path(steps_dir) / f"{step}.json"
        if path.exists():
            out[step] = json.loads(path.read_text())
    return out


def _seconds(v: float) -> str:
    return f"{v:,.0f}"


def _row(step: str, r: dict, base: dict, prev: dict | None) -> str:
    sz, t = r["sizes"], r["timings"]
    per = sz["woff2"] / r["glyphs"]
    vs_base = _pct(base["sizes"]["woff2"], sz["woff2"]) if base is not r else "—"
    vs_prev = _pct(prev["sizes"]["woff2"], sz["woff2"]) if prev is not None else "—"
    pts = r["points"]["total"]
    mark = "*" if r.get("note") else ""  # the step's note qualifies its timings
    cells = [
        step,
        f"{sz['woff2']:,}",
        f"{per:,.0f}",
        vs_base,
        vs_prev,
        f"{sz['glyf']:,}",
        f"{sz['gvar']:,}",
        f"{pts:,}",
        f"{pts / r['contour_glyphs']:.1f}",
        _seconds(t["build"]) + mark,
        _seconds(t["measure"]) + mark,
        f"{_seconds(t['quantize_cpu'])}{mark} ({t['computed']}/{t['cached']})",
        f"{r['merged_knots']:,}",
        f"{r['dropped_points']:,}",
        f"{len(r['anchors']['failures'])} of {r['anchors']['count']}",
        f"{len(r['interior']['failures'])} of {r['interior']['count']}",
    ]
    return "| " + " | ".join(cells) + " |"


HEADER = (
    "| step | WOFF2 B | B/glyph | WOFF2 vs baseline | vs step before | glyf B | gvar B | points "
    "| points/contour glyph | build s | measure s | quantize CPU s (computed/cached) | knots merged "
    "| points dropped | anchors failing | interior failing |"
)


def markdown(steps: dict[str, dict], steps_dir: Path = STEP_DIR) -> str:
    rel = Path(steps_dir)
    try:
        rel = rel.relative_to(ROOT)
    except ValueError:
        pass
    lines = [
        "# Point reduction: the steps, measured",
        "",
        f"Generated by `{COMMAND} report` from the records in `{rel}/` (each written by "
        f"`{COMMAND} record STEP` after that step's `python -m tools.space.place --from-committed "
        "--strict` run); do not edit.",
        "",
        "Points: the TTF's default master (glyf), on- and off-curve, `.notdef` left out (ufo2ft adds "
        "it, 8 on-curve points; the spike's 22,442 counted it). B/glyph: WOFF2 bytes over every glyph "
        "of the font, `.notdef` included, as masters.json counts them. Build and measure: the run's "
        "wall-clock seconds. Quantize CPU: the per-glyph quantize jobs' own seconds summed, cached "
        "glyphs at the seconds they took when computed (computed in this build / read from the cache). A step's timings marked * have a note under the "
        "table.",
        "",
    ]
    if not steps:
        return "\n".join([*lines, "No step is recorded yet.", ""])
    names = list(steps)
    base = steps[names[0]]
    lines += [HEADER, "|" + "---|" * HEADER.count(" | ") + "---|"]
    prev = None
    for step in names:
        lines.append(_row(step, steps[step], base, prev))
        prev = steps[step]
    lines.append("")
    noted = [(step, steps[step]["note"]) for step in names if steps[step].get("note")]
    if noted:
        for step, note in noted:
            lines += [f"\\* {step}: {note}", ""]
    for a, b in zip(names, names[1:]):
        lines += [f"**{a} → {b}.** {effect_text(steps[a], steps[b])}", ""]
    for step in names:
        r = steps[step]
        worst = r["anchors"]["worst_tight"]
        if worst:
            n = max(worst, key=lambda k: (worst[k], k))
            lines.append(f"- {step}: worst tight distance over the {r['anchors']['count']} anchors "
                         f"{worst[n]:.2f} units ({n}); {r['masters']} masters; "
                         f"{r['contour_glyphs']} glyphs with contours of {r['glyphs']}.")
        for where, fs in sorted(r["anchors"]["failures"].items()):
            lines.append(f"  - FAIL anchor {where}: " + "; ".join(fs))
        for where, fs in sorted(r["interior"]["failures"].items()):
            lines.append(f"  - FAIL interior {where}: " + "; ".join(fs))
        for where, notes in sorted(r["interior"]["accepted"].items()):
            lines.append(f"  - accepted at {where}: " + "; ".join(notes))
        if "tolerances" in r:
            ts = sorted(r["tolerances"], key=float, reverse=True)  # the JSON's keys are sorted as text
            hist = ", ".join(f"{r['tolerances'][t]} at {t}" for t in ts)
            lines.append(f"  - cu2qu tolerances (units): {hist}")
        dropped = r.get("dropped_by_glyph") or {}
        if dropped:
            why = Counter()
            for rs in dropped.values():
                why.update(rs)
            per = sorted(dropped, key=lambda g: (-sum(dropped[g].values()), g))
            lines.append("  - points dropped by reason: "
                         + ", ".join(f"{k} {n}" for k, n in sorted(why.items(), key=lambda kv: (-kv[1], kv[0])))
                         + "; by glyph: " + ", ".join(f"{g} {sum(dropped[g].values())}" for g in per))
    lines.append("")
    last = steps[names[-1]]
    lines += [f"## The {TOP_CHANGED} glyphs whose points changed most", ""]
    if len(names) < 2:
        lines += [f"Only {names[0]} is recorded: nothing to compare yet.", ""]
    else:
        def total(r, n):
            p = r["per_glyph"].get(n)
            return sum(p) if p else 0

        glyphs = sorted(set(base["per_glyph"]) | set(last["per_glyph"]))
        change = {n: total(last, n) - total(base, n) for n in glyphs}
        top = sorted((n for n in glyphs if change[n]), key=lambda n: (-abs(change[n]), n))[:TOP_CHANGED]
        if not top:
            lines += [f"No glyph's points changed from {names[0]} to {names[-1]}.", ""]
        else:
            lines += ["| glyph | " + " | ".join(names) + f" | {names[0]} → {names[-1]} |",
                      "|---|" + "---|" * len(names) + "---|"]
            for n in top:
                pts = [total(steps[s], n) for s in names]
                lines.append(f"| {n} | " + " | ".join(f"{p:,}" for p in pts)
                             + f" | {_signed(pts[-1] - pts[0], 0)} ({_pct(pts[0], pts[-1])}) |")
            lines.append("")
    lines += ["Figures: `steps.png` (points per glyph by step, every glyph), `glyphs.png` "
              f"({', '.join(FIGURE_GLYPHS)} at the default master, one column per step).", ""]
    return "\n".join(lines)


def _draw(ax, outline: dict, title: str) -> None:
    """A TrueType outline (quadratic, implied on-curve points) and its points."""
    import numpy as np

    pts = np.array(outline["coords"], dtype=float).reshape(-1, 2)
    on = np.array(outline["flags"], dtype=bool)
    start = 0
    for end in outline["ends"]:
        P, O = pts[start:end + 1], on[start:end + 1]
        start = end + 1
        n = len(P)
        if not n:
            continue
        k0 = int(np.argmax(O)) if O.any() else 0
        P, O = np.roll(P, -k0, axis=0), np.roll(O, -k0)
        if not O[0]:  # all off-curve: start at an implied point
            P = np.vstack([(P[-1] + P[0]) / 2, P])
            O = np.concatenate([[True], O])
            n += 1
        cur, ctrl = P[0], None
        for i in range(1, n + 1):
            p, is_on = P[i % n], O[i % n]
            if is_on:
                if ctrl is None:
                    ax.plot([cur[0], p[0]], [cur[1], p[1]], color="#333", lw=0.6)
                else:
                    _quad(ax, cur, ctrl, p)
                cur, ctrl = p, None
            else:
                if ctrl is not None:
                    mid = (ctrl + p) / 2
                    _quad(ax, cur, ctrl, mid)
                    cur = mid
                ctrl = p
    ax.scatter(pts[on, 0], pts[on, 1], s=7, color="#1f5fbf", zorder=3, label="on-curve")
    ax.scatter(pts[~on, 0], pts[~on, 1], s=7, facecolors="none", edgecolors="#d0542c", lw=0.6, zorder=3,
               label="off-curve")
    ax.set_title(f"{title}: {int(on.sum())} on + {int((~on).sum())} off = {len(on)}", fontsize=8)
    ax.set_aspect("equal")
    ax.axis("off")


def _quad(ax, a, c, b) -> None:
    import numpy as np

    t = np.linspace(0, 1, 24)[:, None]
    q = (1 - t) ** 2 * a + 2 * (1 - t) * t * c + t**2 * b
    ax.plot(q[:, 0], q[:, 1], color="#333", lw=0.6)


def figures(steps: dict[str, dict], out: Path = EVIDENCE) -> list[Path]:
    """steps.png and glyphs.png in `out`."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    names = list(steps)
    paths = []
    base = steps[names[0]] if names else {"per_glyph": {}}
    glyphs = sorted(base["per_glyph"], key=lambda n: (-sum(base["per_glyph"][n]), n))
    for r in steps.values():
        glyphs += [n for n in sorted(r["per_glyph"]) if n not in glyphs]
    fig, ax = plt.subplots(figsize=(max(8.0, 0.12 * len(glyphs)), 4.6))
    x = list(range(len(glyphs)))
    for step in names:
        pg = steps[step]["per_glyph"]
        ax.plot(x, [sum(pg.get(n, (0, 0))) for n in glyphs], marker="o", ms=2.5, lw=0.7,
                label=f"{step} ({steps[step]['points']['total']:,} points)")
    ax.set_xticks(x)
    ax.set_xticklabels(glyphs, rotation=90, fontsize=5)
    ax.set_xlim(-1, len(glyphs))
    ax.set_ylabel("points (default master, on + off)")
    ax.set_title("Points per glyph by step (glyphs in the order of the first step's points)", fontsize=10)
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    paths.append(out / "steps.png")
    fig.savefig(paths[-1], dpi=170)
    plt.close(fig)

    rows = [n for n in FIGURE_GLYPHS if any(n in r["outlines"] for r in steps.values())] or list(FIGURE_GLYPHS)
    cols = max(1, len(names))
    fig, axes = plt.subplots(len(rows), cols, figsize=(max(4.4, 3.4 * cols), 3.4 * len(rows)), squeeze=False)
    for i, n in enumerate(rows):
        for j in range(cols):
            ax = axes[i][j]
            r = steps[names[j]] if names else None
            if r is None or n not in r["outlines"]:
                ax.axis("off")
                ax.set_title(f"{n}: not in {names[j] if names else 'any step'}", fontsize=8)
                continue
            _draw(ax, r["outlines"][n], f"{n}, {names[j]}")
    handles, labels = axes[0][0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=8, frameon=False)
    fig.suptitle("Default master (cmr10), by step", fontsize=10)
    fig.tight_layout(rect=(0, 0.03, 1, 0.97))
    paths.append(out / "glyphs.png")
    fig.savefig(paths[-1], dpi=170)
    plt.close(fig)
    return paths


def report(steps_dir: Path = STEP_DIR, out: Path = EVIDENCE) -> str:
    """Write steps.md, steps.png and glyphs.png in `out` from the records in
    `steps_dir`; returns steps.md's text."""
    steps = load_steps(steps_dir)
    text = markdown(steps, steps_dir)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "steps.md").write_text(text)
    figures(steps, out)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="write STEP_DIR/STEP.json from the saved placement")
    rec.add_argument("step", choices=STEPS)
    rec.add_argument("--placement", type=Path, default=PLACEMENT)
    rec.add_argument("--note", help="kept in the record and printed under steps.md's table "
                     "(its timings marked *): what the numbers can't say, e.g. contended timings")
    sub.add_parser("report", help="write steps.md, steps.png and glyphs.png from the records")
    args = ap.parse_args(argv)
    if args.cmd == "record":
        try:
            path = record(args.step, args.placement, note=args.note)
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"wrote {path}")
        return 0
    report()
    for name in ("steps.md", "steps.png", "glyphs.png"):
        print(f"wrote {EVIDENCE / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
