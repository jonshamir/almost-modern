"""Direct generation: any location of the axes, run by TeX itself, cached.

A location's parameters (params_at) are written as a driver file cpm_<key>.mf
and run under MetaPost through the overlay (chars_at: the outlines' geometry)
or under METAFONT from Knuth's pristine sources with the overlay's `bulb`
redefined after cmbase loads (reference_at: bitmaps and advance widths of the
shipped design). Knuth's f-ligature fonts have no straight quotes, so their
reference is a run of its own, his romsub.mf at ligs=0 (quote_driver_text),
merged in at our codes. The key covers the driver, the overlay and the code that runs
and reads TeX, so each result is computed once, in CACHE/<key>/.

`omit` leaves out deliberate departures from Knuth's shapes by id
(tools/space/deviations.py): the hairline and overshoot floors (params_at)
and the bulb deviations (the overlay, and the knuth driver's prelude). With
every one left out, both runs are Knuth's design with the pixel constants at
zero.

A run works in its own directory and its files are renamed into place when it
is done, the one that marks a good result (chars.pkl, ref.gf) last. A run
that fails or dies leaves no marker and is rerun next time.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import pickle
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fontTools.tfmLib import TFM

from tools.check.gf import GFFont, read_gf
from tools.check.make_reference import ROOT, MetafontError, run_mf
from tools.check.raster import UPM
from tools.mfrun.run import OVERLAY, MetaPostError, run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.axes import PARAM_DEVIATIONS, Location, params_at
from tools.space.overlay import BULB_DEVIATIONS, KNUTH_QUOTE_CODES, render_overlay
from tools.space.params import Params, driver_text, quote_driver_text

CACHE = ROOT / "build" / "cache"
# the code a cached result depends on
CODE_FILES = [
    ROOT / "tools" / "mfrun" / "spy.py",
    ROOT / "tools" / "mfrun" / "run.py",
    ROOT / "tools" / "check" / "make_reference.py",
    Path(__file__).resolve(),
]
TIMEOUT = 300.0  # seconds for one TeX run; a normal one takes under 1
DEVIATIONS = frozenset({*PARAM_DEVIATIONS, *BULB_DEVIATIONS})  # the ones `omit` takes


class GenerationError(RuntimeError):
    pass


def _split(omit: frozenset[str]) -> tuple[frozenset[str], frozenset[str]]:
    """(parameter deviations, bulb deviations) of `omit`."""
    omit = frozenset(omit)
    if omit - DEVIATIONS:
        raise ValueError(f"not a deviation: {sorted(omit - DEVIATIONS)}")
    return omit & PARAM_DEVIATIONS, omit & set(BULB_DEVIATIONS)


def overlay_variant(omit: frozenset[str]) -> dict[str, str]:
    """The overlay files that differ from sources/overlay when the bulb
    deviations in `omit` are left out, by name; a run puts them first on
    its search path."""
    bulb = _split(omit)[1]
    if not bulb:
        return {}
    return {
        name: text
        for name, text in render_overlay(bulb).items()
        if (OVERLAY / name).read_text(encoding="latin-1") != text
    }


def cache_key(
    params: Params,
    base: str,
    forced: dict[str, int],
    omit: frozenset[str] = frozenset(),
) -> str:
    """16 hex digits of the driver text, the overlay (cpmspy.mp too) and its
    variant without `omit`'s bulb deviations, CODE_FILES and UPM. (`params`
    already has or lacks the floors.) `base` is a driver_text base, or
    "quotes": the straight quotes' METAFONT run, whose driver is
    quote_driver_text (driver_text has no such base)."""
    bulb = _split(omit)[1]
    if base == "quotes":
        if forced:
            raise ValueError("the quotes' run has no branch hooks")
        text = quote_driver_text(params, bulb)
    else:
        text = driver_text(params, base, forced, bulb if base == "knuth" else frozenset())
    h = hashlib.sha256(text.encode("latin-1"))
    overlay = [
        p for p in sorted(OVERLAY.iterdir()) if p.is_file() and p.name[0] != "."
    ]
    for path in [*overlay, *CODE_FILES]:
        data = path.read_bytes()
        h.update(f"\0{path.name}\0{len(data)}\0".encode())
        h.update(data)
    if base == "overlay":
        for name, variant in sorted(overlay_variant(bulb).items()):
            data = variant.encode("latin-1")
            h.update(f"\0variant {name}\0{len(data)}\0".encode())
            h.update(data)
    h.update(f"\0upm {UPM}".encode())
    return h.hexdigest()[:16]


@contextmanager
def _run_dir(key: str, marker: str) -> Iterator[Path]:
    """A directory of its own for one run; on leaving, its files are renamed
    into CACHE/<key>/, `marker` last. After an exception the marker is
    dropped and the rest is kept for reading."""
    CACHE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"{key}.tmp-", dir=CACHE))
    ok = False
    try:
        yield work
        ok = True
    finally:
        final = CACHE / key
        final.mkdir(exist_ok=True)
        for path in sorted(work.iterdir(), key=lambda p: p.name == marker):
            if ok or path.name != marker:
                os.replace(path, final / path.name)
        shutil.rmtree(work)


def _write_driver(work: Path, job: str, text: str) -> None:
    (work / f"{job}.mf").write_text(text, encoding="latin-1")


def _overlay_run(
    loc: Location, forced: dict[str, int] | None, omit: frozenset[str]
) -> tuple[str, Params, frozenset[str]]:
    """(cache key, parameters, bulb deviations) of chars_at's run."""
    floor, bulb = _split(omit)
    params = params_at(loc, floor)
    return cache_key(params, "overlay", forced or {}, bulb), params, bulb


