"""scripts/part3_variant_sensitivity.py on SYNTHETIC records only: a cluster draw keeps both variants of a run; with one
case per cluster (clusters ordered like the case ids) the copied engine equals the locked registered draw for the same
seed; and the script refuses to write when the registered values are not reproduced."""
from __future__ import annotations

import importlib.util
import random
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LEAK, LEAK_N = "silent.pixel_tag_leakage.v1", "silent.pixel_tag_leakage_neutral.v1"
FLIP, HEALTHY, BENIGN = "silent.label_flip.v1", "control.healthy_image.v1", "control.benign_img_lr.v1"


def _load():
    spec = importlib.util.spec_from_file_location("part3_variant_sensitivity",
                                                  ROOT / "scripts" / "part3_variant_sensitivity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v = _load()
p3 = v.p3


def _rec(cid, op, tier, arm, p_hit, rng, strength=None, seed=None, cond=p3.HAIKU):
    hit = rng.random() < p_hit
    return {"case_id": cid, "_op": op, "_tier": tier, "_agent": p3.STATIC, "_anchor": arm, "_strength": strength,
            "_seed": seed, "model": {"model_id": cond[0]}, "conditions": dict(cond[1]),
            "scores": {"detection": {"correct": hit, "detected_predicted": hit}}}


def _records(arms_p: dict, n_seeds=6, repeats=2, seed=7):
    """Faulty: leakage in two variants per (strength, seed) + one-variant label flip; controls: healthy + benign."""
    rng = random.Random(seed)
    recs = []
    for arm, (p_fault, p_ctrl) in arms_p.items():
        for s in ("mild", "severe"):
            for sd in range(n_seeds):
                for op, tag in ((LEAK, "a"), (LEAK_N, "b"), (FLIP, "f")):
                    for _ in range(repeats):
                        recs.append(_rec(f"c_{tag}_{s}_{sd}", op, "silent", arm, p_fault, rng, s, sd))
        for i in range(10):
            for op in (HEALTHY, BENIGN):
                recs.append(_rec(f"k_{op[-8:]}_{i}", op, "control", arm, p_ctrl, rng))
    return recs


def test_a_cluster_draw_always_contains_both_variants_of_a_drawn_run():
    recs = _records({p3.OFF: (0.4, 0.3)})
    keys = v.run_keys(recs)
    side = p3.Side(recs, p3.HAIKU, {p3.STATIC}, p3.OFF)
    fs, _ = p3._strata(side, None, sorted(side.f))
    cl = v.cluster_strata(fs, keys)
    assert {len(g) for g in cl["data_leakage"]} == {2} and {len(g) for g in cl["label_corruption"]} == {1}
    rng = random.Random(1)
    for _ in range(500):
        d = v.draw_clusters(rng, cl)
        leak = Counter(d["data_leakage"])
        assert len(d["data_leakage"]) == len(fs["data_leakage"])
        for c, k in leak.items():                     # each run's descriptive and neutral case drawn equally often
            assert leak[c.replace("_a_", "_b_") if "_a_" in c else c.replace("_b_", "_a_")] == k
        assert len(d["label_corruption"]) == len(fs["label_corruption"])


def test_cluster_structure_is_counted_per_mechanism():
    keys = v.run_keys(_records({p3.OFF: (0.4, 0.3)}))
    assert v.cluster_structure(keys) == {"data_leakage": {2: 12}, "label_corruption": {1: 12}}


def test_one_case_per_cluster_draw_equals_the_registered_draw():
    strata = {"m1": [f"c{i:02d}" for i in range(17)], "m2": [f"d{i:02d}" for i in range(9)]}
    singletons = v.cluster_strata(strata, lambda c: c)
    assert singletons == {m: [[c] for c in cs] for m, cs in strata.items()}       # ordered like the case ids
    a, b = random.Random(20261001), random.Random(20261001)
    for _ in range(200):
        assert v.draw_clusters(a, singletons) == p3._draw(b, strata)


def test_one_case_per_cluster_engine_equals_the_locked_paired_bootstrap():
    recs = _records({p3.OFF: (0.3, 0.4), p3.STATS: (0.8, 0.2)})
    lo, hi = (p3.Side(recs, p3.HAIKU, {p3.STATIC}, a) for a in (p3.OFF, p3.STATS))
    mechs = sorted(lo.f)
    want = p3.paired(lo, hi, mechs, 20261010, n=400)
    got = v.paired_clustered(lo, hi, mechs, 20261010, lambda c: c, n=400)
    assert got["boots"] == want["boots"]
    assert (got["delta"], got["d_det"], got["d_fa"]) == (want["delta"], want["d_det"], want["d_fa"])
    clustered = v.paired_clustered(lo, hi, mechs, 20261010, v.run_keys(recs), n=400)
    assert clustered["delta"] == want["delta"] and clustered["boots"] != want["boots"]   # the change is real


def test_one_case_per_cluster_engine_equals_the_locked_h16(monkeypatch):
    monkeypatch.setattr(p3, "N_BOOT", 300)
    recs = _records({p3.OFF: (0.2, 0.3), p3.STATS: (0.7, 0.2), p3.RULE: (0.9, 0.1)})
    reg = p3.h16(recs)["H16[Haiku 4.5]"]
    arms = {a: p3.Side(recs, p3.HAIKU, {p3.STATIC}, a) for a in (p3.OFF, p3.STATS, p3.RULE)}
    got = v.h16_clustered(arms, reg["eligible"], 20261030, lambda c: c)
    assert (got["f"], got["lo"], got["hi"], got["p"], got["B"]) == (reg["f"], reg["lo"], reg["hi"], reg["p"], reg["B"])


def _delta_result(lo=0.1, p=0.0):
    return {"testable": True, "kind": "delta", "delta": 0.3, "lo": lo, "hi": 0.5, "p": p}


def _registered():
    out = {n: _delta_result() for n in v.TESTS}
    out["H15"] = {"testable": True, "eligible": ["m"], "p": 0.0,
                  "per_mechanism": {"m": {"delta": 0.2, "lo": 0.1, "hi": 0.3, "p": 0.0}}}
    for n in v.TESTS:
        if n.startswith("H16"):
            out[n] = {"testable": True, "f": 0.8, "lo": 0.7, "hi": 0.9, "p": 0.0}
    return out


def test_reproduction_guard_passes_only_on_an_exact_match():
    reg = _registered()
    assert v.reproduction_problems(reg, _registered(), "doc", "doc") == []
    assert v.reproduction_problems(reg, _registered(), "doc", "doc changed")       # the verdicts doc differs
    bad = _registered()
    bad["H17"]["lo"] = 0.1000001
    assert any("H17" in p for p in v.reproduction_problems(reg, bad, "doc", "doc"))
    bad = _registered()
    bad["H15"]["per_mechanism"]["m"]["p"] = 0.0002
    assert any("H15" in p for p in v.reproduction_problems(reg, bad, "doc", "doc"))
    reg_untestable = _registered()
    reg_untestable["H13a"] = {"testable": False, "reason": "x"}
    assert any("H13a" in p for p in v.reproduction_problems(reg_untestable, _registered(), "doc", "doc"))


@pytest.fixture()
def world(tmp_path, monkeypatch):
    for n in p3.PART3_SWEEPS:
        (tmp_path / "results_release" / n / "trials").mkdir(parents=True)
    verdicts = tmp_path / "verdicts.md"
    verdicts.write_text("committed verdicts\n")
    monkeypatch.setattr(v, "ROOT", tmp_path)
    monkeypatch.setattr(v, "OUT", tmp_path / "report.md")
    monkeypatch.setattr(v, "VERDICTS", verdicts)
    return tmp_path


def test_refuses_to_write_when_the_registered_values_do_not_reproduce(world, monkeypatch, capsys):
    monkeypatch.setattr(v, "build", lambda root, committed: ("report\n", ["H17: engine != registered"], {}))
    assert v.main(["--release-root", str(world), "--write"]) == 1
    assert not (world / "report.md").exists()
    assert "REFUSING" in capsys.readouterr().err


def test_check_mode_byte_matches_and_never_writes(world, monkeypatch, capsys):
    (world / "report.md").write_text("report\n")
    monkeypatch.setattr(v, "build", lambda root, committed: ("report\n", [], {}))
    assert v.main(["--release-root", str(world), "--check"]) == 0
    monkeypatch.setattr(v, "build", lambda root, committed: ("report 2\n", [], {}))
    assert v.main(["--release-root", str(world), "--check"]) == 1
    assert (world / "report.md").read_text() == "report\n"


def test_missing_release_exits_2(tmp_path):
    assert v.main(["--release-root", str(tmp_path), "--check"]) == 2


def test_the_real_cluster_expectation_is_asserted():
    with pytest.raises(SystemExit):
        v.assert_structure({"data_leakage": {2: 17, 1: 2}})
    v.assert_structure({m: {size: n} for m, (n, size) in v.EXPECTED_CLUSTERS.items()})
