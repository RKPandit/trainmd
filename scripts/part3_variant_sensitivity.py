"""EXPLORATORY, post hoc: the nine registered Part 3 tests with the two naming variants of one
(mechanism, strength, seed) resampled TOGETHER.
Written 2026-12-20, AFTER the Part 3 verdicts, at an independent reviewer's suggestion; it re-emits no registered
verdict and changes none.

Why. Data leakage and metric inflation each have two naming variants (descriptive and neutral keys). The two
variants share the mechanism, the strength and the seed and differ in key names; their recorded metrics are identical
in 30 of 36 pairs. The 6 pairs of seed 43 differ: in each, the two variants were built on different AMD models (EPYC
7763 and EPYC 9V74), and image training at seed 43 is not identical across these two models (at seeds 42 and 45 it
is; LIMITATIONS L46). The registered bootstrap (harness/prereg_part3.py) resamples CASE ids, so it treats the two
variants as independent cases.

What. For each of the nine registered tests (H13a, H13b, H14 ×3, H15, H16 ×2, H17):
  (a) as registered — computed by the LOCKED code (`part3_verdicts`), and checked against the committed
      docs/audits/stage4_part3_verdicts.md byte-for-byte; and
  (b) with ONE change: within each mechanism, the resampling unit for FAULTY cases is the cluster
      (mechanism, strength, seed), so both variants are always drawn together (a mechanism with one variant
      keeps one case per cluster).
Everything else is as registered: the locked `Side` counts (a case's repeats stay together), the strata (mechanism;
control type), case-level draws for controls (`_draw`, imported), the registered eligible mechanisms and
configurations (headroom and gap screens are NOT re-run), B = 10,000, the registered seeds and draw order,
`percentile_ci`, `two_sided_p`, each test's own rule (H15's intersection–union p, H16's share f_J with its own p),
and the same drawn clusters on both sides of a paired contrast. The Holm step-down (`_holm`, imported) is applied to
the nine new p-values — exploratory, no verdict.

COPIED, not imported (the locked functions draw faulty cases inside their loops, so the draw cannot be swapped
without editing harness/prereg_part3.py, which this script does not do):
  - the resampling loop of `paired` (→ `paired_clustered`);
  - the three-arm strata and the f_J resampling loop of `h16` (→ `h16_clustered`).
As a guard on the copies, the same engine run with ONE CASE PER CLUSTER must reproduce every registered estimate,
interval and p exactly; the script refuses to write if it does not.

Reads ONLY results_release/stage4_part3_static/ and results_release/stage4_part3_react/ (read-only). The report holds
aggregate numbers only — no case ids, no hidden labels.

    python scripts/part3_variant_sensitivity.py [--release-root DIR] [--write]
    python scripts/part3_variant_sensitivity.py [--release-root DIR] --check  # or: make verify-part3-variant-sensitivity
"""
from __future__ import annotations

import argparse
import difflib
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import prereg_part1 as pp1  # noqa: E402
from harness import prereg_part3 as p3  # noqa: E402
from harness import sweep_stats as ss  # noqa: E402
from harness.prereg_part2 import percentile_ci, two_sided_p  # noqa: E402

OUT = ROOT / "docs" / "audits" / "stage4_part3_variant_sensitivity.md"
VERDICTS = ROOT / p3.VERDICTS_DOC
TESTS = ("H13a", "H13b", "H14[Haiku 4.5]", "H14[Sonnet 5 thinking off]", "H14[GPT-5.6 Luna medium]", "H15",
         "H16[Haiku 4.5]", "H16[GPT-5.6 Luna medium]", "H17")
EXPECTED_CLUSTERS = {"data_leakage": (18, 2), "metric_inflation": (18, 2), "label_corruption": (18, 1),
                     "lr_decay_unit": (18, 1)}      # mechanism: (clusters, cases per cluster)
NDIGITS = 12


# --------------------------------------------------------------------------- clusters

