"""EXPLORATORY, post hoc: the nine registered Part 3 tests WITHOUT the 36 neutral-name image cases; plus two
DESCRIPTIVE tables (detection by naming variant; Table 1 without the 18 neutral-name tabular cases).
Written 2026-12-20, AFTER the Part 3 verdicts; it re-emits no registered verdict and changes none.

Why. The agent's instruction names the workload, and for the neutral-name variants that name ends in `_neutral`
(LIMITATIONS L47). Several configurations detect the neutral-name variant more often than the descriptive one. The
question is whether the pre-specified Study 2 results depend on the neutral-name cases.

Neutral-name cases: the faulty cases whose operator id contains `_neutral` (image: silent.pixel_tag_leakage_neutral.v1
and silent.confident_subset_neutral.v1, 18 cases each; tabular: silent.data_leakage_neutral.v1, 18 cases).

Part 1 (EXPLORATORY). For each of the nine registered tests (H13a, H13b, H14 ×3, H15, H16 ×2, H17):
  (a) as registered, from the LOCKED code (`part3_verdicts`), checked against the committed
      docs/audits/stage4_part3_verdicts.md byte-for-byte; and
  (b) the same procedure on the records with the 36 neutral-name faulty cases removed.
Everything else is as registered: the 104 controls, the fault types and configurations that qualified in the
registered analysis (the screens are NOT re-run for the test), B = 10,000, the registered seeds, `percentile_ci`,
`two_sided_p`, each test's own rule (H15's intersection–union p, H16's share f_J with its own p), the H13 clause rule
(component lower bound > 0 and component ≥ half of ΔJ). Holm over the nine new p-values is exploratory, no verdict.
Separately, and for information only, the registered screens are re-run on the reduced records to say whether they
would select the same fault types (or, for H14 and H17, whether the unit would still be testable).

Engine. The resampling loops are IMPORTED from scripts/part3_variant_sensitivity.py (`engine`, `paired_clustered`,
`h16_clustered`), run with one case per cluster — which that script's own guard shows to be exactly the registered
procedure. Guard here: with ALL cases this engine must reproduce every registered estimate, interval and p exactly
(and the locked code must re-render the verdicts document byte-for-byte); otherwise the script refuses to write.
Nothing is copied from harness/prereg_part3.py; it is not edited.

Part 2 (DESCRIPTIVE). Detected trials / trials on the descriptive-name and the neutral-name variant, by protocol,
model configuration and statistics condition: image data leakage and metric inflation (Study 2), tabular data
leakage (Study 1, both experiments). "Detected" = the scored detection is correct (`scores.detection.correct`, the
quantity behind every J). Records as Table 2 counts them: no pilot, no exploratory trials.

Part 3 (DESCRIPTIVE). The six columns of Table 1 (tabular, static review, no statistics, GPT-5.6 Luna none and
medium; stage4_part2) without the 18 neutral-name tabular cases. The exhibit itself is not changed.

Reads ONLY the local releases results_release/stage4_part{1,2,2_react,3_static,3_react}/ (read-only). Aggregate
numbers only — no case ids, no hidden labels.

    python scripts/part3_names_sensitivity.py [--release-root DIR] [--write | --check]
    (make verify-part3-names-sensitivity)
"""
from __future__ import annotations

import argparse
import difflib
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from harness import prereg_part1 as pp1  # noqa: E402
from harness import prereg_part3 as p3  # noqa: E402
from harness import sweep_stats as ss  # noqa: E402
from harness.prereg_part2 import percentile_ci, two_sided_p  # noqa: E402
import part3_variant_sensitivity as pvs  # noqa: E402

OUT = ROOT / "docs" / "audits" / "stage4_part3_descriptive_names_sensitivity.md"
VERDICTS = ROOT / p3.VERDICTS_DOC
TESTS = pvs.TESTS
STUDY1 = (("Study 1, first experiment", ("stage4_part1",)),
          ("Study 1, second experiment", ("stage4_part2", "stage4_part2_react")))
EXPECTED_NEUTRAL = {"image": {"data_leakage": 18, "metric_inflation": 18}, "tabular": {"data_leakage": 18}}
IDENT = lambda c: c  # noqa: E731  — one case per cluster: the registered draw
COMPONENTS = (("fewer false alarms", "FA"), ("more detections", "DET"))
CLAUSE_COMPONENT = {"via false alarms": "FA", "via misses": "DET"}


