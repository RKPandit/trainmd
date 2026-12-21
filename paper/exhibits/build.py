#!/usr/bin/env python3
"""Build every table, figure data file and numbers.json of the paper, from the releases and committed reports.

    python -m paper.exhibits.build --data-root DIR            # write paper/tables, paper/figures/*.json, numbers.json
    python -m paper.exhibits.build --data-root DIR --check    # rebuild in memory; fail if any file differs

DIR holds results_release/ (the local Stage 4 releases, read-only). The PDFs are drawn from the figure data files
by paper/render_figures.py (its own locked environment); the check compares the data files, not PDF bytes.

Presentation only: the analysis is the locked code (harness/prereg_part3.py, harness/sweep_stats.py) and the
committed reports, unchanged. Every exhibit asserts its numbers against a registered verdict or a committed report
and stops (writing nothing) if any differs. Display names: paper/display_names.yaml.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from paper.exhibits.common import (PAPER, ROOT, Data, Numbers, booktabs, close, count_from_rate, f3, group_row, hl,
                                   md_row, md_tables, name, names, parse_val, stack, pct, require, same3, scan, tex_ci, tex_num, tex_pct,
                                   tex_text, tname, val_str)

from harness import prereg_part3 as p3  # noqa: E402
from harness import sweep_stats as ss  # noqa: E402

TABULAR = ("stage4_part1", "stage4_part2", "stage4_part2_react")
IMAGE = p3.PART3_SWEEPS
VERDICTS_DOC = "docs/audits/stage4_part3_verdicts.md"
SENS_DOC = "docs/audits/stage4_part3_sensitivity.md"
AV1, AV2, AV3 = ("docs/audits/agent_value_part1_200.md", "docs/audits/agent_value_part2_static.md",
                 "docs/audits/agent_value_part3.md")
DESC_DOC = "docs/audits/stage4_part3_descriptive.md"
GEN = {"static": "docs/audits/sweep_stage4_part3_static_generated.md",
       "react": "docs/audits/sweep_stage4_part3_react_generated.md"}
P1_GEN, P2_GEN = "docs/audits/sweep_stage4_part1_generated.md", "docs/audits/sweep_stage4_part2_generated.md"

CONFIGS = [("haiku", p3.HAIKU), ("sonnet_off", p3.SONNET_OFF), ("luna_none", p3.LUNA_NONE),
           ("luna_medium", p3.LUNA_MED)]
COND_KEY = {c: k for k, c in CONFIGS}
GEN_SECTION = {p3.HAIKU: "claude-haiku-4-5-20251001", p3.SONNET_OFF: "claude-sonnet-5 (thinking=disabled)",
               p3.LUNA_MED: "gpt-5.6-luna (effort=medium, strict)", p3.LUNA_NONE: "gpt-5.6-luna (effort=none, strict)"}
DESC_LABEL = {p3.HAIKU: "claude-haiku-4.5", p3.SONNET_OFF: "claude-sonnet-5 [thinking off]",
              p3.LUNA_MED: "gpt-5.6-luna [medium strict]", p3.LUNA_NONE: "gpt-5.6-luna [none strict]"}
NONCRASH = ("data_leakage", "label_corruption", "lr_decay_unit", "metric_inflation")
SILENT = tuple(sorted(p3.SILENT_MECHANISMS))
F2_SEED = 20261219            # descriptive arm-level intervals (F2); not a registered seed
HEALTHY_OPS = {"control.healthy.v1", "control.healthy_image.v1"}


# ---------------------------------------------------------------------------------------------- shared pieces
def counts(side: p3.Side, mechs=None) -> dict:
    """Trial counts behind a Side: flagged faulty trials per mechanism, alarms per control type."""
    f = {m: (sum(k for k, _ in v.values()), sum(n for _, n in v.values()))
         for m, v in side.f.items() if mechs is None or m in mechs}
    c = {t: (sum(k for k, _ in v.values()), sum(n for _, n in v.values())) for t, v in side.c.items()}
    return {"f": f, "c": c}


def jdf(side: p3.Side, mechs) -> tuple[float, float, float]:
    fs, cs = p3._strata(side, None, mechs)
    return side.stat(fs, cs)


def ctrl_split(c: dict) -> dict:
    hk = sum(k for t, (k, n) in c.items() if t in HEALTHY_OPS)
    hn = sum(n for t, (k, n) in c.items() if t in HEALTHY_OPS)
    bk = sum(k for t, (k, n) in c.items() if t not in HEALTHY_OPS)
    bn = sum(n for t, (k, n) in c.items() if t not in HEALTHY_OPS)
    return {"healthy": (hk, hn), "benign": (bk, bn), "all": (hk + bk, hn + bn)}


def section_tables(rel: str) -> dict:
    """{section heading ('Condition: ...' etc.): [tables]} for the per-condition generated reports."""
    out, sec = defaultdict(list), "Pooled"
    text = (ROOT / rel).read_text().splitlines()
    cur, tables = None, []
    for line in text:
        if line.startswith("## Condition:") or line.startswith("## Provider:") or line.startswith("## Pooled"):
            sec = line[3:].strip()
            cur = None
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cur is None:
                cur = {"header": cells, "rows": []}
                out[sec].append(cur)
            elif not all(set(c) <= set("-:") for c in cells):
                cur["rows"].append(cells)
        else:
            cur = None
    return out


def op_detection(agent: str, cond) -> dict:
    """{operator: {arm: point}} from the generated report's 'Detection by operator × arm' table for a condition."""
    tabs = section_tables(GEN[agent])[f"Condition: {GEN_SECTION[cond]}"]
    t = next(t for t in tabs if t["header"][0] == "operator")
    return {r[0]: {t["header"][i]: parse_val(r[i])[0] for i in range(1, len(r))} for r in t["rows"]}


def assert_ops(recs, agent, cond, arm, what) -> None:
    """Per-operator detection of these records equals the generated report (3 decimals)."""
    rep = op_detection(agent, cond)
    by = defaultdict(list)
    for r in recs:
        if r["_tier"] != "control" and r["_agent"] == agent and r["_anchor"] == arm and p3._matches(r, cond):
            by[r["_op"]].append(bool(ss._detect_correct(r)))
    require(set(by) == set(rep), f"{what}: operators {sorted(by)} != report {sorted(rep)}")
    for op, v in by.items():
        same3(sum(v) / len(v), f3(rep[op][arm]), f"{what}: detection of {op}, {arm}")


def desc_alarms(cond, agent: str, arm: str) -> tuple[int, int]:
    """(alarms, controls) from the descriptive report's 'all controls' column (section 3a)."""
    row = None
    for t in md_tables(DESC_DOC):
        if t["header"][:3] == ["condition", "agent", "arm"] and "all controls" in t["header"]:
            for r in t["rows"]:
                if r[0] == DESC_LABEL[cond] and r[1] == agent and r[2] == arm:
                    row = dict(zip(t["header"], r))
    require(row is not None, f"descriptive report has no row {DESC_LABEL[cond]} / {agent} / {arm}")
    k, n = re.match(r"(\d+)/(\d+)", row["all controls"]).groups()
    return int(k), int(n)


def verdict_rows() -> dict:
    return {r[0]: dict(zip(["test", "verdict", "estimate", "p", "m", "why"], r))
            for t in md_tables(VERDICTS_DOC) for r in t["rows"]}


def assert_part3_verdicts(res: dict) -> None:
    """The locked computation reproduces every row of the committed verdicts document."""
    doc = verdict_rows()
    require(set(doc) == set(res), f"verdict tests {sorted(res)} != document {sorted(doc)}")
    for k, r in res.items():
        d = doc[k]
        require(d["verdict"].strip("*") == r["verdict"], f"{k}: verdict {r['verdict']} != document {d['verdict']}")
        if r["kind"] == "delta":
            est = f"ΔJ = {f3(r['delta'])} [{f3(r['lo'])}, {f3(r['hi'])}]"
            if r.get("clause"):
                c = r["clause"]
                est += f"; {c['name']}: {f3(c['point'])} [{f3(c['lo'])}, {f3(c['hi'])}]"
        elif r["kind"] == "f":
            est = f"f_J = {f3(r['f'])} [{f3(r['lo'])}, {f3(r['hi'])}]"
        else:
            est = "; ".join(f"{m} {f3(r['per_mechanism'][m]['delta'])} [{f3(r['per_mechanism'][m]['lo'])}, "
                            f"{f3(r['per_mechanism'][m]['hi'])}]" for m in r["eligible"])
        require(d["estimate"] == est, f"{k}: estimate '{est}' != document '{d['estimate']}'")
        require(d["p"] == f"{r['p']:.4f}", f"{k}: p {r['p']:.4f} != document {d['p']}")


class Ctx:
    def __init__(self, data: Data):
        self.data = data
        self.num = Numbers()
        self.out: dict[str, str] = {}
        self._p3 = None

    @property
    def img(self):
        return self.data.records(*IMAGE)

    @property
    def p3res(self) -> dict:
        if self._p3 is None:
            res = p3.part3_verdicts(self.img)
            assert_part3_verdicts(res)
            self._p3 = res
        return self._p3


def cond_name(cond) -> str:
    return name("models", COND_KEY[cond])


def frac(k, n) -> str:
    return f"{k}/{n}"


# ---------------------------------------------------------------------------------------------- T1
def t1(ctx: Ctx) -> None:
    """Opening example: tabular, Static review, no statistics, Luna none vs medium (Part 2 static sweep)."""
    recs = ctx.data.records("stage4_part2")
    src = "results_release/stage4_part2 (trials)"
    h11 = {r[0]: r for t in md_tables(P2_GEN) for r in t["rows"]
           if any("H11" in h for h in t["headings"]) and t["header"][0] == "mechanism"}
    body = []
    for key, cond in (("luna_none", p3.LUNA_NONE), ("luna_medium", p3.LUNA_MED)):
        side = p3.Side(recs, cond, {p3.STATIC}, p3.OFF)
        c = counts(side)
        mechs = sorted(c["f"])
        require(mechs == ["data_leakage", "label_corruption", "lr_warmup", "metric_inflation"], f"T1 mechanisms {mechs}")
        for m in mechs:     # per-fault-type detection = the committed H11 table (none: as printed; medium: none + Δ)
            k, n = c["f"][m]
            less, dlt = parse_val(h11[m][1])[0], parse_val(h11[m][3])[0]
            want = less if key == "luna_none" else less + dlt
            require(abs(k / n - want) <= 0.0011, f"T1 {key} {m}: detection {k}/{n} vs committed {want:.3f}")
        cs = ctrl_split(c["c"])
        rowname = {"luna_none": "gpt-5.6-luna (effort=none, strict) · static · off.v2",
                   "luna_medium": "gpt-5.6-luna (effort=medium, strict) · static · off.v2"}[key]
        rep = md_row(AV2, rowname, header_has="false alarms (all 92 controls)")
        same3(cs["all"][0] / cs["all"][1], val_str(rep["false alarms (all 92 controls)"]).split()[0], f"T1 {key} FA")
        same3(cs["healthy"][0] / cs["healthy"][1], val_str(rep["false alarms: healthy (20)"]).split()[0], f"T1 {key} healthy")
        same3(cs["benign"][0] / cs["benign"][1], val_str(rep["false alarms: benign (72)"]).split()[0], f"T1 {key} benign")
        j, det, fa = jdf(side, mechs)
        fk = sum(k for k, _ in c["f"].values())
        fn = sum(n for _, n in c["f"].values())
        require((fn, cs["healthy"][1], cs["benign"][1], cs["all"][1]) == (180, 20, 72, 92), f"T1 denominators {fn}")
        how_c = "count over trials, static protocol, no-statistics arm, faulty non-crash trials (2 per case)"
        close(j, det - cs["all"][0] / cs["all"][1], f"T1 {key}: J != mean detection - false-alarm rate")
        mean_det = ctx.num.add(f"T1.{key}.mean_detection", det, pct(det),
                               src + "; checked against " + P2_GEN + " (H11 table)",
                               "unweighted mean over the 4 non-crash fault types of the detection rate on faulty trials "
                               "(harness/prereg_part3.Side), as a percentage")
        j_txt = ctx.num.add(f"T1.{key}.J", j, f3(j), src + "; checked against " + P2_GEN + " (H11 table) and " + AV2,
                            "J = DET - FA; DET = unweighted mean over the 4 non-crash fault types of the detection rate; "
                            "FA = share of the 92 control trials flagged (harness/prereg_part3.Side)")
        body.append([tname("short", key),
                     ctx.num.add(f"T1.{key}.faulty_flagged", fk, frac(fk, fn), src, how_c + "; flagged = detected"),
                     ctx.num.add(f"T1.{key}.healthy_flagged", cs["healthy"][0], frac(*cs["healthy"]), src,
                                 "count of untouched healthy control trials with detected = true"),
                     ctx.num.add(f"T1.{key}.benign_flagged", cs["benign"][0], frac(*cs["benign"]), src,
                                 "count of legitimate-edit control trials with detected = true"),
                     ctx.num.add(f"T1.{key}.all_false_alarms", cs["all"][0], frac(*cs["all"]), src,
                                 "count of all control trials with detected = true"),
                     mean_det.replace("%", r"\%"), tex_num(j_txt)])
    hdr = stack([hl("short", "effort_header")] + [hl("measures", k) for k in (
        "faulty_flagged", "healthy_flagged", "benign_flagged", "all_false_alarms", "mean_detection", "j")])
    ctx.out["tables/t1_opening_example.tex"] = booktabs("@{}lrrrrrr@{}", hdr, body)


