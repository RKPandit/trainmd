# Paper exhibits

Every table and figure of the paper is built by script; nothing here is hand-edited.

    make paper-exhibits PAPER_DATA=<checkout with the local Stage 4 results_release/>
    make paper-exhibits-check PAPER_DATA=<same>      # fails if any rebuilt file differs from the committed one

| exhibit | file | built from |
|---|---|---|
| T1 opening example | `tables/t1_opening_example.tex` | `results_release/stage4_part2`; checked against the Part 2 report's H11 table and `agent_value_part2_static.md` |
| T2 design (case counts) | `tables/t2_design.tex` | release `cases/*.json` |
| T2 experiments | `tables/t2_experiments.tex` | release `*_plan.yaml` cells and trial records, per experiment (exploratory trials excluded; their count is in `numbers.json`); "all three" = the three statistics conditions; the dates of the first and last trial (UTC), asserted equal for every model configuration of an experiment |
| F1 error components | `figures/f1_error_components.{pdf,json}` | Part 3 releases; checked against `stage4_part3_sensitivity.md` and `stage4_part3_verdicts.md` |
| F2 grid (descriptive) | `figures/f2_grid.{pdf,json}` | Part 3 releases; checked against the generated Part 3 reports, `stage4_part3_descriptive.md` and the sensitivity report |
| T3 statistics | `tables/t3_statistics.tex` | Part 3 releases + `stage4_part3_verdicts.md`, `agent_value_part3.md` |
| TM main comparison | `tables/tm_main_comparison.tex` | Part 3 releases, computed by `scripts/part3_sensitivity.py` (imported) and checked against `stage4_part3_sensitivity.md`; the registered quantities (dagger) against `stage4_part3_verdicts.md`; false alarms by kind of control (in `numbers.json` only) against `stage4_part3_descriptive.md` section 3a |
| T4 agent versus alarm | `tables/t4_agent_vs_alarm.tex` | `agent_value_part1_200.md`, `agent_value_part2_static.md`, `agent_value_part3.md` section (iv) (its GPT-5.6 Luna none row was appended 2026-12-20) |
| T5 sensitivity (exploratory) | `tables/t5_sensitivity.tex` | `stage4_part3_sensitivity.md` |
| T6 Static review versus Tool use | `tables/t6_protocols.tex` | Part 3 releases + `stage4_part3_verdicts.md` |
| TA pre-specified tests | `tables/ta_prespecified_tests.tex`, `tables/ta_screening.tex` | Part 1 / Part 2 reports (including the four legitimate-edit contrasts of the first experiment, static review), the locked Part 3 code re-run on the releases |
| TA share of the rule's gain from statistics alone | `tables/ta_fraction_of_rule_gain.tex` (file name kept) | Part 1 report (H10: detection, Static review + Tool use pooled), `stage4_part3_verdicts.md` (H16: J, Static review) |
| TA naming variants drawn together (EXPLORATORY) | `tables/ta_variant_check.tex` | `stage4_part3_variant_sensitivity.md`; registered columns asserted equal to `stage4_part3_verdicts.md` |
| TA without the neutral-name cases (EXPLORATORY) | `tables/ta_names_check.tex` | `stage4_part3_descriptive_names_sensitivity.md`; registered columns asserted equal to `stage4_part3_verdicts.md` |
| TA leave one training seed out (EXPLORATORY) | `tables/ta_seed_leaveout.tex` | `stage4_part3_seed_leaveout.md` (`scripts/part3_seed_leaveout.py`); the "none (as registered)" row asserted equal to `stage4_part3_verdicts.md` |
| TA verified recovery without repairs recovered from text (DESCRIPTIVE) | `tables/ta_recovery_strict.tex` | trial records of `stage4_part1`, `stage4_part2`, `stage4_part3_static` (static review, Statistics; `harness.sweep_stats._recovered`, `_strict_recovered`, `submission_parse_warning.recovered`); the verified-recovery column asserted equal to T4's sources and, for the first-experiment GPT-5.6 Luna row, to 0.489 |
| TA answers without a stated detection (DESCRIPTIVE) | `tables/ta_missing_answers.tex` | trial records of the five releases (the trials Table 2 counts); Study 2 asserted equal to `stage4_part3_descriptive.md` section 2 |
| TA request settings (DESCRIPTIVE) | `tables/ta_request_settings.tex` | trial records of the five releases (`model`, `tool_config`, `llm_transcript[*].api_model`, `environment.timestamp_utc`); each value with its count if it varies; a strict flag the records do not store prints "not recorded". The model returned by the API is asserted equal to the model requested and not printed; the provider and the trial dates are not printed either (the dates are in T2 experiments); their `numbers.json` entries are kept. The only file exempt from the model-name check (`SCAN_ALSO_ALLOWED`), because it must print the API model IDs |

