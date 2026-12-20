#!/usr/bin/env python3
"""What do the non-LLM baselines achieve on the IMAGE workload? — DESCRIPTIVE (Part 3, 230 cases).

B1 (final-epoch visible metric outside mean ± 2 SD of the case's public image reference band), B0 ∨ B1 (nonzero exit
OR B1) and B2 (config delta against the image workload's clean resolved config) on the 230 image cases, over three
fault subsets, each with all 104 controls (20 healthy + 84 benign):
  (i)   all 126 faults (the channel-mismatch crash included),
  (ii)  the 108 non-crash faults,
  (iii) the 72 leakage + metric-inflation faults (both key variants) — with the ReAct STATS-arm rows of Haiku 4.5,
        Sonnet 5 thinking off and GPT-5.6 Luna medium beside it;
  (iv)  all 126 faults again, in the full agent-value layout (identification and verified repair included), with the
        STATIC stats-arm rows of the same three conditions — the image block of the paper's agent-versus-alarm table.
        Added 2026-12-19; (i)–(iii) are unchanged. On 2026-12-21 a GPT-5.6 Luna none row was appended to (iv) only;
        every earlier line of the report is unchanged.

Every statistic is `scripts/agent_value_table.summarize`, unchanged (the definitions of the existing agent-value
reports): detection = unweighted mean over mechanisms of the end-to-end detection rate on faulty cases; false
alarms over controls, healthy and benign separately; J = detection − false alarms; 95% case-bootstrap intervals
(10,000 resamples), with the exact Clopper–Pearson treatment at rates of exactly 0 or 1 and for deterministic
baselines (marked † / ‡). Descriptive only: no test, no verdict, nothing pre-registered.

Baselines read only each case's agent-visible surface and are graded by the frozen scorer, which reads the hidden
card — so they need the local `cases/` (read-only). Agent rows come from the local releases (read-only).

    python scripts/agent_value_part3.py --data-root /path/to/checkout-with-cases-and-releases [--write]
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import prereg_part3 as p3  # noqa: E402
from harness import sweep_stats as ss  # noqa: E402

_spec = importlib.util.spec_from_file_location("agent_value_table", ROOT / "scripts" / "agent_value_table.py")
avt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(avt)

OUT = ROOT / "docs" / "audits" / "agent_value_part3.md"
BASELINES = [("B1 band, final epoch (public band)", "b1"),
             ("B0 ∨ B1 (nonzero exit or final metric outside the band)", "b01"), ("B2 config delta", "b2")]
SUBSETS = [("(i) all 126 faults + 104 controls", lambda m: True),
           ("(ii) 108 non-crash faults + 104 controls", lambda m: m not in p3.CRASH_MECHANISMS),
           ("(iii) 72 leakage + metric-inflation faults + 104 controls", lambda m: m in p3.SILENT_MECHANISMS)]
AGENT_CONDITIONS = (p3.HAIKU, p3.SONNET_OFF, p3.LUNA_MED)
IV_CONDITIONS = AGENT_CONDITIONS + (p3.LUNA_NONE,)     # (iv) only: Luna none appended 2026-12-21
EXPECT = {"cases": 230, "faulty": 126, "noncrash": 108, "silent": 72, "controls": 104, "healthy": 20, "benign": 84}


def subset(recs, keep_mech):
    return [r for r in recs if r.get("_tier") == "control" or keep_mech(ss.mechanism_of(r["_op"]))]


def _counts(recs) -> dict:
    cases = {r["case_id"]: r for r in recs}
    f = [r for r in cases.values() if r.get("_tier") != "control"]
    c = [r for r in cases.values() if r.get("_tier") == "control"]
    m = [ss.mechanism_of(r["_op"]) for r in f]
    return {"cases": len(cases), "faulty": len(f), "noncrash": sum(x not in p3.CRASH_MECHANISMS for x in m),
            "silent": sum(x in p3.SILENT_MECHANISMS for x in m), "controls": len(c),
            "healthy": sum(not r.get("_benign_form") for r in c), "benign": sum(bool(r.get("_benign_form")) for r in c)}


def _table(rows):
    L = ["| contestant | cases | detection (by mechanism) | false alarms: healthy (20) | false alarms: benign (84) "
         "| false alarms: all (104) | J = detection − false alarms |", "|---|---|---|---|---|---|---|"]
    for name, s in rows:
        L.append(f"| {name} | {s['n_cases']} | {avt._fmt(s['det'])} | {avt._fmt(s['far_h'])} | {avt._fmt(s['far_b'])} "
                 f"| {avt._fmt(s['far'])} | {avt._fmt(s['j'])} |")
    return L


def _section_iv(base, agents) -> list[str]:
    """(iv): all 126 faults + 104 controls in agent_value_table's full layout — the baselines, then the STATIC stats-arm
    rows (identification = the stored frozen-scorer verdict; baselines are scored live by the same scorer)."""
    rows = [(label, avt.summarize(base[key], verified_repair=False)) for label, key in BASELINES]
    for cond in IV_CONDITIONS:
        recs = [r for r in agents if r["_agent"] == p3.STATIC and r["_anchor"] == p3.STATS and p3._matches(r, cond)]
        rows.append((f"{p3.CONDITION_NAMES[cond]} · static · stats", avt.summarize(recs)))
    mechs = sorted({m for _, s in rows for m in s["per_mech"]})
    L = ["## (iv) all 126 faults + 104 controls — full layout, static stats arm (added 2026-12-19)", "",
         "The same baselines on all 126 faults (the crash included) beside the STATIC stats-arm rows, in the layout of "
         "the workload-1 agent-value reports (`scripts/agent_value_table._main_table`): identification is the stored "
         "frozen-scorer verdict for agents and is scored live by the same scorer for the baselines (B1 and B0 ∨ B1 "
         "state no fault class, so 0 by construction); repair is verified recovery (agents only). Descriptive only.", ""]
    L += avt._main_table(rows) + ["", "Detection / identification by mechanism (point; trials):", "",
                                  "| contestant | " + " | ".join(mechs) + " |", "|" + "---|" * (len(mechs) + 1)]
    for name, s in rows:
        L.append(f"| {name} | " + " | ".join(
            f"{s['per_mech'][m][0]:.2f} / {s['per_mech'][m][1]:.2f} ({s['per_mech'][m][2]})" if m in s["per_mech"]
            else "—" for m in mechs) + " |")
    L += ["", "The GPT-5.6 Luna none row was appended on 2026-12-21 (each row's bootstrap has its own fixed seed, so the "
          "earlier rows are unchanged)."]
    return L + [""]


def build(data_root: Path) -> str:
    agents = []
    for n in p3.PART3_SWEEPS:
        agents += [r for r in ss.load_from_release(data_root / "results_release" / n) if not r["_exploratory"]]
    case_ids = {r["case_id"] for r in agents}
    base = {key: avt.baseline_records(data_root, key, case_ids) for _, key in BASELINES}
    got = _counts(base["b1"])
    if got != EXPECT:
        raise SystemExit(f"agent_value_part3: case counts {got} != the Part 3 design {EXPECT}")
    stats_rows = {}
    for cond in AGENT_CONDITIONS:
        recs = [r for r in agents if r["_agent"] == p3.REACT and r["_anchor"] == p3.STATS and p3._matches(r, cond)]
        stats_rows[cond] = recs

    L = ["# Baselines on the image workload (Stage 4 Part 3) — DESCRIPTIVE", "",
         "> Machine-generated by `python scripts/agent_value_part3.py --write`; do NOT hand-edit. **Descriptive only** "
         "(no test, no verdict, not pre-registered; written 2026-12-17, after the Part 3 verdicts). Baselines: B1 = the "
         "final-epoch visible metric outside mean ± 2 SD of the case's public image reference band (the knowledge the "
         "stats arm is given); B0 ∨ B1 = nonzero exit OR B1, per case from its own outputs; B2 = any difference between "
         "the run's resolved config and the image workload's clean resolved config (declared workload knowledge). All "
         "read only the agent-visible surface and are graded end-to-end by the frozen scorer. Statistics are "
         "`scripts/agent_value_table.summarize`, unchanged: detection = unweighted mean over mechanisms (variants of a "
         "mechanism pooled); false alarms over controls (a stated `detected: true`); J = detection − false alarms; 95% "
         "case-bootstrap intervals (10,000 resamples); † = a rate of exactly 0 or 1 with the exact Clopper–Pearson "
         "interval over its unique cases; ‡ = a deterministic baseline's by-mechanism rate, the mean of the "
         "per-mechanism exact limits (for J: detection's exact limits minus the false-alarm rate's). Data: the 230 "
         "image cases (126 faulty = 7 operators × 3 strengths × 6 seeds; 104 controls = 20 healthy + 7 benign types "
         "× 12) and the local releases `results_release/stage4_part3_{static,react}/`.", ""]
    for title, keep in SUBSETS:
        rows = [(label, avt.summarize(subset(base[key], keep), verified_repair=False)) for label, key in BASELINES]
        L += [f"## {title}", ""]
        if keep is SUBSETS[2][1]:
            for cond in AGENT_CONDITIONS:
                rows.append((f"{p3.CONDITION_NAMES[cond]} · ReAct · stats", avt.summarize(subset(stats_rows[cond], keep))))
        L += _table(rows) + [""]
        mechs = sorted({m for _, s in rows for m in s["per_mech"]})
        L += ["Detection by mechanism (point; cases or trials):", "",
              "| contestant | " + " | ".join(mechs) + " |", "|" + "---|" * (len(mechs) + 1)]
        for name, s in rows:
            L.append(f"| {name} | " + " | ".join(
                f"{s['per_mech'][m][0]:.2f} ({s['per_mech'][m][2]})" if m in s["per_mech"] else "—" for m in mechs)
                + " |")
        L.append("")
    L += ["**Reading this table.** B1 is the fair floor for the stats arm: it uses exactly the reference band that arm "
          "is shown. B2 flags every configuration difference, so its benign false-alarm rate is the cost of that "
          "policy, and it detects every fault whose injection is a config change. The channel-mismatch crash is in (i) "
          "only; B1 cannot see a crash (no metric), B0 ∨ B1 can. Agent rows are one trial per scheduled cell, the "
          "exploratory and pilot trials excluded; Luna medium is the condition H13–H15 use.", "",
          "**B1's detection on (iii) holds BY CONSTRUCTION, not by measurement.** The leakage and metric-inflation "
          "operators are positive-symptom faults, and their build guard (`build_guard_checks`, "
          "`operators/margins.positive_symptom_bar`) refuses to build a case unless its final visible metric is at "
          "least mean + 4σ + 1e-3 — strictly above B1's mean + 2σ band edge. So every one of the 72 cases is outside "
          "the band, and B1 = 1.000 on (iii) follows from the benchmark's design. For label corruption and LR decay "
          "the guard constrains only the HIDDEN metric (below tolerance); their visible values leaving the band "
          "(B1 = 1.00 on both) is an empirical result, not a guarantee."]
    L += [""] + _section_iv(base, agents)[:-1]      # appended: everything above is unchanged byte-for-byte
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", type=Path, default=ROOT, help="checkout holding cases/ and results_release/")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    md = build(a.data_root)
    if a.write:
        OUT.write_text(md)
        print(f"wrote {OUT}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