# ---------------------------------------------------------------------------------------------- T2
def _design(ctx: Ctx, sweeps, key: str) -> dict:
    cases = {}
    for s in sweeps:
        for c in ctx.data.cases(s):
            cases.setdefault(c["case_id"], c)
    case_sets = [{c["case_id"] for c in ctx.data.cases(s)} for s in sweeps]
    require(all(cs <= case_sets[0] for cs in case_sets), f"T2 {key}: sweeps use different case sets")
    faulty = [c for c in cases.values() if not c["operator_id"].startswith("control.")]
    ctrl = [c for c in cases.values() if c["operator_id"].startswith("control.")]
    by_mech = Counter(ss.MECHANISM[c["operator_id"]] for c in faulty)
    healthy = [c for c in ctrl if c["operator_id"] in HEALTHY_OPS]
    benign = [c for c in ctrl if c["operator_id"] not in HEALTHY_OPS]
    agents, confs = set(), set()
    confs_by_agent = defaultdict(set)
    n_exploratory = 0
    arms = defaultdict(set)
    reps = defaultdict(set)
    trials = 0
    for s in sweeps:
        plan = ctx.data.plan(s)
        cells = plan["cells"]
        require(plan["header"]["n_cells"] == len(cells), f"T2 {s}: n_cells != cells")
        per = Counter()
        n_expl_cells = sum(1 for c in cells if c.get("exploratory"))
        for cell in cells:
            if cell.get("exploratory"):            # the exploratory arm is not part of the design
                continue
            agents.add(cell["agent"])
            arms[cell["agent"]].add(cell["anchor"])
            confs.add((cell["model"], cell.get("effort"), cell.get("thinking")))
            confs_by_agent[cell["agent"]].add((cell["model"], cell.get("effort"), cell.get("thinking")))
            per[(cell["case_id"], cell["model"], cell.get("effort"), cell.get("thinking"), cell["agent"],
                 cell["anchor"])] += 1
        for (cid, *_rest), n in per.items():
            kind = "control" if cases[cid]["operator_id"].startswith("control.") else "faulty"
            reps[(_rest[-2], kind)].add(n)
        recs = ctx.data.records(s)
        n_expl = sum(1 for r in ctx.data.all_records(s) if r.get("_exploratory"))
        require(len(recs) + n_expl == len(cells) and n_expl == n_expl_cells,
                f"T2 {s}: {len(recs)} confirmatory + {n_expl} exploratory records != {len(cells)} cells ({n_expl_cells} exploratory)")
        trials += len(recs)
        n_exploratory += n_expl
    return {"confs_by_agent": confs_by_agent, "n_exploratory": n_exploratory,"by_mech": by_mech, "faulty": len(faulty), "healthy": len(healthy), "benign": len(benign),
            "benign_types": len({c["operator_id"] for c in benign}), "cases": len(cases), "agents": agents,
            "arms": arms, "confs": len(confs), "reps": reps, "trials": trials}


EXPERIMENTS = [("study1_first", ("stage4_part1",), "tabular_adult"),
               ("study1_second", ("stage4_part2", "stage4_part2_react"), "tabular_adult"),
               ("study2", IMAGE, "image_fmnist")]


def t2(ctx: Ctx) -> None:
    """Design, case counts only (columns: workloads)."""
    d = {"tabular_adult": _design(ctx, TABULAR, "tabular"), "image_fmnist": _design(ctx, IMAGE, "image")}
    t, i = d["tabular_adult"], d["image_fmnist"]
    require((t["cases"], t["faulty"], t["healthy"], t["benign"]) == (200, 108, 20, 72), f"T2 tabular design {t}")
    require((i["cases"], i["faulty"], i["healthy"], i["benign"]) == (230, 126, 20, 84), f"T2 image design {i}")
    require(i["trials"] == 4272 + 1840, f"T2 image trials {i['trials']} != the verdicts document's 4272 + 1840")
    wl = list(d)
    src = {"tabular_adult": "results_release/{stage4_part1,stage4_part2,stage4_part2_react} (cases/*.json)",
           "image_fmnist": "results_release/{stage4_part3_static,stage4_part3_react} (cases/*.json)"}
    body = []
    mechs = ["data_leakage", "metric_inflation", "label_corruption", "lr_warmup", "lr_decay_unit", "shape_mismatch"]
    body.append([r"\textit{" + tname("design", "faulty_by_type") + "}"] + [""] * len(wl))
    for m in mechs:
        row = ["\\quad " + tname("fault_types", m)]
        for w in wl:
            n = d[w]["by_mech"].get(m, 0)
            row.append(ctx.num.add(f"T2.{w}.faulty.{m}", n, str(n), src[w], "count of built cases of this fault type "
                                   "(key variants pooled), from the release's cases/*.json") if n else "--")
        body.append(row)
    for label_key, field, how in (("faulty_total", "faulty", "count of faulty cases"),
                                  ("healthy", "healthy", "count of untouched healthy control cases"),
                                  ("benign_types", "benign_types", "count of distinct legitimate-edit control types"),
                                  ("benign", "benign", "count of legitimate-edit control cases"),
                                  ("cases", "cases", "count of all cases")):
        body.append([tname("design", label_key)] + [ctx.num.add(f"T2.{w}.{label_key}", d[w][field], str(d[w][field]),
                                                                src[w], how) for w in wl])
    hdr = [[""] + [tname("workloads", w) for w in wl]]
    ctx.out["tables/t2_design.tex"] = booktabs("@{}lrr@{}", hdr, body)


def t2_experiments(ctx: Ctx) -> None:
    """Design of the three experiments: configurations, statistics conditions, trials per case, trials analysed."""
    d = {k: _design(ctx, sweeps, k) for k, sweeps, _w in EXPERIMENTS}
    src = {k: "results_release/{" + ",".join(sweeps) + "} (*_plan.yaml cells, trials)" for k, sweeps, _w in EXPERIMENTS}
    keys = [k for k, _s, _w in EXPERIMENTS]
    body = [[tname("design", "workload")] + [tname("workloads", w) for _k, _s, w in EXPERIMENTS]]
    body.append([tname("design", "configs")] + [
        ctx.num.add(f"T2.experiments.{k}.configs", d[k]["confs"], str(d[k]["confs"]), src[k],
                    "count of distinct model configurations (model + reasoning setting) in the sweep plans, both "
                    "protocols, exploratory cells excluded") for k in keys])

    def arms_cell(k, agent):
        a = {y.split(".")[0] for y in d[k]["arms"].get(agent, set())}
        if a == {"off", "stats", "rule"}:
            return tname("design", "all_arms")
        return ", ".join(tname("reference_arms", x) for x in ("off", "stats", "rule") if x in a) or "--"

    def reps_cell(k, agent):
        parts = []
        for kind in ("faulty", "control"):
            ns = sorted(d[k]["reps"].get((agent, kind), set()))
            if not ns:
                parts.append(tname("design", "no_controls" if kind == "control" else "no_faulty"))
                continue
            txt = "--".join(str(x) for x in (ns if len(ns) == 1 else (ns[0], ns[-1])))
            ctx.num.add(f"T2.experiments.{k}.{agent}.trials_per_case.{kind}", ns, txt, src[k],
                        "trials per case per model configuration and statistics condition, from the sweep plans' cells")
            parts.append(f"{tname('design', kind)} {txt}")
        return ", ".join(parts)

    for agent in ("static", "react"):
        body.append(group_row(tname("protocols", agent), 1 + len(keys)))
        if agent == "react":
            body.append(["\\quad " + tname("design", "configs")] + [
                ctx.num.add(f"T2.experiments.{k}.react.configs", len(d[k]["confs_by_agent"].get("react", ())),
                            str(len(d[k]["confs_by_agent"].get("react", ()))), src[k],
                            "count of distinct model configurations run in the tool-use protocol") for k in keys])
        body.append(["\\quad " + tname("design", "arms")] + [arms_cell(k, agent) for k in keys])
        body.append(["\\quad " + tname("design", "per_case_uc")] + [reps_cell(k, agent) for k in keys])
    body.append("midrule")
    body.append([tname("design", "trials")] + [
        ctx.num.add(f"T2.experiments.{k}.trials", d[k]["trials"], f"{d[k]['trials']:,}", src[k],
                    "count of trial records included in the analysis (exploratory trials excluded); equals the "
                    "planned cells minus the exploratory ones").replace(",", "{,}") for k in keys])
    # dates of the first and last trial: one row each, as every model configuration of an experiment shares them
    ts = defaultdict(lambda: defaultdict(list))
    for k, _s, r in _experiment_records(ctx):
        t = (r.get("environment") or {}).get("timestamp_utc")
        require(t, f"T2 experiments {k}: a trial has no timestamp")
        ts[k][model_key(r)].append(t)
    for which, fn in (("first", min), ("last", max)):
        row = [tname("request", which)]
        for k in keys:
            per = {mk: fn(v)[:10] for mk, v in ts[k].items()}
            require(len(set(per.values())) == 1, f"T2 experiments {k}: {which} trial date differs by configuration {per}")
            day = next(iter(per.values()))
            row.append(ctx.num.add(f"T2.experiments.{k}.{which}_trial", day, day,
                                   "results_release/{" + ",".join(next(sw for kk, sw, _w in EXPERIMENTS if kk == k))
                                   + "} (trials)", f"date (UTC) of the {'earliest' if which == 'first' else 'latest'} "
                                   "trial timestamp (environment.timestamp_utc); the same for every model configuration "
                                   "of the experiment (asserted)"))
        body.append(row)
    s1 = d["study1_first"]["trials"] + d["study1_second"]["trials"]
    tab = _design(ctx, TABULAR, "tabular")["trials"]
    require(s1 == tab, f"T2 experiments: Study 1 trials {s1} != tabular total {tab}")
    ctx.num.add("T2.experiments.study1.trials_total", s1, f"{s1:,}", src["study1_first"] + " + " + src["study1_second"],
                "NOT PRINTED: Study 1 trials included in the analysis, both experiments")
    for k in keys:
        ctx.num.add(f"T2.experiments.{k}.exploratory_excluded", d[k]["n_exploratory"], str(d[k]["n_exploratory"]), src[k],
                    "NOT PRINTED: exploratory trial records excluded from every analysis (Study 1 first experiment: "
                    "tool-use trials with the reasoning not passed back)")
    hdr = stack([""] + [hl("experiments", k) for k in keys])
    ctx.out["tables/t2_experiments.tex"] = booktabs("@{}llll@{}", hdr, body)