- **Assertions.** Each exhibit checks its numbers against the registered verdicts (the locked `harness/prereg_part3.py`
  is re-run and must reproduce every row of `docs/audits/stage4_part3_verdicts.md`) or a committed report, and the
  build stops without writing anything if one differs.
- **numbers.json** lists every number printed in an exhibit: its value, the printed form, its source file and how it
  was computed. Check the paper text against it.
- **Names.** Every printed label comes from `display_names.yaml`. Rename there and rebuild.
- **Figures.** `render_figures.py` draws the PDFs from the committed `figures/*.json` in its own environment, locked
  by `render_figures.py.lock` (`uv run --locked --script paper/render_figures.py`); the harness dependencies, `uv.lock`
  and the Docker image are not involved. The check compares the data files, not the PDF bytes, which can differ
  between machines. The PDFs are 6.5 inches wide with 8-point text and carry no timestamp.
- **Inputs not in the releases.** T4's image baseline rows need the hidden answer keys to score identification; they
  are computed once from the local `cases/` by `scripts/agent_value_part3.py` and committed in
  `docs/audits/agent_value_part3.md`, which the exhibits read. T4's tabular block and TA's tabular tests are copied
  from committed reports that were themselves generated from `cases/` or `results/`.

## Numbering in the shortened paper

File names and `numbers.json` prefixes are kept; this is where each exhibit appears in the paper.

| in the paper | file | `numbers.json` prefix |
|---|---|---|
| Table 1 | `tables/t1_opening_example.tex` | `T1` |
| Table 2 | `tables/t2_design.tex` | `T2` |
| Table 3 | `tables/tm_main_comparison.tex` | `TM` |
| Table 4 | `tables/t3_statistics.tex` | `T3` |
| Table 5 | `tables/t4_agent_vs_alarm.tex` | `T4` |
| Table 6 | `tables/t2_experiments.tex` | `T2.experiments` |
| Table 7 | `tables/ta_prespecified_tests.tex` | `TA (tests), TA.p, TA.legit` |
| Table 8 | `tables/ta_screening.tex` | `TA.screen` |
| Table 9 | `tables/t5_sensitivity.tex` | `T5` |
| Table 10 | `tables/ta_variant_check.tex` | `TA.variant` |
| Table 11 | `tables/ta_names_check.tex` | `TA.names` |
| Table 12 | `tables/ta_seed_leaveout.tex` | `TA.seed` |
| Table 13 | `tables/t6_protocols.tex` | `T6` |
| Table 14 | `tables/ta_fraction_of_rule_gain.tex` | `TA.fraction` |
| Table 15 | `tables/ta_missing_answers.tex` | `TA.missing` |
| Table 16 | `tables/ta_recovery_strict.tex` | `TA.recovery` |
| Table 17 | `tables/ta_request_settings.tex` | `TA.request` |
| Figure 1 | `figures/f1_error_components.{pdf,json}` | `F1A, F1B` |
| Figure 2 | `figures/f2_grid.{pdf,json}` | `F2` |

## Layout

Every table is a bare `tabular` (no float, caption, notes or scaling) that fits a 6.5-inch text width without scaling:
the main-text tables at `\small`, the appendix tables at `\footnotesize` (most also at `\small`). It needs only
`booktabs` and `array` (ragged-right `p{}` columns). Long headers print on two or three lines (`header_lines` in
`display_names.yaml`); experiments, studies and tests are group header rows. In the appendix test table the rule for
multiple tests prints as a code A–E (`multiple_tests_code`; the full rules are under `multiple_tests`).

The width was checked by compiling every table with pdflatex and `tmlr.sty`; height is not part of the rule. At
`\footnotesize`, `ta_prespecified_tests.tex` (about 719 pt) and `ta_screening.tex` (about 596 pt) are taller than one
page together with their captions. The paper's LaTeX handles this (the first breaks across two pages, the second is set
with tighter rows); the files stay plain tabulars.

## Number formats

Detection, "Correct identification" and "Verified recovery" print as percentages with one decimal; false alarms as counts
k/n; J and gains as three-decimal values. A count in T3 or T4 that comes from a committed report is recovered from
its printed three-decimal rate and the number of control trials, and the build stops unless exactly one count
prints as that rate. In T4 a dagger marks a J interval that the source report marks († or ‡): J = 1.000 with a degenerate bootstrap,
so the interval comes from the exact limits of its parts (the reason is in `numbers.json`). The alarms are not
retrained, so their "Verified recovery" cell reads "none proposed" (range alarms) or "not retrained" (configuration
diff). T1's mean detection is the unweighted mean of the detection rate over the four non-crash fault types; its J
is that mean minus the false-alarm rate over the 92 controls.
