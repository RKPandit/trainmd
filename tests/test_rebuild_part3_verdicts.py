"""The Part 3 pre-registered verdicts rebuild FROM THE RELEASES ALONE (scripts/rebuild_part3_verdicts.py).

The per-sweep reports have `rebuild_tables.py`; the verdicts span both Part 3 sweeps (one Holm family), so they get
their own external-reviewer command. On a synthetic Part 3 world exported by the real `export_release`:
(1) the results-path and release-path documents are byte-identical and non-trivial; (2) the script reproduces the
committed document in an isolated reviewer dir holding only the analysis modules + the two releases + the document
(no cases/, results/ or operators/); (3) a changed release trial, or a missing release, fails the check.
"""
from __future__ import annotations

import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import prereg_part3 as p3  # noqa: E402

FAULT_OPS = ["silent.pixel_tag_leakage.v1", "silent.label_flip.v1", "silent.decay_unit.v1",
             "silent.confident_subset.v1"]
CONTROL_OPS = ["control.healthy_image.v1"] * 4
CONDITIONS = {  # provider, model, extra conditions
    "haiku": ("anthropic", p3.HAIKU[0], {}),
    "luna_med": ("openai", p3.LUNA_MED[0], dict(p3.LUNA_MED[1])),
}
ANCHORS = ("off", "stats", "rule")


@pytest.fixture(autouse=True)
def _fast_bootstrap(monkeypatch):
    monkeypatch.setattr(p3, "N_BOOT", 300)
    monkeypatch.setattr(p3, "N_BOOT_HEADROOM", 300)


