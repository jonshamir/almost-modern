"""THROWAWAY spike code (2026-12-26): serif axis, roman <-> sans.

Not product code. Kept only so that the figures and tables in
notes/phase2-shared-designspace.md ("Spike: serif axis") can be regenerated:

    cd <repo>; PYTHONPATH=. python notes/evidence/shared-designspace/spike/run_spike.py

Everything runs through the Phase 2 zero overlay (sources/overlay/alm*.mf),
copied into a scratch directory and patched there (patch sets below), and put
first on the input path. Knuth's files and the committed overlay are only read.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from functools import cache
from pathlib import Path

from tools.check.make_reference import KNUTH
from tools.geom.engine import build_outline
from tools.mfrun.run import OVERLAY, run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.params import Params, _ASSIGNMENT, _FONT_SIZE, _evaluate, driver_text

GLYPHS = {"H": 72, "n": 110, "a": 97, "e": 101}
SCRATCH = Path(tempfile.gettempdir()) / "alm-serif-spike"  # MetaPost runs, scratch overlay


def read_params_any(font: str) -> Params:
    """tools.space.params.read_params, but tolerant of cmss10's `1/sqrt 2`."""
    text = (KNUTH / f"{font}.mf").read_text(encoding="latin-1")
    text = re.sub(r"%.*", "", text).replace("sqrt 2", "sqrt2")
    size = float(_FONT_SIZE.search(text).group(1))
    values = {}
    for name, expr in _ASSIGNMENT.findall(text):
        if name == "font_identifier":
            continue
        v = _evaluate(expr)
        values[name] = v / size if name.endswith("#") else v
    return Params(values, size)


def lerp(p0: Params, p1: Params, t: float, booleans: dict[str, bool]) -> Params:
    """Per-em linear interpolation of the numbers (same design size), with
    the switches given explicitly."""
    vals = {}
    for k, v0 in p0.values.items():
        v1 = p1.values[k]
        if isinstance(v0, bool):
            vals[k] = booleans.get(k, v0)
        elif isinstance(v0, str):
            vals[k] = v0
        else:
            vals[k] = (1 - t) * v0 + t * v1
    return Params(vals, p0.design_size)


# ---------------------------------------------------------------------------
# Patch sets on the overlay copy: (file, line, old, new). Lines are Knuth's.

# S1 "serifs exist": every serif and dish piece is drawn even at zero size.
#   cmbase.mf:36  serif()'s side test `if jut<0`: a left serif at jut = 0 is
#                 -0 = 0 and takes the RIGHT branch (it is drawn on the stem's
#                 right half, so it cannot shrink to the left edge). The side
#                 is passed by dish_serif instead (alm_left_).
#   cmbase.mf:54  `if dish>0` -> always erase the dish lens (zero depth at 0).
#   cmbase.mf:71/83 sloped serif: `if drop>0` erase -> always.
S1 = [
    ("almbase.mf", 36, "if jut<0:", "if if known alm_left_: alm_left_=1 else: jut<0 fi:"),
    ("almbase.mf", 52, "serif($,$$,@,left_darkness,-left_jut) modifier;",
     "alm_left_:=1; serif($,$$,@,left_darkness,-left_jut) modifier; alm_left_:=0;"),
    ("almbase.mf", 63, "serif($,$$,@,left_darkness,-left_jut) modifier;",
     "alm_left_:=1; serif($,$$,@,left_darkness,-left_jut) modifier; alm_left_:=0;"),
    ("almbase.mf", 54, "if dish>0:", "if dish>=0:"),
    ("almbase.mf", 71, "if drop>0:", "if drop>=0:"),
    ("almbase.mf", 83, "if drop>0:", "if drop>=0:"),
]


# S2 = S1 + the bulb keeps its arc when the near-circle no longer meets the
#   link (cmbase.mf:128): `subpath(0,t)` at t = 0 (or -1, no intersection) is
#   a single knot, so the bulb loses a segment. Written with explicit controls
#   it is always one segment (of zero length at t = 0).
S2 = S1 + [
    ("almbase.mf", 128, "filldraw subpath(0,xpart(path_.r intersectiontimes path_.l)) of path_.r",
     "alm_t_:=max(0,xpart(path_.r intersectiontimes path_.l)); "
     "filldraw (point 0 of path_.r)..controls (postcontrol 0 of subpath(0,alm_t_) of path_.r) "
     "and (precontrol 1 of subpath(0,alm_t_) of path_.r)..(point alm_t_ of path_.r)"),
]

