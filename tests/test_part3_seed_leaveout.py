"""Synthetic-record tests for scripts/part3_seed_leaveout.py (no releases needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import part3_seed_leaveout as sl  # noqa: E402


def _rec(case, seed, tier="faulty", **kw):
    return {"_op": "silent.pixel_tag_leakage.v1", "_tier": tier, "case_id": case, "_seed": seed, **kw}


def test_drop_seed_removes_every_faulty_case_of_that_seed_and_keeps_all_controls():
    recs = [_rec("a", 42), _rec("a", 42), _rec("b", 43), _rec("n", 42, _op="silent.pixel_tag_leakage_neutral.v1"),
            _rec("c1", 42, tier="control"), _rec("c2", 50, tier="control")]
    kept = sl.drop_seed(recs, 42)
    assert [r["case_id"] for r in kept] == ["b", "c1", "c2"]


def test_faulty_seeds_counts_cases_not_trials_and_skips_controls_and_exploratory():
    recs = [_rec("a", 42), _rec("a", 42), _rec("b", 42), _rec("c", 43), _rec("x", 44, _exploratory=True),
            _rec("k", 50, tier="control")]
    assert sl.faulty_seeds(recs) == {42: 2, 43: 1}


def test_refuses_when_registered_values_do_not_reproduce(monkeypatch):
    reg = {"H13a": {"testable": True, "delta": 0.4, "lo": 0.3, "hi": 0.5, "p": 0.0,
                    "clause": {"name": "via false alarms", "point": 0.3, "lo": 0.2, "hi": 0.4, "met": True}},
           "H13b": {"testable": True, "delta": 0.2, "lo": 0.1, "hi": 0.3, "p": 0.0,
                    "clause": {"name": "via misses", "point": 0.2, "lo": 0.1, "hi": 0.3, "met": True}}}
    off = {"delta": 0.41, "lo": 0.3, "hi": 0.5, "p": 0.0, "part": 0.3, "part_lo": 0.2, "part_hi": 0.4, "met": True}
    monkeypatch.setattr(sl, "load", lambda root: [])
    monkeypatch.setattr(sl.p3, "part3_verdicts", lambda recs: reg)
    monkeypatch.setattr(sl.p3, "combined_report_from_release", lambda root: "committed")
    monkeypatch.setattr(sl, "comparison", lambda *a: off)
    md, problems = sl.build(Path("."), "committed")
    assert md == "" and problems and all("H13" in p for p in problems)
