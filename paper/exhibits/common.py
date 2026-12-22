"""Shared helpers for the paper exhibits: data loading, the numbers registry, report parsing, LaTeX output.

Every exhibit is computed from the releases (results_release/<sweep>/, read-only) and the committed reports
(docs/audits/*.md), with the locked analysis code (harness/prereg_part3.py, harness/sweep_stats.py) unchanged.
Each exhibit asserts its numbers against a registered verdict or a committed report and stops if they differ.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper"
AUDITS = ROOT / "docs" / "audits"
DECIMALS = 3


class ExhibitMismatch(SystemExit):
    """An exhibit's number differs from its registered verdict or committed report: stop, write nothing."""


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise ExhibitMismatch(f"paper exhibits: STOP — {msg}")


# ---------------------------------------------------------------------------------------------- names
@lru_cache(maxsize=None)
def names() -> dict:
    return yaml.safe_load((PAPER / "display_names.yaml").read_text())


def name(section: str, key: str) -> str:
    table = names()[section]
    require(key in table, f"no display name for {section}.{key} in paper/display_names.yaml")
    return table[key]


def tname(section: str, key: str) -> str:
    """A label for a LaTeX table: the `tex` override from the names file if one exists, else the escaped name."""
    override = (names().get("tex") or {}).get(f"{section}.{key}")
    return override if override is not None else tex_text(name(section, key))


def hl(section: str, key: str) -> list[str]:
    """A column header as its lines: the LaTeX lines under `header_lines` in the names file (used verbatim) if given,
    else the one-line label (tname)."""
    lines = (names().get("header_lines") or {}).get(f"{section}.{key}")
    return list(lines) if lines else [tname(section, key)]


def stack(cols: list) -> list[list[str]]:
    """Header rows from per-column labels (a string or a list of lines), bottom-aligned."""
    cols = [[c] if isinstance(c, str) else list(c) for c in cols]
    n = max(len(c) for c in cols)
    cols = [[""] * (n - len(c)) + c for c in cols]
    return [[c[i] for c in cols] for i in range(n)]


def group_row(text: str, ncols: int, style: str = "textit") -> str:
    """A group header row spanning the whole table (raw LaTeX row for `booktabs`)."""
    return f"\\multicolumn{{{ncols}}}{{@{{}}l}}{{\\{style}{{{text}}}}} \\\\"


# ---------------------------------------------------------------------------------------------- data
class Data:
    """Read-only access to the local releases (records attached by harness.sweep_stats, exploratory excluded)."""

    def __init__(self, data_root: Path):
        self.root = Path(data_root)
        self._cache: dict = {}

    def release(self, sweep: str) -> Path:
        d = self.root / "results_release" / sweep
        require((d / "trials").is_dir(), f"release {sweep} not found under {self.root / 'results_release'}")
        return d

    def records(self, *sweeps: str) -> list[dict]:
        from harness import sweep_stats as ss
        out = []
        for s in sweeps:
            if s not in self._cache:
                self._cache[s] = [r for r in ss.load_from_release(self.release(s)) if not r.get("_exploratory")]
            out += self._cache[s]
        return out

    def all_records(self, sweep: str) -> list[dict]:
        from harness import sweep_stats as ss
        return ss.load_from_release(self.release(sweep))

    def cases(self, sweep: str) -> list[dict]:
        return [json.loads(p.read_text()) for p in sorted((self.release(sweep) / "cases").glob("*.json"))]

    def plan(self, sweep: str) -> dict:
        return yaml.safe_load((self.release(sweep) / f"{sweep}_plan.yaml").read_text())


