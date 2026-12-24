"""The floor/ceiling audit (spec §6) lists every call site in the programs in scope."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNUTH = ROOT / "sources" / "knuth"
AUDIT = ROOT / "notes" / "phase1-floor-ceiling.md"

IN_SCOPE = ["cmbase", "roman", "romanu", "romanl", "greeku", "romand", "romanp",
            "romspl", "romspu", "punct", "accent", "romlig", "comlig", "romsub"]


# A METAFONT symbolic token is a run of letters and underscores, so
# `2ceiling` (cmbase.mf:303) is a call; `\b` would miss it after a digit.
CALL = re.compile(r"(?<![A-Za-z_])(floor|ceiling)(?![A-Za-z_])")


def test_audit_covers_every_site():
    sites = {f"{f}.mf:{n}" for f in IN_SCOPE
             for n, line in enumerate((KNUTH / f"{f}.mf").read_text().splitlines(), 1)
             if CALL.search(line.split("%")[0])}
    assert len(sites) == 16  # spec §6 counted 15; it missed cmbase.mf:303
    rows = set(re.findall(r"^\| `?(\w+\.mf:\d+)`? \|", AUDIT.read_text(), re.M))
    assert rows == sites