def _export_module():
    spec = importlib.util.spec_from_file_location("export_release", ROOT / "scripts" / "export_release.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mk_part3_root(tmp: Path) -> Path:
    """A project root with both Part 3 sweeps' trials (results/), hidden cards (cases/) and sweep plan/manifest."""
    rng = random.Random(7)
    (tmp / "sweeps").mkdir(parents=True)
    ops = [(f"case_{201 + i:04d}", op) for i, op in enumerate(FAULT_OPS * 3 + CONTROL_OPS)]
    for cid, op in ops:
        control = op.startswith("control.")
        (tmp / "cases" / cid / "hidden").mkdir(parents=True)
        (tmp / "results" / cid / "trials").mkdir(parents=True)
        (tmp / "cases" / cid / "hidden" / "verify.yaml").write_text(yaml.dump({
            "faulty_value": 0.80, "tolerance_lower": 0.79, "reference_metric_mean": 0.85,
            "reference_metric_std": 0.01, "hidden_eval_seeds": [100, 101, 102]}))
        (tmp / "cases" / cid / "hidden" / "card.hidden.yaml").write_text(yaml.dump({
            "operator_id": op, "layer": "control" if control else "dynamics", "strength": "moderate", "seed": 42,
            "case_build_id": "bid", "symptom_direction": None if control else "negative",
            "visible_sigma_distance": -5.0, "hidden_sigma_distance": -3.0}))
        (tmp / "cases" / cid / "card.public.yaml").write_text(yaml.dump({"case_id": cid}))
        n = 0
        for sweep, agent in (("stage4_part3_static", p3.STATIC), ("stage4_part3_react", p3.REACT)):
            for cname, (provider, model, extra) in CONDITIONS.items():
                for anchor in ANCHORS:
                    p_det = {"off": 0.3, "stats": 0.8, "rule": 0.9}[anchor] + (0.1 if cname == "luna_med" else 0)
                    alarm = rng.random() < p_det
                    correct = (not alarm) if control else alarm
                    rec = {"case_id": cid, "run_id": f"{cid}-{sweep}-{cname}-{anchor}", "trusted": False,
                           "card_superseded": False,
                           "conditions": {"sweep_name": sweep, "agent_type": agent, "anchor": anchor,
                                          "repeat_index": 0, "provider": provider, **extra},
                           "submission": {"diagnosis": {"detected": alarm}},
                           "scores": {"detection": {"correct": correct, "detected_predicted": alarm},
                                      "identification": {"correct": correct and not control},
                                      "evidence": {"f1": 0.5},
                                      "recovery": {"verdict": "recovered" if correct else "not_recovered"}},
                           "tool_transcript": [], "llm_transcript": [], "usage": {"estimated_cost_usd": 0.01},
                           "model": {"model_id": model}, "environment": {},
                           "prompt": {"text": "p", "prompt_version": f"{agent}-2"}}
                    (tmp / "results" / cid / "trials" / f"t{n}.yaml").write_text(yaml.dump(rec))
                    n += 1
    for sweep in p3.PART3_SWEEPS:
        (tmp / "sweeps" / f"{sweep}_plan.yaml").write_text(yaml.dump({"header": {
            "name": sweep, "model": "m", "n_cells": 1, "factor_levels": {"anchors": list(ANCHORS)}}}))
        (tmp / "sweeps" / f"{sweep}_manifest.yaml").write_text(yaml.dump({"timestamp_utc": "2026-10-01T00:00:00+00:00"}))
    return tmp


@pytest.fixture
def part3_root(tmp_path):
    root = _mk_part3_root(tmp_path / "build")
    exp = _export_module()
    for sweep in p3.PART3_SWEEPS:
        exp.export(root, sweep)
    return root


def test_results_path_and_release_path_are_byte_identical(part3_root):
    from_cases = p3.combined_report(part3_root)
    from_release = p3.combined_report_from_release(part3_root)
    assert from_cases == from_release
    assert "H15" in from_release and "H13a" in from_release            # the whole locked family rendered
    for sweep in p3.PART3_SWEEPS:
        assert f"`{sweep}` (" in from_release and f"`{sweep}` (0 records)" not in from_release


def _reviewer_dir(tmp: Path, root: Path, doc: str) -> Path:
    """ONLY the analysis modules + the two releases + the committed document: no cases/, results/, operators/."""
    rev = tmp / "reviewer"
    (rev / "harness").mkdir(parents=True)
    (rev / "scripts").mkdir()
    (rev / "docs" / "audits").mkdir(parents=True)
    for m in ("__init__.py", "anchors.py", "sweep_stats.py", "report_gen.py", "prereg_part1.py", "prereg_part2.py",
              "prereg_part3.py"):
        shutil.copy2(ROOT / "harness" / m, rev / "harness" / m)
    shutil.copy2(ROOT / "scripts" / "rebuild_part3_verdicts.py", rev / "scripts" / "rebuild_part3_verdicts.py")
    for sweep in p3.PART3_SWEEPS:
        shutil.copytree(root / "results_release" / sweep, rev / "results_release" / sweep)
    (rev / p3.VERDICTS_DOC).write_text(doc)
    assert not any((rev / d).exists() for d in ("cases", "results", "operators"))
    return rev


def _run(rev: Path):
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(rev)}
    return subprocess.run([sys.executable, str(rev / "scripts" / "rebuild_part3_verdicts.py"),
                           "--project-root", str(rev)], capture_output=True, text=True, env=env)


def test_script_reproduces_the_document_from_the_releases_alone(tmp_path, part3_root, monkeypatch):
    # The subprocess uses the module's real bootstrap sizes, so the committed document must too.
    monkeypatch.undo()
    rev = _reviewer_dir(tmp_path, part3_root, p3.combined_report(part3_root))
    r = _run(rev)
    assert r.returncode == 0, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "reproduces from the releases alone" in r.stdout


def test_a_changed_release_trial_fails_the_check(tmp_path, part3_root, monkeypatch):
    monkeypatch.undo()
    rev = _reviewer_dir(tmp_path, part3_root, p3.combined_report(part3_root))
    flipped = 0
    for f in sorted((rev / "results_release" / "stage4_part3_react" / "trials").glob("*.json")):
        d = json.loads(f.read_text())
        if d["conditions"]["anchor"] == "off":
            det = d["scores"]["detection"]
            det["correct"] = not det["correct"]
            det["detected_predicted"] = not det["detected_predicted"]
            f.write_text(json.dumps(d))
            flipped += 1
    assert flipped
    r = _run(rev)
    assert r.returncode == 1 and "do NOT reproduce" in r.stderr


def test_a_missing_release_is_a_clear_failure(tmp_path, part3_root):
    rev = _reviewer_dir(tmp_path, part3_root, "x")
    shutil.rmtree(rev / "results_release" / "stage4_part3_static")
    r = _run(rev)
    assert r.returncode == 2 and "no release for ['stage4_part3_static']" in r.stderr
