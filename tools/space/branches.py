"""The `a` and `7` branches: Knuth's side at any location, and the switch rule.

Two glyphs change construction inside the design space. The overlay hooks
force either construction (tools.space.overlay):

    alm_a_foot    1 = the a's foot, 0 = its hook (romanl.mf:38,
                  `hair#+.5stem#>1.5u#`)
    alm_arm_flip  1/0 for the beak's upward extension of the 7
                  (cmbase.mf:110 inside the arm call at romand.mf:230)

The variable font carries both forms and swaps them by feature-variation
rules: a few axis-aligned boxes per glyph (`switch_rule`), read from
sources/designspace/rules.json. Inside a box the glyph takes the side other
than its side at DEFAULT. The rule puts every Knuth anchor on Knuth's side;
between anchors it may differ from Knuth's test, and there the 20-unit check
compares against direct generation forced the way the rule says
(`forced_for`).

    python -m tools.space.branches [--no-scan | --scan-all]

maps Knuth's side on the grid over AXES (wght step 25, wdth step 7.5 and
the ends, opsz at Knuth's sizes, 24 and the midpoints; slant on a subset at
both ends, where it is checked to change neither side, then slnt 0 only),
fits one box per glyph, writes rules.json and writes the evidence
(notes/evidence/phase2/branches.md and branches.png). A location that fails
to generate is recorded there and counts for neither side. It also scans
every glyph's structure signature against cmr10's (the a and the 7 against
cmr10's, forced to their Knuth side): by default on the grid inside Knuth's
range and its subset at cmsl's slant, with --scan-all on the whole grid. It
exits 1 if anything other than the known fl and ffl changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import combinations_with_replacement, product
from pathlib import Path

import numpy as np

from tools.check.make_reference import ROOT
from tools.space import generate
from tools.space.axes import ANCHORS, AXES, DEFAULT, SLNT_SL, Location, params_at

BRANCHES = {"a": ("alm_a_foot", ord("a")), "seven": ("alm_arm_flip", ord("7"))}
# the hooks' values at DEFAULT (cmr10): the a's hook, Knuth's arm test
DEFAULT_SIDE: dict[str, int] = {"a": 0, "seven": 0}

RULES = ROOT / "sources" / "designspace" / "rules.json"
EVIDENCE = ROOT / "notes" / "evidence" / "phase2"
COMMAND = "python -m tools.space.branches"

KNUTH_SIZES = (5, 6, 7, 8, 9, 10, 12, 17.28)
GRID_OPSZ = (*KNUTH_SIZES, 24)  # with their midpoints
GRID_WGHT = tuple(range(300, 801, 25))
GRID_WDTH = (90, 97.5, 100, 107.5, 115, 122.5, 125)
# Knuth's own range: the structure scan's default grid
KNUTH_BOX = {"wght": (400, 700), "wdth": (100, 115), "opsz": (5, 17.28)}
BOX_AXES = ("wght", "wdth", "opsz")  # a box spans the whole slnt axis
# glyphs known to change structure on the grid for a reason other than a
# construction branch: the f's knot snap at a cut crossing, found at cmb10
# in Phase 1 (notes/phase1-carryover.md §4), settled by the structure plan
KNOWN_FLIPS = {"The ligature fl", "The ligature ffl"}


class BranchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Box:
    lo: Location
    hi: Location

    def contains(self, loc: Location) -> bool:
        return all(
            getattr(self.lo, a) <= getattr(loc, a) <= getattr(self.hi, a) for a in AXES
        )


# --- Knuth's side ----------------------------------------------------------


def _signature(ch) -> tuple:
    from tools.geom.engine import build_outline

    return build_outline(ch).signature()


def _seven_signatures(loc: Location) -> tuple:
    """The 7's signature unforced, forced 0 and forced 1."""
    hook, code = BRANCHES["seven"]
    return tuple(
        _signature(generate.chars_at(loc, f)[code])
        for f in (None, {hook: 0}, {hook: 1})
    )