EPS = 1e-4  # per em: 0.2 units at UPM 2000, far below every tolerance
FLOORED = ("dish#", "jut#", "cap_jut#", "tiny#")  # crisp# is 0 in cmr10 too: leave it


def floored(p: Params, eps: float = EPS, names=FLOORED) -> Params:
    """Serif sizes floored at eps. A dish of zero depth is a lens of zero
    area, which the engine (dish.as_dish, negative.overlap) does not see; a
    jut of zero puts the lens tips exactly on the stem's corners, so whether a
    sliver of the base survives the cut is decided by noise."""
    v = dict(p.values)
    for k in names:
        v[k] = max(v[k], eps)
    return Params(v, p.design_size)


@cache
def overlay_dir(patches: tuple[tuple[str, int, str, str], ...]) -> Path:
    """A copy of sources/overlay with `patches` applied, keyed by their hash."""
    d = SCRATCH / f"ov-{abs(hash(patches)):x}"
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(OVERLAY, d)
    files: dict[str, list[str]] = {}
    for name, line, old, new in patches:
        lines = files.setdefault(name, (d / name).read_text(encoding="latin-1").split("\n"))
        if lines[line - 1].count(old) != 1:
            raise ValueError(f"{name}:{line}: {old!r} not in {lines[line - 1]!r}")
        lines[line - 1] = lines[line - 1].replace(old, new)
    for name, lines in files.items():
        (d / name).write_text("\n".join(lines), encoding="latin-1")
    return d


def run(tag: str, p: Params, patches=(), forced=None) -> dict[int, Char]:
    """Run the overlay roman with parameters p; chars by code."""
    ov = overlay_dir(tuple(patches))
    out = SCRATCH / "runs" / tag
    out.mkdir(parents=True, exist_ok=True)
    drv = out / "almspk.mf"
    drv.write_text(driver_text(p, "overlay", forced), encoding="latin-1")
    res = run_mp("almspk", out / "mp", overlay=ov, search=[out])
    if res.errors:
        print(f"[{tag}] {len(res.errors)} MetaPost errors, first: {res.errors[0][:300]}")
    return {c.code: c for c in parse_spy(res.spy.read_text())}


def sig(ch: Char):
    return build_outline(ch).signature()


def first_diff(a, b) -> str:
    """Where two signatures first differ, in words."""
    if len(a) != len(b):
        return f"pieces {len(a)} vs {len(b)}: ordinals {[p[0] for p in a]} vs {[p[0] for p in b]}"
    for pa, pb in zip(a, b):
        if pa[0] != pb[0]:
            return f"piece ordinal {pa[0]} vs {pb[0]}"
        if len(pa[1]) != len(pb[1]):
            return f"piece {pa[0]}: contours {len(pa[1])} vs {len(pb[1])}"
        for i, (ca, cb) in enumerate(zip(pa[1], pb[1])):
            if ca != cb:
                return f"piece {pa[0]} contour {i}: {len(ca)} vs {len(cb)} elements; {ca} vs {cb}"
    return "same"


# ---------------------------------------------------------------------------
# "Never delete, shrink": the engine-side change. A cut (or a zero-size pen)
# can remove an element in one master that another keeps (a join the cut
# passes through, a corner arc of radius 0). Padding puts it back as an
# element of zero length at the place it vanished, so the structure is the
# union over masters. Only insertions are allowed: if the element ORDER
# differs, padding fails (that is a real structure difference).

from tools.geom.outline import Contour, Element, Outline, Piece  # noqa: E402
import numpy as np  # noqa: E402


def _key(e: Element):
    return (e.kind, e.src, len(e.segs))


def _scs(a: list, b: list) -> list | None:
    """Shortest common supersequence of two key lists."""
    n, m = len(a), len(b)
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if a[i] == b[j] else max(L[i + 1][j], L[i][j + 1])
    out, i, j = [], 0, 0
    while i < n and j < m:
        if a[i] == b[j]:
            out.append(a[i]); i += 1; j += 1
        elif L[i + 1][j] >= L[i][j + 1]:
            out.append(a[i]); i += 1
        else:
            out.append(b[j]); j += 1
    out += a[i:] + b[j:]
    return out


