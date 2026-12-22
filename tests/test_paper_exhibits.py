"""Paper exhibits: the helpers every exhibit relies on, the names file, and the committed outputs' hygiene.

The full rebuild needs the local Stage 4 releases (gitignored), so it is `make paper-exhibits-check`, not a CI test;
these tests cover what can be checked without them."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from paper.exhibits import common as C

PAPER = Path(__file__).resolve().parent.parent / "paper"


def test_parse_val_reads_points_intervals_and_signs():
    assert C.parse_val("0.889 [0.846, 0.928]") == (0.889, 0.846, 0.928)
    assert C.parse_val("+0.551 [+0.418, +0.686]") == (0.551, 0.418, 0.686)
    assert C.parse_val("-0.308 [-0.394, -0.221]") == (-0.308, -0.394, -0.221)
    assert C.parse_val("1.000 [0.966, 1.000]†") == (1.0, 0.966, 1.0)
    assert C.parse_val("0.433 (no case-level variation)") == (0.433, None, None)
    with pytest.raises(SystemExit):
        C.parse_val("—")


def test_same3_stops_on_a_one_unit_difference_and_ignores_a_plus_sign():
    C.same3(0.4292, "+0.429", "ok")
    C.same3(-0.0001, "0.000", "negative zero")
    with pytest.raises(C.ExhibitMismatch):
        C.same3(0.4302, "0.429", "off by one in the third decimal")


def test_md_row_needs_exactly_one_match(tmp_path, monkeypatch):
    doc = tmp_path / "r.md"
    doc.write_text("# T\n\n## A\n\n| contestant | x |\n|---|---|\n| B1 | 0.5 |\n\n## B\n\n| contestant | y |\n"
                   "|---|---|\n| B1 | 0.7 |\n")
    monkeypatch.setattr(C, "ROOT", tmp_path)
    C.md_tables.cache_clear()
    assert C.md_row("r.md", "B1", heading="B") == {"contestant": "B1", "y": "0.7"}
    with pytest.raises(SystemExit):
        C.md_row("r.md", "B1")                       # ambiguous
    C.md_tables.cache_clear()


def test_booktabs_fragment_shape():
    t = C.booktabs("lr", [["", "J"]], [["a", "0.1"], "midrule", ["b", "0.2"]])
    lines = t.splitlines()
    assert lines[1] == r"\begin{tabular}{lr}" and lines[2] == r"\toprule" and lines[-1] == r"\end{tabular}"
    assert r"\midrule" in lines and r"\bottomrule" in lines and not any("caption" in x for x in lines)


def test_tex_helpers():
    assert C.tex_num("-0.019") == "$-$0.019" and C.tex_num("0.5") == "0.5"
    assert C.tex_text("A & B_1 50%") == r"A \& B\_1 50\%"
    assert C.f3(-0.0001) == "0.000"


@pytest.mark.parametrize("text, appendix, bad", [
    ("H13a gain", False, True), ("H13a gain", True, False), ("Stage 4 result", True, True),
    ("Part 3 tests", False, True), ("B1 alarm", False, True), ("ReAct agent", False, True),
    ("claude-haiku-4-5", False, True), ("data_leakage", False, True), ("Static, Tool, Range alarm", False, False)])
def test_internal_names_are_refused_in_exhibits(text, appendix, bad):
    probs = [p for p in C.scan(text, "x", appendix) if "internal" in p]
    assert bool(probs) == bad


def test_identifying_strings_are_read_at_run_time_not_stored():
    src = (Path(C.__file__)).read_text()
    for s in C.identifying_strings():
        if s in ("github.com", "/Users/", "/home/"):
            continue
        assert s not in src
    assert any("github.com" == s for s in C.identifying_strings())


def test_names_file_covers_the_required_keys():
    n = C.names()
    assert n["protocols"] == {"static": "Static review", "react": "Tool use"}
    assert n["reference_arms"] == {"off": "No statistics", "stats": "Statistics", "rule": "Statistics and rule"}
    for k, v in {"luna_none": "GPT-5.6 Luna, none", "luna_medium": "GPT-5.6 Luna, medium",
                 "sonnet_off": "Claude Sonnet 5, thinking disabled", "haiku": "Claude Haiku 4.5",
                 "luna_default": "GPT-5.6 Luna, medium, without strict schemas"}.items():
        assert n["models"][k] == v
    assert n["fault_types"]["data_leakage"] == "Data leakage"
    assert n["baselines"]["b2"] == "Configuration diff"
    assert {n["control_types"][k] for k in ("control.healthy.v1", "control.healthy_image.v1")} == {"Untouched healthy run"}
    for section in ("fault_types", "control_types", "baselines", "workloads", "verdicts"):
        assert n[section]


def test_tex_overrides_set_the_reasoning_setting_in_monospace():
    assert C.tname("models", "luna_none") == r"GPT-5.6 Luna, \texttt{none}"
    assert C.tname("short", "luna_medium") == r"\texttt{medium}"
    assert C.tname("models", "haiku") == "Claude Haiku 4.5"            # no override: the escaped plain name


def test_old_control_labels_are_gone_from_the_exhibits():
    files = sorted(PAPER.glob("tables/*.tex")) + sorted(PAPER.glob("figures/*.json"))
    if not files:
        pytest.skip("exhibits not generated yet")
    for p in files:
        text = p.read_text()
        assert not re.search(r"\b(Healthy run|Benign edit|No reference|Config diff)", text), p.name


def test_committed_outputs_carry_no_identifying_or_internal_strings():
    files = sorted(PAPER.glob("tables/*.tex")) + sorted(PAPER.glob("figures/*.json"))
    if not files:
        pytest.skip("exhibits not generated yet")
    from paper.exhibits.build import SCAN_ALSO_ALLOWED
    for p in files:
        appendix = p.name.startswith("ta_")
        allowed = SCAN_ALSO_ALLOWED.get(f"tables/{p.name}", ())
        assert C.scan(p.read_text(), p.name, appendix, also_allowed=allowed) == [], p.name
    nums = PAPER / "numbers.json"
    assert [x for x in C.scan(nums.read_text(), "numbers.json", True) if "identifying" in x] == []


def test_numbers_json_entries_are_complete():
    nums = PAPER / "numbers.json"
    if not nums.exists():
        pytest.skip("exhibits not generated yet")
    d = json.loads(nums.read_text())
    assert d and all(set(v) == {"value", "printed", "source", "how"} and v["source"] and v["how"] for v in d.values())
    assert all(re.match(r"^(T[1-6]|TM|F[12][AB]?|TA)\.", k) for k in d)


def test_model_name_exemption_is_one_file_and_one_pattern():
    from paper.exhibits.build import SCAN_ALSO_ALLOWED
    assert SCAN_ALSO_ALLOWED == {"tables/ta_request_settings.tex": (r"claude-|gpt-\d",)}
    allowed = SCAN_ALSO_ALLOWED["tables/ta_request_settings.tex"]
    assert C.scan("claude-sonnet-5 gpt-5.6-luna", "x", True, also_allowed=allowed) == []
    # every other pattern still applies to the exempt file
    assert C.scan("claude-sonnet-5 ReAct Stage 4", "x", True, also_allowed=allowed) != []
    # no other file is exempt
    assert C.scan("claude-sonnet-5", "x", True) != []