def knuth_side(glyph: str, loc: Location) -> int:
    """The hook's value that draws what Knuth's program draws at `loc`."""
    if glyph == "a":
        v = params_at(loc).values
        return int(v["hair#"] + 0.5 * v["stem#"] > 1.5 * v["u#"])
    if glyph == "seven":
        unforced, off, on = _seven_signatures(loc)
        match = [side for side, sig in ((0, off), (1, on)) if sig == unforced]
        if not match:
            raise BranchError(f"{loc}: the 7 matches neither forced branch")
        if len(match) == 2:
            raise BranchError(f"{loc}: the 7 matches both forced branches")
        return match[0]
    raise KeyError(glyph)


# --- the rule --------------------------------------------------------------


def _location(d: dict) -> Location:
    return Location(d["wght"], d["wdth"], d["opsz"], d["slnt"])


def switch_rule(glyph: str) -> list[Box]:
    """The boxes (rules.json) where `glyph` takes its non-default side."""
    data = json.loads(RULES.read_text())[glyph]
    return [Box(_location(b["lo"]), _location(b["hi"])) for b in data["boxes"]]


def rule_side(glyph: str, loc: Location) -> int:
    inside = any(box.contains(loc) for box in switch_rule(glyph))
    return 1 - DEFAULT_SIDE[glyph] if inside else DEFAULT_SIDE[glyph]


def forced_for(loc: Location) -> dict[str, int]:
    """Both hooks' values as the rule sets them at `loc`."""
    return {hook: rule_side(glyph, loc) for glyph, (hook, _) in BRANCHES.items()}


# --- mapping and fitting ---------------------------------------------------


def _opsz_values() -> list[float]:
    mids = [(a + b) / 2 for a, b in zip(GRID_OPSZ, GRID_OPSZ[1:])]
    return sorted([*GRID_OPSZ, *mids])


def grid(slnt: float = 0.0) -> list[Location]:
    """Over AXES: wght step 25, wdth step 7.5 (and the ends), opsz at Knuth's
    sizes, 24 and the midpoints."""
    return [
        Location(w, d, s, slnt) for w, d, s in product(GRID_WGHT, GRID_WDTH, _opsz_values())
    ]


def _in_knuth_box(loc: Location) -> bool:
    return all(lo <= getattr(loc, a) <= hi for a, (lo, hi) in KNUTH_BOX.items())


def _edges(values: list[float], axis: str) -> tuple[list[float], list[float]]:
    """A box's lo and hi candidates on one axis: the axis' end, or halfway
    between neighbouring grid values (lo[i] admits values[i:], hi[j] admits
    values[:j+1])."""
    lo_end, hi_end = AXES[axis]
    mids = [(a + b) / 2 for a, b in zip(values, values[1:])]
    return [lo_end, *mids], [*mids, hi_end]


def fit_box(
    sides: dict[Location, int | None], anchors: dict[Location, int], default: int
) -> Box:
    """The single box that puts every anchor on its side and disagrees with
    `sides` at the fewest grid points (ties: the box reaching the most axis
    ends, then the most grid points). A side of None (the location failed)
    counts for neither."""
    values = {a: sorted({getattr(loc, a) for loc in sides}) for a in BOX_AXES}
    edges = {a: _edges(values[a], a) for a in BOX_AXES}
    ranges = [
        list(combinations_with_replacement(range(len(values[a])), 2)) for a in BOX_AXES
    ]
    far = 1 - default
    # grid cells as value indices, anchors as values
    known = {loc: s for loc, s in sides.items() if s is not None}
    cells = np.array([[values[a].index(getattr(loc, a)) for a in BOX_AXES] for loc in known])
    cell_far = np.array([s == far for s in known.values()])
    points = np.array([[getattr(loc, a) for a in BOX_AXES] for loc in anchors])
    anchor_far = np.array([s == far for s in anchors.values()])
    best, best_key = None, None
    for box in product(*ranges):
        lo = np.array([edges[a][0][i] for a, (i, _) in zip(BOX_AXES, box)])
        hi = np.array([edges[a][1][j] for a, (_, j) in zip(BOX_AXES, box)])
        held = np.all((lo <= points) & (points <= hi), axis=1)
        if np.any(held != anchor_far):
            continue
        ij = np.array(box)
        inside = np.all((ij[:, 0] <= cells) & (cells <= ij[:, 1]), axis=1)
        wrong = int(np.sum(inside != cell_far))
        ends = sum((i == 0) + (j == len(values[a]) - 1) for a, (i, j) in zip(BOX_AXES, box))
        key = (wrong, -ends, -int(inside.sum()))
        if best_key is None or key < best_key:
            best, best_key = (dict(zip(BOX_AXES, lo.tolist())), dict(zip(BOX_AXES, hi.tolist()))), key
    if best is None:
        raise BranchError("no single box puts every anchor on Knuth's side")
    lo, hi = best
    slnt = AXES["slnt"]
    return Box(Location(**lo, slnt=slnt[0]), Location(**hi, slnt=slnt[1]))


