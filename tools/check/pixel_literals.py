"""The literal-constant search of the floor/ceiling audit (notes/phase1-floor-ceiling.md §2).

Finds every literal number next to a sign or a comparison in the programs in
scope, with comments removed, and puts each hit in one category: a row of
the audit's §1 or §2 table, or one of the listed exclusions. A hit that fits
none is "unclassified"; tests/test_floor_ceiling_audit.py requires there to
be none and the counts in the notes to be these.

    python -m tools.check.pixel_literals           # counts by category
    python -m tools.check.pixel_literals --list    # every hit, with its category
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass

from tools.check.make_reference import KNUTH, ROOT

AUDIT = ROOT / "notes" / "phase1-floor-ceiling.md"
FILES = ["cmbase", "roman", "romanu", "romanl", "greeku", "romand", "romanp",
         "romspl", "romspu", "punct", "accent", "romlig", "comlig", "romsub"]  # fmt: skip

NUM = r"(\d+(?:\.\d+)?|\.\d+)"
# not a coefficient (.5u, 2vair), a sharp value, a mediation, a call, a
# fraction or part of a longer number
TAIL = r"(?![\w#\[(./\d])"
HEAD = r"(?<![\w.#'\])@$])"
PATTERNS = [
    re.compile(r"[+-]\s*" + NUM + TAIL),  # 1. a signed literal: h+1, -.9
    re.compile(HEAD + NUM + r"\s*[+-]"),  # 2. a literal, then a sign: 1+vround
    re.compile(r"[<>]=?\s*" + NUM + TAIL),  # 3. compared with a literal
    re.compile(HEAD + NUM + r"\s*[<>]"),  # 4. the same, literal first
]

# (key, description), in the order they are tried
CATEGORIES = [
    ("pen angle", "a pen angle in degrees: the second argument of `pos`/`penpos`"),
    ("other angle", "an angle in degrees elsewhere (`theta`, `angle`, `rotated`, `direction`)"),
    ("row", "a row of the §1 or §2 table"),
    ("proof marks", "proof marks, cmbase.mf:605–616 (`makebox`/`maketicks`), run only with `proofing>0`"),
    ("ligs test", "a `ligs` level test"),
    ("zero test", "a test against 0, a sign and not a pixel threshold"),
    ("math delimiters", "cmbase.mf:316–430, the math delimiter macros, which no program in scope calls"),
    ("loop or labels", "a loop bound or a label list"),
    ("ratio", "a dimensionless ratio (`gamma_`, `superness`)"),
    ("sharp", "a sharp (pt) value"),
]  # fmt: skip
POS_CALL = re.compile(r"(?:pen)?pos[\w@$']*\s*$")


@dataclass(frozen=True)
class Hit:
    file: str  # "romanl.mf"
    line: int
    col: int  # of the literal, in the line with its comment removed
    value: float
    patterns: tuple[int, ...]  # which of PATTERNS (1-4) found it
    code: str  # the line, comment removed


def code_of(line: str) -> str:
    """The line without its comment: `%` to the end, outside a string."""
    in_string = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_string = not in_string
        elif ch == "%" and not in_string:
            return line[:i]
    return line


def search() -> tuple[list[Hit], int]:
    """(the hits, one per literal, by file, line and column; the number of
    pattern matches, which counts a literal once per pattern that finds it)."""
    found: dict[tuple[str, int, int], list[int]] = {}
    codes: dict[tuple[str, int], str] = {}
    matches = 0
    for f in FILES:
        name = f"{f}.mf"
        text = (KNUTH / name).read_text(encoding="latin-1")
        for n, line in enumerate(text.splitlines(), 1):
            code = code_of(line)
            codes[(name, n)] = code
            for k, pattern in enumerate(PATTERNS, 1):
                for m in pattern.finditer(code):
                    matches += 1
                    found.setdefault((name, n, m.start(1)), []).append(k)
    hits = [
        Hit(f, n, c, float(re.match(NUM, codes[(f, n)][c:])[0]), tuple(ps), codes[(f, n)])
        for (f, n, c), ps in sorted(found.items())
    ]
    return hits, matches


def _statement(code: str, col: int) -> str:
    start = code.rfind(";", 0, col) + 1
    end = code.find(";", col)
    return code[start : end if end >= 0 else len(code)]


def _pos_angle(code: str, col: int) -> bool:
    """Whether the literal at `col` is in the second argument of a pos or
    penpos call."""
    depth, commas = 0, 0
    for i in range(col - 1, -1, -1):
        ch = code[i]
        if ch in ")]":
            depth += 1
        elif ch in "([":
            if depth == 0:
                return ch == "(" and commas == 1 and bool(POS_CALL.search(code[:i]))
            depth -= 1
        elif ch == "," and depth == 0:
            commas += 1
        elif ch == ";" and depth == 0:
            return False
    return False


def classify(hit: Hit, rows: set[tuple[str, int]]) -> str:
    """The first category of CATEGORIES the hit fits, or "unclassified"."""
    statement = _statement(hit.code, hit.col)
    if _pos_angle(hit.code, hit.col):
        return "pen angle"
    if re.search(r"\b(angle|theta_?|rotated|direction)\b", statement):
        return "other angle"
    if (hit.file, hit.line) in rows:
        return "row"
    if hit.file == "cmbase.mf" and 605 <= hit.line <= 616:
        return "proof marks"
    if re.search(r"\bligs\b", statement):
        return "ligs test"
    if hit.value == 0 and set(hit.patterns) & {3, 4}:
        return "zero test"
    if hit.file == "cmbase.mf" and 316 <= hit.line <= 430:
        return "math delimiters"
    if re.search(r"\bstep\b|\blabels\(", statement):
        return "loop or labels"
    if re.search(r"gamma_|superness", statement):
        return "ratio"
    if "#" in statement:
        return "sharp"
    return "unclassified"


def _lines(text: str) -> list[int]:
    lines = []
    for a, b in re.findall(r"(\d+)(?:–(\d+))?", text):
        lines += range(int(a), int(b or a) + 1)
    return lines


def audit_rows(text: str | None = None) -> set[tuple[str, int]]:
    """(file, line) of every site that a row of the audit's §1 or §2 table
    names in its first two cells: `file.mf:N` (§1), or `file.mf` followed by
    lines and ranges (`romanu.mf` 344, 346 or 617–624) up to the next file
    or the end of the cell (§2)."""
    text = AUDIT.read_text() if text is None else text
    section = text.split("## 1.")[1].split("## 3.")[0]
    rows = set()
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("|---"):
            continue
        for cell in line.split("|")[1:3]:
            for f, n in re.findall(r"`(\w+\.mf):(\d+)`", cell):
                rows.add((f, int(n)))
            for f, after in re.findall(r"`(\w+\.mf)`([^`|]*)", cell):
                rows |= {(f, n) for n in _lines(after)}
    return rows


def counts(hits: list[Hit], rows: set[tuple[str, int]]) -> Counter:
    return Counter(classify(h, rows) for h in hits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print every hit")
    args = ap.parse_args(argv)
    hits, matches = search()
    rows = audit_rows()
    if args.list:
        for h in hits:
            print(f"{h.file}:{h.line}:{h.col}\t{classify(h, rows)}\t{h.code.strip()}")
    print(f"{len(hits)} literals ({matches} pattern matches)")
    tally = counts(hits, rows)
    for key, description in CATEGORIES + [("unclassified", "none of these")]:
        print(f"- {tally.get(key, 0)}: {description}")
    return 1 if tally.get("unclassified") else 0


if __name__ == "__main__":
    raise SystemExit(main())