def run_keys(recs) -> dict:
    """{faulty case id: (mechanism, strength, seed)} — the run a case was built from (crash excluded)."""
    out = {}
    for r in recs:
        if r.get("_tier") == "control" or (r.get("conditions") or {}).get("pilot") or r.get("_exploratory"):
            continue
        m = ss.mechanism_of(r["_op"])
        if m in p3.CRASH_MECHANISMS:
            continue
        key = (m, r.get("_strength"), r.get("_seed"))
        if None in key:
            raise ValueError("a faulty case has no strength or seed in its release metadata")
        if out.setdefault(r["case_id"], key) != key:
            raise ValueError("one case id maps to two runs")
    return out


def cluster_structure(keys: dict) -> dict:
    """{mechanism: Counter(cases per cluster → number of clusters)}."""
    per = defaultdict(list)
    for cid, key in keys.items():
        per[key].append(cid)
    out = defaultdict(Counter)
    for key, cids in per.items():
        out[key[0]][len(cids)] += 1
    return {m: dict(c) for m, c in sorted(out.items())}


def assert_structure(found: dict) -> None:
    want = {m: {size: n} for m, (n, size) in EXPECTED_CLUSTERS.items()}
    if found != want:
        raise SystemExit(f"part3_variant_sensitivity: STOP — cluster structure {found} != expected {want}")


def cluster_strata(fs: dict, keys) -> dict:
    """Faulty strata {mechanism: [case ids]} → {mechanism: [cluster, ...]}, each cluster a sorted list of the stratum's
    cases from one (mechanism, strength, seed), clusters ordered by their first case id. With one case per cluster this is exactly the
    registered stratum, in the registered order. `keys` maps a case id to its cluster key (a dict, or a callable)."""
    key = keys if callable(keys) else keys.__getitem__
    out = {}
    for m, cases in fs.items():
        groups = defaultdict(list)
        for c in cases:
            groups[key(c)].append(c)
        out[m] = sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])
    return out


def draw_clusters(rng: random.Random, cstrata: dict) -> dict:
    """One resample of the faulty strata: per mechanism, as many cluster draws (with replacement) as clusters, each
    contributing ALL its cases. The same rng calls as `p3._draw` when every cluster holds one case."""
    return {m: [c for g in [rng.choice(v) for _ in v] for c in g] for m, v in cstrata.items()}


# --------------------------------------------------------------------------- the engine (copied loops)

def paired_clustered(a: p3.Side, b: p3.Side, mechs, seed, keys, n=None) -> dict:
    """COPY of `p3.paired` with one change: faulty cases are drawn by cluster (`draw_clusters`); controls by case
    (`p3._draw`, imported). Same strata, seed, draw order and component definitions."""
    n = n or p3.N_BOOT
    fs, cs = p3._strata(a, b, mechs)
    fcl = cluster_strata(fs, keys)
    ja, da, fa = a.stat(fs, cs)
    jb, db, fb = b.stat(fs, cs)
    rng = random.Random(seed)
    boots = {"J": [], "DET": [], "FA": []}
    for _ in range(n):
        f, c = draw_clusters(rng, fcl), p3._draw(rng, cs)
        (ja_, da_, fa_), (jb_, db_, fb_) = a.stat(f, c), b.stat(f, c)
        boots["J"].append(jb_ - ja_)
        boots["DET"].append(db_ - da_)
        boots["FA"].append(fa_ - fb_)
    return {"delta": jb - ja, "d_det": db - da, "d_fa": fa - fb, "boots": boots,
            "clusters": {m: len(v) for m, v in fcl.items()}, "cases": {m: len(v) for m, v in fs.items()}}