def is_neutral(r) -> bool:
    return r.get("_tier") != "control" and "_neutral" in str(r.get("_op", ""))


def usable(r) -> bool:
    return not ((r.get("conditions") or {}).get("pilot") or r.get("_exploratory"))


def neutral_cases(recs) -> dict:
    out = defaultdict(set)
    for r in recs:
        if is_neutral(r) and usable(r):
            out[ss.mechanism_of(r["_op"])].add(r["case_id"])
    return {m: len(v) for m, v in sorted(out.items())}


def drop_neutral(recs) -> list:
    return [r for r in recs if not is_neutral(r)]


# --------------------------------------------------------------------------- part 1

def components(lower, upper, mechs, seed) -> dict:
    """ΔJ with BOTH components (ΔFA = fewer false alarms, ΔDET = more detections), each with its interval, from the
    registered paired draw (one case per cluster)."""
    b = pvs.paired_clustered(lower, upper, mechs, seed, IDENT)
    out = {"FA": b["d_fa"], "DET": b["d_det"], "delta": b["delta"]}
    for comp in ("FA", "DET"):
        out[comp + "_ci"] = percentile_ci(b["boots"][comp])
    return out


def h13_components(recs, registered) -> dict:
    out = {}
    for name, agent, seed in (("H13a", p3.STATIC, 20261001), ("H13b", p3.REACT, 20261002)):
        lower, upper = p3.Side(recs, p3.LUNA_NONE, {agent}, p3.OFF), p3.Side(recs, p3.LUNA_MED, {agent}, p3.OFF)
        c = components(lower, upper, registered[name]["mechanisms"], seed)
        clause = registered[name]["clause"]["name"]
        comp = CLAUSE_COMPONENT[clause]
        lo = c[comp + "_ci"][0]
        c["clause"] = clause
        c["met"] = lo > 0 and c[comp] >= p3.CLAUSE_SHARE * c["delta"]
        out[name] = c
    return out


def faulty_cases(name: str, r: dict) -> int:
    if name == "H15":
        return None
    return sum((r.get("cases") or r.get("clusters")).values())


def h15_cases(recs, registered) -> dict:
    agents = {p3.STATIC, p3.REACT}
    haiku, luna = p3.Side(recs, p3.HAIKU, agents, p3.OFF), p3.Side(recs, p3.LUNA_MED, agents, p3.OFF)
    fs, _ = p3._strata(haiku, luna, registered["H15"]["eligible"])
    return {m: len(v) for m, v in fs.items()}


def screens(res: dict) -> dict:
    """What the registered screen selects, per test: eligible fault types, or testable (H14, H17)."""
    out = {}
    for name in TESTS:
        r = res[name]
        if name in ("H13a", "H13b", "H15"):
            hr = r.get("headroom") or {}
            out[name] = ("eligible", tuple(sorted(m for m, d in hr.items() if d["eligible"])))
        elif name.startswith("H16"):
            out[name] = ("eligible", tuple(sorted(r.get("eligible") or [m for m, g in (r.get("gaps") or {}).items()
                                                                         if g >= p3.H16_MIN_GAP])))
        else:
            out[name] = ("testable", bool(r.get("testable")))
    return out


# --------------------------------------------------------------------------- parts 2 and 3

def config_label(r) -> str:
    m = r.get("model") or {}
    c = r.get("conditions") or {}
    bits = [m.get("model_id", "?")]
    eff = c.get("effort") or m.get("reasoning_effort")
    if eff:
        bits.append(f"effort {eff}")
    if c.get("thinking"):
        bits.append(f"thinking {c['thinking']}")
    return ", ".join(bits)


def variant_detection(recs, mechs) -> dict:
    """{(protocol, configuration, arm, mechanism): {"descriptive": (k, n), "neutral": (k, n)}}."""
    out = defaultdict(lambda: {"descriptive": [0, 0], "neutral": [0, 0]})
    for r in recs:
        if not usable(r) or r.get("_tier") == "control":
            continue
        m = ss.mechanism_of(r["_op"])
        if m not in mechs:
            continue
        cell = out[(r["_agent"], config_label(r), r["_anchor"], m)]["neutral" if is_neutral(r) else "descriptive"]
        cell[0] += bool(ss._detect_correct(r))
        cell[1] += 1
    return dict(out)