# ---------------------------------------------------------------------------------------------- numbers
class Numbers:
    """Every number printed in an exhibit, with its source and how it was computed (paper/numbers.json)."""

    def __init__(self):
        self.entries: dict = {}

    def add(self, key: str, value, printed: str, source: str, how: str) -> str:
        require(key not in self.entries, f"duplicate number key {key}")
        v = round(value, 6) if isinstance(value, float) else value
        self.entries[key] = {"value": v, "printed": printed, "source": source, "how": how}
        return printed

    def dumps(self) -> str:
        return json.dumps(self.entries, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------------------------- formatting
def f3(x) -> str:
    """Plain 3-decimal string (the committed reports' precision), '-' for negatives (ASCII)."""
    s = f"{x:.{DECIMALS}f}"
    return "0.000" if s == "-0.000" else s


def pct(x) -> str:
    """A rate as a percentage with one decimal ('88.9%'), as printed in numbers.json; tables escape the '%'."""
    return f"{100 * x:.1f}%"


def tex_pct(x) -> str:
    return pct(x).replace("%", r"\%")


def count_from_rate(rate: float, n: int, what: str) -> int:
    """The number of flagged trials behind a committed 3-decimal rate over n trials — required to be unique."""
    ks = [k for k in range(n + 1) if f3(k / n) == f3(rate)]
    require(len(ks) == 1, f"{what}: rate {f3(rate)} over {n} trials maps to {ks}")
    return ks[0]


def tex_num(s: str) -> str:
    return f"$-${s[1:]}" if s.startswith("-") else s


def tex_ci(lo, hi) -> str:
    return f"[{tex_num(f3(lo))}, {tex_num(f3(hi))}]"


def same3(got: float, want: str, what: str) -> None:
    """`got` printed at the reports' precision must equal the committed string `want` (sign '+' ignored)."""
    w = want.lstrip("+")
    require(f3(got) == ("0.000" if w == "-0.000" else w), f"{what}: computed {f3(got)}, committed {want}")


def close(got: float, want: float, what: str, tol: float = 1e-9) -> None:
    require(abs(got - want) <= tol, f"{what}: {got!r} != {want!r}")


TEX_ESCAPES = {"&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#"}


def tex_text(s: str) -> str:
    return "".join(TEX_ESCAPES.get(c, c) for c in s)


def booktabs(colspec: str, header: list[list[str]], body: list, note: str | None = None,
             cmidrules: list[str] | None = None) -> str:
    """A booktabs tabular fragment (no float, no caption: the paper carries those). `body` items are row lists or
    the strings 'midrule' / 'addlinespace', or a raw-LaTeX string starting with a backslash (e.g. a \\cmidrule).
    Header rows may contain raw LaTeX (e.g. \\multicolumn); `cmidrules` go after the first header row."""
    L = [f"% Generated by `make paper-exhibits`; do not edit. Labels: paper/display_names.yaml.",
         f"\\begin{{tabular}}{{{colspec}}}", "\\toprule"]
    for i, h in enumerate(header):
        L.append(" & ".join(h) + r" \\")
        if i == 0 and cmidrules:
            L.append(" ".join(cmidrules))
    L.append("\\midrule")
    for row in body:
        if row == "midrule":
            L.append("\\midrule")
        elif row == "addlinespace":
            L.append("\\addlinespace")
        elif isinstance(row, str):
            L.append(row)
        else:
            L.append(" & ".join(row) + r" \\")
    L += ["\\bottomrule", "\\end{tabular}"]
    if note:
        L.append(note)
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------------------------- reports
NUM = r"[+-]?\d+\.\d+"
VAL_RE = re.compile(rf"^\s*({NUM})(?:\s*\[({NUM}),\s*({NUM})\])?")


def parse_val(cell: str) -> tuple[float, float | None, float | None]:
    m = VAL_RE.match(cell)
    require(m is not None, f"not a value: {cell!r}")
    p, lo, hi = m.groups()
    return float(p), (float(lo) if lo else None), (float(hi) if hi else None)


def val_str(cell: str) -> str:
    """The value part of a report cell, as printed (point, or 'point [lo, hi]'), without markers."""
    m = VAL_RE.match(cell)
    require(m is not None, f"not a value: {cell!r}")
    return m.group(0).strip()


@lru_cache(maxsize=None)
def md_tables(rel: str) -> list[dict]:
    """Every markdown table in a committed report: {'headings': [...], 'header': [...], 'rows': [[...]]}."""
    path = ROOT / rel
    require(path.exists(), f"committed report {rel} missing")
    out, headings, cur = [], [], None
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            headings = headings[:level - 1] + [line.lstrip("#").strip()]
            cur = None
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cur is None:
                cur = {"headings": list(headings), "header": cells, "rows": []}
                out.append(cur)
            elif not all(set(c) <= set("-:") for c in cells):
                cur["rows"].append(cells)
        else:
            cur = None
    return out


def md_row(rel: str, first: str, heading: str | None = None, header_has: str | None = None) -> dict:
    """The unique row whose first cell is `first` (optionally under a heading containing `heading`, in a table whose
    header contains `header_has`), as {column: cell}."""
    hits = []
    for t in md_tables(rel):
        if heading and not any(heading in h for h in t["headings"]):
            continue
        if header_has and not any(header_has in c for c in t["header"]):
            continue
        for r in t["rows"]:
            if r[0] == first:
                hits.append(dict(zip(t["header"], r)))
    require(len(hits) == 1, f"{rel}: expected one row '{first}' (heading {heading!r}), found {len(hits)}")
    return hits[0]


# ---------------------------------------------------------------------------------------------- privacy scan
def identifying_strings() -> list[str]:
    """Strings that would identify the author or the repository, read from the environment at run time (never
    stored in the repository): git user name and e-mail, the remote's owner and repository name, the home path."""
    out = set()

    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()
        except OSError:
            return ""
    for v in (git("config", "user.name"), git("config", "user.email")):
        if v:
            out.add(v)
            out.update(p for p in re.split(r"[\s@.]+", v) if len(p) >= 4)
    url = git("remote", "get-url", "origin")
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", url)
    if m:
        out.update({m.group(1), f"{m.group(1)}/{m.group(2)}"})
    home = os.path.expanduser("~")
    if home and home != "~":
        out.add(home)
        out.add(Path(home).name)
    out.update({"github.com", "/Users/", "/home/"})
    return sorted(s for s in out if len(s) >= 4)


INTERNAL = [r"\bH\d+[a-z]?\b", r"Stage\s*\d", r"Part\s*\d", r"\bB[0-3F]\b", r"ReAct", r"\breact\b", r"\bstatic\b",
            r"off\.v2|stats\.v2|rule\.v2", r"claude-|gpt-\d", r"data_leakage|metric_inflation|label_corruption"]
APPENDIX_ALLOWED = [r"\bH\d+[a-z]?\b"]          # the appendix table may keep hypothesis IDs


def scan(text: str, where: str, appendix: bool, also_allowed: tuple[str, ...] = ()) -> list[str]:
    """Problems in one exhibit file. `also_allowed` names INTERNAL patterns this one file may contain (exact pattern
    strings; build.SCAN_ALSO_ALLOWED keeps the per-file list). The identifying-string check is never skipped."""
    problems = []
    low = text.lower()
    for s in identifying_strings():
        if s.lower() in low:
            problems.append(f"{where}: contains an identifying string (author / repository / home path)")
            break
    for pat in INTERNAL:
        if (appendix and pat in APPENDIX_ALLOWED) or pat in also_allowed:
            continue
        if re.search(pat, text):
            problems.append(f"{where}: internal name matching /{pat}/")
    return problems
