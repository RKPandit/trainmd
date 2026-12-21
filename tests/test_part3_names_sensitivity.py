"""Synthetic-record tests for scripts/part3_names_sensitivity.py (no releases needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import part3_names_sensitivity as ns  # noqa: E402


def _rec(op, tier="faulty", case="c1", **kw):
    return {"_op": op, "_tier": tier, "case_id": case, **kw}


def test_drop_neutral_removes_only_neutral_faulty_cases():
    recs = [_rec("silent.pixel_tag_leakage.v1"), _rec("silent.pixel_tag_leakage_neutral.v1", case="c2"),
            _rec("silent.confident_subset_neutral.v1", case="c3"), _rec("control.healthy_image.v1", "control", "c4")]
    kept = ns.drop_neutral(recs)
    assert [r["case_id"] for r in kept] == ["c1", "c4"]


def test_neutral_cases_counts_cases_not_trials_and_skips_exploratory():
    recs = [_rec("silent.data_leakage_neutral.v1", case="a"), _rec("silent.data_leakage_neutral.v1", case="a"),
            _rec("silent.data_leakage_neutral.v1", case="b"),
            _rec("silent.data_leakage_neutral.v1", case="x", _exploratory=True)]
    assert ns.neutral_cases(recs) == {"data_leakage": 2}


def test_refuses_when_registered_values_do_not_reproduce(monkeypatch):
    monkeypatch.setattr(ns, "load", lambda root, names: [])
    monkeypatch.setattr(ns, "neutral_cases", lambda recs: dict(ns.EXPECTED_NEUTRAL["image"]))
    monkeypatch.setattr(ns.p3, "part3_verdicts", lambda recs: {})
    monkeypatch.setattr(ns.p3, "combined_report_from_release", lambda root: "rendered")
    monkeypatch.setattr(ns.pvs, "engine", lambda recs, reg, keys: {})
    monkeypatch.setattr(ns.pvs, "reproduction_problems", lambda *a: ["H17: mismatch"])
    monkeypatch.setattr(ns, "h13_components", lambda recs, reg: {})
    md, problems = ns.build(Path("."), "committed")
    assert md == "" and problems == ["H17: mismatch"]