def h16_clustered(arms: dict, eligible, seed, keys, n=None) -> dict:
    """COPY of the strata and resampling loop of `p3.h16` for one model, with faulty cases drawn by cluster."""
    n = n or p3.N_BOOT
    fs = {m: sorted(set.intersection(*(set(s.f.get(m, {})) for s in arms.values()))) for m in eligible}
    cs = {t: sorted(set.intersection(*(set(s.c.get(t, {})) for s in arms.values()))) for t in arms[p3.OFF].c}
    fs, cs = {m: v for m, v in fs.items() if v}, {t: v for t, v in cs.items() if v}
    fcl = cluster_strata(fs, keys)

    def f_of(fd, cd):
        j = {a: arms[a].stat(fd, cd)[0] for a in arms}
        den = j[p3.RULE] - j[p3.OFF]
        return None if den == 0 else (j[p3.STATS] - j[p3.OFF]) / den

    f_hat = f_of(fs, cs)
    rng = random.Random(seed)
    boots = [v for v in (f_of(draw_clusters(rng, fcl), p3._draw(rng, cs)) for _ in range(n)) if v is not None]
    below = sum(1 for v in boots if v < p3.H16_NULL_F)
    p = min(1.0, 2 * min(below, len(boots) - below) / len(boots)) if boots else 1.0
    lo, hi = percentile_ci(boots) if boots else (None, None)
    return {"f": f_hat, "lo": lo, "hi": hi, "p": p, "B": len(boots), "clusters": {m: len(v) for m, v in fcl.items()}}


def _delta(lower, upper, mechs, seed, keys, clause=None) -> dict:
    b = paired_clustered(lower, upper, mechs, seed, keys)
    lo, hi = percentile_ci(b["boots"]["J"])
    out = {"delta": b["delta"], "lo": lo, "hi": hi, "p": two_sided_p(b["boots"]["J"]), "B": len(b["boots"]["J"]),
           "clusters": b["clusters"], "cases": b["cases"]}
    if clause:
        comp = "FA" if clause == "via false alarms" else "DET"
        clo, chi = percentile_ci(b["boots"][comp])
        out["clause"] = {"name": clause, "point": b["d_fa"] if comp == "FA" else b["d_det"], "lo": clo, "hi": chi}
    return out


def engine(recs, registered: dict, keys) -> dict:
    """The nine tests with faulty cases drawn by `keys`-cluster. Eligible mechanisms and configurations are TAKEN from
    the registered results (no screen is re-run); seeds are the registered ones."""
    out = {}
    for name, agent, seed, clause in (("H13a", p3.STATIC, 20261001, "via false alarms"),
                                      ("H13b", p3.REACT, 20261002, "via misses")):
        lower, upper = p3.Side(recs, p3.LUNA_NONE, {agent}, p3.OFF), p3.Side(recs, p3.LUNA_MED, {agent}, p3.OFF)
        out[name] = _delta(lower, upper, registered[name]["mechanisms"], seed, keys, clause)
    for i, cond in enumerate(p3.H14_CONDITIONS):
        name = f"H14[{p3.CONDITION_NAMES[cond]}]"
        off = p3.Side(recs, cond, {p3.REACT}, p3.OFF, p3.SILENT_MECHANISMS)
        st = p3.Side(recs, cond, {p3.REACT}, p3.STATS, p3.SILENT_MECHANISMS)
        out[name] = _delta(off, st, registered[name]["mechanisms"], 20261010 + i, keys)
    agents = {p3.STATIC, p3.REACT}
    haiku, luna = p3.Side(recs, p3.HAIKU, agents, p3.OFF), p3.Side(recs, p3.LUNA_MED, agents, p3.OFF)
    reg15 = registered["H15"]
    per = {}
    for i, m in enumerate(sorted(reg15["headroom"])):          # the registered seed index runs over ALL mechanisms
        per[m] = _delta(haiku, luna, [m], 20261021 + i, keys)
    out["H15"] = {"per_mechanism": per, "eligible": reg15["eligible"],
                  "p": max(per[m]["p"] for m in reg15["eligible"])}
    for i, cond in enumerate(p3.H16_CONDITIONS):
        name = f"H16[{p3.CONDITION_NAMES[cond]}]"
        arms = {a: p3.Side(recs, cond, {p3.STATIC}, a) for a in (p3.OFF, p3.STATS, p3.RULE)}
        out[name] = h16_clustered(arms, registered[name]["eligible"], 20261030 + i, keys)
    react = p3.Side(recs, p3.SONNET_OFF, {p3.REACT}, p3.OFF, p3.SILENT_MECHANISMS)
    static = p3.Side(recs, p3.SONNET_OFF, {p3.STATIC}, p3.OFF, p3.SILENT_MECHANISMS)
    out["H17"] = _delta(react, static, registered["H17"]["mechanisms"], 20261041, keys)
    return out