def _seven_side_job(loc: Location) -> tuple[int | None, str]:
    try:
        return knuth_side("seven", loc), ""
    except (generate.GenerationError, BranchError) as e:
        return None, f"{type(e).__name__}: {e}"


def map_sides(
    locs: list[Location], pool: ProcessPoolExecutor, failures: dict | None = None
) -> dict[str, dict]:
    """Knuth's side of each glyph at each location; a location whose 7 cannot
    be generated or matched gets None, and its error goes into `failures`."""
    sevens = list(pool.map(_seven_side_job, locs, chunksize=4))
    if failures is not None:
        failures.update({loc: err for loc, (_, err) in zip(locs, sevens) if err})
    return {
        "a": {loc: knuth_side("a", loc) for loc in locs},
        "seven": {loc: side for loc, (side, _) in zip(locs, sevens)},
    }


# --- the structure scan ----------------------------------------------------


def _engine_hash() -> str:
    h = hashlib.sha256()
    for path in sorted((ROOT / "tools" / "geom").glob("*.py")):
        h.update(path.name.encode() + b"\0" + path.read_bytes())
    return h.hexdigest()[:16]


def signatures(loc: Location, forced: dict[str, int] | None = None) -> dict:
    """name -> structure signature of every character at `loc`, cached next
    to the MetaPost run."""
    chars = generate.chars_at(loc, forced)
    key = generate.cache_key(params_at(loc), "overlay", forced or {})
    path = generate.CACHE / key / f"signatures-{_engine_hash()}.pkl"
    if path.exists():
        return pickle.loads(path.read_bytes())
    sigs = {ch.name: _signature(ch) for ch in chars.values()}
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(sigs))
    os.replace(tmp, path)
    return sigs


def _signatures_job(job: tuple[Location, dict[str, int] | None]) -> dict:
    return signatures(*job)


def _name(glyph: str) -> str:
    return generate.chars_at(DEFAULT)[BRANCHES[glyph][1]].name


def scan(
    locs: list[Location], sides: dict[str, dict], pool: ProcessPoolExecutor
) -> dict[str, list[Location]]:
    """Glyph name -> locations where its signature differs from cmr10's (the
    a and the 7: from cmr10's forced to Knuth's side there)."""
    hooks = [hook for hook, _ in BRANCHES.values()]
    bases = [(DEFAULT, None), *((DEFAULT, {h: s}) for h in hooks for s in (0, 1))]
    jobs = [*bases, *((loc, None) for loc in locs)]
    results = list(pool.map(_signatures_job, jobs))
    base, forced = results[0], iter(results[1 : len(bases)])
    branch = {}
    for g in BRANCHES:
        off, on = next(forced), next(forced)
        branch[_name(g)] = {0: off[_name(g)], 1: on[_name(g)]}
    glyph_of = {_name(g): g for g in BRANCHES}
    changed: dict[str, list[Location]] = {}
    for loc, sigs in zip(locs, results[len(bases):]):
        for name, sig in sigs.items():
            if name in glyph_of:
                want = branch[name][sides[glyph_of[name]][loc]]
            else:
                want = base.get(name)
            if sig != want:
                changed.setdefault(name, []).append(loc)
    return changed


# --- evidence --------------------------------------------------------------