def plan(outlines: list[Outline]):
    """Union structure per (piece index, contour index); None if pieces or
    contours differ in number (padding cannot fix those)."""
    n = {len(o.pieces) for o in outlines}
    if len(n) != 1:
        return None
    result = []
    for pi in range(n.pop()):
        ords = {o.pieces[pi].ordinal for o in outlines}
        nc = {len(o.pieces[pi].contours) for o in outlines}
        if len(ords) != 1 or len(nc) != 1:
            return None
        conts = []
        for ci in range(nc.pop()):
            u = None
            for o in outlines:
                keys = [_key(e) for e in o.pieces[pi].contours[ci].source_order()]
                u = keys if u is None else _scs(u, keys)
                if u is None:
                    return None
            conts.append(u)
        result.append(conts)
    return result


def pad(o: Outline, p) -> Outline:
    """o with every element of plan p, missing ones at zero length; contours
    are returned in the source direction (reversed=False)."""
    pieces = []
    for pi, piece in enumerate(o.pieces):
        conts = []
        for ci, c in enumerate(piece.contours):
            src = c.turned() if c.reversed else c  # travelled in source order
            els = list(src.elements)
            out, k = [], 0
            for key in p[pi][ci]:
                if k < len(els) and _key(els[k]) == key:
                    out.append(els[k]); k += 1
                    continue
                at = out[-1].segs[-1, 3] if out else els[k].segs[0, 0]
                out.append(Element(key[0], key[1], np.tile(at, (key[2], 4, 1))))
            assert k == len(els)
            conts.append(Contour(out))
        pieces.append(Piece(piece.ordinal, piece.op, conts))
    return Outline(o.code, o.name, o.advance, pieces)


def inserted(o: Outline, p) -> list[tuple]:
    """The elements pad() would add to o: (piece ordinal, key)."""
    out = []
    for pi, piece in enumerate(o.pieces):
        for ci, c in enumerate(piece.contours):
            have = [_key(e) for e in c.source_order()]
            k = 0
            for key in p[pi][ci]:
                if k < len(have) and have[k] == key:
                    k += 1
                else:
                    out.append((piece.ordinal, key))
    return out


def plan_points(p) -> int:
    return sum(3 * key[2] for piece in p for contour in piece for key in contour)


def blend(a: Outline, b: Outline, t: float) -> Outline:
    """Point-wise linear blend of two padded outlines (same structure)."""
    pieces = []
    for pa, pb in zip(a.pieces, b.pieces):
        conts = [
            Contour([Element(ea.kind, ea.src, (1 - t) * ea.segs + t * eb.segs)
                     for ea, eb in zip(ca.elements, cb.elements)])
            for ca, cb in zip(pa.contours, pb.contours)
        ]
        pieces.append(Piece(pa.ordinal, pa.op, conts))
    return Outline(a.code, a.name, (1 - t) * a.advance + t * b.advance, pieces)


def hausdorff(a: Outline, b: Outline, steps: int = 32) -> float:
    """Largest distance, over corresponding contours, from a point of one to
    the other contour (both densely sampled), in font units."""
    worst = 0.0
    for pa, pb in zip(a.polygons(steps), b.polygons(steps)):
        d = np.hypot(*(pa[:, None, :] - pb[None, :, :]).transpose(2, 0, 1))
        worst = max(worst, d.min(1).max(), d.min(0).max())
    return float(worst)


def n_points(o: Outline) -> int:
    """On- and off-curve points as cubics: 3 per cubic (closed contours)."""
    return sum(3 * len(e.segs) for p in o.pieces for c in p.contours for e in c.elements)


def compare(a: Outline, b: Outline) -> str:
    """'same'; 'joins' (same once zero-length joins are padded in); 'padded'
    (same once other elements are padded in too: a cut in one master against
    an uncut edge in the other, both kept, one at zero length); 'differ'
    (pieces or contours differ in number)."""
    if a.signature() == b.signature():
        return "same"
    p = plan([a, b])
    if p is None:
        return "differ"
    ins = inserted(a, p) + inserted(b, p)
    return "joins" if all(k[0] == "join" for _, k in ins) else "padded"
