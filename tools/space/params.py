"""Knuth's font parameters: read them from a driver file, write driver files.

A parameter whose name ends in `#` is a length in points ("sharp" units). It
is held per em, as a fraction of the design size, so that fonts of different
sizes compare; `driver_text` multiplies it back. Knuth's files are only read.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal

from tools.check.make_reference import KNUTH
from tools.space.overlay import knuth_prelude

Value = float | bool | str

# input file and `generate` target of each base; "overlay" names our copies
# of Knuth's cmbase.mf and roman.mf.
BASES = {"knuth": ("cmbase", "roman"), "overlay": ("cpmbase", "cpmroman")}

_FONT_SIZE = re.compile(r"font_size\s+([0-9.]+)\s*pt#")
_ASSIGNMENT = re.compile(r"([A-Za-z_]+#?)\s*:=\s*([^;]*?)\s*;")
_NUMBER = r"(?:\d+(?:\.\d*)?|\.\d+|sqrt2)"
_EXPRESSION = re.compile(rf"(-?)({_NUMBER})(?:/({_NUMBER}))?(pt#)?")


@dataclass(frozen=True)
class Params:
    values: dict[str, Value]  # in the driver file's order
    design_size: float  # points


def _evaluate(text: str) -> Value:
    """The value forms Knuth's roman drivers use: `-a/b pt#`, booleans, strings.

    `pt#` is 1, so a length comes out in points.
    """
    if text in ("true", "false"):
        return text == "true"
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return text[1:-1]
    m = _EXPRESSION.fullmatch(text)
    if not m:
        raise ValueError(f"cannot evaluate {text!r}")
    sign, num, den, _pt = m.groups()
    value = math.sqrt(2) if num == "sqrt2" else float(num)
    if den:
        value /= math.sqrt(2) if den == "sqrt2" else float(den)
    return -value if sign else value


def read_params(font: str) -> Params:
    """Every `name:=value;` of sources/knuth/<font>.mf but font_identifier."""
    text = (KNUTH / f"{font}.mf").read_text(encoding="latin-1")
    text = re.sub(r"%.*", "", text)  # no driver has a % inside a string
    size = _FONT_SIZE.search(text)
    if not size:
        raise ValueError(f"no font_size in {font}.mf")
    design_size = float(size.group(1))
    values: dict[str, Value] = {}
    assignments = _ASSIGNMENT.findall(text)
    if len(assignments) != text.count(":="):
        raise ValueError(f"{font}.mf: an assignment is not of the form name:=value;")
    for name, expression in assignments:
        if name == "font_identifier":
            continue
        value = _evaluate(expression)
        if name.endswith("#"):
            value /= design_size
        values[name] = value
    return Params(values, design_size)


def _literal(value: Value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    return str(int(value)) if value == int(value) else f"{value:.10f}"


def _sharp(points: float) -> str:
    """A length in points, written so that METAFONT gets Knuth's own number.

    Knuth writes most lengths as `x/36pt#`. METAFONT rounds x to 1/65536
    before dividing, so the decimal quotient can be one such unit off (cmbx6's
    `1.1/36pt#` is), enough to move pixels. Lengths of that form are written
    as Knuth writes them; others (interpolated ones) as decimals.
    """
    x = points * 36
    if abs(x - round(x, 4)) < 1e-8:
        return f"{round(x, 4):.10g}/36pt#"
    return f"{points:.10f}pt#"


def _parameter_lines(p: Params, **override: Value) -> list[str]:
    """`name:=value;` for every parameter of `p`, in order; `override` gives
    some of them other values."""
    lines = []
    for name, value in p.values.items():
        value = override.get(name, value)
        if name.endswith("#"):
            lines.append(f"{name}:={_sharp(value * p.design_size)};")
        else:
            lines.append(f"{name}:={_literal(value)};")
    return lines


def driver_text(
    p: Params,
    base: Literal["knuth", "overlay"],
    forced: dict[str, int] | None = None,
    omit: frozenset[str] = frozenset(),
) -> str:
    """A driver file for `p`; `forced` sets the overlay's branch hooks.

    The "knuth" driver runs Knuth's own files with the overlay's bulb
    deviations (other than `omit`) redefined after cmbase loads
    (tools.space.overlay.knuth_prelude): the shipped design under METAFONT.
    The "overlay" driver gets them from the overlay itself, so `omit` must
    be empty there; tools.space.generate runs an overlay without them."""
    base_file, target = BASES[base]
    if base == "overlay" and omit:
        raise ValueError("the overlay driver takes its deviations from the overlay")
    prelude = knuth_prelude(frozenset(omit)) if base == "knuth" else ""
    lines = [
        f"if unknown {base_file}: input {base_file} fi",
        *prelude.splitlines(),
        f'font_identifier:="CPM"; font_size {p.design_size:.10g}pt#;',
    ]
    lines += _parameter_lines(p)
    lines += [f"{name}:={_literal(v)};" for name, v in (forced or {}).items()]
    lines.append(f"generate {target}")
    return "\n".join(lines) + "\n"


def quote_driver_text(p: Params, omit: frozenset[str] = frozenset()) -> str:
    """A METAFONT driver for the straight quotes at `p` (cpmquote.mf's
    reference): Knuth's own romsub.mf with ligs=0, where he draws "Straight
    single quote" at oct"015" and "Straight double quotes" at oct"042"
    (tools.space.overlay.KNUTH_QUOTE_CODES maps them to ours), after his
    cmbase with the overlay's bulb deviations other than `omit` (as the
    "knuth" driver). The run draws romsub's other substitutes too."""
    if "ligs" not in p.values:
        raise ValueError("no ligs parameter to set to 0")
    lines = [
        "if unknown cmbase: input cmbase fi",
        *knuth_prelude(frozenset(omit)).splitlines(),
        f'font_identifier:="CPM"; font_size {p.design_size:.10g}pt#;',
    ]
    lines += _parameter_lines(p, ligs=0)
    lines += ["mode_setup; font_setup;", "input romsub;", "bye."]
    return "\n".join(lines) + "\n"