def _grouped(locs: list[Location]) -> str:
    """Locations as `slnt s, wdth d, opsz o: wght w1 w2 ...` groups."""
    groups: dict[tuple, list[float]] = {}
    for loc in sorted(locs, key=lambda x: (x.slnt, x.wdth, x.opsz, x.wght)):
        groups.setdefault((loc.slnt, loc.wdth, loc.opsz), []).append(loc.wght)
    return "; ".join(
        f"slnt {sl:.2f} wdth {d:g} opsz {o:g}: wght {' '.join(f'{w:g}' for w in ws)}"
        for (sl, d, o), ws in groups.items()
    )


def _box_json(box: Box) -> dict:
    return {"lo": box.lo.__dict__, "hi": box.hi.__dict__}


def write_rules(boxes: dict[str, Box]) -> None:
    data = {
        "_generated_by": COMMAND,
        **{
            g: {"hook": hook, "default": DEFAULT_SIDE[g], "boxes": [_box_json(boxes[g])]}
            for g, (hook, _) in BRANCHES.items()
        },
    }
    RULES.parent.mkdir(parents=True, exist_ok=True)
    RULES.write_text(json.dumps(data, indent=2) + "\n")


def _figure(sides: dict[str, dict], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    wghts = sorted({loc.wght for loc in sides["a"]})
    wdths = sorted({loc.wdth for loc in sides["a"]})
    opszs = _opsz_values()
    fig, axs = plt.subplots(2, len(wdths), figsize=(3.2 * len(wdths), 8), sharey=True)
    colors = {0: "#dfe7f2", 1: "#f2c48d", None: "#888888"}
    for row, glyph in enumerate(BRANCHES):
        boxes = switch_rule(glyph)
        for col, wdth in enumerate(wdths):
            ax = axs[row][col]
            for i, w in enumerate(wghts):
                for j, s in enumerate(opszs):
                    loc = Location(w, wdth, s, 0)
                    side = sides[glyph][loc]
                    ax.add_patch(Rectangle((i - 0.5, j - 0.5), 1, 1, color=colors[side]))
                    if side is not None and side != rule_side(glyph, loc):
                        ax.plot(i, j, "x", color="#b00020", ms=5)
            for box in boxes:
                if not box.lo.wdth <= wdth <= box.hi.wdth:
                    continue

                def pos(v, vals):
                    # an edge at an axis end sits on the outer cell edge
                    if v <= vals[0]:
                        return -0.5
                    if v >= vals[-1]:
                        return len(vals) - 0.5
                    k = max(n for n, x in enumerate(vals) if x <= v)
                    return k + (v - vals[k]) / (vals[k + 1] - vals[k])

                x0, x1 = pos(box.lo.wght, wghts), pos(box.hi.wght, wghts)
                y0, y1 = pos(box.lo.opsz, opszs), pos(box.hi.opsz, opszs)
                ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, lw=2, ec="#222"))
            for font, loc in ANCHORS.items():
                if loc.wdth == wdth and loc.slnt == 0:
                    ax.plot(wghts.index(loc.wght), opszs.index(loc.opsz), "o", color="#222", ms=4)
            # Knuth's own range
            kx0, kx1 = wghts.index(400) - 0.5, wghts.index(700) + 0.5
            ky0, ky1 = opszs.index(5) - 0.5, opszs.index(17.28) + 0.5
            if 100 <= wdth <= 115:
                ax.add_patch(Rectangle((kx0, ky0), kx1 - kx0, ky1 - ky0, fill=False, lw=1, ls="--", ec="#555"))
            ax.set_xlim(-0.5, len(wghts) - 0.5)
            ax.set_ylim(-0.5, len(opszs) - 0.5)
            ax.set_xticks(range(0, len(wghts), 4), [f"{w:g}" for w in wghts[::4]], fontsize=7)
            ax.set_yticks(range(len(opszs)), [f"{s:g}" for s in opszs], fontsize=7)
            ax.set_title(f"{glyph}: wdth {wdth:g}", fontsize=10)
            ax.set_xlabel("wght")
        axs[row][0].set_ylabel("opsz")
    fig.suptitle(
        "Knuth's side (orange = hook value 1, grey = failed) on the slnt 0 grid; "
        "solid box = rule; dashed = Knuth's range; x = rule differs; dot = anchor",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=130, facecolor="white")
    plt.close(fig)


