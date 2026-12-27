"""Masters: a location's glyphs on both sides of the a/7 switch, and one
structure plan per glyph across all masters.

A master carries its characters twice. `chars` has both branch hooks
(tools.space.branches.BRANCHES) at their DEFAULT_SIDE, `alt_chars` both on
the other side; only the a and the 7 are taken from `alt_chars`, as the
glyphs `a.alt` and `seven.alt`. Every master carries both constructions, so
each is planned across all masters, and the designspace rule (Task 10) picks
one per location.

font_plan() plans every glyph from its Char in every master
(tools.geom.plan.make_plan, masters[0] the default), one glyph per job in
the pool (tools.space.pool). master_outlines() builds one master's glyphs
with those plans: the outlines and the alternates, as
tools.build.ufo.write_ufo takes them.
"""

from __future__ import annotations

from dataclasses import dataclass

from tools.build.glyphs import alternate_name, glyph_identity
from tools.geom.engine import EngineConfig, build_outline
from tools.geom.outline import Outline
from tools.geom.plan import GlyphPlan, PlanError, make_plan
from tools.mfrun.spy import Char
from tools.space import generate
from tools.space.axes import DEFAULT, Location
from tools.space.branches import BRANCHES, DEFAULT_SIDE
from tools.space.pool import run_parallel


@dataclass
class Master:
    loc: Location
    chars: dict[int, Char]  # by code, both hooks at DEFAULT_SIDE
    alt_chars: dict[int, Char]  # by code, both hooks on the other side


def sides(alt: bool) -> dict[str, int]:
    """The hooks' values for a master's `chars` (alt=False) or `alt_chars`."""
    return {hook: DEFAULT_SIDE[g] ^ int(alt) for g, (hook, _) in BRANCHES.items()}


def master_at(loc: Location) -> Master:
    """The master at `loc`: both sides, generated in parallel."""
    return masters_at([loc])[0]


def masters_at(locs: list[Location]) -> list[Master]:
    """The masters at `locs`. Every location's two runs go to the pool at
    once to fill generate's cache, and are then read from it."""
    jobs = [(generate.chars_at, (loc,), {"forced": sides(alt)}) for loc in locs for alt in (False, True)]
    results = run_parallel(jobs, quiet=True, keep=False)
    failed = [
        f"{loc} {'alt' if alt else 'default'} side: {r.error}"
        for (loc, alt), r in zip(((loc, alt) for loc in locs for alt in (False, True)), results)
        if not r.ok
    ]
    if failed:
        raise generate.GenerationError("; ".join(failed))
    return [
        Master(loc, generate.chars_at(loc, forced=sides(False)), generate.chars_at(loc, forced=sides(True)))
        for loc in locs
    ]


def _by_name(chars: dict[int, Char], where: object = "") -> dict[str, Char]:
    """`chars` by glyph name, in code order. Characters are matched across
    masters by name, never by slot (tools.build.glyphs). PlanError if two
    share a name."""
    out: dict[str, Char] = {}
    for code in sorted(chars):
        name = glyph_identity(chars[code].name)[0]
        if name in out:
            raise PlanError(f"{where}: codes {out[name].code} and {code} are both {name!r}")
        out[name] = chars[code]
    return out


def master_glyphs(m: Master) -> dict[str, Char]:
    """`m`'s glyphs by name: its `chars`, and `a.alt` and `seven.alt` from
    its `alt_chars`."""
    out, alt = _by_name(m.chars, m.loc), _by_name(m.alt_chars, m.loc)
    for glyph in BRANCHES:
        if glyph in out:
            if glyph not in alt:
                raise PlanError(f"{m.loc}: alt_chars lack {glyph!r}")
            out[alternate_name(glyph)] = alt[glyph]
    return out


def glyph_chars(masters: list[Master]) -> dict[str, list]:
    """Per glyph name, its Char in every master: the a and the 7 from `chars`,
    and as `a.alt` and `seven.alt` from `alt_chars`. PlanError if the
    masters do not have the same glyphs."""
    glyphs = [master_glyphs(m) for m in masters]
    for m, g in zip(masters[1:], glyphs[1:]):
        if g.keys() != glyphs[0].keys():
            odd = sorted(g.keys() ^ glyphs[0].keys())
            raise PlanError(f"{m.loc}: other glyphs than the default's: {odd}")
    return {name: [g[name] for g in glyphs] for name in glyphs[0]}


def _plan_job(chars: list[Char]) -> GlyphPlan:
    return make_plan(chars, default=0)


def plan_chars(
    by_name: dict[str, list[Char]], workers: int | None = None
) -> dict[str, GlyphPlan | str]:
    """Per glyph name, the plan across its Chars (the first the default's),
    or the error that stopped it as text ("PlanError: ..."). One glyph per
    job in the pool."""
    jobs = [(_plan_job, (chars,), {}) for chars in by_name.values()]
    results = run_parallel(jobs, workers, quiet=True)
    return {name: r.value if r.ok else r.error for name, r in zip(by_name, results)}


def plan_glyphs(masters: list[Master], workers: int | None = None) -> dict[str, GlyphPlan | str]:
    """plan_chars over every glyph of `masters` (masters[0] at DEFAULT)."""
    if not masters:
        raise ValueError("no masters")
    if masters[0].loc != DEFAULT:
        raise ValueError(f"masters[0] is at {masters[0].loc}, not at DEFAULT")
    return plan_chars(glyph_chars(masters), workers)


def font_plan(masters: list[Master], workers: int | None = None) -> dict[str, GlyphPlan]:
    """Per glyph name, alternates included, the plan across `masters`
    (masters[0] at DEFAULT). PlanError naming every glyph that cannot be
    planned."""
    plans = plan_glyphs(masters, workers)
    failed = {n: p for n, p in plans.items() if isinstance(p, str)}
    if failed:
        raise PlanError("; ".join(f"{n}: {e}" for n, e in failed.items()))
    return plans  # type: ignore[return-value]


def master_outlines(
    m: Master, plans: dict[str, GlyphPlan], workers: int | None = None
) -> tuple[list[Outline], dict[str, Outline]]:
    """`m`'s glyphs built with `plans`, by code, and the alternates by the
    name of the glyph they stand for ({"a": ..., "seven": ...}). PlanError
    if a glyph's paint is not its plan's, or a build fails."""
    glyphs = master_glyphs(m)
    jobs = [(build_outline, (ch, EngineConfig(), plans[n]), {}) for n, ch in glyphs.items()]
    results = run_parallel(jobs, workers, quiet=True)
    failed = [f"{n}: {r.error}" for n, r in zip(glyphs, results) if not r.ok]
    if failed:
        raise PlanError(f"{m.loc}: " + "; ".join(failed))
    alternates = {alternate_name(g): g for g in BRANCHES}
    outlines, alts = [], {}
    for n, r in zip(glyphs, results):
        if n in alternates:
            alts[alternates[n]] = r.value
        else:
            outlines.append(r.value)
    return outlines, alts


def compat_signature(o: Outline) -> tuple:
    """What masters must share to interpolate: the structure
    (Outline.signature()), each contour's direction, and which elements are
    written as lines."""
    return (
        o.signature(),
        tuple(tuple(c.reversed for c in p.contours) for p in o.pieces),
        tuple(tuple(tuple(e.line for e in c.elements) for c in p.contours) for p in o.pieces),
    )
