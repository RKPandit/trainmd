"""EXPLORATORY, post hoc: leave one training seed of the faulty cases out of the two main Study 2 comparisons
(H13a, H13b). Written 2026-12-21, AFTER the Part 3 verdicts; it re-emits no registered verdict and changes none.

Why. Every fault type is built on the same training seeds (42–47) at each strength, so faulty cases of different
fault types share seeds (LIMITATIONS L45, item 3) and no registered analysis looks at that reuse. The question here
is narrower: does one training seed drive the two main comparisons of Study 2?

What. GPT-5.6 Luna, medium minus none, no statistics:
  H13a — static review, the four non-crash fault types (108 faulty cases), clause "via false alarms";
  H13b — tool use, data leakage + metric inflation (72 faulty cases), clause "via misses".
For each training seed of the faulty cases (as found in the records' release metadata, `_seed`), every faulty case
built on that seed is removed — all fault types, strengths and naming variants — and the comparison is repeated.
Everything else is as registered: all 104 controls, the registered fault types (the screen is NOT re-run),
B = 10,000, the registered seeds (H13a 20261001, H13b 20261002), the 95% percentile interval, the two-sided
bootstrap p and the H13 clause rule (the predicted part's lower bound > 0 and the part ≥ half of ΔJ). No Holm
correction and no verdict.

Engine. The paired resampling loop is IMPORTED from scripts/part3_variant_sensitivity.py (`paired_clustered`, run with
one case per cluster, which that script shows to be exactly the registered `p3.paired`). Guard: with all cases the
script must reproduce the registered H13a and H13b estimates, intervals, p-values and clause components exactly, and
the locked code must re-render docs/audits/stage4_part3_verdicts.md byte-for-byte; otherwise it refuses to write.
Nothing is copied from harness/prereg_part3.py; it is not edited.

Reads ONLY the local releases results_release/stage4_part3_{static,react}/ (read-only). Aggregate numbers only — no
case ids, no hidden labels.

    python scripts/part3_seed_leaveout.py [--release-root DIR] [--write | --check]
    (make verify-part3-seed-leaveout)
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from harness import prereg_part3 as p3  # noqa: E402
from harness import sweep_stats as ss  # noqa: E402
from harness.prereg_part2 import percentile_ci, two_sided_p  # noqa: E402
import part3_variant_sensitivity as pvs  # noqa: E402

OUT = ROOT / "docs" / "audits" / "stage4_part3_seed_leaveout.md"
VERDICTS = ROOT / p3.VERDICTS_DOC
IDENT = lambda c: c  # noqa: E731  — one case per cluster: the registered draw
# name, protocol, registered seed, clause, the component the clause predicts
COMPARISONS = (("H13a", p3.STATIC, 20261001, "via false alarms", "FA"),
               ("H13b", p3.REACT, 20261002, "via misses", "DET"))
PART = {"FA": "fewer false alarms", "DET": "higher detection"}


def usable(r) -> bool:
    return not ((r.get("conditions") or {}).get("pilot") or r.get("_exploratory"))


def faulty_seeds(recs) -> dict:
    """{training seed: number of faulty cases built on it} over the usable faulty records."""
    cases = {}
    for r in recs:
        if r.get("_tier") == "control" or not usable(r):
            continue
        seed = r.get("_seed")
        if seed is None:
            raise ValueError("a faulty case has no seed in its release metadata")
        if cases.setdefault(r["case_id"], seed) != seed:
            raise ValueError("one case id maps to two seeds")
    out: dict = {}
    for seed in cases.values():
        out[seed] = out.get(seed, 0) + 1
    return dict(sorted(out.items()))


def drop_seed(recs, seed) -> list:
    """The records without any faulty case built on `seed` (controls are kept)."""
    return [r for r in recs if r.get("_tier") == "control" or r.get("_seed") != seed]


def comparison(recs, registered: dict, name: str, agent: str, seed: int, comp: str) -> dict:
    """ΔJ (medium − none) with its interval and p, and the predicted part with its interval, the registered way."""
    lower, upper = p3.Side(recs, p3.LUNA_NONE, {agent}, p3.OFF), p3.Side(recs, p3.LUNA_MED, {agent}, p3.OFF)
    mechs = registered[name]["mechanisms"]
    b = pvs.paired_clustered(lower, upper, mechs, seed, IDENT)
    _fs, cs = p3._strata(lower, upper, mechs)
    lo, hi = percentile_ci(b["boots"]["J"])
    plo, phi = percentile_ci(b["boots"][comp])
    part = b["d_fa"] if comp == "FA" else b["d_det"]
    return {"delta": b["delta"], "lo": lo, "hi": hi, "p": two_sided_p(b["boots"]["J"]), "part": part,
            "part_lo": plo, "part_hi": phi, "met": plo > 0 and part >= p3.CLAUSE_SHARE * b["delta"],
            "faulty": sum(b["cases"].values()), "controls": sum(len(v) for v in cs.values())}


def reproduction_problems(registered: dict, full: dict, rendered: str, committed: str) -> list:
    problems = []
    if rendered != committed:
        problems.append(f"the locked code does not reproduce {p3.VERDICTS_DOC} byte-for-byte")
    for name, _agent, _seed, clause, _comp in COMPARISONS:
        r = registered.get(name)
        if r is None or not r.get("testable"):
            problems.append(f"{name}: not a testable registered result")
            continue
        cl = r["clause"]
        want = pvs._rounded((r["delta"], r["lo"], r["hi"], r["p"], cl["point"], cl["lo"], cl["hi"], cl["met"],
                             cl["name"]))
        g = full[name]
        got = pvs._rounded((g["delta"], g["lo"], g["hi"], g["p"], g["part"], g["part_lo"], g["part_hi"], g["met"],
                            clause))
        if want != got:
            problems.append(f"{name}: all-cases run {got} != registered {want}")
    return problems


def load(release_root: Path) -> list:
    recs = []
    for n in p3.PART3_SWEEPS:
        recs += ss.load_from_release(p3.release_dir(release_root, n))
    return recs


def build(release_root: Path, committed_verdicts: str) -> tuple[str, list]:
    recs = load(release_root)
    registered = p3.part3_verdicts(recs)
    rendered = p3.combined_report_from_release(release_root)
    full = {name: comparison(recs, registered, name, agent, seed, comp)
            for name, agent, seed, _clause, comp in COMPARISONS}
    problems = reproduction_problems(registered, full, rendered, committed_verdicts)
    if problems:
        return "", problems
    seeds = faulty_seeds(recs)
    runs = {}
    for s in seeds:
        reduced = drop_seed(recs, s)
        runs[s] = {name: comparison(reduced, registered, name, agent, seed, comp)
                   for name, agent, seed, _clause, comp in COMPARISONS}
    return render(registered, full, seeds, runs), []


# --------------------------------------------------------------------------- report

def _p(p: float) -> str:
    return pvs._p(p)


def _ci(point, lo, hi) -> str:
    return f"{point:.3f} [{lo:.3f}, {hi:.3f}]"


def _cells(c: dict) -> str:
    return (f"{c['faulty']} | {_ci(c['delta'], c['lo'], c['hi'])} | {_ci(c['part'], c['part_lo'], c['part_hi'])} | "
            f"{'yes' if c['met'] else '**no**'} | {_p(c['p'])}")


def render(registered, full, seeds, runs) -> str:
    rows = ["| none (as registered) | " + " | ".join(_cells(full[n]) for n, *_ in COMPARISONS) + " |"]
    rows += [f"| {s} | " + " | ".join(_cells(runs[s][n]) for n, *_ in COMPARISONS) + " |" for s in seeds]
    rng = []
    fails = []
    for name, *_rest in COMPARISONS:
        d = {s: runs[s][name]["delta"] for s in seeds}
        lo_s, hi_s = min(d, key=d.get), max(d, key=d.get)
        rng.append(f"- **{name}**: smallest gain in J {d[lo_s]:.3f} (seed {lo_s} left out), largest {d[hi_s]:.3f} "
                   f"(seed {hi_s} left out); as registered {full[name]['delta']:.3f}.")
        fails += [f"{name} without seed {s}" for s in seeds if not runs[s][name]["met"]]
    zero = [f"{name} without seed {s}" for name, *_ in COMPARISONS for s in seeds if runs[s][name]["lo"] <= 0]
    hdr_sub = " | ".join(f"{n}: faulty cases | {n}: gain in J [95% CI] | {n}: part from {PART[c]} [95% CI] | "
                         f"{n}: clause holds | {n}: p" for n, _a, _s, _cl, c in COMPARISONS)
    L = ["# Stage 4 Part 3 — leave one training seed out of H13a and H13b (EXPLORATORY, post hoc)", "",
         "> **EXPLORATORY - post hoc. Not pre-registered, not part of the Holm family, no verdict.** Written after the "
         "Part 3 verdicts (docs/audits/stage4_part3_verdicts.md); it neither changes nor re-emits them. "
         "Machine-generated by `python scripts/part3_seed_leaveout.py --write` from the local releases "
         "`results_release/stage4_part3_static/` and `results_release/stage4_part3_react/`; do NOT hand-edit.", "",
         "> **Why.** Every fault type is built on the same training seeds at each strength, so faulty cases of "
         "different fault types share seeds (LIMITATIONS L45, item 3). This asks whether one training seed drives "
         "the two main comparisons of Study 2.", "",
         "> **The one change.** For each training seed of the faulty cases, every faulty case built on that seed is "
         "removed (all fault types, strengths and naming variants) and the comparison is repeated. Everything else is "
         "as registered: GPT-5.6 Luna medium − none, no statistics; H13a static review on the four non-crash fault "
         "types, H13b tool use on data leakage + metric inflation (the registered fault types; the screen is not "
         f"re-run); all {full['H13a']['controls']} controls; B = {p3.N_BOOT:,}; the registered seeds (H13a 20261001, "
         "H13b 20261002); 95% percentile intervals; the two-sided bootstrap p (a p of exactly 0 is printed as "
         f"< {2 / p3.N_BOOT:.4f}). The predicted part is the registered clause's component: H13a fewer false alarms "
         "(FA(none) − FA(medium)), H13b higher detection (DET(medium) − DET(none)). The clause holds if the part's "
         f"lower bound is above 0 and the part is at least {p3.CLAUSE_SHARE} × the gain in J. No Holm correction.", "",
         "**Training seeds of the faulty cases found in the records** (faulty cases per seed, all fault types): "
         + ", ".join(f"{s} ({n})" for s, n in seeds.items()) + ".", "",
         "| seed left out | " + hdr_sub + " |", "|---|" + "---|" * (5 * len(COMPARISONS)), *rows, "",
         "**Range of the gain in J over the runs that leave one seed out:**", "", *rng, "",
         "**Runs in which the clause does not hold:** " + (", ".join(fails) if fails else "none") + ".", "",
         "**Runs whose gain-in-J interval reaches 0:** " + (", ".join(zero) if zero else "none") + ".", "",
         "**Reproduction check.** The row *none (as registered)* is computed by the imported engine on all cases and "
         "equals the registered H13a and H13b estimates, intervals, p-values and clause components exactly; the "
         "locked code re-renders docs/audits/stage4_part3_verdicts.md byte-for-byte. Both are asserted when this "
         "document is generated.", ""]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="EXPLORATORY Part 3: leave one training seed out of H13a and H13b")
    ap.add_argument("--release-root", type=Path, default=ROOT, help="directory holding results_release/ (read-only)")
    ap.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(ROOT)} (otherwise print)")
    ap.add_argument("--check", action="store_true", help=f"byte-match against the committed {OUT.relative_to(ROOT)}")
    a = ap.parse_args(argv)
    missing = [n for n in p3.PART3_SWEEPS if not (p3.release_dir(a.release_root, n) / "trials").is_dir()]
    if missing:
        print(f"part3_seed_leaveout: FAIL — no release for {missing}", file=sys.stderr)
        return 2
    md, problems = build(a.release_root, VERDICTS.read_text())
    if problems:
        print("part3_seed_leaveout: REFUSING — the registered values do not reproduce:\n  " + "\n  ".join(problems),
              file=sys.stderr)
        return 1
    if a.check:
        want = OUT.read_text()
        if md != want:
            diff = difflib.unified_diff(want.splitlines(), md.splitlines(), str(OUT.relative_to(ROOT)),
                                        "rebuilt-from-releases", lineterm="", n=1)
            print("\n".join(list(diff)[:80]), file=sys.stderr)
            print(f"part3_seed_leaveout: FAIL — {OUT.relative_to(ROOT)} does not reproduce byte-for-byte.",
                  file=sys.stderr)
            return 1
        print(f"part3_seed_leaveout: OK — {OUT.relative_to(ROOT)} reproduces from the releases alone.")
        return 0
    if a.write:
        OUT.write_text(md)
        print(f"wrote {OUT}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