def table1(recs) -> list:
    """Table 1's six columns for Luna none / medium (static, no statistics), neutral-name tabular cases removed."""
    rows = []
    for label, cond in (("none", p3.LUNA_NONE), ("medium", p3.LUNA_MED)):
        side = p3.Side(drop_neutral(recs), cond, {p3.STATIC}, p3.OFF)
        mechs = sorted(side.f)
        if mechs != ["data_leakage", "label_corruption", "lr_warmup", "metric_inflation"]:
            raise SystemExit(f"part3_names_sensitivity: STOP — Table 1 fault types {mechs}")
        fk = sum(k for v in side.f.values() for k, _ in v.values())
        fn = sum(n for v in side.f.values() for _, n in v.values())
        hk = sum(k for t, v in side.c.items() if t.startswith("control.healthy") for k, _ in v.values())
        hn = sum(n for t, v in side.c.items() if t.startswith("control.healthy") for _, n in v.values())
        ak = sum(k for v in side.c.values() for k, _ in v.values())
        an = sum(n for v in side.c.values() for _, n in v.values())
        fs, cs = p3._strata(side, None, mechs)
        j, det, fa = side.stat(fs, cs)
        per = {m: sum(k for k, _ in side.f[m].values()) / sum(n for _, n in side.f[m].values()) for m in mechs}
        rows.append({"label": label, "faulty": (fk, fn), "healthy": (hk, hn), "benign": (ak - hk, an - hn),
                     "all": (ak, an), "det": det, "j": j, "per": per})
    return rows


# --------------------------------------------------------------------------- build

def load(release_root: Path, names) -> list:
    recs = []
    for n in names:
        recs += ss.load_from_release(p3.release_dir(release_root, n))
    return recs


def build(release_root: Path, committed_verdicts: str) -> tuple[str, list]:
    recs = load(release_root, p3.PART3_SWEEPS)
    neu = neutral_cases(recs)
    if neu != EXPECTED_NEUTRAL["image"]:
        return "", [f"neutral-name image cases {neu} != expected {EXPECTED_NEUTRAL['image']}"]
    registered = p3.part3_verdicts(recs)
    rendered = p3.combined_report_from_release(release_root)
    full = pvs.engine(recs, registered, IDENT)
    problems = pvs.reproduction_problems(registered, full, rendered, committed_verdicts)
    if problems:
        return "", problems
    full_comp = h13_components(recs, registered)
    for name in ("H13a", "H13b"):          # the clause component and point split must match the registered ones
        reg, got = registered[name], full_comp[name]
        cl = reg["clause"]
        comp = CLAUSE_COMPONENT[cl["name"]]
        if pvs._rounded((got[comp], *got[comp + "_ci"], got["met"], got["FA"], got["DET"])) != \
                pvs._rounded((cl["point"], cl["lo"], cl["hi"], cl["met"], reg["d_fa"], reg["d_det"])):
            problems.append(f"{name}: components do not reproduce the registered clause")
    if problems:
        return "", problems
    reduced_recs = drop_neutral(recs)
    reduced = pvs.engine(reduced_recs, registered, IDENT)
    red_comp = h13_components(reduced_recs, registered)
    new_holm = pp1._holm({k: reduced[k]["p"] for k in TESTS}, p3.ALPHA)
    screen_reg, screen_red = screens(registered), screens(p3.analyse_all(reduced_recs))
    cases = {"full": {**{n: faulty_cases(n, full[n]) for n in TESTS}, "H15": h15_cases(recs, registered)},
             "reduced": {**{n: faulty_cases(n, reduced[n]) for n in TESTS}, "H15": h15_cases(reduced_recs, registered)}}

    det = {"Study 2": variant_detection(recs, p3.SILENT_MECHANISMS)}
    s1_neutral = {}
    for label, sweeps in STUDY1:
        r1 = load(release_root, sweeps)
        s1_neutral[label] = neutral_cases(r1)
        if s1_neutral[label] != EXPECTED_NEUTRAL["tabular"]:
            return "", [f"{label}: neutral-name tabular cases {s1_neutral[label]} != expected"]
        det[label] = variant_detection(r1, {"data_leakage"})
    t1 = table1(load(release_root, ("stage4_part2",)))
    md = render(registered, reduced, full_comp, red_comp, new_holm, screen_reg, screen_red, cases, det, t1)
    return md, []


