"""CI's byte-identity check of independent builds of the committed masters.

    python -m tools.space.check_builds OUTPUT OUTPUT [...]

Each OUTPUT holds what `python -m tools.space.place --build-only` printed.
Fails (exit 1) unless there are at least two, every one has both sha256
values, they agree with each other, and they are the ones recorded in
sources/designspace/masters.json. Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MASTERS = Path(__file__).resolve().parents[2] / "sources" / "designspace" / "masters.json"
KINDS = ("ttf", "woff2")


def read_hashes(text: str) -> dict[str, str]:
    """{"ttf": ..., "woff2": ...} from --build-only's output; what is missing
    is left out."""
    return dict(re.findall(r"^(ttf|woff2) sha256 ([0-9a-f]{64})$", text, re.MULTILINE))


def check(outputs: dict[str, str], recorded: dict) -> list[str]:
    """One line per failure; none when the check passes. `outputs`: each
    build's printed text by its name; `recorded`: masters.json."""
    if len(outputs) < 2:
        return [f"FAIL: {len(outputs)} build(s) to compare, need two"]
    builds = {name: read_hashes(text) for name, text in outputs.items()}
    lines = []
    for kind in KINDS:
        key = f"{kind}_sha256"
        want = recorded.get("font", {}).get(key)
        got = {name: h.get(kind) for name, h in builds.items()}
        each = ", ".join(f"{name} {value}" for name, value in got.items())
        if not want:
            lines.append(f"FAIL: masters.json records no {key}")
        if None in got.values():
            lines.append(f"FAIL: no {kind} sha256 in a build's output: {each}")
        elif len(set(got.values())) > 1:
            lines.append(f"FAIL: the {kind} builds differ from each other (not reproducible): {each}")
        elif want and set(got.values()) != {want}:
            lines.append(
                f"FAIL: the {kind} builds agree but are not the recorded one "
                f"(this platform builds other bytes, or masters.json is stale): {each}; recorded {want}"
            )
    return lines


def main(argv: list[str] | None = None) -> int:
    paths = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    outputs = {str(p): p.read_text() for p in paths}
    lines = check(outputs, json.loads(MASTERS.read_text()))
    for line in lines or [f"ok: {len(outputs)} builds are byte-identical and as recorded"]:
        print(line)
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