# --------------------------------------------------------------------------- reproduction guard

def _summary(name: str, r: dict) -> dict:
    """The published numbers of one test: point, interval, p (and the clause; H15 per mechanism)."""
    if name == "H15":
        out = {"p": r["p"]}
        for m in r["eligible"]:
            d = r["per_mechanism"][m]
            out[m] = (d["delta"], d["lo"], d["hi"], d["p"])
        return out
    point = r["f"] if name.startswith("H16") else r["delta"]
    out = {"est": (point, r["lo"], r["hi"]), "p": r["p"]}
    if r.get("clause"):
        c = r["clause"]
        out["clause"] = (c["point"], c["lo"], c["hi"])
    return out


def _rounded(x):
    if isinstance(x, dict):
        return {k: _rounded(v) for k, v in x.items()}
    if isinstance(x, tuple):
        return tuple(_rounded(v) for v in x)
    return round(x, NDIGITS) if isinstance(x, float) else x


def reproduction_problems(registered: dict, singleton: dict, rendered_verdicts: str, committed_verdicts: str) -> list:
    """Refusal reasons: (1) the locked code does not re-render the committed verdicts document byte-for-byte; (2) a
    registered test is missing or untestable; (3) the copied engine with one case per cluster does not reproduce a
    registered estimate, interval or p exactly."""
    problems = []
    if rendered_verdicts != committed_verdicts:
        problems.append(f"the locked code does not reproduce {p3.VERDICTS_DOC} byte-for-byte")
    for name in TESTS:
        r = registered.get(name)
        if r is None or not r.get("testable"):
            problems.append(f"{name}: not a testable registered result")
            continue
        want, got = _rounded(_summary(name, r)), _rounded(_summary(name, singleton[name]))
        if want != got:
            problems.append(f"{name}: one-case-per-cluster engine {got} != registered {want}")
    return problems


# --------------------------------------------------------------------------- report

def _p(p: float) -> str:
    return f"< {2 / p3.N_BOOT:.4f}" if p == 0 else f"{p:.4f}"


def _ci(point, lo, hi) -> str:
    return f"{point:.3f} [{lo:.3f}, {hi:.3f}]"


def _ratio(new, old) -> str:
    return f"{(new[1] - new[0]) / (old[1] - old[0]):.2f}"


def load(release_root: Path) -> list:
    recs = []
    for n in p3.PART3_SWEEPS:
        recs += ss.load_from_release(p3.release_dir(release_root, n))
    return recs


def build(release_root: Path, committed_verdicts: str) -> tuple[str, list, dict]:
    recs = load(release_root)
    keys = run_keys(recs)
    structure = cluster_structure(keys)
    assert_structure(structure)
    registered = p3.part3_verdicts(recs)
    rendered = p3.combined_report_from_release(release_root)
    singleton = engine(recs, registered, lambda c: c)                     # one case per cluster
    problems = reproduction_problems(registered, singleton, rendered, committed_verdicts)
    if problems:
        return "", problems, structure
    clustered = engine(recs, registered, keys)
    new_holm = pp1._holm({k: clustered[k]["p"] for k in TESTS}, p3.ALPHA)
    md = render(registered, clustered, new_holm, structure)
    return md, [], structure


