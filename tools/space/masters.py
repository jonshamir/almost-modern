"""Masters: a location's glyphs on both sides of the a/7 switch, and one
structure plan per glyph across all masters.

A master carries its characters twice. `chars` has both branch hooks
(tools.space.branches.BRANCHES) at their DEFAULT_SIDE, `alt_chars` both on
the other side; only the a and the 7 are taken from `alt_chars`, as the
glyphs `a.alt` and `seven.alt`. Every master carries both constructions, so
each is planned across all masters, and the designspace rule (Task 10) picks
one per location. A master also carries its kerns and its f-ligatures, by
glyph name, from the TFM of its `chars`' run (tools.build.kerning,
tools.build.liga).

font_plan() plans every glyph from its Char in every master
(tools.geom.plan.make_plan, masters[0] the default), one glyph per job in
the pool (tools.space.pool). master_outlines() builds one master's glyphs
with those plans: the outlines and the alternates, as
tools.build.ufo.write_ufo takes them; with `cache`, each outline is kept on
disk by the digests of its Char and its plan (char_digest, plan_digest) and
of the engine's code, so a glyph whose plan an added master leaves alone is
not built again.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import pickle
import tempfile
from dataclasses import dataclass, field
from functools import cache as memo
from pathlib import Path

import numpy as np

from tools.build.glyphs import alternate_name, glyph_identity
from tools.build.kerning import Pair, font_names, master_kerning
from tools.build.liga import tfm_ligatures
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
    kerning: dict[Pair, int] = field(default_factory=dict)  # font units, a.alt's too
    ligatures: dict[tuple[str, ...], str] = field(default_factory=dict)  # (f, f, i) -> f_f_i


def sides(alt: bool) -> dict[str, int]:
    """The hooks' values for a master's `chars` (alt=False) or `alt_chars`."""
    return {hook: DEFAULT_SIDE[g] ^ int(alt) for g, (hook, _) in BRANCHES.items()}


def master_at(loc: Location) -> Master:
    """The master at `loc`: both sides, generated in parallel."""
    return masters_at([loc])[0]


def masters_at(locs: list[Location], workers: int | None = None) -> list[Master]:
    """The masters at `locs`. Every location's two runs go to the pool (of
    `workers`) at once to fill generate's cache, and are then read from it,
    with the kerns and ligatures of the default side's TFM."""
    jobs = [(generate.chars_at, (loc,), {"forced": sides(alt)}) for loc in locs for alt in (False, True)]
    results = run_parallel(jobs, workers, quiet=True, keep=False)
    failed = [
        f"{loc} {'alt' if alt else 'default'} side: {r.error}"
        for (loc, alt), r in zip(((loc, alt) for loc in locs for alt in (False, True)), results)
        if not r.ok
    ]
    if failed:
        raise generate.GenerationError("; ".join(failed))
    return [_master(loc) for loc in locs]


def _master(loc: Location) -> Master:
    chars = generate.chars_at(loc, forced=sides(False))
    tfm = generate.tfm_at(loc, forced=sides(False))
    return Master(
        loc,
        chars,
        generate.chars_at(loc, forced=sides(True)),
        kerning=master_kerning(loc, chars, tfm),
        ligatures=tfm_ligatures(tfm, font_names(chars)),
    )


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


# --- digests and the outline cache ----------------------------------------

ROOT = Path(__file__).resolve().parents[2]


def module_file(name: str) -> Path | None:
    """The file of a `tools.*` module (a package's __init__.py), or None."""
    base = ROOT.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path
    return None


def tools_imports(path: Path) -> set[str]:
    """The `tools.*` modules a file imports, anywhere in it (also inside
    functions); `from tools.x import y` counts tools.x, and tools.x.y if
    that is a module."""
    import ast

    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names if a.name.split(".")[0] == "tools")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] == "tools":
                out.add(node.module)
                out.update(
                    f"{node.module}.{a.name}" for a in node.names if module_file(f"{node.module}.{a.name}")
                )
    return out