def _report(
    boxes: dict[str, Box],
    sides: dict[str, dict],
    anchor_sides: dict[str, dict[str, int]],
    slant: tuple[int, int],
    changed: dict[str, list[Location]] | None,
    figure: Path,
    failures: dict[Location, str],
    scan_scope: str,
) -> str:
    lines = [
        "# The a and 7 branches",
        "",
        f"Generated by `{COMMAND}`. Figure: `{figure.name}`.",
        "",
        "Hooks: `alm_a_foot` (1 = foot, Knuth's test `hair#+.5stem#>1.5u#` at "
        "romanl.mf:38) and `alm_arm_flip` (the 7's beak extension, cmbase.mf:110 "
        "in the arm call at romand.mf:230). Knuth's side of the a is its test on "
        "`params_at`; of the 7, the forced run whose 7 has the unforced run's "
        "structure signature.",
        "",
        "## Grid",
        "",
        f"Over AXES {AXES}: wght {GRID_WGHT[0]}-{GRID_WGHT[-1]} step 25, wdth "
        f"{'/'.join(f'{d:g}' for d in GRID_WDTH)}, opsz {', '.join(f'{s:g}' for s in _opsz_values())}; "
        f"slnt 0: {len(sides['a'])} locations. Past Knuth's range (wght 400-700, wdth "
        "100-115, opsz 5-17.28) the parameters are params_at's extrapolation.",
        "",
        f"Failed locations (the 7 could not be generated or matched; grey in the "
        f"figure, counted for neither side): {len(failures)}.",
        *(f"- {_grouped([loc])}: {err}" for loc, err in sorted(failures.items(), key=lambda x: str(x[0]))),
        "",
        f"Slant: on the subset (wght 300/400/550/700/800 x wdth 90/100/115/125 x opsz 5/7/10/17.28/24) "
        f"at slnt 0 and slnt {AXES['slnt'][0]:.2f}, {slant[0]} of {slant[1]} "
        "(glyph, location) pairs keep their side when slanted. "
        + ("Slant enters neither test, so the grid is mapped at slnt 0 and the boxes span the slnt axis."
           if slant[0] == slant[1] else "**Slant changes a side.**"),
        "",
        "## Boxes (sources/designspace/rules.json)",
        "",
        "| glyph | default | box: wght | wdth | opsz | slnt | grid points | far side (Knuth) | rule differs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for g, box in boxes.items():
        far = sum(s is not None and s != DEFAULT_SIDE[g] for s in sides[g].values())
        wrong = sum(s is not None and rule_side(g, loc) != s for loc, s in sides[g].items())
        lines.append(
            f"| {g} | {DEFAULT_SIDE[g]} | {box.lo.wght:g}-{box.hi.wght:g} | "
            f"{box.lo.wdth:g}-{box.hi.wdth:g} | {box.lo.opsz:g}-{box.hi.opsz:g} | "
            f"{box.lo.slnt:.2f}-{box.hi.slnt:g} | {len(sides[g])} | {far} | {wrong} |"
        )
    lines += [
        "",
        "## Anchors",
        "",
        "| font | a (Knuth) | a (rule) | 7 (Knuth) | 7 (rule) |",
        "|---|---|---|---|---|",
    ]
    for font, loc in ANCHORS.items():
        k = anchor_sides[font]
        lines.append(
            f"| {font} | {k['a']} | {rule_side('a', loc)} | {k['seven']} | {rule_side('seven', loc)} |"
        )
    lines += [
        "",
        "## Where the rule differs from Knuth's test (slnt 0 grid)",
        "",
        "Not failures: between anchors the 20-unit check compares against direct "
        "generation with the branch forced the way the rule says.",
        "",
    ]
    for g in BRANCHES:
        for side in (0, 1):
            diff = [loc for loc, s in sides[g].items() if s == side != rule_side(g, loc)]
            lines.append(f"- **{g}**, Knuth {side}, rule {1 - side} ({len(diff)}): {_grouped(diff) or 'none'}")
    lines.append("")
    lines += [
        "## Structure scan",
        "",
        "Every glyph's signature against cmr10's; the a and the 7 against "
        "cmr10's forced to Knuth's side at that location. "
        f"Scanned: {scan_scope}.",
        "",
    ]
    if changed is None:
        lines.append("Not run (--no-scan).")
    elif not changed:
        lines.append("No glyph changes structure.")
    for name, locs in sorted((changed or {}).items()):
        tag = "known (knot snap at a cut crossing)" if name in KNOWN_FLIPS else "**unexpected**"
        at = [f for f, loc in ANCHORS.items() if loc in locs]
        lines.append(
            f"- {name}: {len(locs)} locations ({len(at)} anchors: {', '.join(at) or 'none'}), "
            f"{tag}: {_grouped(locs)}"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--no-scan", action="store_true", help="skip the structure scan")
    scope.add_argument(
        "--scan-all", action="store_true",
        help="scan the whole grid (default: the grid inside Knuth's range, "
        "and that range's slanted subset)",
    )
    args = ap.parse_args(argv)
    slanted = AXES["slnt"][0]
    subset = [
        Location(w, d, s, 0)
        for w in (300, 400, 550, 700, 800)
        for d in (90, 100, 115, 125)
        for s in (5, 7, 10, 17.28, 24)
    ]
    subset_sl = [Location(loc.wght, loc.wdth, loc.opsz, slanted) for loc in subset]
    # the scan's slanted locations: cmsl's slant, inside Knuth's range
    scan_sl = [
        Location(w, d, s, SLNT_SL) for w in (400, 550, 700) for d in (100, 115) for s in KNUTH_SIZES
    ]
    locs = grid()
    failures: dict[Location, str] = {}
    with ProcessPoolExecutor() as pool:
        sides = map_sides(locs, pool, failures)
        sl = map_sides(subset_sl, pool, failures)
        pairs = [(g, a, b) for g in BRANCHES for a, b in zip(subset, subset_sl)
                 if sides[g][a] is not None and sl[g][b] is not None]
        slant = (sum(sl[g][b] == sides[g][a] for g, a, b in pairs), len(pairs))
        anchor_locs = list(ANCHORS.values())
        at_anchors = map_sides(anchor_locs, pool, failures)
        anchor_sides = {
            font: {g: at_anchors[g][loc] for g in BRANCHES} for font, loc in ANCHORS.items()
        }
        if any(v is None for k in anchor_sides.values() for v in k.values()):
            raise BranchError("an anchor's 7 could not be generated or matched")
        boxes = {}
        for g in BRANCHES:
            anchors = {
                Location(loc.wght, loc.wdth, loc.opsz, 0): anchor_sides[f][g]
                for f, loc in ANCHORS.items()
            }
            boxes[g] = fit_box(sides[g], anchors, DEFAULT_SIDE[g])
        write_rules(boxes)
        changed = None
        if args.scan_all:
            scan_locs, scope_text = [*locs, *scan_sl], "the whole slnt 0 grid and the cmsl-slant subset"
        else:
            scan_locs = [loc for loc in [*locs, *scan_sl] if _in_knuth_box(loc)]
            scope_text = (
                "the slnt 0 grid inside Knuth's range (wght 400-700, wdth 100-115, "
                "opsz 5-17.28) and its subset at cmsl's slant (wght 400/550/700 x "
                "wdth 100/115 x Knuth's sizes); the extrapolated grid takes "
                "`--scan-all`"
            )
        if not args.no_scan:
            ssl = map_sides([loc for loc in scan_sl if loc in scan_locs], pool, failures)
            all_sides = {g: {**sides[g], **ssl[g]} for g in BRANCHES}
            ok = [loc for loc in scan_locs if all_sides["seven"].get(loc) is not None]
            changed = scan(ok, all_sides, pool)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    figure = EVIDENCE / "branches.png"
    _figure(sides, figure)
    text = _report(boxes, sides, anchor_sides, slant, changed, figure, failures,
                   scope_text if not args.no_scan else "nothing")
    (EVIDENCE / "branches.md").write_text(text)
    bad = [n for n in (changed or {}) if n not in KNOWN_FLIPS]
    if bad:
        print("structure changes on the grid:", ", ".join(sorted(bad)), file=sys.stderr)
    return 1 if bad or slant[0] != slant[1] else 0


if __name__ == "__main__":
    raise SystemExit(main())