def _intervals(name: str, r: dict) -> dict:
    """{label: (lo, hi, null)} for every interval of one test."""
    if name == "H15":
        return {f"H15 {m}": (r["per_mechanism"][m]["lo"], r["per_mechanism"][m]["hi"], 0.0) for m in r["eligible"]}
    out = {name: (r["lo"], r["hi"], p3.H16_NULL_F if name.startswith("H16") else 0.0)}
    if r.get("clause"):
        out[f"{name} {r['clause']['name']}"] = (r["clause"]["lo"], r["clause"]["hi"], 0.0)
    return out


def includes_null(registered, clustered) -> list:
    """Labels of the intervals that include their null value with variants drawn together but did not as registered."""
    out = []
    for name in TESTS:
        reg, new = _intervals(name, registered[name]), _intervals(name, clustered[name])
        for label, (lo, hi, null) in new.items():
            rlo, rhi, _ = reg[label]
            if lo <= null <= hi and not rlo <= null <= rhi:
                out.append(label)
    return out


def render(registered, clustered, new_holm, structure) -> str:
    rows = []
    for name in TESTS:
        reg, new = registered[name], clustered[name]
        rej = "yes" if new_holm[name] else "**no**"
        if name == "H15":
            for i, m in enumerate(reg["eligible"]):
                a, b = reg["per_mechanism"][m], new["per_mechanism"][m]
                rows.append(f"| {'H15' if i == 0 else ''} | ΔJ {m} | {_ci(a['delta'], a['lo'], a['hi'])} | "
                            f"{_p(a['p'])} | [{b['lo']:.3f}, {b['hi']:.3f}] | {_p(b['p'])} | "
                            f"{_ratio((b['lo'], b['hi']), (a['lo'], a['hi']))} | {'' if i else rej} |")
            rows.append(f"| | intersection–union p (max over eligible) | | {_p(reg['p'])} | | {_p(new['p'])} | | |")
            continue
        est, point = ("f_J", reg["f"]) if name.startswith("H16") else ("ΔJ", reg["delta"])
        rows.append(f"| {name} | {est} | {_ci(point, reg['lo'], reg['hi'])} | {_p(reg['p'])} | "
                    f"[{new['lo']:.3f}, {new['hi']:.3f}] | {_p(new['p'])} | "
                    f"{_ratio((new['lo'], new['hi']), (reg['lo'], reg['hi']))} | {rej} |")
        if reg.get("clause"):
            a, b = reg["clause"], new["clause"]
            rows.append(f"| | {a['name']} (component) | {_ci(a['point'], a['lo'], a['hi'])} | | "
                        f"[{b['lo']:.3f}, {b['hi']:.3f}] | | {_ratio((b['lo'], b['hi']), (a['lo'], a['hi']))} | |")
    excl = includes_null(registered, clustered)
    not_rej = [n for n in TESTS if not new_holm[n]]
    struct = "; ".join(f"{m}: {n} cluster(s) × {size} case(s)" for m, d in structure.items() for size, n in d.items())
    L = ["# Stage 4 Part 3 — naming variants resampled together (EXPLORATORY, post hoc)", "",
         "> **EXPLORATORY - post hoc. Not pre-registered, not part of the Holm family, no verdict.** Written after the "
         "Part 3 verdicts (docs/audits/stage4_part3_verdicts.md) at an independent reviewer's suggestion; it neither "
         "changes nor re-emits them. Machine-generated by `python scripts/part3_variant_sensitivity.py --write` from "
         "the local releases `results_release/stage4_part3_static/` and `results_release/stage4_part3_react/`; do NOT "
         "hand-edit.", "",
         "> **The one change.** The registered bootstrap resamples faulty CASES within each mechanism, so the "
         "descriptive-key and neutral-key variants (data leakage, metric inflation) are drawn as if independent. The two "
         "variants share the mechanism, the strength and the seed and differ in key names; their recorded metrics are "
         "identical in 30 of 36 pairs. The 6 pairs of seed 43 differ: in each, the two variants were built on different "
         "AMD models (EPYC 7763 and EPYC 9V74), and image training at seed 43 is not identical across these two models "
         "(at seeds 42 and 45 it is; LIMITATIONS L46). Here the faulty resampling unit is the cluster (mechanism, "
         "strength, seed): the two variants are always drawn together; a mechanism with one variant keeps one case per cluster. Everything else "
         "is as registered: the locked per-case counts (a case's repeats stay together), strata by mechanism and "
         f"control type, case-level draws for controls, the registered eligible mechanisms and configurations (no "
         f"screen re-run), B = {p3.N_BOOT:,}, the registered seeds, 95% percentile intervals, the two-sided bootstrap "
         "p (ties count half; H16: its own p for f_J = 0.5), each test's own rule, and the same draws on both sides of "
         "a paired contrast. Point estimates do not change. A p of exactly 0 means no resample on the null side out "
         f"of B = {p3.N_BOOT:,} and is printed as < {2 / p3.N_BOOT:.4f}.", "",
         f"> **Clusters (faulty cases, all conditions).** {struct}. Controls: case-level, as registered.", "",
         "| test | estimate | registered: estimate [95% CI] | registered p | variants drawn together: [95% CI] | p | "
         "width ratio (together / registered) | Holm over the nine new p (exploratory): rejected |",
         "|---|---|---|---|---|---|---|---|", *rows, "",
         f"**Holm (exploratory).** Step-down at α = {p3.ALPHA} over the nine new p-values; H15 enters with its "
         "intersection–union p. Rejected: "
         f"{sum(new_holm.values())} of 9" + (f"; not rejected: {', '.join(not_rej)}." if not_rej else "."), "",
         "**Intervals that now include the null value (0 for ΔJ and the clause components; 0.5 for f_J), where the "
         "registered interval did not:** " + (", ".join(excl) if excl else "none") + ".", "",
         "**Reproduction check.** The registered columns are computed by the locked code (`part3_verdicts`), which "
         "re-renders docs/audits/stage4_part3_verdicts.md byte-for-byte; and this script's resampling engine, run with "
         "one case per cluster, reproduces every registered estimate, interval and p exactly. Both are asserted when "
         "this document is generated.", ""]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="EXPLORATORY Part 3: naming variants resampled together")
    ap.add_argument("--release-root", type=Path, default=ROOT, help="directory holding results_release/ (read-only)")
    ap.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(ROOT)} (otherwise print)")
    ap.add_argument("--check", action="store_true",
                    help=f"byte-match the rebuilt report against the committed {OUT.relative_to(ROOT)}")
    a = ap.parse_args(argv)
    missing = [n for n in p3.PART3_SWEEPS if not (p3.release_dir(a.release_root, n) / "trials").is_dir()]
    if missing:
        print(f"part3_variant_sensitivity: FAIL — no release for {missing} under "
              f"{p3.release_dir(a.release_root, '')}", file=sys.stderr)
        return 2
    md, problems, structure = build(a.release_root, VERDICTS.read_text())
    print("cluster structure (mechanism: {cases per cluster: clusters}): " + str(structure), file=sys.stderr)
    if problems:
        print("part3_variant_sensitivity: REFUSING — the registered values do not reproduce:\n  "
              + "\n  ".join(problems), file=sys.stderr)
        return 1
    if a.check:
        want = OUT.read_text()
        if md != want:
            diff = difflib.unified_diff(want.splitlines(), md.splitlines(), str(OUT.relative_to(ROOT)),
                                        "rebuilt-from-releases", lineterm="", n=1)
            print("\n".join(list(diff)[:80]), file=sys.stderr)
            print(f"part3_variant_sensitivity: FAIL — the releases do NOT reproduce {OUT.relative_to(ROOT)} "
                  "byte-for-byte.", file=sys.stderr)
            return 1
        print(f"part3_variant_sensitivity: OK — {OUT.relative_to(ROOT)} reproduces from the releases alone.")
        return 0
    if a.write:
        OUT.write_text(md)
        print(f"wrote {OUT}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
