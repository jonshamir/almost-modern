"""How much rounding to a units-per-em grid moves TFM metrics.

All metric values are in em (TFM values are relative to the design size,
which is the em of Computer Postmodern at every optical size).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

TFM_PRECISION_EM = 2**-20  # TFM fix_word resolution, relative to the design size


@dataclass
class RoundingStats:
    upm: int
    count: int
    max_err_units: float
    mean_err_units: float
    exact_fraction: float

    @property
    def max_err_em(self) -> float:
        return self.max_err_units / self.upm


def _err(value: float, upm: int) -> float:
    scaled = value * upm
    return round(scaled) - scaled


def rounding_stats(values: Iterable[float], upm: int) -> RoundingStats:
    errs = [abs(_err(v, upm)) for v in values]
    if not errs:
        return RoundingStats(upm, 0, 0.0, 0.0, 1.0)
    return RoundingStats(
        upm=upm,
        count=len(errs),
        max_err_units=max(errs),
        mean_err_units=sum(errs) / len(errs),
        exact_fraction=sum(e <= TFM_PRECISION_EM * upm for e in errs) / len(errs),
    )


def line_drift(text: str, widths: Mapping[int, float], upm: int) -> float:
    """Signed accumulated rounding error, in font units, over a line of text."""
    return sum(_err(widths[ord(c)], upm) for c in text if ord(c) in widths)