# ---------------------------------------------------------------------------------------------- F1
def f1(ctx: Ctx) -> None:
    sec = {t["headings"][-1]: t for t in md_tables(SENS_DOC)}
    panel_a = []
    for agent, heading in (("static", "Static agent"), ("react", "ReAct agent")):
        row = next(r for r in sec[heading]["rows"] if r[0].startswith("silent (72)") and r[1] == "all (104)")
        for key, cond, col in (("luna_none", p3.LUNA_NONE, 2), ("luna_medium", p3.LUNA_MED, 3)):
            side = p3.Side(ctx.img, cond, {agent}, p3.OFF, p3.SILENT_MECHANISMS)
            c = counts(side)
            ns = {n for _, n in c["f"].values()}
            require(len(ns) == 1, f"F1 {agent} {key}: unequal trials per fault type {c['f']}")
            j, det, fa = jdf(side, SILENT)
            want_det, want_fa, _ = [x.strip() for x in row[col].split("/")]
            same3(det, want_det, f"F1 {agent} {key} detection vs {SENS_DOC}")
            same3(fa, want_fa, f"F1 {agent} {key} false alarms vs {SENS_DOC}")
            dk, dn = sum(k for k, _ in c["f"].values()), sum(n for _, n in c["f"].values())
            ak, an = ctrl_split(c["c"])["all"]
            src = f"results_release/{'stage4_part3_static' if agent == 'static' else 'stage4_part3_react'} (trials)"
            base = f"F1A.{agent}.{key}"
            ctx.num.add(base + ".detection", det, f3(det), src + "; checked against " + SENS_DOC,
                        "detection on the 72 leakage + metric-inflation faults, no-reference arm (mean over the two "
                        "fault types; equal trials per type, so = flagged/total)")
            ctx.num.add(base + ".detection_count", [dk, dn], frac(dk, dn), src, "flagged faulty trials / faulty trials")
            ctx.num.add(base + ".false_alarm", fa, f3(fa), src + "; checked against " + SENS_DOC,
                        "share of the 104 control trials flagged")
            ctx.num.add(base + ".false_alarm_count", [ak, an], frac(ak, an), src, "flagged control trials / control trials")
            panel_a.append({"label": f"{name('protocols', agent)}, {name('short', key)}",
                            "protocol": name("protocols", agent), "configuration": name("models", key),
                            "detection": round(det, 6), "detection_k": dk, "detection_n": dn,
                            "false_alarm": round(fa, 6), "false_alarm_k": ak, "false_alarm_n": an})
    res = ctx.p3res
    panel_b = []
    for test, agent, comp_key, fault_key, n_faults in (("H13a", "static", "gain_fewer_false_alarms", "noncrash", 108),
                                                       ("H13b", "react", "gain_more_detected", "silent", 72)):
        r = res[test]
        require(sum(v for k, v in r["clusters"].items() if k != "controls") == n_faults,
                f"F1 {test}: {r['clusters']} faults != {n_faults}")
        c = r["clause"]
        for what, pt, lo, hi in (("gain_j", r["delta"], r["lo"], r["hi"]),
                                 (comp_key, c["point"], c["lo"], c["hi"])):
            key = f"F1B.{agent}.{what}"
            ctx.num.add(key, pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", VERDICTS_DOC + " (recomputed by harness/prereg_part3, asserted equal)",
                        f"registered {test}: Luna medium - none, no-reference arm, {n_faults} faults, 104 controls; paired "
                        "case bootstrap, B = 10,000")
            panel_b.append({"protocol": name("protocols", agent), "faults": n_faults,
                            "measure": name("measures", what), "estimate": round(pt, 6), "lo": round(lo, 6),
                            "hi": round(hi, 6)})
    ctx.out["figures/f1_error_components.json"] = json.dumps(
        {"figure": "F1", "panel_a": panel_a, "panel_b": panel_b,
         "labels": {"detection": name("measures", "detection"), "false_alarm": name("measures", "false_alarm"),
                    "faults_a": name("fault_sets", "silent"), "controls": name("control_sets", "all"),
                    "title_a": name("figure_panels", "f1_a"), "title_b": name("figure_panels", "f1_b"),
                    "x_a": name("measures", "rate"), "x_b": name("measures", "gain_axis")}},
        indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------------------------- F2
def f2(ctx: Ctx) -> None:
    sens = {t["headings"][-1]: t for t in md_tables(SENS_DOC)}
    registered_j = {}
    for agent, heading in (("static", "Static agent"), ("react", "ReAct agent")):
        row = next(r for r in sens[heading]["rows"] if r[0].startswith("non-crash (108)") and r[1] == "all (104)")
        registered_j[(agent, p3.LUNA_NONE)] = row[2].split("/")[2].strip()
        registered_j[(agent, p3.LUNA_MED)] = row[3].split("/")[2].strip()
    rows, i = [], 0
    for key, cond in CONFIGS:
        for agent in ("static", "react"):
            pts = {}
            for arm in (p3.OFF, p3.STATS):
                side = p3.Side(ctx.img, cond, {agent}, arm, set(NONCRASH))
                arm_short = arm.split(".")[0]
                assert_ops(ctx.img, agent, cond, arm, f"F2 {key} {agent} {arm_short}")
                ak, an = ctrl_split(counts(side)["c"])["all"]
                require((ak, an) == desc_alarms(cond, agent, arm_short),
                        f"F2 {key} {agent} {arm_short}: alarms {ak}/{an} != descriptive report {desc_alarms(cond, agent, arm_short)}")
                ci = p3.j_interval(side, list(NONCRASH), F2_SEED + i, n=p3.N_BOOT)
                i += 1
                if arm == p3.OFF and (agent, cond) in registered_j:
                    same3(ci["point"], registered_j[(agent, cond)], f"F2 {key} {agent} off J vs {SENS_DOC}")
                src = f"results_release/{'stage4_part3_static' if agent == 'static' else 'stage4_part3_react'} (trials)"
                base = f"F2.{key}.{agent}.{arm_short}"
                ctx.num.add(base + ".J", ci["point"], f3(ci["point"]), src,
                            "J = DET - FA on the 108 non-crash faults and 104 controls (harness/prereg_part3.Side); "
                            "DESCRIPTIVE")
                ctx.num.add(base + ".J_ci", [ci["lo"], ci["hi"]], f"[{f3(ci['lo'])}, {f3(ci['hi'])}]", src,
                            f"DESCRIPTIVE arm-level 95% percentile interval, case bootstrap stratified by fault type and "
                            f"control type, B = 10,000, seed {F2_SEED + i - 1} (harness/prereg_part3.j_interval)")
                pts[arm_short] = {"J": round(ci["point"], 6), "lo": round(ci["lo"], 6), "hi": round(ci["hi"], 6)}
            rows.append({"configuration": name("models", key), "protocol": name("protocols", agent),
                         "no_reference": pts["off"], "statistics": pts["stats"]})
    ctx.out["figures/f2_grid.json"] = json.dumps(
        {"figure": "F2", "rows": rows, "descriptive": True,
         "labels": {"x": name("measures", "j"), "x_axis": name("measures", "j_axis"), "off": name("reference_arms", "off"),
                    "stats": name("reference_arms", "stats"), "faults": name("fault_sets", "noncrash"),
                    "controls": name("control_sets", "all")},
         "bootstrap": {"B": p3.N_BOOT, "seeds": [F2_SEED, F2_SEED + i - 1]}},
        indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------------------------- T3
def t3(ctx: Ctx) -> None:
    res = ctx.p3res
    body = []
    av3 = {(r[0]): dict(zip(t["header"], r)) for t in md_tables(AV3) if any("(iii)" in h for h in t["headings"])
           for r in t["rows"] if "false alarms: all (104)" in t["header"]}
    src = "results_release/stage4_part3_react (trials)"
    for key, cond in (("haiku", p3.HAIKU), ("sonnet_off", p3.SONNET_OFF), ("luna_medium", p3.LUNA_MED)):
        test = f"H14[{p3.CONDITION_NAMES[cond]}]"
        r = res[test]
        off = p3.Side(ctx.img, cond, {p3.REACT}, p3.OFF, p3.SILENT_MECHANISMS)
        st = p3.Side(ctx.img, cond, {p3.REACT}, p3.STATS, p3.SILENT_MECHANISMS)
        j0, d0, fa0 = jdf(off, SILENT)
        j1, d1, fa1 = jdf(st, SILENT)
        close(j1 - j0, r["delta"], f"T3 {key}: J(stats) - J(off) vs registered {test}")
        close(d1 - d0, r["d_det"], f"T3 {key}: detection(stats) - detection(off) vs registered {test}")
        rep = av3[f"{p3.CONDITION_NAMES[cond]} · ReAct · stats"]
        same3(j1, val_str(rep["J = detection − false alarms"]).split()[0], f"T3 {key} J with statistics vs {AV3}")
        same3(d1, val_str(rep["detection (by mechanism)"]).split()[0], f"T3 {key} detection with statistics vs {AV3}")
        same3(fa1, val_str(rep["false alarms: all (104)"]).split()[0], f"T3 {key} FA with statistics vs {AV3}")
        a0, a1 = ctrl_split(counts(off)["c"])["all"], ctrl_split(counts(st)["c"])["all"]
        require(a0 == desc_alarms(cond, "react", "off") and a1 == desc_alarms(cond, "react", "stats"),
                f"T3 {key}: alarm counts vs {DESC_DOC}")
        b = f"T3.{key}"
        how = "Tool use, 72 leakage + metric-inflation faults, 104 controls (harness/prereg_part3.Side)"
        body.append([tname("models", key),
                     ctx.num.add(b + ".detection_off", d0, pct(d0), src + "; = detection(statistics) - registered detection component",
                                 "detection (mean over the two fault types), no statistics; " + how).replace("%", r"\%"),
                     ctx.num.add(b + ".detection_stats", d1, pct(d1), src + "; checked against " + AV3,
                                 "detection (mean over the two fault types), statistics; " + how).replace("%", r"\%"),
                     tex_num(ctx.num.add(b + ".J_off", j0, f3(j0), src + "; = J(stats) - registered gain", "J = DET - FA, no statistics; " + how)),
                     tex_num(ctx.num.add(b + ".J_stats", j1, f3(j1), src + "; checked against " + AV3, "J = DET - FA, statistics; " + how)),
                     tex_num(ctx.num.add(b + ".gain", r["delta"], f3(r["delta"]), VERDICTS_DOC, f"registered {test}")) + " "
                     + ctx.num.add(b + ".gain_ci", [r["lo"], r["hi"]], tex_ci(r["lo"], r["hi"]), VERDICTS_DOC,
                                   f"registered {test}: 95% paired case bootstrap, B = 10,000"),
                     ctx.num.add(b + ".false_alarms_off", a0[0], frac(*a0), src + "; checked against " + DESC_DOC,
                                 "flagged control trials, no statistics"),
                     ctx.num.add(b + ".false_alarms_stats", a1[0], frac(*a1), src + "; checked against " + DESC_DOC,
                                 "flagged control trials, statistics")])
    b1 = av3["B1 band, final epoch (public band)"]
    jb = parse_val(b1["J = detection − false alarms"])[0]
    db = parse_val(b1["detection (by mechanism)"])[0]
    kb = count_from_rate(parse_val(b1["false alarms: all (104)"])[0], 104, "T3 range alarm false alarms")
    body.append("midrule")
    body.append([tname("baselines", "b1"), "--",
                 ctx.num.add("T3.range_alarm.detection", db, pct(db), AV3 + " (iii)",
                             "range alarm detection on the same 72 faults (committed descriptive report)").replace("%", r"\%"),
                 "--",
                 tex_num(ctx.num.add("T3.range_alarm.J", jb, f3(jb), AV3 + " (iii)", "range alarm J on the same 72 faults "
                                     "and 104 controls (committed descriptive report)")), "--", "--",
                 ctx.num.add("T3.range_alarm.false_alarms", kb, frac(kb, 104), AV3 + " (iii)",
                             "range alarm: flagged controls; the committed 3-decimal rate x 104 controls (unique count)")])
    off, sts = tname("t3", "without"), tname("t3", "with")
    hdr = [["", r"\multicolumn{2}{c}{" + tname("measures", "detection") + "}",
            r"\multicolumn{2}{c}{" + tname("measures", "j") + "}", tname("measures", "gain_j"),
            r"\multicolumn{2}{c}{" + tname("measures", "false_alarm") + "}"],
           ["", off, sts, off, sts, "[95\\% CI]", off, sts]]
    ctx.out["tables/t3_statistics.tex"] = booktabs("@{}>{\\raggedright\\arraybackslash}p{2.9cm}rrrrcrr@{}", hdr, body,
                                                   cmidrules=[r"\cmidrule(lr){2-3}", r"\cmidrule(lr){4-5}",
                                                              r"\cmidrule(lr){7-8}"])


def _script(name: str):
    """Import a committed analysis script from scripts/ (not a package) without copying its code."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"_scripts_{name}", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def whole_pct(x: float) -> str:
    """A rate as a whole percentage, rounded half up ('71%')."""
    from decimal import ROUND_HALF_UP, Decimal
    return f"{Decimal(repr(100 * x)).quantize(Decimal(1), rounding=ROUND_HALF_UP)}%"


def desc_alarms_by_kind(cond, agent: str, arm: str) -> dict:
    """{healthy, benign: (alarms, controls)} from section 3a of the descriptive report (benign = both benign forms)."""
    t = next(t for t in md_tables(DESC_DOC) if t["header"][:4] == ["condition", "agent", "arm", "healthy"])
    row = next(dict(zip(t["header"], r)) for r in t["rows"] if r[:3] == [DESC_LABEL[cond], agent, arm])

    def kn(cell):
        k, n = re.match(r"(\d+)/(\d+)", cell).groups()
        return int(k), int(n)
    v, a = kn(row["benign, value changed"]), kn(row["benign, key added"])
    return {"healthy": kn(row["healthy"]), "benign": (v[0] + a[0], v[1] + a[1])}


# (row key, protocol, fault set: None = the four non-crash fault types, registered test or None)
TM_ROWS = [("static_noncrash", p3.STATIC, None, "H13a"), ("react_silent", p3.REACT, SILENT, "H13b"),
           ("react_noncrash", p3.REACT, None, None)]


def tm_main(ctx: Ctx) -> None:
    """Main comparison (paper Table 3): GPT-5.6 Luna medium - none, no statistics, Study 2. Registered quantities
    asserted against the verdicts; every value computed by scripts/part3_sensitivity.py (imported) and asserted
    against docs/audits/stage4_part3_sensitivity.md."""
    sens = _script("part3_sensitivity")
    tabs = {t["headings"][-1]: t for t in md_tables(SENS_DOC)}
    res = ctx.p3res
    body = []
    dag = r"$^\dagger$"
    for key, agent, mechs, test in TM_ROWS:
        c = sens.cell(ctx.img, agent, list(mechs) if mechs else None, False)
        label_f = "silent (72)" if mechs else "non-crash (108)"
        rep = next(r for r in tabs["Static agent" if agent == p3.STATIC else "ReAct agent"]["rows"]
                   if r[0].startswith(label_f) and r[1] == "all (104)")
        require(("as registered" in rep[0]) == (test is not None), f"TM {key}: registered marker in {SENS_DOC}")
        n0 = [x.strip() for x in rep[2].split("/")]
        n1 = [x.strip() for x in rep[3].split("/")]
        for (d, fa, j), want, side in ((c["none"], n0, "none"), (c["med"], n1, "medium")):
            same3(d, want[0], f"TM {key} {side} detection vs {SENS_DOC}")
            same3(fa, want[1], f"TM {key} {side} false alarms vs {SENS_DOC}")
            same3(j, want[2], f"TM {key} {side} J vs {SENS_DOC}")
        gain = c["dJ"]
        det = c["dDET"]
        fewer = (-c["dFA"][0], -c["dFA"][2], -c["dFA"][1])     # none - medium: positive = fewer false alarms
        for got, cell, what in ((gain, rep[4], "gain in J"), (det, rep[5], "part from higher detection")):
            pt, lo, hi = parse_val(cell)
            require((f3(got[0]), f3(got[1]), f3(got[2])) == (f3(pt), f3(lo), f3(hi)),
                    f"TM {key} {what}: computed {got} != {SENS_DOC} {cell}")
        pt, lo, hi = parse_val(rep[6])
        require((f3(fewer[0]), f3(fewer[1]), f3(fewer[2])) == (f3(-pt), f3(-hi), f3(-lo)),
                f"TM {key} part from fewer false alarms: computed {fewer} != -({rep[6]}) in {SENS_DOC}")
        nf = sum(v for k, v in c["clusters"].items() if k != "controls")
        require(c["clusters"]["controls"] == 104, f"TM {key}: {c['clusters']['controls']} controls")
        registered = set()
        if test:
            r = res[test]
            require((f3(r["delta"]), f3(r["lo"]), f3(r["hi"])) == tuple(f3(x) for x in gain),
                    f"TM {key}: gain in J != registered {test}")
            cl = r["clause"]
            comp = fewer if cl["component"] == "FA" else det
            require((f3(cl["point"]), f3(cl["lo"]), f3(cl["hi"])) == tuple(f3(x) for x in comp),
                    f"TM {key}: {cl['name']} component != registered {test}")
            require(sum(v for k, v in r["clusters"].items() if k != "controls") == nf, f"TM {key}: faulty cases")
            registered = {"gain_j", "part_fewer_false_alarms" if cl["component"] == "FA" else "part_higher_detection"}
        src_rel = f"results_release/{'stage4_part3_static' if agent == p3.STATIC else 'stage4_part3_react'} (trials)"
        src = src_rel + "; computed by scripts/part3_sensitivity.py (imported), checked against " + SENS_DOC
        src_reg = src + " and " + VERDICTS_DOC + f" (registered {test})"
        b = f"TM.{key}"
        how0 = (f"GPT-5.6 Luna, no statistics, {nf} faulty cases ("
                + ("data leakage + metric inflation" if mechs else "the four non-crash fault types")
                + "), 104 controls; harness/prereg_part3.Side")
        ctx.num.add(b + ".faulty_cases", nf, str(nf), src, "faulty cases in the comparison (paired strata)")
        dets, fas = [], []
        for side_key, cond, (d, fa, j) in (("luna_none", p3.LUNA_NONE, c["none"]), ("luna_medium", p3.LUNA_MED, c["med"])):
            dets.append(ctx.num.add(f"{b}.detection.{side_key}", d, whole_pct(d), src,
                                    "detection: unweighted mean over fault types of the detection rate on faulty trials, "
                                    "as a whole percentage; " + how0))
            s = p3.Side(ctx.img, cond, {agent}, p3.OFF, set(mechs) if mechs else None)
            ak, an = ctrl_split(counts(s)["c"])["all"]
            require(an == 104 and f3(ak / an) == f3(fa), f"TM {key} {side_key}: alarms {ak}/{an} vs FA {fa}")
            require((ak, an) == desc_alarms(cond, agent, "off"), f"TM {key} {side_key}: alarms vs {DESC_DOC} (3a)")
            ctx.num.add(f"{b}.false_alarms.{side_key}", [ak, an], str(ak), src + " and " + DESC_DOC + " (3a)",
                        "flagged control trials out of 104 (one trial per control case), no statistics")
            fas.append(str(ak))

        def two(val, kind):
            regd = kind in registered
            k = f"{b}.{kind}"
            ctx.num.add(k, val[0], f"{f3(val[0])} [{f3(val[1])}, {f3(val[2])}]" + ("†" if regd else ""),
                        src_reg if regd else src,
                        {"gain_j": "J(medium) - J(none), J = detection - false-alarm rate",
                         "part_higher_detection": "detection(medium) - detection(none)",
                         "part_fewer_false_alarms": "false-alarm rate(none) - false-alarm rate(medium)"}[kind]
                        + "; paired case bootstrap stratified by fault type and control type, B = 10,000, seed "
                        + ("20261001 (registered H13a)" if agent == p3.STATIC else "20261002 (registered H13b)")
                        + ", 95% percentile interval; " + how0
                        + ("; DAGGER: a registered quantity" if regd else "; EXPLORATORY" if not test else ""))
            return tex_num(f3(val[0])) + (dag if regd else ""), tex_ci(val[1], val[2])
        g, dd, ff = two(gain, "gain_j"), two(det, "part_higher_detection"), two(fewer, "part_fewer_false_alarms")
        arrow = r" $\rightarrow$ "
        lab = names()["main_comparison"]["rows"][key]
        l1, l2 = (tex_text(x.format(n=nf)) for x in lab)
        body.append([l1, arrow.join(x.replace("%", r"\%") for x in dets), arrow.join(fas), g[0], dd[0], ff[0]])
        body.append([l2, "", "", g[1], dd[1], ff[1]])
        if key != TM_ROWS[-1][0]:
            body.append("addlinespace")
    # false alarms by kind of control (not printed; cited in the caption), from the descriptive report's section 3a
    for agent in (p3.STATIC, p3.REACT):
        for side_key, cond in (("luna_none", p3.LUNA_NONE), ("luna_medium", p3.LUNA_MED)):
            s = p3.Side(ctx.img, cond, {agent}, p3.OFF)
            cs = ctrl_split(counts(s)["c"])
            want = desc_alarms_by_kind(cond, agent, "off")
            for kind in ("healthy", "benign"):
                require(cs[kind] == want[kind], f"TM false alarms by kind {agent} {side_key} {kind}: {cs[kind]} != {want[kind]}")
                ctx.num.add(f"TM.false_alarms_by_kind.{agent}.{side_key}.{kind}", list(cs[kind]), frac(*cs[kind]),
                            f"results_release/stage4_part3_{agent} (trials); checked against {DESC_DOC} (3a)",
                            "NOT PRINTED (cited in the caption): flagged control trials / control trials of this kind "
                            "(healthy = untouched healthy runs; benign = legitimate edits, both forms), no statistics")
    mc = lambda k: tname("main_comparison", k)  # noqa: E731
    hdr = [["", r"\multicolumn{2}{c}{" + tname("short", "luna_none") + r" $\rightarrow$ " + tname("short", "luna_medium")
            + "}", mc("gain_j"), mc("part_det_1"), mc("part_fa_1")],
           ["", mc("detection"), mc("false_alarms"), "", mc("part_det_2"), mc("part_fa_2")]]
    ctx.out["tables/tm_main_comparison.tex"] = booktabs("@{}lccccc@{}", hdr, body, cmidrules=[r"\cmidrule(lr){2-3}"])


def ta_fraction(ctx: Ctx) -> None:
    """Appendix: the pre-specified fraction of the rule gain that statistics alone delivered."""
    res = ctx.p3res
    h10 = md_row(P1_GEN, "anthropic", heading="H10")
    require(h10["verdict"] == "CONFIRMING", "fraction table: tabular H10 (Haiku) verdict changed")
    f_t, lo_t, hi_t = parse_val(h10["f [95% CI]"])
    ops = [x.strip() for x in h10["eligible operators (rule − off ≥ 0.30)"].split(",")]
    both = f"{tname('protocols', 'static')} + {tname('protocols', 'react')}"

    def op_label(op):
        return tname("fault_types", ss.MECHANISM[op]) + (f" ({tname('fault_variants', 'neutral')})" if "_neutral" in op else "")
    body = [[tname("workloads", "tabular_adult"), both, tname("models", "haiku"), tname("measures", "detection"),
             ", ".join(op_label(o) for o in ops),
             tex_num(ctx.num.add("TA.fraction.tabular.haiku", f_t, f3(f_t), P1_GEN + " (H10)",
                                 "registered H10: f = (stats - off)/(rule - off) on detection, Haiku, pooled over the "
                                 "static and tool-use protocols (locked estimand)")) + " "
             + ctx.num.add("TA.fraction.tabular.haiku_ci", [lo_t, hi_t], tex_ci(lo_t, hi_t), P1_GEN + " (H10)",
                           "registered H10 95% interval")]]
    for key, cond in (("haiku", p3.HAIKU), ("luna_medium", p3.LUNA_MED)):
        r = res[f"H16[{p3.CONDITION_NAMES[cond]}]"]
        body.append([tname("workloads", "image_fmnist"), tname("protocols", "static"), tname("models", key),
                     tname("measures", "j"), ", ".join(tname("fault_types", m) for m in r["eligible"]),
                     tex_num(ctx.num.add(f"TA.fraction.image.{key}", r["f"], f3(r["f"]), VERDICTS_DOC,
                                         f"registered H16: f_J = (J_stats - J_off)/(J_rule - J_off), {key}, static")) + " "
                     + ctx.num.add(f"TA.fraction.image.{key}_ci", [r["lo"], r["hi"]], tex_ci(r["lo"], r["hi"]), VERDICTS_DOC,
                                   "registered H16 95% interval")])
    hdr = stack([hl("fraction_table", k) for k in ("workload", "protocols", "configuration", "measure", "qualified",
                                                    "share")])
    ctx.out["tables/ta_fraction_of_rule_gain.tex"] = booktabs("@{}l>{\\raggedright\\arraybackslash}p{1.9cm}>{\\raggedright\\arraybackslash}p{2.3cm}l>{\\raggedright\\arraybackslash}p{3.6cm}l@{}", hdr, body)


# ---------------------------------------------------------------------------------------------- T4
T4_COLS = [("detection", "detection (faulty, by mechanism)"), ("false_alarm", "false alarms (all {n} controls)"),
           ("j", "J = detection − false alarms"), ("names_fault", "identification (by mechanism)"),
           ("verified_repair", "repair: verified recovery")]


T4_NO_REPAIR = {"b1": "none_proposed", "b01": "none_proposed", "b2": "not_retrained"}


def t4(ctx: Ctx) -> None:
    blocks = {
        "tabular_adult": [("b1", AV1, "B1 band, final epoch (public band)"),
                          ("b01", AV1, "B0 ∨ B1 (nonzero exit or final metric outside the band)"),
                          ("b2", AV1, "B2 config delta"),
                          ("haiku", AV1, "claude-haiku-4-5-20251001 · static · stats.v2"),
                          ("luna_none", AV2, "gpt-5.6-luna (effort=none, strict) · static · stats.v2"),
                          ("luna_medium", AV2, "gpt-5.6-luna (effort=medium, strict) · static · stats.v2"),
                          ("sonnet_off", AV2, "claude-sonnet-5 (thinking=disabled) · static · stats.v2")],
        "image_fmnist": [("b1", AV3, "B1 band, final epoch (public band)"),
                         ("b01", AV3, "B0 ∨ B1 (nonzero exit or final metric outside the band)"),
                         ("b2", AV3, "B2 config delta"),
                         ("haiku", AV3, "Haiku 4.5 · static · stats"),
                         ("luna_none", AV3, "GPT-5.6 Luna none · static · stats"),
                         ("luna_medium", AV3, "GPT-5.6 Luna medium · static · stats"),
                         ("sonnet_off", AV3, "Sonnet 5 thinking off · static · stats")]}
    body = []
    for w, rows in blocks.items():
        n_ctrl = 104 if w == "image_fmnist" else 92
        body.append(group_row(tname("workloads", w), 6))
        for key, rel, first in rows:
            heading = "(iv)" if rel == AV3 else None
            r = md_row(rel, first, heading=heading, header_has="identification (by mechanism)")
            if rel == AV1 and key in ("b1", "b01", "b2"):        # the two tabular reports carry the same baselines
                r2 = md_row(AV2, first, header_has="identification (by mechanism)")
                require(all(r[c[1].format(n=92)] == r2[c[1].format(n=92)] for c in T4_COLS),
                        f"T4 tabular {key}: {AV1} and {AV2} differ")
            row = [tname("baselines", key) if key.startswith("b") else tname("models", key)]
            for col, col_tpl in T4_COLS:
                col_name = col_tpl.format(n=n_ctrl)
                cell = r[col_name]
                nk = f"T4.{w}.{key}.{col}"
                if cell.startswith("not verified"):
                    require(key in T4_NO_REPAIR, f"T4 {w} {key}: 'not verified' on a row that is not a baseline")
                    txt = tname("t4_cells", T4_NO_REPAIR[key])
                    row.append(txt)
                    ctx.num.add(nk, None, name("t4_cells", T4_NO_REPAIR[key]), rel,
                                "baselines are not trained, so repair is not verified: the range alarms propose no "
                                "repair; the configuration diff names a change but nothing is retrained")
                    continue
                marked = "†" in cell or "‡" in cell
                require(not marked or col in ("j", "names_fault", "verified_repair", "detection", "false_alarm"),
                        f"T4 {w} {key}: marker in column {col}")
                pt, lo, hi = parse_val(cell)
                how = f"from the committed report, row '{first}', column '{col_name}'"
                if col == "false_alarm":
                    k = count_from_rate(pt, n_ctrl, f"T4 {w} {key} false alarms")
                    row.append(ctx.num.add(nk, k, frac(k, n_ctrl), rel, how + f"; the 3-decimal rate x {n_ctrl} control "
                                           "trials (one per control case; the unique count that prints as that rate)"))
                elif col == "j":
                    why = ""
                    if marked:
                        require(f3(pt) == "1.000" and not key.startswith("b"),
                                f"T4 {w} {key}: J interval marked in the source, but J = {f3(pt)} on row {key}")
                        why = ("; DAGGER printed: the source marks this interval ('" + ("‡" if "‡" in cell else "†")
                               + "'): every faulty trial was detected and no control was flagged, so every bootstrap "
                               "resample gives J = 1.000 and the case bootstrap is degenerate; the interval is instead "
                               "detection's exact Clopper-Pearson limits minus the false-alarm rate's "
                               "(scripts/agent_value_table.summarize)")
                    ctx.num.add(nk, pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]" + ("†" if marked else ""), rel,
                                how + " (with its 95% interval)" + why)
                    row.append(tex_num(f3(pt)) + " " + tex_ci(lo, hi) + (r"$^\dagger$" if marked else ""))
                else:
                    row.append(ctx.num.add(nk, pt, pct(pt), rel, how + "; shown as a percentage").replace("%", r"\%"))
            body.append(row)
        if w == "tabular_adult":
            body.append("midrule")
    hdr = stack([""] + [hl("measures", c[0]) for c in T4_COLS])
    ctx.out["tables/t4_agent_vs_alarm.tex"] = booktabs("@{}>{\\raggedright\\arraybackslash}p{3.1cm}rrlrr@{}", hdr, body)


# ---------------------------------------------------------------------------------------------- T5
def t5(ctx: Ctx) -> None:
    secs = {t["headings"][-1]: t for t in md_tables(SENS_DOC)}
    settings = [("silent", "all"), ("silent", "benign"), ("noncrash", "all"), ("noncrash", "benign")]
    label_f = {"silent": "silent (72)", "noncrash": "non-crash (108)"}
    label_c = {"all": "all (104)", "benign": "benign only (84)"}
    registered = {("static", "noncrash", "all"): "H13a", ("react", "silent", "all"): "H13b"}
    body = []
    for agent, heading in (("static", "Static agent"), ("react", "ReAct agent")):
        row = [tname("protocols", agent)]
        for fs, cs in settings:
            r = next(r for r in secs[heading]["rows"] if r[0].startswith(label_f[fs]) and r[1] == label_c[cs])
            pt, lo, hi = parse_val(r[4])
            if (agent, fs, cs) in registered:      # the registered cells equal the verdicts document
                v = ctx.p3res[registered[(agent, fs, cs)]]
                require(f3(v["delta"]) == f3(pt) and f3(v["lo"]) == f3(lo) and f3(v["hi"]) == f3(hi),
                        f"T5 {agent} {fs}/{cs}: sensitivity cell != registered {registered[(agent, fs, cs)]}")
            ctx.num.add(f"T5.{agent}.{fs}.{cs}", pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", SENS_DOC,
                        "EXPLORATORY: Luna medium - none, no-reference arm, Delta J with its paired case-bootstrap 95% "
                        "interval (B = 10,000)" + ("; = the registered " + registered[(agent, fs, cs)]
                                                    if (agent, fs, cs) in registered else ""))
            mark = r"$^\dagger$" if (agent, fs, cs) in registered else ""
            row.append(f"{tex_num(f3(pt))}{mark} {tex_ci(lo, hi)}")
        body.append(row)
    hdr = [["", r"\multicolumn{2}{c}{" + tname("fault_sets", "silent") + "}",
            r"\multicolumn{2}{c}{" + tname("fault_sets", "noncrash") + "}"],
           ["", tname("control_sets", "all"), tname("control_sets", "benign"),
            tname("control_sets", "all"), tname("control_sets", "benign")]]
    ctx.out["tables/t5_sensitivity.tex"] = booktabs("@{}lllll@{}", hdr, body,
                                                    note=r"% \dagger = the pre-specified cell (equals the registered result).")


# ---------------------------------------------------------------------------------------------- T6
def t6(ctx: Ctx) -> None:
    r17 = ctx.p3res["H17"]
    h14s = ctx.p3res[f"H14[{p3.CONDITION_NAMES[p3.SONNET_OFF]}]"]
    body, js = [], {}
    for agent in ("static", "react"):
        side = p3.Side(ctx.img, p3.SONNET_OFF, {agent}, p3.OFF, p3.SILENT_MECHANISMS)
        assert_ops(ctx.img, agent, p3.SONNET_OFF, p3.OFF, f"T6 {agent}")
        j, det, fa = jdf(side, SILENT)
        js[agent] = j
        c = counts(side)
        src = f"results_release/{'stage4_part3_static' if agent == 'static' else 'stage4_part3_react'} (trials)"
        row = [tname("protocols", agent),
               tex_num(ctx.num.add(f"T6.{agent}.J", j, f3(j), src, "J = DET - FA, Sonnet 5 thinking disabled, "
                                   "no-statistics arm, 72 leakage + metric-inflation faults, 104 controls "
                                   "(harness/prereg_part3.Side)"))]
        for m in ("data_leakage", "metric_inflation"):
            k, n = c["f"][m]
            row.append(ctx.num.add(f"T6.{agent}.detection.{m}", k / n, pct(k / n), src + "; checked against " + GEN[agent],
                                   f"detection rate on {m} faulty trials ({k}/{n}), as a percentage").replace("%", r"\%"))
        a = ctrl_split(c["c"])["all"]
        row.append(ctx.num.add(f"T6.{agent}.false_alarms", a[0], frac(*a), src, "flagged control trials / control trials"))
        body.append(row)
    close(js["static"] - js["react"], r17["delta"], "T6: J(static) - J(tool) vs registered H17")
    close(js["react"], h14s["headroom"]["point"], "T6: Tool J vs the registered H14 screening value")
    body.append("midrule")
    body.append([tname("measures", "difference"), tex_num(ctx.num.add("T6.difference", r17["delta"], f3(r17["delta"]), VERDICTS_DOC,
                                                   "registered H17: J(static) - J(tool), paired by case")) + " "
                 + ctx.num.add("T6.difference_ci", [r17["lo"], r17["hi"]], tex_ci(r17["lo"], r17["hi"]), VERDICTS_DOC,
                               "registered H17 95% paired case-bootstrap interval, B = 10,000"), "", "", ""])
    hdr = [["", tname("measures", "j"),
            r"\multicolumn{2}{c}{" + tname("measures", "detection") + "}", tname("measures", "false_alarm")],
           ["", "", tname("fault_types", "data_leakage"), tname("fault_types", "metric_inflation"), ""]]
    ctx.out["tables/t6_protocols.tex"] = booktabs("@{}llrrr@{}", hdr, body)


# ---------------------------------------------------------------------------------------------- TA
def _verdict(v: str) -> str:
    return tname("verdicts", v)


def p_str(p: float) -> str:
    """A bootstrap or exact p at 4 decimals; exactly 0 (no resample of B = 10,000 on the null side) as '< 0.0002'."""
    return "< 0.0002" if f"{p:.4f}" == "0.0000" else f"{p:.4f}"


def tex_p(s: str) -> str:
    return s.replace("<", "$<$")


def ta(ctx: Ctx) -> None:
    res = ctx.p3res
    tests, screen = [], []
    T, I = name("workloads", "tabular_adult"), name("workloads", "image_fmnist")

    def fault(m):
        return tname("fault_types", m)

    def op_label(op):
        m = ss.MECHANISM[op]
        return fault(m) + (f" ({tname('fault_variants', 'neutral')})" if "_neutral" in op else "")

    # ---- tabular H9
    h9 = [dict(zip(t["header"], r)) for t in md_tables(P1_GEN) if any("H9" in h for h in t["headings"])
          and t["header"][0] == "operator" for r in t["rows"]]
    head9 = next(t for t in md_tables(P1_GEN) if any("H9" in h for h in t["headings"]))["headings"][-1]
    v9 = re.search(r"\*\*(\w+)\*\*", head9).group(1)
    first = True
    for d in h9:
        if d["status"] != "carries_decision":
            continue
        pt, lo, hi = parse_val(d["Δ Luna − Haiku [95% CI]"])
        op = d["operator"]
        ctx.num.add(f"TA.H9.{ss.MECHANISM[op]}", pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", P1_GEN + " (H9)",
                    "registered H9: Luna - Haiku detection, no reference, per decision-carrying fault type")
        tests.append(["H9" if first else "", tex_text(T) if first else "",
                      f"{tname('models', 'luna_default')} $-$ {tname('models', 'haiku')} detection, "
                      f"{tname('reference_arms', 'off')}: " + op_label(op),
                      f"{tex_num(f3(pt))} {tex_ci(lo, hi)}", "--" if first else "",
                      tname("multiple_tests", "h9") if first else "", _verdict(v9) if first else ""])
        first = False
    for d in h9:
        if d["operator"].startswith("leakage"):
            continue
        pt, lo, hi = parse_val(d["Haiku off detect [95% CI]"])
        ok = d["status"] == "carries_decision"
        require(ok == (hi < 0.85), f"TA H9 screen {d['operator']}: status vs upper bound {hi}")
        screen.append(["H9", (tname('models', 'haiku'), f"{tname('measures', 'detection_lc')}, {tname('reference_arms', 'off')}", ": "),
                       op_label(d["operator"]), tex_num(f3(pt)), tex_num(f3(hi)),
                       r"$<$ 0.85", tname("screening", "yes" if ok else "no")])
        ctx.num.add(f"TA.screen.H9.{ss.MECHANISM[d['operator']]}", [pt, hi], f"{f3(pt)} / {f3(hi)}", P1_GEN + " (H9)",
                    "screen: Haiku no-reference detection and its 95% upper bound; passes if upper < 0.85")
    # ---- tabular H10
    h10 = {r[0]: dict(zip(t["header"], r)) for t in md_tables(P1_GEN) if any("H10" in h for h in t["headings"])
           and t["header"][0] == "model" for r in t["rows"]}
    sec = [{"model": r[0], "operator": r[1], "symptom": r[2], "arm": r[3], "benefit": r[6]}
           for t in md_tables(P1_GEN) if any("Secondary" in h for h in t["headings"]) for r in t["rows"]]
    for prov, key in (("anthropic", "haiku"), ("openai", "luna_p1")):
        d = h10[prov]
        label = tname("models", "haiku" if prov == "anthropic" else "luna_default")   # LaTeX form
        if d["verdict"] == "UNTESTABLE":
            tests.append(["H10", tex_text(T), f"{tname('measures', 'share_rule_gain')} ({tname('measures', 'detection_lc')}): {label}", "--",
                          "--", tname("multiple_tests", "h10"), _verdict("UNTESTABLE")])
        else:
            pt, lo, hi = parse_val(d["f [95% CI]"])
            ctx.num.add(f"TA.H10.{key}", pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", P1_GEN + " (H10)",
                        "registered H10 fraction f with its 95% interval")
            p10 = float(d["bootstrap p (f = 0.5)"])
            ps = ctx.num.add(f"TA.p.H10.{key}", p10, p_str(p10), P1_GEN + " (H10, column 'bootstrap p (f = 0.5)')",
                             "registered H10 bootstrap p for f = 0.5 (B = 10,000); 0.0000 printed as < 0.0002")
            tests.append(["H10", tex_text(T), f"{tname('measures', 'share_rule_gain')} ({tname('measures', 'detection_lc')}): {label}",
                          f"{tex_num(f3(pt))} {tex_ci(lo, hi)}", tex_p(ps), tname("multiple_tests", "h10"),
                          _verdict(d["verdict"])])
        elig = set() if d["eligible operators (rule − off ≥ 0.30)"] == "none" else set(
            x.strip() for x in d["eligible operators (rule − off ≥ 0.30)"].split(","))
        for s in sec:
            if s["model"] != prov or s["arm"] != "rule.v2" or s["symptom"] == "crash":
                continue
            gap = float(s["benefit"])
            ok = gap >= 0.30
            require(ok == (s["operator"] in elig), f"TA H10 screen {prov} {s['operator']}: gap {gap} vs eligible list")
            screen.append(["H10", (label, f"{tname('measures', 'detection_lc')}, {tname('reference_arms', 'rule')} $-$ "
                           f"{tname('reference_arms', 'off')}", ": "), op_label(s["operator"]),
                           tex_num(f3(gap)), "--", r"$\geq$ 0.30", tname("screening", "yes" if ok else "no")])
            ctx.num.add(f"TA.screen.H10.{key}.{s['operator']}", gap, f3(gap), P1_GEN + " (secondary table, rule arm)",
                        "screen: rule - off detection gap; operator enters f if gap >= 0.30")
    # ---- tabular legitimate-edit contrasts (Part 1, static review only: the first experiment ran no tool-use controls)
    p1_ctrl = Counter(r["_agent"] for r in ctx.data.records("stage4_part1") if r["_tier"] == "control")
    require(set(p1_ctrl) == {"static"}, f"TA legitimate edits: Part 1 control trials by protocol {dict(p1_ctrl)}")
    bt = next(t for t in md_tables(P1_GEN) if any("Benign controls" in h for h in t["headings"]))
    require("Holm over the 4 contrasts" in (ROOT / P1_GEN).read_text(), "TA legitimate edits: multiplicity line changed")
    require(len(bt["rows"]) == 4, f"TA legitimate edits: {len(bt['rows'])} contrasts")
    for r in bt["rows"]:
        d = dict(zip(bt["header"], r))
        prov, arms_ = d["contrast"].split(":")
        arm = arms_.split("-")[0]
        label = tname("models", "haiku" if prov == "anthropic" else "luna_default")
        pt, lo, hi = parse_val(d["Δ [Newcombe 95% CI]"])
        pv = float(d["McNemar p"])
        base = f"TA.legit.{prov}.{arm}"
        ctx.num.add(base, pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", P1_GEN + " (Benign controls - paired arm contrast)",
                    f"registered contrast: false-alarm rate on the 72 legitimate edits, {arm} - off, static review, "
                    "paired by case; Newcombe 95% interval")
        ps = ctx.num.add(f"TA.p.legit.{prov}.{arm}", pv, p_str(pv), P1_GEN + " (Benign controls - paired arm contrast)",
                         "exact two-sided McNemar p")
        tests.append([tname("test_names", "legit"), tex_text(T),
                      f"{label}, {tname('protocols', 'static')}: {tname('reference_arms', arm)} $-$ "
                      f"{tname('reference_arms', 'off')}, {tname('measures', 'legit_fa_rate')}",
                      f"{tex_num(f3(pt))} {tex_ci(lo, hi)}", tex_p(ps), tname("multiple_tests", "legit"),
                      _verdict(d["verdict"])])
    # ---- tabular H11 / H12
    for hyp, model_label in (("H11", f"{tname('models', 'luna_medium')} $-$ {tname('models', 'luna_none')}"),
                             ("H12", f"{tname('models', 'sonnet_xhigh')} $-$ {tname('models', 'sonnet_off')}")):
        t = next(t for t in md_tables(P2_GEN) if any(hyp in h for h in t["headings"]) and t["header"][0] == "mechanism")
        v = re.search(r"\*\*(\w+)\*\*", t["headings"][-1]).group(1)
        tests.append([hyp, tex_text(T), f"{model_label}, detection", "--", "--", tname("multiple_tests", "h11_h12"),
                      _verdict(v)])
        for r in t["rows"]:
            pt, lo, hi = parse_val(r[1])
            ok = r[2] == "yes"
            require(ok == (hi < 0.85), f"TA {hyp} screen {r[0]}")
            screen.append([hyp, (tname("screening", "less_reasoning"), f"{tname('measures', 'detection_lc')}, "
                                                                     f"{tname('reference_arms', 'off')}", ": "), fault(r[0]), tex_num(f3(pt)), tex_num(f3(hi)),
                           r"$<$ 0.85", tname("screening", "yes" if ok else "no")])
            ctx.num.add(f"TA.screen.{hyp}.{r[0]}", [pt, hi], f"{f3(pt)} / {f3(hi)}", P2_GEN + f" ({hyp})",
                        "screen: less-reasoning detection and its 95% upper bound; passes if upper < 0.85")
    # ---- image tests (locked code, asserted against the verdicts document)
    nm = {k: tname("models", k) for k in ("luna_medium", "luna_none", "haiku", "sonnet_off")}
    pr = {k: tname("protocols", k) for k in ("static", "react")}
    off = tname("reference_arms", "off")
    desc = {"H13a": f"{nm['luna_medium']} $-$ {nm['luna_none']}, {pr['static']}, {off}: J",
            "H13b": f"{nm['luna_medium']} $-$ {nm['luna_none']}, {pr['react']}, {off}: J",
            "H15": f"{nm['luna_medium']} $-$ {nm['haiku']}, {off}: J",
            "H17": f"{nm['sonnet_off']}, {off}: {pr['static']} $-$ {pr['react']} J"}
    for k, r in res.items():
        src = VERDICTS_DOC + " (recomputed by harness/prereg_part3, asserted equal)"
        if k.startswith("H14"):
            cond = next(c for c in p3.H14_CONDITIONS if p3.CONDITION_NAMES[c] in k)
            d = (f"{tname('models', COND_KEY[cond])}, {tname('protocols', 'react')}: "
                 f"{tname('reference_arms', 'stats')} $-$ {tname('reference_arms', 'off')} J")
        elif k.startswith("H16"):
            cond = next(c for c in p3.H16_CONDITIONS if p3.CONDITION_NAMES[c] in k)
            d = (f"{tname('models', COND_KEY[cond])}, {tname('protocols', 'static')}: "
                 f"{tname('measures', 'share_rule_gain_lc')} ({tname('measures', 'j')})")
        else:
            d = desc[k]
        hid = k.split("[")[0]
        if r["kind"] == "iu":
            for j, m in enumerate(r["eligible"]):
                pm = r["per_mechanism"][m]
                ctx.num.add(f"TA.{k}.{m}", pm["delta"], f"{f3(pm['delta'])} [{f3(pm['lo'])}, {f3(pm['hi'])}]", src,
                            f"registered {k}: per fault type Delta J")
                if j == 0:
                    ps = ctx.num.add(f"TA.p.{k}", r["p"], p_str(r["p"]), src,
                                     "registered H15 intersection-union p: the largest p among its qualifying fault types "
                                     "(B = 10,000); 0.0000 printed as < 0.0002")
                tests.append([hid if j == 0 else "", tex_text(I) if j == 0 else "", d + ", " + fault(m),
                              f"{tex_num(f3(pm['delta']))} {tex_ci(pm['lo'], pm['hi'])}", tex_p(ps) if j == 0 else "",
                              tname("multiple_tests", "image") if j == 0 else "", _verdict(r["verdict"]) if j == 0 else ""])
            continue
        pt = r["f"] if r["kind"] == "f" else r["delta"]
        ctx.num.add(f"TA.{k}", pt, f"{f3(pt)} [{f3(r['lo'])}, {f3(r['hi'])}]", src, f"registered {k}")
        ps = ctx.num.add(f"TA.p.{k}", r["p"], p_str(r["p"]), src,
                         f"registered {k} two-sided bootstrap p (B = 10,000); 0.0000 printed as < 0.0002")
        tests.append([hid, tex_text(I), d, f"{tex_num(f3(pt))} {tex_ci(r['lo'], r['hi'])}", tex_p(ps),
                      tname("multiple_tests", "image"), _verdict(r["verdict"])])
    # image screening: per fault type where the registered rule is per fault type
    for k, lower in (("H13a", tname("models", "luna_none") + ", " + tname("protocols", "static")),
                     ("H13b", tname("models", "luna_none") + ", " + tname("protocols", "react")),
                     ("H15", tname("models", "haiku") + ", " + tname("screening", "both_protocols"))):
        for m, h in sorted(res[k]["headroom"].items()):
            require(h["eligible"] == (h["hi"] < 0.85), f"TA {k} screen {m}")
            screen.append([k, (lower, f"{tname('measures', 'j')}, {tname('reference_arms', 'off')}", ": "), fault(m), tex_num(f3(h["point"])), tex_num(f3(h["hi"])),
                           r"$<$ 0.85", tname("screening", "yes" if h["eligible"] else "no")])
            ctx.num.add(f"TA.screen.{k}.{m}", [h["point"], h["hi"]], f"{f3(h['point'])} / {f3(h['hi'])}",
                        VERDICTS_DOC + " (screen recomputed by the locked harness/prereg_part3)",
                        "screen: lower side's J and its 95% upper bound (case bootstrap, B = 2,000); passes if upper < 0.85")
    for k, r in res.items():
        if k.startswith("H14") or k == "H17":
            cond = p3.SONNET_OFF if k == "H17" else next(c for c in p3.H14_CONDITIONS if p3.CONDITION_NAMES[c] in k)
            h = r["headroom"]
            ok = h["hi"] < 0.85
            screen.append([k.split("[")[0], (tname('models', COND_KEY[cond]),
                           f"{tname('protocols', 'react')}: {tname('measures', 'j')}, {tname('reference_arms', 'off')}", ", "),
                           tname("fault_sets", "silent"), tex_num(f3(h["point"])), tex_num(f3(h["hi"])),
                           r"$<$ 0.85", tname("screening", "yes" if ok else "no")])
            ctx.num.add(f"TA.screen.{k}", [h["point"], h["hi"]], f"{f3(h['point'])} / {f3(h['hi'])}",
                        VERDICTS_DOC + " (screen recomputed by the locked harness/prereg_part3)",
                        "screen: Tool no-reference J on leakage + metric inflation (pooled, as registered) and its 95% "
                        "upper bound (B = 2,000); passes if upper < 0.85")
        if k.startswith("H16"):
            cond = next(c for c in p3.H16_CONDITIONS if p3.CONDITION_NAMES[c] in k)
            for m, g in sorted(r["gaps"].items()):
                ok = m in r["eligible"]
                require(ok == (g >= 0.30), f"TA {k} screen {m}")
                screen.append(["H16", (f"{tname('models', COND_KEY[cond])}, {tname('protocols', 'static')}",
                               f"{tname('measures', 'j')}, {tname('reference_arms', 'rule')} $-$ {tname('reference_arms', 'off')}",
                               ": "),
                               fault(m), tex_num(f3(g)), "--", r"$\geq$ 0.30", tname("screening", "yes" if ok else "no")])
                ctx.num.add(f"TA.screen.{k}.{m}", g, f3(g), VERDICTS_DOC + " (screen recomputed by the locked code)",
                            "screen: J(rule) - J(off) gap; the fault type enters f if gap >= 0.30")
    # one tabular, grouped by study; the Workload column becomes the group header; the rule for multiple tests as a
    # code (the codes and their meaning: multiple_tests_code / multiple_tests in the names file)
    code = {tname("multiple_tests", k): tname("multiple_tests_code", k) for k in names()["multiple_tests"]}
    study = {tex_text(T): "study1", tex_text(I): "study2"}
    body, cur = [], None
    for r in tests:
        if r[1] and study[r[1]] != cur:
            cur = study[r[1]]
            if body:
                body.append("addlinespace")
            body.append(group_row(tname("studies", cur), 6, "textbf"))
        body.append([r[0], r[2], r[3], r[4], code[r[5]] if r[5] else "", r[6]])
    hdr = stack([hl("ta_tests", "test"), hl("ta_tests", "contrast"), hl("ta_tests", "estimate"),
                 hl("measures", "p_unadjusted"), hl("measures", "multiple_tests"), hl("ta_tests", "verdict")])
    ctx.out["tables/ta_prespecified_tests.tex"] = booktabs("@{}>{\\raggedright\\arraybackslash}p{1.25cm}>{\\raggedright\\arraybackslash}p{4.5cm}lllr@{}", hdr, body)
    ctx.out["tables/ta_screening.tex"] = booktabs("@{}lrrll@{}", stack(
        [hl("ta_screen", k) for k in ("row", "value", "upper", "rule", "passed")]), screening_rows(screen))


def screening_rows(screen: list) -> list:
    """Screening rows grouped by study, then by test (and by model where a test screens several models on several
    fault types); the part of the screened quantity that a group shares is printed once, in its group header row."""
    tabular_tests = {"H9", "H10", "H11", "H12"}
    out, cur_study = [], None
    groups: list = []
    for r in screen:                                   # consecutive rows of one test form a group
        if groups and groups[-1][0] == r[0]:
            groups[-1][1].append(r)
        else:
            groups.append((r[0], [r]))
    for test, rows in groups:
        st = "study1" if test in tabular_tests else "study2"
        if st != cur_study:
            if out:
                out.append("addlinespace")
            out.append(group_row(tname("studies", st), 5, "textbf"))
            cur_study = st
        models = list(dict.fromkeys(r[1][0] for r in rows))
        faults = {r[2] for r in rows}
        if len(models) > 1 and len(faults) == 1:      # one fault set, several models: the model labels the rows
            rest = {r[1][1] for r in rows}
            require(len(rest) == 1, f"screening {test}: rows differ in more than the model")
            out.append(group_row(f"{test}: {next(iter(rest))}; {next(iter(faults))}", 5))
            out += [["\\quad " + r[1][0]] + r[3:] for r in rows]
            continue
        for m in models:
            sub = [r for r in rows if r[1][0] == m]
            q = sub[0][1]
            out.append(group_row(f"{test}: {q[0]}{q[2]}{q[1]}", 5))
            out += [["\\quad " + r[2]] + r[3:] for r in sub]
    return out


VARIANT_DOC = "docs/audits/stage4_part3_variant_sensitivity.md"


def ta_variant_check(ctx: Ctx) -> None:
    """EXPLORATORY appendix table: the nine registered tests with the two naming variants drawn together
    (docs/audits/stage4_part3_variant_sensitivity.md), beside the registered values (asserted equal to the verdicts)."""
    res = ctx.p3res
    t = next(t for t in md_tables(VARIANT_DOC) if t["header"][0] == "test")
    require("EXPLORATORY" in (ROOT / VARIANT_DOC).read_text().splitlines()[0], "variant check: report not EXPLORATORY")
    body, cur = [], None
    for r in t["rows"]:
        d = dict(zip(["test", "estimate", "reg", "reg_p", "tog", "tog_p", "ratio", "holm"], r))
        if d["test"]:
            cur = d["test"]
        if "component" in d["estimate"] or "intersection" in d["estimate"]:
            continue                       # clause components and H15's IU line: not part of this table
        reg = res[cur]
        mech = d["estimate"].split()[-1] if cur == "H15" else None
        want = reg["per_mechanism"][mech] if mech else reg
        pt_w = want["f"] if cur.startswith("H16") else want["delta"]
        pt, lo, hi = parse_val(d["reg"])
        require((f3(pt), f3(lo), f3(hi)) == (f3(pt_w), f3(want["lo"]), f3(want["hi"])),
                f"variant check {cur} {mech or ''}: registered cell {d['reg']} != the registered verdict")
        require(d["reg_p"] == p_str(want["p"]), f"variant check {cur}: registered p {d['reg_p']} != {p_str(want['p'])}")
        tlo, thi = (float(x) for x in re.match(r"\[(\S+), (\S+)\]", d["tog"]).groups())
        tp = d["tog_p"]
        key = f"TA.variant.{cur}" + (f".{mech}" if mech else "")
        src = VARIANT_DOC + " (EXPLORATORY)"
        ctx.num.add(key + ".registered", pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", src + "; = " + VERDICTS_DOC,
                    "registered estimate with its 95% interval")
        ctx.num.add(key + ".registered_p", want["p"], p_str(want["p"]), src, "registered p (B = 10,000)")
        ctx.num.add(key + ".together_ci", [tlo, thi], f"[{f3(tlo)}, {f3(thi)}]", src,
                    "EXPLORATORY: 95% interval with the two naming variants of one (mechanism, strength, seed) drawn "
                    "together; point estimate unchanged")
        ctx.num.add(key + ".together_p", None if tp.startswith("<") else float(tp), tp, src,
                    "EXPLORATORY: p with the variants drawn together (B = 10,000)")
        what = tname("fault_types", mech) if mech else (
            tname("models", COND_KEY[next(c for c in p3.CONDITION_NAMES if p3.CONDITION_NAMES[c] in cur)])
            if "[" in cur else "")
        est = tname("measures", "f_j" if cur.startswith("H16") else "delta_j")
        body.append([cur.split("[")[0], what, est, f"{tex_num(f3(pt))} {tex_ci(lo, hi)}", tex_p(p_str(want["p"])),
                     tex_ci(tlo, thi), tex_p(tp)])
    require(len({b[0] + b[1] for b in body}) == 11, f"variant check: {len(body)} rows (nine tests, H15 x 3)")
    hdr = [[tname("ta_tests", "test"), "", "", r"\multicolumn{2}{c}{" + tname("variant_check", "registered") + "}",
            r"\multicolumn{2}{c}{" + tname("variant_check", "together") + "}"]]
    hdr += stack(["", "", "", hl("variant_check", "estimate_ci"), hl("measures", "p_unadjusted"),
                  hl("variant_check", "ci"), hl("measures", "p_unadjusted")])
    ctx.out["tables/ta_variant_check.tex"] = booktabs("@{}l>{\\raggedright\\arraybackslash}p{2.6cm}lllll@{}", hdr, body,
                                                     cmidrules=[r"\cmidrule(lr){4-5}", r"\cmidrule(lr){6-7}"],
                                                     note="% EXPLORATORY (post hoc): not pre-registered, no verdict.")


# ---------------------------------------------------------------------------------------------- TA names check
NAMES_DOC = "docs/audits/stage4_part3_descriptive_names_sensitivity.md"


def ta_names_check(ctx: Ctx) -> None:
    """EXPLORATORY appendix table: the nine registered tests without the 36 neutral-name image cases
    (docs/audits/stage4_part3_descriptive_names_sensitivity.md), beside the registered values (asserted equal to the
    verdicts)."""
    res = ctx.p3res
    text = (ROOT / NAMES_DOC).read_text()
    require("EXPLORATORY" in text.splitlines()[0], "names check: report not EXPLORATORY")
    t = next(t for t in md_tables(NAMES_DOC) if t["header"][0] == "test" and len(t["header"]) == 8)
    body, cur = [], None
    for r in t["rows"]:
        d = dict(zip(["test", "estimate", "reg", "reg_p", "red", "red_p", "cases", "holm"], r))
        if d["test"]:
            cur = d["test"]
        if "intersection" in d["estimate"]:
            continue                       # H15's IU line: not part of this table
        reg = res[cur]
        mech = d["estimate"].split()[-1] if cur == "H15" else None
        want = reg["per_mechanism"][mech] if mech else reg
        pt_w = want["f"] if cur.startswith("H16") else want["delta"]
        pt, lo, hi = parse_val(d["reg"])
        require((f3(pt), f3(lo), f3(hi)) == (f3(pt_w), f3(want["lo"]), f3(want["hi"])),
                f"names check {cur} {mech or ''}: registered cell {d['reg']} != the registered verdict")
        require(d["reg_p"] == p_str(want["p"]), f"names check {cur}: registered p {d['reg_p']} != {p_str(want['p'])}")
        npt, nlo, nhi = parse_val(d["red"])
        np_ = d["red_p"]
        c_reg, c_red = (int(x) for x in re.match(r"(\d+) → (\d+)$", d["cases"]).groups())
        key = f"TA.names.{cur}" + (f".{mech}" if mech else "")
        src = NAMES_DOC + " (EXPLORATORY)"
        ctx.num.add(key + ".registered", pt, f"{f3(pt)} [{f3(lo)}, {f3(hi)}]", src + "; = " + VERDICTS_DOC,
                    "registered estimate with its 95% interval")
        ctx.num.add(key + ".registered_p", want["p"], p_str(want["p"]), src, "registered p (B = 10,000)")
        ctx.num.add(key + ".without_neutral", npt, f"{f3(npt)} [{f3(nlo)}, {f3(nhi)}]", src,
                    "EXPLORATORY: the same test without the 36 neutral-name image cases (registered controls, "
                    "qualifying fault types, B = 10,000, seeds and rules), with its 95% interval")
        ctx.num.add(key + ".without_neutral_p", None if np_.startswith("<") else float(np_), np_, src,
                    "EXPLORATORY: p without the neutral-name cases (B = 10,000); 0 printed as < 0.0002")
        ctx.num.add(key + ".faulty_cases", [c_reg, c_red], f"{c_reg} → {c_red}", src,
                    "faulty cases in the test's paired strata, registered -> without the neutral-name cases")
        what = tname("fault_types", mech) if mech else (
            tname("models", COND_KEY[next(c for c in p3.CONDITION_NAMES if p3.CONDITION_NAMES[c] in cur)])
            if "[" in cur else "")
        est = tname("measures", "f_j" if cur.startswith("H16") else "delta_j")
        body.append([cur.split("[")[0], what, est, tex_num(f3(pt)), tex_p(p_str(want["p"])), tex_num(f3(npt)),
                     tex_p(np_), f"{c_reg} $\\rightarrow$ {c_red}"])
        body.append(["", "", "", tex_ci(lo, hi), "", tex_ci(nlo, nhi), "", ""])
    require(len({b[0] + b[1] for b in body[::2]}) == 11, f"names check: {len(body) // 2} rows (nine tests, H15 x 3)")
    hdr = [[tname("ta_tests", "test"), "", "", r"\multicolumn{2}{c}{" + tname("names_check", "registered") + "}",
            r"\multicolumn{2}{c}{" + tname("names_check", "without") + "}", ""]]
    hdr += stack(["", "", "", hl("names_check", "estimate_ci"), hl("measures", "p_unadjusted"),
                  hl("names_check", "estimate_ci"), hl("measures", "p_unadjusted"), hl("names_check", "cases")])
    ctx.out["tables/ta_names_check.tex"] = booktabs("@{}l>{\\raggedright\\arraybackslash}p{2.6cm}llllll@{}", hdr, body,
                                                   cmidrules=[r"\cmidrule(lr){4-5}", r"\cmidrule(lr){6-7}"],
                                                   note="% EXPLORATORY (post hoc): not pre-registered, no verdict.")


# ---------------------------------------------------------------------------------------------- TA seed leave-out
SEED_DOC = "docs/audits/stage4_part3_seed_leaveout.md"


def ta_seed_leaveout(ctx: Ctx) -> None:
    """EXPLORATORY appendix table: H13a and H13b leaving out one training seed of the faulty cases at a time
    (docs/audits/stage4_part3_seed_leaveout.md); the registered row asserted equal to the verdicts."""
    res = ctx.p3res
    text = (ROOT / SEED_DOC).read_text()
    require("EXPLORATORY" in text.splitlines()[0], "seed leave-out: report not EXPLORATORY")
    t = next(t for t in md_tables(SEED_DOC) if t["header"][0] == "seed left out")
    tests = ("H13a", "H13b")
    require(len(t["header"]) == 1 + 5 * len(tests), f"seed leave-out: header {t['header']}")
    src = SEED_DOC + " (EXPLORATORY)"
    body, gains = [], {k: {} for k in tests}
    for r in t["rows"]:
        label = r[0]
        reg = label.startswith("none")
        key = "none" if reg else label
        require(reg or re.fullmatch(r"\d+", label), f"seed leave-out: row label {label!r}")
        line1 = [tname("seed_leaveout", "none") if reg else label]
        line2 = [""]
        for i, test in enumerate(tests):
            nf, gain, part, clause, p = r[1 + 5 * i: 6 + 5 * i]
            g, glo, ghi = parse_val(gain)
            q, qlo, qhi = parse_val(part)
            if reg:
                v = res[test]
                cl = v["clause"]
                require((f3(g), f3(glo), f3(ghi)) == (f3(v["delta"]), f3(v["lo"]), f3(v["hi"])),
                        f"seed leave-out {test}: registered row {gain} != the registered verdict")
                require((f3(q), f3(qlo), f3(qhi)) == (f3(cl["point"]), f3(cl["lo"]), f3(cl["hi"])),
                        f"seed leave-out {test}: registered part {part} != the registered clause component")
                require(p == p_str(v["p"]) and (clause == "yes") == cl["met"],
                        f"seed leave-out {test}: registered p or clause differs")
                require(int(nf) == sum(n for m, n in v["clusters"].items() if m != "controls"),
                        f"seed leave-out {test}: registered faulty cases")
            else:
                gains[test][key] = g
            b = f"TA.seed.{key}.{test}"
            how = ("EXPLORATORY: GPT-5.6 Luna medium - none, no statistics, registered fault types and seed, B = 10,000, "
                   + ("all cases (= the registered result)" if reg else f"without every faulty case built on training seed {key}"))
            ctx.num.add(b + ".faulty_cases", int(nf), nf, src, "faulty cases in the comparison; " + how)
            ctx.num.add(b + ".gain_j", g, f"{f3(g)} [{f3(glo)}, {f3(ghi)}]", src + ("; = " + VERDICTS_DOC if reg else ""),
                        "gain in J with its 95% percentile interval; " + how)
            ctx.num.add(b + ".part", q, f"{f3(q)} [{f3(qlo)}, {f3(qhi)}]", src + ("; = " + VERDICTS_DOC if reg else ""),
                        ("part from fewer false alarms, FA(none) - FA(medium)" if test == "H13a" else
                         "part from higher detection, DET(medium) - DET(none)") + ", with its 95% interval; " + how)
            ctx.num.add(b + ".clause_holds", clause.strip("*") == "yes", clause.strip("*"), src,
                        "NOT PRINTED: the registered clause rule (part's lower bound > 0 and part >= 0.5 x gain); " + how)
            ctx.num.add(b + ".p", None if p.startswith("<") else float(p), p, src,
                        "NOT PRINTED: two-sided bootstrap p of the gain in J; " + how)
            line1 += [nf, tex_num(f3(g)), tex_num(f3(q))]
            line2 += ["", tex_ci(glo, ghi), tex_ci(qlo, qhi)]
        body += [line1, line2]
        if reg:
            body.append("midrule")
    require(len(gains["H13a"]) == 6, f"seed leave-out: {len(gains['H13a'])} seeds")
    for test in tests:
        lo_s = min(gains[test], key=gains[test].get)
        hi_s = max(gains[test], key=gains[test].get)
        for which, sk in (("smallest", lo_s), ("largest", hi_s)):
            ctx.num.add(f"TA.seed.{which}_gain.{test}", gains[test][sk], f"{f3(gains[test][sk])} (seed {sk} left out)",
                        src, f"NOT PRINTED: the {which} gain in J over the six runs that leave one seed out")
    sl = lambda k: tname("seed_leaveout", k)  # noqa: E731
    hdr = [["", r"\multicolumn{3}{c}{" + sl("h13a") + "}", r"\multicolumn{3}{c}{" + sl("h13b") + "}"]]
    hdr += stack([hl("seed_leaveout", "seed"), hl("seed_leaveout", "faulty"), hl("seed_leaveout", "gain"),
                  hl("seed_leaveout", "part_fa"), hl("seed_leaveout", "faulty"), hl("seed_leaveout", "gain"),
                  hl("seed_leaveout", "part_det")])
    ctx.out["tables/ta_seed_leaveout.tex"] = booktabs("@{}lcccccc@{}", hdr, body,
                                                     cmidrules=[r"\cmidrule(lr){2-4}", r"\cmidrule(lr){5-7}"],
                                                     note="% EXPLORATORY (post hoc): not pre-registered, no verdict.")


# ---------------------------------------------------------------------------------------------- TA recovery strict
# (experiment, display key, sweep, source report, the report's row label, condition_of label)
RECOVERY_ROWS = [
    ("study1_first", "haiku", "stage4_part1", AV1, "claude-haiku-4-5-20251001 · static · stats.v2",
     "claude-haiku-4-5-20251001"),
    ("study1_first", "luna_default", "stage4_part1", AV1, "gpt-5.6-luna · static · stats.v2", "gpt-5.6-luna"),
    ("study1_second", "luna_none", "stage4_part2", AV2, "gpt-5.6-luna (effort=none, strict) · static · stats.v2",
     "gpt-5.6-luna (effort=none, strict)"),
    ("study1_second", "luna_medium", "stage4_part2", AV2, "gpt-5.6-luna (effort=medium, strict) · static · stats.v2",
     "gpt-5.6-luna (effort=medium, strict)"),
    ("study1_second", "sonnet_off", "stage4_part2", AV2, "claude-sonnet-5 (thinking=disabled) · static · stats.v2",
     "claude-sonnet-5 (thinking=disabled)"),
    ("study2", "haiku", "stage4_part3_static", AV3, "Haiku 4.5 · static · stats", "claude-haiku-4-5-20251001"),
    ("study2", "luna_none", "stage4_part3_static", AV3, "GPT-5.6 Luna none · static · stats",
     "gpt-5.6-luna (effort=none, strict)"),
    ("study2", "luna_medium", "stage4_part3_static", AV3, "GPT-5.6 Luna medium · static · stats",
     "gpt-5.6-luna (effort=medium, strict)"),
    ("study2", "sonnet_off", "stage4_part3_static", AV3, "Sonnet 5 thinking off · static · stats",
     "claude-sonnet-5 (thinking=disabled)"),
]
PAPER_QUOTED_RECOVERY = {("study1_first", "luna_default"): "0.489"}


def _mech_mean(trials, pred) -> float:
    by = defaultdict(list)
    for t in trials:
        by[ss.mechanism_of(t["_op"])].append(bool(pred(t)))
    rates = [sum(v) / len(v) for v in by.values()]
    return sum(rates) / len(rates)


def ta_recovery_strict(ctx: Ctx) -> None:
    """DESCRIPTIVE appendix table: verified recovery with and without the repairs recovered from text
    (submission_parse_warning.recovered), on T4's agent rows plus the first-experiment Luna row."""
    from harness.report_gen import condition_of
    body, prev = [], None
    for exp, key, sweep, rel, first, cond in RECOVERY_ROWS:
        f = [r for r in ctx.data.records(sweep) if r["_agent"] == "static" and r["_anchor"] == p3.STATS
             and not (r.get("conditions") or {}).get("pilot") and condition_of(r) == cond
             and r.get("_tier") != "control"]
        require(f, f"recovery table {exp} {key}: no faulty trials in the release")
        rec, strict = _mech_mean(f, ss._recovered), _mech_mean(f, ss._strict_recovered)
        folded = sum(1 for r in f if ss._folded(r))
        heading = "(iv)" if rel == AV3 else None
        cell = md_row(rel, first, heading=heading, header_has="identification (by mechanism)")["repair: verified recovery"]
        require(f3(parse_val(cell)[0]) == f3(rec), f"recovery table {exp} {key}: {f3(rec)} != report {cell}")
        if (exp, key) in PAPER_QUOTED_RECOVERY:
            require(f3(rec) == PAPER_QUOTED_RECOVERY[(exp, key)], f"recovery table {exp} {key}: {f3(rec)} != quoted")
        src = f"results_release/{sweep} (trials); column (a) checked against {rel}"
        base = f"TA.recovery.{exp}.{key}"
        how = ("faulty-case trials, static review, statistics arm; unweighted mean over the five fault types of the "
               "per-type rate (as T4)")
        a = ctx.num.add(base + ".verified", rec, pct(rec), src,
                        how + "; verified recovery as T4 prints it (harness.sweep_stats._recovered)")
        b = ctx.num.add(base + ".structured_only", strict, pct(strict), f"results_release/{sweep} (trials)",
                        how + "; only repairs submitted in the repair field count (harness.sweep_stats."
                        "_strict_recovered: recovered and not submission_parse_warning.recovered)")
        c = ctx.num.add(base + ".recovered_from_text", [folded, len(f)], frac(folded, len(f)),
                        f"results_release/{sweep} (trials)",
                        "faulty-case trials whose repair was recovered from text (submission_parse_warning.recovered)"
                        " / all faulty-case trials in the cell")
        if exp != prev:
            body.append(group_row(tname("experiments", exp), 4))
        body.append(["\\quad " + tname("models", key), a.replace("%", r"\%"), b.replace("%", r"\%"), c])
        prev = exp
    hdr = stack([hl("recovery_strict", k) for k in ("configuration", "verified", "structured", "folded")])
    ctx.out["tables/ta_recovery_strict.tex"] = booktabs("@{}lrrr@{}", hdr, body,
                                                       note="% DESCRIPTIVE: not a test.")


MODEL_KEYS = {("claude-haiku-4-5-20251001", None, None): "haiku", ("gpt-5.6-luna", None, None): "luna_default",
              ("claude-sonnet-5", None, "disabled"): "sonnet_off", ("claude-sonnet-5", "xhigh", None): "sonnet_xhigh",
              ("gpt-5.6-luna", "none", None): "luna_none", ("gpt-5.6-luna", "medium", None): "luna_medium",
              ("gpt-6-luna", "medium", None): "gpt6_luna_medium", ("gpt-6-sol", "medium", None): "gpt6_sol_medium"}
MODEL_ORDER = ["haiku", "luna_default", "luna_none", "luna_medium", "sonnet_off", "sonnet_xhigh", "gpt6_luna_medium",
               "gpt6_sol_medium"]


def model_key(r) -> str:
    c = r.get("conditions") or {}
    k = ((r.get("model") or {}).get("model_id"), c.get("effort"), c.get("thinking"))
    require(k in MODEL_KEYS, f"no display key for model configuration {k}")
    return MODEL_KEYS[k]


def _experiment_records(ctx: Ctx):
    for k, sweeps, _w in EXPERIMENTS:
        for s in sweeps:
            for r in ctx.data.records(s):
                yield k, s, r


def ta_missing_answers(ctx: Ctx) -> None:
    """DESCRIPTIVE: trials whose scored answer states no detection (submission.diagnosis.detected missing), per
    experiment x protocol x model configuration, statistics conditions pooled; the records Table 2 counts."""
    cells = defaultdict(lambda: {"f": 0, "f_miss": 0, "c": 0, "c_miss": 0})
    for k, _s, r in _experiment_records(ctx):
        cell = cells[(k, r["_agent"], model_key(r))]
        missing = ((r.get("submission") or {}).get("diagnosis") or {}).get("detected") is None
        kind = "c" if r["_tier"] == "control" else "f"
        cell[kind] += 1
        cell[kind + "_miss"] += missing
    # Study 2 equals the committed descriptive report's 'detected not stated' column (n and count per condition x agent)
    desc = {(r[0], r[1]): r for t in md_tables(DESC_DOC) if "detected not stated" in t["header"] for r in t["rows"]}
    for cond, label in DESC_LABEL.items():
        for agent in ("static", "react"):
            c = cells[("study2", agent, COND_KEY[cond])]
            n, miss = c["f"] + c["c"], c["f_miss"] + c["c_miss"]
            want = desc[(label, agent)][6].split()[0]
            require(f"{miss}/{n}" == want, f"missing answers, Study 2 {label} {agent}: {miss}/{n} != {DESC_DOC} {want}")
    total = sum(c["f"] + c["c"] for c in cells.values())
    require(total == 9120 + 6112, f"missing answers: {total} trials != the trials Table 2 counts")
    body, prev = [], None
    exp_order = [k for k, _s, _w in EXPERIMENTS]
    for key in sorted(cells, key=lambda x: (exp_order.index(x[0]), ("static", "react").index(x[1]),
                                            MODEL_ORDER.index(x[2]))):
        k, agent, mk = key
        c = cells[key]
        src = "results_release/{" + ",".join(next(sw for kk, sw, _w in EXPERIMENTS if kk == k)) + "} (trials)"
        base = f"TA.missing.{k}.{agent}.{mk}"
        how = ("trials whose scored answer states no detection (submission.diagnosis.detected missing; the "
               "'detected not stated' column of " + DESC_DOC + "); statistics conditions pooled; DESCRIPTIVE")
        if k != prev:
            body.append(group_row(tname("experiments", k), 6))
            prev = k
        row = [tname("protocols", agent), tname("models", mk),
               ctx.num.add(base + ".faulty", c["f"], f"{c['f']:,}", src, "faulty-case trials").replace(",", "{,}"),
               ctx.num.add(base + ".faulty_missing", c["f_miss"], str(c["f_miss"]), src, how + "; faulty-case trials")]
        if c["c"]:
            row += [ctx.num.add(base + ".control", c["c"], f"{c['c']:,}", src, "control trials").replace(",", "{,}"),
                    ctx.num.add(base + ".control_missing", c["c_miss"], str(c["c_miss"]), src, how + "; control trials")]
        else:
            row += ["--", "--"]
        body.append(row)
    hdr = stack([hl("missing", k) for k in ("protocol", "configuration", "faulty", "without", "control", "without")])
    ctx.out["tables/ta_missing_answers.tex"] = booktabs("@{}l>{\\raggedright\\arraybackslash}p{3.3cm}rrrr@{}", hdr, body,
                                                       note="% DESCRIPTIVE: not a pre-registered analysis.")


def _value_counts(vals) -> str:
    c = Counter(vals)
    if len(c) == 1:
        return str(next(iter(c)))
    return "; ".join(f"{v} ({n:,})" for v, n in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def ta_request_settings(ctx: Ctx) -> None:
    """DESCRIPTIVE: the API request settings stored in each trial record, per experiment x model configuration."""
    cells = defaultdict(lambda: defaultdict(list))
    for k, _s, r in _experiment_records(ctx):
        m = r.get("model") or {}
        tc = r.get("tool_config") or {}
        cell = cells[(k, model_key(r))]
        cell["provider"].append(m.get("provider"))
        cell["requested"].append(m.get("model_id"))
        returned = sorted({t.get("api_model") for t in (r.get("llm_transcript") or []) if t.get("api_model")})
        cell["returned"].append(", ".join(returned) if returned else "not stored")
        if m.get("provider") == "openai":
            cell["reasoning"].append(f"reasoning_effort: {m.get('reasoning_effort', 'not stored')}")
        else:
            cell["reasoning"].append(f"effort: {m.get('effort', 'not stored')}; thinking: {m.get('thinking', 'not stored')}")
        strict = tc.get("strict", m.get("strict_tools"))
        cell["strict"].append(tname("request", "not_recorded") if strict is None and "strict" not in tc
                              and "strict_tools" not in m else ("yes" if strict else "no"))
        cell["temperature"].append("not stored" if "temperature" not in m else
                                   ("null" if m["temperature"] is None else m["temperature"]))
        cell["max_tokens"].append(m.get("max_tokens", "not stored"))
        cell["ts"].append((r.get("environment") or {}).get("timestamp_utc"))
    body, prev = [], None
    exp_order = [k for k, _s, _w in EXPERIMENTS]
    printed = ("requested", "reasoning", "strict", "temperature", "max_tokens")
    for key in sorted(cells, key=lambda x: (exp_order.index(x[0]), MODEL_ORDER.index(x[1]))):
        k, mk = key
        c = cells[key]
        require(all(c["ts"]), f"request settings {key}: a trial has no timestamp")
        require(c["requested"] == c["returned"],
                f"request settings {key}: the model returned by the API differs from the model requested")
        if k != prev:
            body.append(group_row(tname("experiments", k), len(printed) + 1))
            prev = k
        src = "results_release/{" + ",".join(next(sw for kk, sw, _w in EXPERIMENTS if kk == k)) + "} (trials)"
        base = f"TA.request.{k}.{mk}"
        row = [tname("models", mk)]
        for f in ("provider", "requested", "returned", "reasoning", "strict", "temperature", "max_tokens"):
            txt = _value_counts(c[f])
            ctx.num.add(f"{base}.{f}", dict(Counter(map(str, c[f]))), txt, src,
                        f"stored per trial ({f}); each value with its trial count if it varies; DESCRIPTIVE")
            cell_tex = tex_text(txt).replace(",", "{,}") if f == "max_tokens" else tex_text(txt)
            if f == "reasoning":        # effort names in monospace, as in the model names
                cell_tex = re.sub(r"\b(none|medium|xhigh)\b", r"\\texttt{\1}", cell_tex)
            if f in printed:
                row.append(cell_tex)
        first, last = min(c["ts"])[:10], max(c["ts"])[:10]
        # no longer printed here: provider, the returned model (asserted equal to the requested one) and the dates
        # (one row each in t2_experiments); their numbers.json entries are kept unchanged
        ctx.num.add(base + ".first", first, first, src, "date (UTC) of the earliest trial timestamp")
        ctx.num.add(base + ".last", last, last, src, "date (UTC) of the latest trial timestamp")
        body.append(row)
    hdr = stack([hl("request", x) for x in ("configuration",) + printed])
    ctx.out["tables/ta_request_settings.tex"] = booktabs("@{}>{\\raggedright\\arraybackslash}p{2.7cm}l>{\\raggedright\\arraybackslash}p{2.8cm}l>{\\raggedright\\arraybackslash}p{1.5cm}r@{}", hdr, body,
                                                        note="% DESCRIPTIVE: values as stored in the trial records.")


# ---------------------------------------------------------------------------------------------- driver
EXHIBITS = [t1, t2, t2_experiments, f1, f2, t3, tm_main, t4, t5, t6, ta, ta_fraction, ta_variant_check, ta_missing_answers,
            ta_request_settings, ta_names_check, ta_recovery_strict, ta_seed_leaveout]
# The request-settings table must print the API model IDs as requested and as returned (author's decision, 2026-12-20):
# that ONE file is exempt from the model-name pattern only; every other check still applies to it.
SCAN_ALSO_ALLOWED = {"tables/ta_request_settings.tex": (r"claude-|gpt-\d",)}
APPENDIX_FILES = {"tables/ta_prespecified_tests.tex", "tables/ta_screening.tex", "tables/ta_fraction_of_rule_gain.tex",
                  "tables/ta_variant_check.tex", "tables/ta_missing_answers.tex", "tables/ta_request_settings.tex",
                  "tables/ta_names_check.tex", "tables/ta_recovery_strict.tex", "tables/ta_seed_leaveout.tex"}


def build(data_root: Path) -> dict[str, str]:
    ctx = Ctx(Data(data_root))
    for ex in EXHIBITS:
        ex(ctx)
    ctx.out["numbers.json"] = ctx.num.dumps()
    problems = []
    for rel, text in ctx.out.items():
        if rel == "numbers.json":
            problems += [p for p in scan(text, rel, appendix=True) if "identifying" in p]
        else:
            problems += scan(text, rel, appendix=rel in APPENDIX_FILES, also_allowed=SCAN_ALSO_ALLOWED.get(rel, ()))
    require(not problems, "forbidden strings in the exhibits:\n  " + "\n  ".join(problems))
    return ctx.out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", type=Path, default=ROOT, help="directory holding results_release/ (read-only)")
    ap.add_argument("--check", action="store_true", help="fail if any rebuilt file differs from the committed one")
    a = ap.parse_args()
    out = build(a.data_root)
    managed = {p.relative_to(PAPER).as_posix() for d in ("tables", "figures") for p in (PAPER / d).glob("*")
               if p.suffix in (".tex", ".json")} | ({"numbers.json"} if (PAPER / "numbers.json").exists() else set())
    if a.check:
        bad = []
        for rel, text in sorted(out.items()):
            p = PAPER / rel
            old = p.read_text() if p.exists() else ""
            if old != text:
                bad.append(rel)
                sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                                           f"committed/{rel}", f"rebuilt/{rel}"))
        stale = sorted(managed - set(out))
        if bad or stale:
            print(f"paper exhibits: MISMATCH — differs: {bad}; committed but no longer built: {stale}")
            return 1
        print(f"paper exhibits: OK — {len(out)} files rebuild byte-for-byte (tables, figure data, numbers.json).")
        return 0
    for rel, text in out.items():
        p = PAPER / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for rel in sorted(managed - set(out)):
        (PAPER / rel).unlink()
    print(f"paper exhibits: wrote {len(out)} files under paper/ ({sum(1 for k in out if k.startswith('tables/'))} tables, "
          f"{sum(1 for k in out if k.startswith('figures/'))} figure data files, numbers.json).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