def code_closure(modules: list[str]) -> list[Path]:
    """The files of `modules` and of every tools.* module they import, and so
    on, sorted: the code a computation that runs them depends on."""
    seen: dict[str, Path] = {}
    todo = list(modules)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = module_file(name)
        if path is None:
            continue
        seen[name] = path
        todo.extend(tools_imports(path))
    return sorted(set(seen.values()))


# the code an outline or a plan depends on, besides its Char: the engine, the
# planner and this module (_plan_job), with everything they import
ENGINE_MODULES = ["tools.geom.engine", "tools.geom.plan", "tools.space.masters"]
ENGINE_CODE = code_closure(ENGINE_MODULES)


@memo
def engine_digest() -> str:
    """A digest of ENGINE_CODE."""
    h = hashlib.sha256()
    for path in ENGINE_CODE:
        data = path.read_bytes()
        h.update(f"\0{path.name}\0{len(data)}\0".encode())
        h.update(data)
    return h.hexdigest()


def char_digest(ch: Char) -> str:
    """A digest of everything in a Char (its pickle)."""
    return hashlib.sha256(pickle.dumps(ch, protocol=4)).hexdigest()[:24]


def canonical(x: object) -> object:
    """`x` as nested tuples of plain values, the same for equal values in any
    process: sets and dicts sorted, dataclasses by field, arrays by bytes."""
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return (type(x).__name__, tuple((f.name, canonical(getattr(x, f.name))) for f in dataclasses.fields(x)))
    if isinstance(x, dict):
        return ("dict", tuple(sorted(((canonical(k), canonical(v)) for k, v in x.items()), key=repr)))
    if isinstance(x, (set, frozenset)):
        return ("set", tuple(sorted(map(canonical, x), key=repr)))
    if isinstance(x, (list, tuple)):
        return (type(x).__name__, tuple(map(canonical, x)))
    if isinstance(x, np.ndarray):
        return ("ndarray", str(x.dtype), x.shape, x.tobytes())
    if isinstance(x, (float, np.floating)):
        return ("float", repr(float(x)))
    if isinstance(x, np.integer):
        return int(x)
    return x


def plan_digest(plan: GlyphPlan) -> str:
    return hashlib.sha256(pickle.dumps(canonical(plan), protocol=4)).hexdigest()[:24]


def write_atomic(path: Path, data: bytes) -> None:
    """`data` into `path`, renamed into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f"{path.name}.tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def outline_key(ch: Char, plan: GlyphPlan) -> str:
    text = f"{char_digest(ch)}\0{plan_digest(plan)}\0{engine_digest()}"
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def _read(path: Path):
    try:
        return pickle.loads(path.read_bytes())
    except (OSError, EOFError, pickle.UnpicklingError):
        return None


def master_outlines(
    m: Master,
    plans: dict[str, GlyphPlan],
    workers: int | None = None,
    cache: Path | None = None,
) -> tuple[list[Outline], dict[str, Outline]]:
    """`m`'s glyphs built with `plans`, by code, and the alternates by the
    name of the glyph they stand for ({"a": ..., "seven": ...}). PlanError
    if a glyph's paint is not its plan's, or a build fails. With `cache` (a
    directory), outlines are read from and written to <cache>/<outline_key>.pkl."""
    glyphs = master_glyphs(m)
    paths = {n: cache / f"{outline_key(ch, plans[n])}.pkl" for n, ch in glyphs.items()} if cache else {}
    built: dict[str, Outline] = {}
    for n, path in paths.items():
        o = _read(path)
        if o is not None:
            built[n] = o
    todo = [n for n in glyphs if n not in built]
    jobs = [(build_outline, (glyphs[n], EngineConfig(), plans[n]), {}) for n in todo]
    results = run_parallel(jobs, workers, quiet=True)
    failed = [f"{n}: {r.error}" for n, r in zip(todo, results) if not r.ok]
    if failed:
        raise PlanError(f"{m.loc}: " + "; ".join(failed))
    for n, r in zip(todo, results):
        built[n] = r.value
        if cache:
            write_atomic(paths[n], pickle.dumps(r.value, protocol=4))
    alternates = {alternate_name(g): g for g in BRANCHES}
    outlines, alts = [], {}
    for n in glyphs:
        if n in alternates:
            alts[alternates[n]] = built[n]
        else:
            outlines.append(built[n])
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