def chars_at(
    loc: Location,
    forced: dict[str, int] | None = None,
    omit: frozenset[str] = frozenset(),
) -> dict[int, Char]:
    """The characters at `loc` by code, as MetaPost paints them through the
    overlay; `forced` sets the overlay's branch hooks, `omit` leaves out
    deviations."""
    key, params, bulb = _overlay_run(loc, forced, omit)
    cached = CACHE / key / "chars.pkl"
    if cached.exists():
        return pickle.loads(cached.read_bytes())
    job = f"cpm_{key}"
    with _run_dir(key, cached.name) as work:
        _write_driver(work, job, driver_text(params, "overlay", forced))
        for name, text in overlay_variant(bulb).items():
            (work / name).write_text(text, encoding="latin-1")
        try:
            res = run_mp(job, work, overlay=OVERLAY, search=[work], timeout=TIMEOUT)
        except subprocess.TimeoutExpired as e:
            raise GenerationError(f"{loc}: MetaPost timed out ({TIMEOUT} s)") from e
        except MetaPostError as e:
            raise GenerationError(f"{loc}: {e}") from e
        if res.errors:
            raise GenerationError(f"{loc}: {res.errors[0]}")
        if res.returncode != 0:
            raise GenerationError(f"{loc}: MetaPost exit code {res.returncode}")
        lines = res.spy.read_text().splitlines()
        begun = sum(line.startswith("CHAR ") for line in lines)
        if not begun or begun != lines.count("END"):
            raise GenerationError(f"{loc}: the spy log is incomplete")
        chars = {c.code: c for c in parse_spy("\n".join(lines))}
        if len(chars) != begun:
            raise GenerationError(f"{loc}: {begun} CHAR records, {len(chars)} codes")
        if not res.tfm.exists():
            raise GenerationError(f"{loc}: no TFM")
        (work / cached.name).write_bytes(pickle.dumps(chars))
    return chars


def tfm_at(loc: Location, forced: dict[str, int] | None = None) -> Path:
    """The TFM MetaPost wrote in chars_at(loc, forced)'s run (its kerns, and
    the widths the advances come from); runs chars_at first."""
    chars_at(loc, forced)
    key = _overlay_run(loc, forced, frozenset())[0]
    return CACHE / key / f"cpm_{key}.tfm"


def reference_at(
    loc: Location, omit: frozenset[str] = frozenset()
) -> tuple[GFFont, dict[int, float]]:
    """METAFONT's bitmaps at `loc`, at UPM pixels per em, from Knuth's sources
    with the deviations other than `omit`, and its TFM widths by code, in
    font units."""
    floor, bulb = _split(omit)
    return reference_of(params_at(loc, floor), bulb, str(loc))


def _metafont_run(key: str, stem: str, driver: str, loc: str) -> tuple[Path, Path]:
    """(GF, TFM) of METAFONT on `driver`, cached as CACHE/<key>/<stem>.gf and
    <stem>.tfm (the GF marks a good result)."""
    gf, tfm = CACHE / key / f"{stem}.gf", CACHE / key / f"{stem}.tfm"
    if not (gf.exists() and tfm.exists()):
        job = f"cpm_{key}"
        with _run_dir(key, gf.name) as work:
            _write_driver(work, job, driver)
            try:
                res = run_mf(job, work, ppe=UPM, search=[work], timeout=TIMEOUT)
            except subprocess.TimeoutExpired as e:
                msg = f"{loc}: METAFONT timed out ({TIMEOUT} s)"
                raise GenerationError(msg) from e
            except MetafontError as e:
                # its first error line, else the whole message
                lines = str(e).splitlines()
                first = next((x for x in lines if x.startswith("! ")), str(e))
                raise GenerationError(f"{loc}: {first}") from e
            os.replace(res.tfm, work / tfm.name)
            os.replace(res.gf, work / gf.name)
    return gf, tfm


def _widths(tfm: Path) -> dict[int, float]:
    # fontTools gives TFM widths in em (one em = the design size)
    return {code: c["width"] * UPM for code, c in TFM(str(tfm)).chars.items()}


def reference_of(
    params: Params, omit: frozenset[str] = frozenset(), label: str = ""
) -> tuple[GFFont, dict[int, float]]:
    """reference_at for given parameters (`omit`: bulb deviations only;
    `label` names the run in errors). When ligs>1, the straight quotes'
    run (cache_key base "quotes") is merged in: its two quotes at our codes
    (KNUTH_QUOTE_CODES), its other characters dropped."""
    loc = label or f"{params.design_size:g}pt"
    floor, bulb = _split(omit)
    if floor:
        raise ValueError("the floor is in the parameters, not in reference_of's omit")
    key = cache_key(params, "knuth", {}, bulb)
    gf_path, tfm = _metafont_run(key, "ref", driver_text(params, "knuth", omit=bulb), loc)
    gf, widths = read_gf(gf_path), _widths(tfm)
    if params.values["ligs"] > 1:
        key = cache_key(params, "quotes", {}, bulb)
        q_gf, q_tfm = _metafont_run(key, "quotes", quote_driver_text(params, bulb), f"{loc} quotes")
        q_chars, q_widths = read_gf(q_gf).chars, _widths(q_tfm)
        for knuth, ours in KNUTH_QUOTE_CODES.items():
            if ours in gf.chars or ours in widths:
                raise GenerationError(f"{loc}: code {ours:#o} is taken")
            gf.chars[ours] = dataclasses.replace(q_chars[knuth], code=ours)
            widths[ours] = q_widths[knuth]
    return gf, widths
