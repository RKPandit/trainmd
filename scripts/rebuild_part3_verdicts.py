"""Rebuild the Stage 4 Part 3 pre-registered verdicts FROM THE RELEASES ONLY and assert a byte-match.

The external-reviewer path for `docs/audits/stage4_part3_verdicts.md` (the per-sweep reports have
`scripts/rebuild_tables.py`; the verdicts span BOTH Part 3 sweeps, so they get their own command). It reads only
`results_release/stage4_part3_static/` and `results_release/stage4_part3_react/` — no `cases/`, no `results/`,
no importable registry — and renders the document with the same code and locked rules as
`python -m harness.prereg_part3 --write`.

    python scripts/rebuild_part3_verdicts.py                 # or: make verify-part3-verdicts
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--expect", type=Path, default=None,
                    help="committed verdicts document to byte-match (default: docs/audits/stage4_part3_verdicts.md "
                         "under project-root)")
    a = ap.parse_args()
    sys.path.insert(0, str(a.project_root))
    from harness import prereg_part3 as p3

    expect = a.expect or (a.project_root / p3.VERDICTS_DOC)
    try:
        got = p3.combined_report_from_release(a.project_root)
    except FileNotFoundError as e:
        print(f"rebuild_part3_verdicts: FAIL — {e}", file=sys.stderr)
        return 2
    want = expect.read_text()
    if got != want:
        diff = difflib.unified_diff(want.splitlines(), got.splitlines(), str(expect), "rebuilt-from-releases",
                                    lineterm="", n=1)
        print("\n".join(list(diff)[:80]), file=sys.stderr)
        print(f"rebuild_part3_verdicts: FAIL — the releases do NOT reproduce {expect} byte-for-byte.", file=sys.stderr)
        return 1
    print(f"rebuild_part3_verdicts: OK — {expect.name} reproduces from the releases alone "
          f"({', '.join(p3.PART3_SWEEPS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