# --------------------------------------------------------------------------- report

def _p(p):
    return pvs._p(p)


def _ci(point, lo, hi):
    return f"{point:.3f} [{lo:.3f}, {hi:.3f}]"


def _null(name):
    return p3.H16_NULL_F if name.startswith("H16") else 0.0


def _kn(c):
    k, n = c
    return f"{k}/{n} ({k / n:.3f})" if n else "—"


def _pct(x):
    return f"{100 * x:.1f}%"


def render(registered, reduced, full_comp, red_comp, new_holm, screen_reg, screen_red, cases, det, t1) -> str:
    rows, crossed = [], []
    for name in TESTS:
        reg, new = registered[name], reduced[name]
        rej = "yes" if new_holm[name] else "**no**"
        if name == "H15":
            for i, m in enumerate(reg["eligible"]):
                a, b = reg["per_mechanism"][m], new["per_mechanism"][m]
                rows.append(f"| {'H15' if i == 0 else ''} | ΔJ {m} | {_ci(a['delta'], a['lo'], a['hi'])} | "
                            f"{_p(a['p'])} | {_ci(b['delta'], b['lo'], b['hi'])} | {_p(b['p'])} | "
                            f"{cases['full']['H15'][m]} → {cases['reduced']['H15'][m]} | {'' if i else rej} |")
                if b["lo"] <= 0 <= b["hi"] and not a["lo"] <= 0 <= a["hi"]:
                    crossed.append(f"H15 {m}")
            rows.append(f"| | intersection–union p (max over eligible) | | {_p(reg['p'])} | | {_p(new['p'])} | | |")
            continue
        h16 = name.startswith("H16")
        est, rp, npt = ("f_J", reg["f"], new["f"]) if h16 else ("ΔJ", reg["delta"], new["delta"])
        rows.append(f"| {name} | {est} | {_ci(rp, reg['lo'], reg['hi'])} | {_p(reg['p'])} | "
                    f"{_ci(npt, new['lo'], new['hi'])} | {_p(new['p'])} | "
                    f"{cases['full'][name]} → {cases['reduced'][name]} | {rej} |")
        nl = _null(name)
        if new["lo"] <= nl <= new["hi"] and not reg["lo"] <= nl <= reg["hi"]:
            crossed.append(name)

    comp_rows = []
    for name in ("H13a", "H13b"):
        a, b = full_comp[name], red_comp[name]
        for label, comp in COMPONENTS:
            comp_rows.append(f"| {name} | {label} | {_ci(a[comp], *a[comp + '_ci'])} | "
                             f"{_ci(b[comp], *b[comp + '_ci'])} |")
            if b[comp + "_ci"][0] <= 0 <= b[comp + "_ci"][1] and not a[comp + "_ci"][0] <= 0 <= a[comp + "_ci"][1]:
                crossed.append(f"{name} {label}")
    clause_lines = [f"- **{n}** (registered clause “{full_comp[n]['clause']}”): registered "
                    f"{'met' if full_comp[n]['met'] else 'not met'}; without the neutral-name cases "
                    f"{'**met**' if red_comp[n]['met'] else '**not met**'} (rule: the component's lower bound > 0 and "
                    f"the component ≥ {p3.CLAUSE_SHARE} × ΔJ; ΔJ = {red_comp[n]['delta']:.3f}, component = "
                    f"{red_comp[n][CLAUSE_COMPONENT[full_comp[n]['clause']]]:.3f})."
                    for n in ("H13a", "H13b")]

    def scr(v):
        return ("testable" if v[1] else "not testable") if v[0] == "testable" else (", ".join(v[1]) or "none")
    scr_rows = [f"| {n} | {scr(screen_reg[n])} | {scr(screen_red[n])} | "
                f"{'yes' if screen_reg[n] == screen_red[n] else '**no**'} |" for n in TESTS]
    not_rej = [n for n in TESTS if not new_holm[n]]

    det_sections = []
    for study, d in det.items():
        lines = [f"### {study}" + (" (image)" if study == "Study 2" else " (tabular)"), "",
                 "| protocol | model configuration | statistics condition | fault type | descriptive name | "
                 "neutral name | neutral − descriptive |", "|---|---|---|---|---|---|---|"]
        for (agent, cfg, arm, m), v in sorted(d.items()):
            dk, dn = v["descriptive"]
            nk, nn = v["neutral"]
            diff = f"{nk / nn - dk / dn:+.3f}" if dn and nn else "—"
            lines.append(f"| {agent} | {cfg} | {arm} | {m} | {_kn((dk, dn))} | {_kn((nk, nn))} | {diff} |")
        det_sections += lines + [""]

    t1_rows = [f"| {r['label']} | {r['faulty'][0]}/{r['faulty'][1]} | {r['healthy'][0]}/{r['healthy'][1]} | "
               f"{r['benign'][0]}/{r['benign'][1]} | {r['all'][0]}/{r['all'][1]} | {_pct(r['det'])} | {r['j']:.3f} |"
               for r in t1]
    t1_per = [f"| {r['label']} | " + " | ".join(_pct(r["per"][m]) for m in sorted(r["per"])) + " |" for r in t1]

    L = ["# Stage 4 Part 3 — results without the neutral-name cases (EXPLORATORY, post hoc; with DESCRIPTIVE tables)",
         "",
         "> **EXPLORATORY - post hoc. Not pre-registered, not part of the Holm family, no verdict.** Written after the "
         "Part 3 verdicts (docs/audits/stage4_part3_verdicts.md); it neither changes nor re-emits them. Sections 2 and "
         "3 are DESCRIPTIVE. Machine-generated by `python scripts/part3_names_sensitivity.py --write` from the local "
         "releases `results_release/stage4_part1/`, `stage4_part2/`, `stage4_part2_react/`, `stage4_part3_static/` and "
         "`stage4_part3_react/`; do NOT hand-edit.", "",
         "> **Why.** The agent's instruction names the workload; for the neutral-name variants (data leakage and metric "
         "inflation) that name ends in `_neutral` (LIMITATIONS L47), and some answers give it as a reason. "
         "Neutral-name cases are the faulty cases whose operator id contains `_neutral`: 36 image cases (18 data "
         "leakage, 18 metric inflation) and 18 tabular data-leakage cases.", "",
         "## 1. The nine pre-specified Study 2 tests without the 36 neutral-name cases (EXPLORATORY)", "",
         "> **The one change.** The 36 neutral-name faulty cases are removed (all their trials). Everything else is as "
         "registered: the 104 controls, the fault types and configurations that qualified in the registered analysis "
         f"(no screen re-run for the test), B = {p3.N_BOOT:,}, the registered seeds, 95% percentile intervals, the "
         "two-sided bootstrap p (ties count half; H16: its own p for f_J = 0.5), each test's own rule. Point "
         "estimates change because cases are removed. A p of exactly 0 means no resample on the null side out of "
         f"B = {p3.N_BOOT:,} and is printed as < {2 / p3.N_BOOT:.4f}. Faulty cases are those in the test's paired "
         "strata (H15: per eligible fault type).", "",
         "| test | estimate | registered: estimate [95% CI] | registered p | without neutral-name cases: estimate "
         "[95% CI] | p | faulty cases (registered → reduced) | Holm over the nine new p (exploratory): rejected |",
         "|---|---|---|---|---|---|---|---|", *rows, "",
         f"**Holm (exploratory).** Step-down at α = {p3.ALPHA} over the nine new p-values; H15 enters with its "
         f"intersection–union p. Rejected: {sum(new_holm.values())} of 9"
         + (f"; not rejected: {', '.join(not_rej)}." if not_rej else "."), "",
         "**Intervals that now include the null value (0 for ΔJ and its components; 0.5 for f_J), where the "
         "registered interval did not:** " + (", ".join(crossed) if crossed else "none") + ".", "",
         "### H13a and H13b: the two contributions", "",
         "ΔJ = (fewer false alarms: FA(none) − FA(medium)) + (more detections: DET(medium) − DET(none)), each with its "
         "95% interval from the same paired draws.", "",
         "| test | contribution | registered: estimate [95% CI] | without neutral-name cases: estimate [95% CI] |",
         "|---|---|---|---|", *comp_rows, "", *clause_lines, "",
         "### Would the registered screening select the same fault types on the reduced set? (report only)", "",
         "The registered screens (headroom: lower side's J upper bound < 0.85; H16: J rule − off gap ≥ 0.30; H14 and "
         "H17: the pooled silent-fault J upper bound < 0.85) re-run on the records without the neutral-name cases. "
         "The tests above do NOT use these; they keep the registered selection.", "",
         "| test | registered selection | selection on the reduced set | same |", "|---|---|---|---|", *scr_rows, "",
         "**Reproduction check.** The registered columns are computed by the locked code (`part3_verdicts`), which "
         "re-renders docs/audits/stage4_part3_verdicts.md byte-for-byte; the resampling engine (imported from "
         "scripts/part3_variant_sensitivity.py, one case per cluster) run on ALL cases reproduces every registered "
         "estimate, interval and p, and the H13 clause components, exactly. Both are asserted when this document is "
         "generated.", "",
         "## 2. Detection by naming variant (DESCRIPTIVE)", "",
         "Detected trials / trials (rate) on the descriptive-name and the neutral-name variant. Detected = the scored "
         "detection is correct (`scores.detection.correct`, the quantity behind every J). Records as Table 2 counts "
         "them: no pilot and no exploratory trials. Protocol: static = static review, react = tool use. Statistics "
         "condition: the arm as recorded (off = no statistics).", "", *det_sections,
         "## 3. Table 1 without the 18 neutral-name tabular cases (DESCRIPTIVE)", "",
         "Tabular workload, static review, no statistics (stage4_part2), GPT-5.6 Luna; the same six columns and "
         "definitions as Table 1 (paper/tables/t1_opening_example.tex, which is not changed). Mean detection = the "
         "unweighted mean over the four non-crash fault types of the detection rate; J = mean detection − the share "
         "of the 92 control trials flagged. The controls are unchanged.", "",
         "| effort | faulty trials flagged | untouched healthy runs flagged | legitimate edits flagged | all false "
         "alarms | mean detection | J |", "|---|---|---|---|---|---|---|", *t1_rows, "",
         "Per fault type (detection rate, reduced set):", "",
         "| effort | " + " | ".join(sorted(t1[0]["per"])) + " |", "|---|" + "---|" * len(t1[0]["per"]), *t1_per, ""]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="EXPLORATORY Part 3: results without the neutral-name cases")
    ap.add_argument("--release-root", type=Path, default=ROOT, help="directory holding results_release/ (read-only)")
    ap.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(ROOT)} (otherwise print)")
    ap.add_argument("--check", action="store_true", help=f"byte-match against the committed {OUT.relative_to(ROOT)}")
    a = ap.parse_args(argv)
    names = p3.PART3_SWEEPS + ("stage4_part1", "stage4_part2", "stage4_part2_react")
    missing = [n for n in names if not (p3.release_dir(a.release_root, n) / "trials").is_dir()]
    if missing:
        print(f"part3_names_sensitivity: FAIL — no release for {missing}", file=sys.stderr)
        return 2
    md, problems = build(a.release_root, VERDICTS.read_text())
    if problems:
        print("part3_names_sensitivity: REFUSING — the registered values do not reproduce:\n  "
              + "\n  ".join(problems), file=sys.stderr)
        return 1
    if a.check:
        want = OUT.read_text()
        if md != want:
            diff = difflib.unified_diff(want.splitlines(), md.splitlines(), str(OUT.relative_to(ROOT)),
                                        "rebuilt-from-releases", lineterm="", n=1)
            print("\n".join(list(diff)[:80]), file=sys.stderr)
            print(f"part3_names_sensitivity: FAIL — {OUT.relative_to(ROOT)} does not reproduce byte-for-byte.",
                  file=sys.stderr)
            return 1
        print(f"part3_names_sensitivity: OK — {OUT.relative_to(ROOT)} reproduces from the releases alone.")
        return 0
    if a.write:
        OUT.write_text(md)
        print(f"wrote {OUT}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
