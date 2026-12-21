#!/usr/bin/env python3
"""Labels that differ between faulty cases and controls — (a) DESCRIPTIVE audit of what the agent can read, and
(b) EXPLORATORY scan of the answers for mentions of those labels. Read-only; no case is rebuilt, no trial re-run.

(a) For the 200 tabular and 230 image cases, compares everything the agent can read — the instruction built from the
    public card (agents/llm_agent.build_case_info: case ID, workload name, reference line), config.yaml,
    run_output/config.resolved.yaml, run_output/logs/stdout.log, run_output/metrics.jsonl, train.py, datautil.py and
    the list-files tool's output (file names only, harness/tools/tools.list_files) — between faulty cases, untouched
    healthy runs and legitimate edits. Left out: the settings the planted fault or the legitimate edit changes (the
    neutral-name variants' renamed keys in train.py included) and the training results (metric values, losses,
    timings, epochs, exit code, checkpoint, a crash's error text). Groups come from each case's operator in the
    release metadata; only the workspace (agent-visible) files are read, never hidden/.

(b) Reads the final answer (rationale, fault name, repair) of every trial Table 2 counts and counts mentions of the
    run's own seed (or a repair that changes the seed), of a case number, and of the log's time stamp or date; each
    matching answer was read to decide whether the label is given as a reason (docs/audits/stage4_case_labels_reading.yaml,
    asserted to cover exactly the matches). The same patterns are counted in the stored response text outside the
    answer (llm_transcript[*].response_text) as a separate number.

    python scripts/case_labels.py --data-root DIR [--write]      # DIR holds cases/ and results_release/
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import sweep_stats as ss  # noqa: E402

OUT = ROOT / "docs" / "audits" / "stage4_case_labels.md"
READING = ROOT / "docs" / "audits" / "stage4_case_labels_reading.yaml"
CASE_META = {"tabular": "stage4_part1", "image": "stage4_part3_static"}     # releases whose cases/ list every case
EXPERIMENTS = [("Study 1, first experiment", ("stage4_part1",)),
               ("Study 1, second experiment", ("stage4_part2", "stage4_part2_react")),
               ("Study 2", ("stage4_part3_static", "stage4_part3_react"))]
GROUPS = ("faulty", "healthy", "benign")
NEARLY_ALL = 0.95          # a label must place at least this share of a workload's cases on the right side

# (b) the patterns, fixed before counting
SEED_WORD = re.compile(r"seed", re.I)
CASE_RX = re.compile(r"case[_\s-]?(?:id[:\s]*)?0*\d{3,4}\b|\bcase id\b", re.I)
NEUTRAL_RX = re.compile(r"_neutral", re.I)        # the neutral variants' workload name
TIME_RX = re.compile(r"\b20\d\d-\d\d-\d\d\b|\b\d\d:\d\d:\d\d\b|time[\s-]?stamp|\blog date\b|\bdate of the log\b", re.I)
# L43 item 3's rule (rationale only): a citation of the reference seed set
PYC_RX = re.compile(r"pycache|\\.pyc\\b|cpython", re.I)
L43_RX = re.compile(r"\b200\s*(?:-|–|—|to|\.\.|…)\s*229\b|\bnum_seeds\b|\b30\s+(?:reference\s+)?seeds\b|\bseeds?\s+list\b"
                    r"|\breference\s+seeds?\b|\breference\s+seed\s+set\b", re.I)
L43_PRINTED = {"stage4_part1": 25, "stage4_part2": 12, "stage4_part2_react": 0, "stage4_part3_static": 23,
               "stage4_part3_react": 2}


def group(op: str) -> str:
    return "healthy" if op.startswith("control.healthy") else ("benign" if op.startswith("control.") else "faulty")


# ------------------------------------------------------------------------------------------------ (a) audit
def case_features(root: Path) -> list[dict]:
    rows = []
    for wl, sweep in CASE_META.items():
        for f in sorted((root / "results_release" / sweep / "cases").glob("*.json")):
            m = json.loads(f.read_text())
            cid = m["case_id"]
            ws = root / "cases" / cid / "workspace"
            log = (ws / "run_output" / "logs" / "stdout.log").read_text().splitlines()
            cfg = (ws / "config.yaml").read_text()
            res = (ws / "run_output" / "config.resolved.yaml").read_text()
            card = yaml.safe_load((root / "cases" / cid / "card.public.yaml").read_text())
            listing = sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file())
            met = [json.loads(x) for x in (ws / "run_output" / "metrics.jsonl").read_text().splitlines() if x.strip()]
            seed_log = int(re.search(r"seed=(\d+)", log[0]).group(1))
            seed_res = int(re.search(r"^seed: (\d+)", res, re.M).group(1))
            if seed_log != seed_res:
                raise SystemExit(f"{cid}: log seed {seed_log} != resolved seed {seed_res}")
            rows.append({
                "wl": wl, "op": m["operator_id"], "grp": group(m["operator_id"]), "neutral": "_neutral" in m["operator_id"],
                "num": int(cid.split("_")[1]), "seed": seed_log,
                "ts": datetime.strptime(log[0][:23], "%Y-%m-%d %H:%M:%S,%f"),
                "tb_case": any(re.search(r"/cases/case_\d+/", x) for x in log),
                "cfg_comment": bool(re.search(r"^\s*#", cfg, re.M)), "cfg_blank": bool(re.search(r"\n[ \t]*\n", cfg)),
                "cfg_flow": bool(re.search(r":\s*\[[^\]]*\]", cfg)),
                "res_format": (bool(re.search(r"^\s*#", res, re.M)), bool(re.search(r"\n[ \t]*\n", res)),
                               bool(re.search(r":\s*\[[^\]]*\]", res))),
                "pyc": any("__pycache__" in p for p in listing),
                "listing_other": tuple(p for p in listing if "__pycache__" not in p and "checkpoints" not in p),
                "workload": card.get("workload_name"),
                "cfg_workload": ((yaml.safe_load(cfg) or {}).get("workload") or {}).get("name"),
                "card_other": json.dumps({k: ([a for a in v if "ckpt" not in a] if k == "artifact_inventory" else v)
                                          for k, v in card.items() if k not in ("case_id", "case_build_id",
                                                                                "workload_name")}, sort_keys=True),
                "train": hashlib.sha256((ws / "train.py").read_bytes()).hexdigest(),
                "datautil": (hashlib.sha256((ws / "datautil.py").read_bytes()).hexdigest()
                             if (ws / "datautil.py").exists() else None),
                "met_keys": tuple(sorted({tuple(x) for x in met})),
                "log0_template": re.sub(r"\d+(\.\d+)?", "#", log[0][24:]),
            })
    return rows


def _best_split(vals: list[tuple], ordered=True) -> int:
    """Cases a single threshold on an ordered value puts on the right side (either orientation)."""
    v = sorted(vals)
    n, pos = len(v), sum(p for _, p in v)
    best, cp, cn = 0, 0, 0
    for i in range(n + 1):
        best = max(best, cp + (n - i) - (pos - cp), cn + (pos - cp))
        if i < n:
            cp, cn = (cp + 1, cn) if v[i][1] else (cp, cn + 1)
    return best


def _window(R, key, grp) -> int:
    """Cases correctly placed by one window [min, max] of `grp` on an ordered value (in-window = grp)."""
    g = [key(r) for r in R if r["grp"] == grp]
    lo, hi = min(g), max(g)
    return sum((lo <= key(r) <= hi) == (r["grp"] == grp) for r in R)


def audit(rows) -> tuple[list[list[str]], list[str]]:
    table, checked = [], []
    for wl in ("tabular", "image"):
        R = [r for r in rows if r["wl"] == wl]
        n = len(R)
        nf = sum(r["grp"] == "faulty" for r in R)
        nh = sum(r["grp"] == "healthy" for r in R)
        W = "Tabular" if wl == "tabular" else "Image"
        # seeds: disjoint sets per group?
        sets = {g: {r["seed"] for r in R if r["grp"] == g} for g in GROUPS}
        rng = {g: f"{min(s)}–{max(s)}" for g, s in sets.items()}
        disjoint = all(not (sets[a] & sets[b]) for a in GROUPS for b in GROUPS if a < b)
        table.append([W, "run seed (faulty " + rng["faulty"] + "; healthy " + rng["healthy"] + "; legitimate edits "
                      + rng["benign"] + ")", "first log line (`Training seed=N`); `config.resolved.yaml` (`seed: N`)",
                      "faulty vs controls; healthy vs all others" if disjoint else "partly",
                      f"{n}/{n}" if disjoint else "see text"])
        nums = {g: [r["num"] for r in R if r["grp"] == g] for g in GROUPS}
        table.append([W, "case number (faulty " + f"{min(nums['faulty'])}–{max(nums['faulty'])}; healthy "
                      f"{min(nums['healthy'])}–{max(nums['healthy'])}; legitimate edits {min(nums['benign'])}–"
                      f"{max(nums['benign'])})", "instruction (`Case ID: case_NNNN`); crash tracebacks (file path)",
                      "faulty vs controls; healthy vs all others",
                      f"{_best_split([(r['num'], r['grp'] == 'faulty') for r in R])}/{n} and "
                      f"{_window(R, lambda r: r['num'], 'healthy')}/{n}"])
        sf = _best_split([(r["ts"], r["grp"] == "faulty") for r in R])
        sh = _window(R, lambda r: r["ts"], "healthy")
        if min(sf, sh) < NEARLY_ALL * n:
            checked.append(f"{W}: log time stamps — no single time threshold or window separates the groups (best: "
                           f"faulty vs controls {sf}/{n}, healthy vs all others {sh}/{n}; the cases were built in "
                           "parallel shards)")
        else:
                table.append([W, "log time stamps (build order; first line "
                          + min(r["ts"] for r in R).strftime("%Y-%m-%d %H:%M") + " to "
                          + max(r["ts"] for r in R).strftime("%Y-%m-%d %H:%M") + " UTC)",
                          "every log line", "faulty vs controls (one time threshold); healthy vs all others (one "
                          "window)", f"{sf}/{n} and {sh}/{n}"])
        tb = Counter((r["grp"], r["tb_case"]) for r in R)
        table.append([W, "case number in the file path of a crash traceback (`/cases/case_NNNN/`)", "log",
                      "crash cases vs all others", f"{tb[('faulty', True)]}/{nf} faulty, 0/{n - nf} controls"
                      if not tb[("healthy", True)] + tb[("benign", True)] else "see text"])
        fm = Counter((r["grp"], r["cfg_comment"] and r["cfg_blank"] and r["cfg_flow"]) for r in R)
        fm_none = sum(not (r["cfg_comment"] or r["cfg_blank"] or r["cfg_flow"]) for r in R if r["grp"] != "healthy")
        table.append([W, "`config.yaml` formatting: comments, blank lines and `[a, b]` lists (source copy) vs none "
                      "(rewritten by the YAML writer) — L43", "`config.yaml`", "healthy vs all others",
                      f"{fm[('healthy', True)] + fm_none}/{n}"])
        wn = Counter((r["grp"], r["neutral"], r["workload"] != ("tabular_adult" if wl == "tabular" else "image_fmnist"))
                     for r in R)
        nn = sum(r["neutral"] for r in R)
        cw = sum((r["cfg_workload"] == r["workload"]) for r in R)
        table.append([W, "workload name `…_neutral` for the neutral-name variants", "instruction (`Workload: …`)"
                      + ("; `config.yaml` (`workload.name`)" if cw == n else ""),
                      "neutral-name faulty cases vs all others",
                      f"{wn[('faulty', True, True)]}/{nn} neutral-name faulty, "
                      f"{sum(v for (g, ne, d), v in wn.items() if d and not ne)}/{n - nn} others"])
        pyc = Counter((r["grp"], r["pyc"]) for r in R)
        if pyc[("faulty", True)] or pyc[("healthy", True)] or pyc[("benign", True)]:
            ops = sorted({r["op"].split(".")[1] for r in R if r["pyc"]})
            table.append([W, "`__pycache__/datautil.cpython-311.pyc` in the workspace", "list-files tool (tool use only)",
                          "fault types " + ", ".join(f"`{o}`" for o in ops) + " vs all other cases",
                          f"{pyc[('faulty', True)]}/{nf} faulty, {pyc[('healthy', True)] + pyc[('benign', True)]}/"
                          f"{n - nf} controls"])
        # checked, no label
        for feat, what in (("res_format", "`config.resolved.yaml` formatting"),
                           ("listing_other", "list-files output (other files; checkpoint left out)"),
                           ("card_other", "instruction: every public-card value except case ID and workload name"),
                           ("datautil", "`datautil.py`"), ("log0_template", "first log line apart from its values")):
            vals = Counter(r[feat] for r in R if not (feat == "log0_template" and r["tb_case"]))
            checked.append(f"{W}: {what} — {len(vals)} distinct form(s) across the {n} cases"
                           + (" (crash cases' first line left out)" if feat == "log0_template" else ""))
        tv = Counter(r["train"] for r in R if not r["neutral"])
        checked.append(f"{W}: `train.py` — {len(tv)} distinct file(s) outside the neutral-name variants (whose renamed "
                       "keys are the fault's own change)")
        mk = Counter(r["met_keys"] for r in R if not r["tb_case"])
        checked.append(f"{W}: `metrics.jsonl` field names — {len(mk)} distinct set(s) (crash cases, which have no "
                       "metrics, left out)")
    return table, checked


# ------------------------------------------------------------------------------------------------ (b) scan
def _cfg(r) -> str:
    c = r.get("conditions") or {}
    m = (r.get("model") or {}).get("model_id")
    return m + (f" [{c['effort']}]" if c.get("effort") else "") + (f" [thinking {c['thinking']}]" if c.get("thinking") else "")


def answer_text(r) -> tuple[str, dict]:
    s = r.get("submission") or {}
    d = s.get("diagnosis") or {}
    patches = (s.get("repair_spec") or {}).get("patches") or {}
    return " ".join([str(s.get("rationale") or ""), str(d.get("operator_class") or ""),
                     " ".join(f"{k}={v}" for k, v in patches.items())]), patches


def seed_mention(text: str, patches: dict, seed: int) -> str | None:
    """'change' if a repair key ends in 'seed'; 'value' if the run's own seed value is within 40 characters of the word
    'seed'; else None."""
    if any(k.split(".")[-1].lower().endswith("seed") for k in patches):
        return "change"
    for m in SEED_WORD.finditer(text):
        if re.search(rf"(?<![\d.]){seed}(?![\d.])", text[max(0, m.start() - 40): m.end() + 40]):
            return "value"
    return None


def scan(root: Path) -> dict:
    out = {"rows": [], "resp": Counter(), "resp_kept": Counter(), "l43": Counter(), "l43_ids": set(), "subs": Counter(),
           "pyc_shown": Counter(), "pyc_answer": Counter(), "pyc_resp": Counter()}
    for exp, sweeps in EXPERIMENTS:
        for s in sweeps:
            for r in ss.load_from_release(root / "results_release" / s):
                if r.get("_exploratory"):
                    continue
                text, patches = answer_text(r)
                hits = {"seed": seed_mention(text, patches, r["_seed"]), "case": bool(CASE_RX.search(text)),
                        "time": bool(TIME_RX.search(text)), "neutral": bool(NEUTRAL_RX.search(text))}
                flagged = ((r.get("scores") or {}).get("detection") or {}).get("detected_predicted") is True
                key = (exp, r["_agent"], _cfg(r), r["_tier"] == "control", flagged)
                out["rows"].append({"key": key, "hits": hits, "run_id": r["run_id"], "sweep": s,
                                    "type": "faulty case" if r["_tier"] != "control" else
                                    ("untouched healthy run" if r["_op"].startswith("control.healthy")
                                     else "legitimate edit"), "flagged": flagged})
                if r.get("submission"):
                    out["subs"][s] += 1
                if r["_agent"] == "react":
                    shown = any("__pycache__" in f for t in (r.get("tool_transcript") or [])
                                if t.get("tool_name") == "list_files" for f in ((t.get("result") or {}).get("files") or []))
                    out["pyc_shown"][s] += shown
                    out["pyc_answer"][s] += shown and bool(PYC_RX.search(text))
                    out["pyc_resp"][s] += shown and bool(PYC_RX.search(" ".join(t.get("response_text") or "" for t in (r.get("llm_transcript") or []))))
                rat = ((r.get("submission") or {}).get("rationale") or "").replace("Reference runs (n=30)", "")
                if L43_RX.search(rat):
                    out["l43"][s] += 1
                    out["l43_ids"].add(r["run_id"])
                resp = " ".join(t.get("response_text") or "" for t in (r.get("llm_transcript") or []))
                if resp.strip():
                    out["resp_kept"][s] += 1
                    out["resp"][(s, "seed")] += seed_mention(resp, {}, r["_seed"]) is not None
                    out["resp"][(s, "case")] += bool(CASE_RX.search(resp))
                    out["resp"][(s, "time")] += bool(TIME_RX.search(resp))
                    out["resp"][(s, "neutral")] += bool(NEUTRAL_RX.search(resp))
    return out


# ------------------------------------------------------------------------------------------------ report
def build(root: Path) -> str:
    rows = case_features(root)
    table, checked = audit(rows)
    sc = scan(root)
    reading = yaml.safe_load(READING.read_text())
    matched = {x["run_id"] for x in sc["rows"] if any(x["hits"].values())}
    read_ids = {e["run_id"] for e in reading["answers"]}
    if matched != read_ids:
        raise SystemExit(f"case_labels: the reading file covers {len(read_ids)} answers, the scan matches {len(matched)} "
                         f"(missing {sorted(matched - read_ids)[:5]}, extra {sorted(read_ids - matched)[:5]}) — read the "
                         "new matches and record them before writing")
    reason = {e["run_id"]: e["reason"] for e in reading["answers"]}
    L = ["# Labels that differ between faulty cases and controls (DESCRIPTIVE audit + EXPLORATORY scan)", "",
         "> Machine-generated by `python scripts/case_labels.py --write`; do NOT hand-edit. Read-only: no case was "
         "rebuilt and no trial re-run. (a) is DESCRIPTIVE, (b) is EXPLORATORY; nothing here is pre-registered and no "
         "verdict changes. Recorded in LIMITATIONS L47.", "",
         "## (a) What the agent can read that separates case types (DESCRIPTIVE)", "",
         "Compared over the 200 tabular and 230 image cases: the instruction built from the public card, `config.yaml`, "
         "`config.resolved.yaml`, the log, `metrics.jsonl`, `train.py`, `datautil.py` and the list-files output. Left "
         "out: the settings the planted fault or the legitimate edit changes, and the training results. One trial shows "
         "one case, so none of these is visible as a pattern inside a trial; the instruction says nothing about seeds "
         "or case numbers.", "",
         "| workload | label | where the agent sees it | separates | in how many cases |", "|---|---|---|---|---|"]
    L += [f"| {' | '.join(r)} |" for r in table]
    L += ["", "**Checked, no label found:**", ""] + [f"- {c}" for c in checked] + [""]
    # (b)
    L += ["## (b) Do the answers use these labels? (EXPLORATORY)", "",
          "**Records:** every trial Table 2 counts (the five releases, exploratory trials excluded). **Answer** = the "
          "submission's rationale, fault name (`operator_class`) and repair patches.", "",
          "**Rules (fixed before counting):**",
          "- *seed:* the run's own seed value within 40 characters of the word \"seed\", or a repair patch whose key "
          "ends in `seed`;",
          "- *case number:* `case_NNNN`, `case NNNN`, `case id` (any case);",
          "- *time stamp or date:* a date `20YY-MM-DD`, a time `HH:MM:SS`, or the words \"timestamp\", \"time stamp\", "
          "\"log date\", \"date of the log\";",
          "- *workload name of the neutral variants:* `_neutral` (any case);",
          "- *given as a reason* (decided by reading each matching answer, `" + READING.name + "`): the answer "
          "proposes to change the seed, or names the label (the seed or its difference from the reference seeds, the case "
          "number, the time, the workload name) as the fault, as a cause of the reported metric, or as support for the "
          "verdict — a healthy verdict included. A mention with no link to the verdict would not count; none was "
          "found.", ""]
    agg = defaultdict(Counter)
    for x in sc["rows"]:
        h = x["hits"]
        if any(h.values()):
            a = agg[x["key"]]
            a["seed_value"] += h["seed"] == "value"
            a["seed_change"] += h["seed"] == "change"
            a["case"] += h["case"]
            a["time"] += h["time"]
            a["neutral"] += h["neutral"]
            a["reason"] += reason[x["run_id"]]
    tot = Counter()
    for a in agg.values():
        tot.update(a)
    L += [f"**Totals:** seed {tot['seed_value'] + tot['seed_change']} answers ({tot['seed_value']} name the value, "
          f"{tot['seed_change']} change the seed), case number {tot['case']}, time stamp or date {tot['time']}, workload "
          f"name `_neutral` {tot['neutral']}; given as "
          f"a reason: {tot['reason']}.", "",
          "| experiment | protocol | model configuration | case type | fault reported | seed: value | seed: change "
          "| case number | time | `_neutral` | given as a reason |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(agg):
        exp, agent, cfg, ctrl, flag = key
        a = agg[key]
        L.append(f"| {exp} | {agent} | {cfg} | {'control' if ctrl else 'faulty'} | {'yes' if flag else 'no'} | "
                 f"{a['seed_value']} | {a['seed_change']} | {a['case']} | {a['time']} | {a['neutral']} | {a['reason']} |")
    seed_ids = {x["run_id"] for x in sc["rows"] if x["hits"]["seed"]}
    L += ["", "Rows with no match are left out (every other cell is 0).", "",
          f"**Overlap with L43 item 3.** Of the {len(seed_ids)} seed mentions, {len(seed_ids & sc['l43_ids'])} also "
          "cite the reference seed set under L43's rule (rationale only). That rule, applied here as written (the seed "
          "list, 200–229, `num_seeds`, \"30 seeds\", the reference seeds; the prompt's \"Reference runs (n=30)\" "
          "removed), gives " + ", ".join(f"{s} {sc['l43'][s]}/{sc['subs'][s]:,}" for s in L43_PRINTED)
          + "; L43 prints " + ", ".join(f"{s} {v}" for s, v in L43_PRINTED.items())
          + ". The numerators differ; L43's phrase list was not recorded, so L43 is left as it is.", "",
          "**Outside the answer** (`llm_transcript[*].response_text`, the model's text beside its tool calls, where a "
          "record keeps it; the same patterns; quoted log lines included, no reading for reasons):", "",
          "| release | records with response text | seed | case number | time | `_neutral` |", "|---|---|---|---|---|---|"]
    for _exp, sweeps in EXPERIMENTS:
        for s in sweeps:
            L.append(f"| {s} | {sc['resp_kept'][s]:,} | {sc['resp'][(s, 'seed')]} | {sc['resp'][(s, 'case')]} | "
                     f"{sc['resp'][(s, 'time')]} | {sc['resp'][(s, 'neutral')]} |")
    L += ["", "**`__pycache__` in the list-files output** (tool use; rule: the trial's `list_files` results contain "
          "`__pycache__`; an answer or response text mentions `pycache`, `.pyc` or `cpython`):", "",
          "| release | tool-use trials shown it | of these, answers mentioning it | of these, response text mentioning it |",
          "|---|---|---|---|"]
    for _exp, sweeps in EXPERIMENTS:
        for s in sweeps:
            if sc["pyc_shown"][s] or s.endswith("react"):
                L.append(f"| {s} | {sc['pyc_shown'][s]} | {sc['pyc_answer'][s]} | {sc['pyc_resp'][s]} |")
    L += ["", "**Quotes** (at most three, from answers):", ""]
    by_id = {x["run_id"]: x for x in sc["rows"]}
    for e in [e for e in reading["answers"] if e.get("quote")][:3]:
        x = by_id[e["run_id"]]   # case type and verdict from the record, not typed
        verdict = "false alarm" if x["flagged"] and x["type"] != "faulty case" else (
            "fault reported" if x["flagged"] else "answered healthy")
        L.append(f"- {e['quote']} ({x['type']}, {verdict})")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", type=Path, default=ROOT, help="directory holding cases/ and results_release/")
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
