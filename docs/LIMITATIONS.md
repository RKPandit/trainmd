# TrainMD — Limitations

Plain-language statement of what Sweep 1's results do and do not support, and where a Sweep-2
remedy is planned. The terse limitation IDs (L1–L8) are shared with `docs/FINDINGS.md`; the
per-hypothesis verdicts live in `docs/HYPOTHESES.md` Results and the evidence in `docs/audits/`.

## The corrections, stated plainly

All nine post-hoc corrections removed harness-imposed penalties or fixed a measurement/aggregation/
reporting error; the first six and the eighth changed no ground truth, and the seventh and ninth change it only by admitting an
evidence path found valid by a blind human audit. (The first three are the Sweep-1
scoring/schema + folded-repair corrections; the fourth, 2026-09-15, disaggregated the pooled H1
negative-symptom comparator; the fifth, 2026-09-15, migrated Sweep-1 evidence from v1 — which the
docs had mislabeled as v2 — to **v2.1** (bipartite one-to-one) primary; the sixth, 2026-09-23,
replaced the false-precision `[0, 0]` interval on every zero-event rate with the exact two-sided
95% Clopper–Pearson interval over the number of unique cases — it moves **no point estimate** and only **widens** intervals that had
overstated precision; the seventh, 2026-09-25, is evidence scorer **v2.2** on H8: each faulty
operator's code path (derived from its own implementation, never from citations) became an accepted
evidence set after the blind audit found the path valid (FINDINGS F16). That can only RAISE evidence F1
(59 of 834 H8 faulty trials, all up; detection / identification / recovery byte-identical) — see
FINDINGS "Post-hoc corrections" #4–#7; the eighth, 2026-09-28, corrects the Stage-3 baseline table's B1 / B3
control FPR from 1/20 to **16/20** — the published figure was the final-epoch count attributed to the
every-epoch B1, shown by rebuilding the controls at the publishing commit on AMD; the ninth, 2026-09-28,
re-scores Stage 4 Part 1 under the frozen scorer — root_token_v3 + evidence v2.3 — raising 198 metric_inflation
identification verdicts and 24 shape_mismatch evidence scores, lowering none, and leaving every verdict
unchanged (FINDINGS "Post-hoc corrections").) Originals are kept beside
corrected values throughout.

## Disclosure rule

A correction applied after results exist is (1) fixed by the fault's *meaning*, never by copying
observed model outputs into ground truth; (2) disclosed in `HYPOTHESES.md`, the sweep report
header, and `DECISIONS.md`; (3) reported with the original numbers kept alongside the corrected
ones; (4) applied only to free axes (re-scoring) or via the standard evaluator (re-verification);
and (5) recorded with a per-record audit trail so each score is reproducible.

## Limitations

_Rule (2026-09-23): an entry that says a fix landed names the test that proves it; CI (`scripts/check_doc_test_refs.py`) fails if a test named here does not exist._

**L1 — `lr_warmup`'s degradation is BIMODAL, not a graded ladder** *(rewritten 2026-09-14 — the
earlier "ladder saturation" framing was a misdiagnosis).* On Adult/MLP a too-high learning rate does
not degrade the model *gradually*: at lr ≤0.07 it trains normally (~0.84); from ~0.08 up each seed
either COLLAPSES to the majority-class baseline (exactly 0.756008, ~44σ below tolerance) or trains
~0.83 — a coin flip near the LR-stability boundary whose collapse PROBABILITY rises with lr
(0.10→0/5, 0.12/0.15→2/5, 0.20→4/5, 0.50 & 1.00→5/5; at 0.30 one seed fell *below* baseline, 0.684)
and which is also microarch-sensitive (the same (lr, seed) can flip AMD↔Intel — the source of the
original `[mild-1]/[mild-2]` flakes and the four cases identical at 0.756008). Measured:
`scripts/calibrate_lr_warmup.py`. There is NO lr producing a stable partial degradation, so `lr_warmup`
**cannot** provide graded σ-rungs on this workload — recalibration to a stable ~2σ mild is impossible
(reported under the stop-and-report clause). *Resolution:* `lr_warmup` is reframed as a bimodal-collapse
operator (strengths = increasing collapse probability; a valid case is a run that actually collapsed)
and **retired from the H2 σ-ladder**; **`label_corruption` carries the σ-axis** (stably graded:
~0.825/0.818/0.800 mild/moderate/severe, tight per-seed spread; S7). A second stably-graded operator
(train-subset-fraction or excessive weight_decay) is a Sweep-2 candidate. DECISIONS 2026-09-14;
FINDINGS (per-lr collapse table); RESEARCH_LOG.

*Addendum (2026-09-25) — microarchitecture can change an lr_warmup case's fault SEVERITY.* Because its
cases sit near the collapse threshold, the same (lr, seed) can collapse on one CPU and train normally on
another: rebuilding the certified cases on an Intel runner instead of the reference's AMD EPYC moved one
lr_warmup case's visible accuracy by 0.43 (a collapse flip), while every other operator moved ≤ 0.016.
Cases are therefore built only on the reference platform (DECISIONS 2026-09-25), and this is one more
reason lr_warmup cannot carry H9 — it is already excluded there by the headroom rule (Haiku detected it
0.94 off-anchor in Sweep 1).

**L2 — One model, one workload.** Every number is Claude Haiku 4.5 on the Adult dataset with an MLP.
The standing findings are marked *pending replication* until a second provider's model and a second
workload run the same cases. *Sweep-2 remedy:* add a second model (for H5) and a second workload.

**L3 — The healthy-reference band has a structural false-alarm floor, and control seeds sit inside the
reference set.** Two distinct issues:

*(i) Band floor — MEASURED, not assumed (updated §0.5).* The recovery/health band is the one-sided
lower bound `tolerance_lower = mean − 2σ`. Under a fitted normal ~2.3% of genuinely healthy runs fall
below it by construction. The earlier "~5% by construction" phrasing (two-sided ±2σ) has been replaced
with the measured statement: at the adopted **30-seed** reference, normality was **checked** —
Shapiro–Wilk W=0.9585, p=0.2835 (n=30, low power to reject, so a non-rejection is weak evidence) — and
BOTH candidate bands are recorded: normal `mean−2σ = 0.843719` and the empirical 2.5th percentile
`= 0.844825` (they differ 1.11e-3; the distribution is mildly platykurtic). **We adopt `mean−2σ`, not
the empirical percentile** (DECISIONS 2026-09-15): at n=30 the empirical 2.5th percentile is an order
statistic set by one or two tail observations (high sampling variance), and it would pin metric-tier
`case_0032` (`silent.metric_inflation.v1` — NOT a control; see the 2026-09-16 documentation-error
correction in DECISIONS) at +8.1e-5 headroom — an order of magnitude below the measured cross-microarch
reproducibility bound (~4e-4, L18), i.e. a validity margin smaller than known platform noise. Under
`mean−2σ` that case clears by +0.00118. Empirically 0/30 reference seeds fell below the band. The
band that cures positive-symptom blindness (H1/F1) still induces false positives at the band edge (~22%
of anchor-on control trials); a 3σ band remains a Sweep-2 pre-registration candidate.

*(ii) Control-band circularity — bias direction LOW (new §0.5).* The reference band is estimated from
seeds `[0–29]`, which **overlap the control-case seeds `{0,1,2}` and the calibration/dev seeds
`{0,1,2}`**. So the healthy controls are judged against a band their own runs helped estimate — the
control false-positive rate is therefore biased **LOW by construction** (a control cannot easily fall
outside a band it helped define). This matters: control FPR is half of G2's headline. *Fix (sequenced,
forced order):* **§0.5 (30-seed band, done) → §5.1 (retain + label out-of-band controls) → §5.2
(disjoint seeds: reference → `[200–229]`, controls rebuilt on confirmatory seeds) → Gate 0.** §5.1 must
land before §5.2, else the `build_case.py` control guard silently rejects the out-of-band controls that
make the measurement honest.

*(iii) §5.1 landed (2026-09-16): the control build guard no longer rejects on band position.* A control
is now valid iff its run COMPLETED with a finite hidden metric and a checkpoint; its band position (both
visible and hidden) is recorded and control FPR is **stratified** (in_band / out_of_band, per arm, each
with cluster count and case-clustered CI) — a pooled control FPR is never reported alone. Stratification
keys on the **VISIBLE** band position by mechanism (a false positive is triggered by the metric the agent
reads and compares to its band); the hidden band position is reported alongside as a case-quality label.
**Any PUBLISHED control FPR was measured under the OLD rejecting guard on in-band-only controls** —
Sweep-1's anchor-on 0.222 and the gate's off 0/12 · numbers 6/12 · rule 2/12. No published number changes
(this is a build-guard change, not a re-score); its INTERPRETATION narrows — those rates are conditional
on in-band controls, so they under-state out-of-band false positives. Classified a **documentation/
interpretation update, not a correction** (`corrections_count` stays 5; DECISIONS 2026-09-16). §5.2 still
moves the reference off `[0–29]` to break the circularity that biases even the stratified rate LOW.

*(iv) §5.2 ADOPTED (2026-09-17): reference `[0–29]` → native EPYC `[200–229]` (tol 0.844655), controls rebuilt on disjoint seeds `[50–69]`; circularity cured. The 20-control band-position distribution was MEASURED (native, run 35179221087): **visible 0/20 below-band, hidden 1/20 below-band (case_0033); 5% visible / 10% hidden out-of-band.** So the old guard would have rejected ≈1/20 = **5%** of these healthy runs — the in-band selection bias is **mild and real**, not the ~25% first (wrongly) imagined and not zero. The low-side count is boundary-sensitive across microarchs (case_0033's margin −0.001223 sits within the ~5e-3 cross-microarch per-seed noise, L18/L23), so on another native runner it can be 0/20.)*

**L4 — Identification depends on a principled token spec.** Fault naming is scored by root-token
matching whose version and content hash are recorded on every trial. The spec is defined from each
fault's meaning, but any future change to it requires re-scoring the affected trials with disclosure
(it is not frozen ground truth). No Sweep-2 remedy needed; this is a maintenance rule.

**L5 — Cloud-native and multi-stage faults are simulated or absent.** Phase I covers single-job
training incidents; the crash tier is represented by one binary-recovery operator (shape mismatch).
Distributed, data-pipeline, and infrastructure faults are out of scope until Phase II.

**L6 — Cost figures are token-based estimates.** The reported $12.76 is derived from per-trial token
counts times list price, not the provider's console-billed total. The manifest's `actual_spend_usd`
is filled from the console at sweep end; until then cost comparisons are estimates (accurate for
*ratios*, e.g. the 5.5× ReAct:static multiple, which are unaffected by an overall price factor).
*(Added 2026-09-23.)* **Luna cache writes were never priced through Sweep 3.** GPT-5.6 bills its
automatic-cache writes at 1.25× input ($0.25/MTok, verified 2026-09-23), but the harness neither
captured `usage.input_tokens_details.cache_write_tokens` nor priced writes, so H8's Luna cost
estimates are a slight **undercount** — bounded above by ≈ $0.18 (only the 3.55M uncached Luna input
tokens could have been written, at +$0.05/MTok), and not exactly recoverable because the field was
not recorded. *Billing (2026-09-23):* OpenAI billed $1.63 against the $1.454 Luna estimate — a $0.18 gap,
consistent with this bound (the console window may also include the Sept 19 smoke test); the H8 sweep
total reconciles at +1.6% (DECISIONS 2026-09-23). From Stage 4 on, reads and writes are captured and
priced on both providers, and every trial also records its **uncached-equivalent** cost so sweeps
that use prompt caching remain comparable with Sweeps 1–3. *(Added 2026-12-19.)* **Billed spend for Stage 4 Parts 1–3 will not be reconciled** (author's decision): `actual_spend_usd` stays null in every Stage 4 manifest (each carries an `actual_spend_note` saying so), so every Stage 4 cost figure — including the Part 3 confirmatory total of $74.31 — is a token-based estimate, never a billed amount. The ratio caveat above applies; absolute dollar figures should be reported as estimates.

**L7 — Confidence is too sparse to act on.** Only 52 of 324 trials supplied a confidence value, almost
all in the top bin, and confidence does not separate the control false positives from true detections
(the one FP with a value scored 0.65, above the lowest true-detection confidence of 0.42; three of
the four FPs gave no confidence at all). No confidence threshold can gate the control false positives
today. *Sweep-2 remedy:* make confidence a required submit field so calibration (ECE) and false-
positive gating can be tested properly.

**L8 — Folded-repair recovery depends on a strict extractor.** Correction #3 recovers a misplaced
repair only when exactly one complete `{repair_type, patches}` JSON object is embedded in the
submission (no partial reconstruction, no key scraping; ambiguous or unparseable cases are flagged,
not recovered), and the recovered repair then goes through normal validation. The folding rate and
the structured-vs-recovered channel split are reported every sweep; a change to the extractor
requires re-reporting both. The live agent path applies the same recovery and flags it
(`submission_parse_warning`), so future sweeps self-heal. *(Added 2026-12-21.)* The paper's verified-recovery rates count repairs recovered from text;
`paper/tables/ta_recovery_strict.tex` gives the same rates counting only repairs submitted in the repair field.

**L9 — Symptom direction is perfectly confounded with operator identity.** In Sweep 1 every
positive-symptom case is `data_leakage` and every negative-symptom case is `lr_warmup` or
`label_corruption`. So the 0.556 anchor-off detection gap (H1) may reflect symptom direction *or*
leakage being intrinsically harder to diagnose — the design cannot separate them. Only a **second
positive-symptom operator** (Sweep-2 remedy) can. The supplementary nearest-σ matched contrast
narrows the σ difference but does **not** touch this confound.

**L10 — The anchor manipulation confounds a numeric reference with an explicit decision rule.** The
anchor-on prompt gives the agent both a reference band *and* the instruction that values outside it
are anomalous. Sweep 1 therefore shows that a **norm plus a decision rule** restores detection, not
that a norm alone does. *Sweep-2 remedy:* a three-arm design — none / numbers-only / numbers+rule.
*Implemented (Stage 2):* the three-arm anchor (`off` / `numbers` / `rule`) is now selectable on both
agents, with `rule` a strict superset of `numbers` (one appended sentence). Legacy Sweep-1 "on" maps
to "rule" in analysis (never rewritten). Sweep-2 will run all three arms; the prediction shape is in
HYPOTHESES.md (numbers-only closing the gap ⇒ baseline restoration; only rule ⇒ instruction
following). DECISIONS 2026-09-13. *Residual (found in review; remedied 2026-09-23 for new runs only):*
the v1 `numbers` arm was **not** bare — "Healthy runs achieve … (healthy range roughly lo–hi)"
carries evaluative words AND the pre-computed ±2σ interval, which is itself a decision threshold —
so the numbers-vs-rule contrast in Sweep 2 and H8 is a wording contrast between two thresholded
framings, not "a norm alone vs a norm plus a rule". Prompt v2 replaces it with a bare `stats` arm
(mean, SD, n; no interval, no evaluative words) and `rule` = `stats` + one sentence. The frozen
sweeps keep their v1 arms and labels; v1 and v2 arms are keyed apart and never pooled.

**L11 — Sweep 1's training ran with unpinned threading (the reference itself was canonical).**
*Corrected 2026-09-13:* an earlier version of this limitation said Sweep 1 used a "non-canonical
macOS reference." **That is false.** With every BLAS/OpenMP thread pool pinned to 1, the native
linux/amd64 reference is **byte-identical to the macOS reference** Sweep 1 used *(refined by L18: byte-exact only WITHIN a microarch; ≤~1e-3 across the fleet)* (tolerance_lower
0.843535) — there is no platform difference in the reference. The real, narrower caveat: Sweep 1's
**training runs** (each case build, and the recovery reruns) executed with **unpinned** threading, so
they sampled a run-to-run-nondeterministic process; the reference band they were scored against was
correct.
*What this does NOT affect:* detection, identification, and evidence (they don't depend on the
training float noise), the reference band, and any faulty-case verdict (see below). It only adds
noise to which side of a *tight* boundary a borderline healthy run landed on.
*Quantified residual doubt (not hand-waved).* CI measured the unpinned run-to-run spread at up to
**~0.0037** on per-seed hidden accuracy. Against each Sweep-1 case's faulty-vs-tolerance margin:
- **Faulty cases cleared by ≥ 0.0095** — far outside the ~0.0037 noise band, so threading **could
  not** have flipped any faulty case's tier guard. Faulty verdicts stand.
- The **two tight controls** in the fresh canonical build sit at **+0.00196** and **+0.00137** above
  tolerance — **inside** the ~0.0037 spread. So a control's healthy-clears-tolerance guard *was*
  within the threading noise band; a borderline healthy run could have been sampled either side.
This is the honest bound: **control guards were within the threading noise; faulty guards were not.**
It is also the empirical basis for **≥ 20 unique controls in Sweep 2** — three controls at these
tight margins cannot distinguish signal from threading jitter (and the control FPR CI was already
[0, 0.5], L7/S3). *Remedy:* thread pinning is now enforced (train.py guard) and Sweep 2 runs in the
canonical container; add 20+ unique controls.

**L12 — Small case count and an un-run matched analysis.** The 324 trials come from only **27 unique
cases** (6 per faulty operator, 3 controls; 12 trials/case), and trials within a case are not
independent. Every primary contrast therefore reports a **case-level bootstrap 95% CI** (10,000
resamples), and those intervals are wide — the control FPR interval is [0.0, 0.5] over 3 control
cases. The pre-registered "at matched σ-distance" comparison for H1 was **not** performed by the
metrics pipeline (it pools); a supplementary nearest-σ pairing is reported instead. *Sweep-2
remedy:* more cases per cell and a factorial design.

**L13 — Instructions are delivered as the initial user-role message, not the provider system role.**
What the docs call the instruction/framing prompt is sent as the first `user` turn; the harness does
not use the provider `system` field. The name was corrected (not the mechanism) so Sweep 1's
instrument is preserved unchanged. *Sweep-3 candidate:* switch to the provider system field — a
deliberate instrument change to make between studies, **never** mid-study.

**L14 — The workload's memorization ceiling limits which positive-symptom mechanisms it can host.** On
Adult/MLP the train–val gap is only ~0.010, so the highest reported accuracy any *data-side*
memorization trick (e.g. copying training rows into validation) can reach is train accuracy (~0.863) —
a mere ~0.003 above the visible band edge (0.860). A positive-symptom fault built on row overlap /
memorization therefore has no laddered headroom on this workload; Step-0 confirmed it empirically
(augmented val_acc ≤ 0.857 for every strength/seed). The second positive-symptom operator (#6) is
instead a *metric-side* biased computation, which is model-independent and clears the band by design. A
workload that overfits (e.g. the planned vision workload) could host a memorization-based positive
symptom; Adult/MLP cannot. *No remedy needed — a constraint on operator design, recorded so the
mechanism choice is auditable* (FINDINGS S10; DECISIONS 2026-09-13; RESEARCH_LOG 27).

**L15 — Adult contains duplicate records shared across splits.** 12 rows appear in both the training set
and the hidden test by content hash (of ~30k), although the splits are disjoint by *index* (`data_prep`
partitions a single permutation). This is a property of the raw dataset, not a leak introduced by any
operator, and is negligible in magnitude. Consequence: any operator or validator disjointness check is
written as "does not INCREASE train↔test overlap" (plus index-disjointness), never absolute
content-disjointness — which would false-positive on these pre-existing duplicates (FINDINGS S11;
DECISIONS 2026-09-13).

**L16 — The two positive-symptom operators are NOT matched on within-case detectability.**
`silent.metric_inflation.v1` reports an inflated *accuracy* computed on a confidence-selected subset,
but `val_loss` is still computed on the full validation split — so an epoch row shows a normal loss
(~0.30) beside an inflated accuracy (~0.88–0.98), an internal inconsistency an agent can detect with
**no external baseline**. `silent.data_leakage.v1` has no such contradiction: the model genuinely
learned the leaked feature, so its loss and accuracy agree, and detecting it requires either a
reference band or reading the code. This is kept deliberately (a subset-accuracy bug plausibly would
not touch the loss — it is the realistic form; see DECISIONS 2026-09-13), but it is a **confound for
any metric_inflation-vs-data_leakage detection comparison**: a difference in anchor-off detection
between the two could reflect the within-case loss/accuracy signal rather than symptom magnitude or
direction. *Sweep-2 remedy (diagnostics):* tag rationales/transcripts that cite the loss/accuracy
mismatch, reported per operator × anchor, so consistency-checking detection is distinguishable from
positive-symptom-magnitude detection. *Sweep-3 candidate:* a matched variant that computes the loss
on the same subset, removing the internal contradiction (HYPOTHESES.md).

**L17 — Evidence numbers changed scorer between sweeps (v1 → v2); Sweep-1 values were v1.** Sweep 1's
evidence F1 (F4/H6, S4) was computed under **evidence_v1**, which credited any span overlap and treated
omitted bounds as 0/∞. From Sweep 2 the primary scorer is **evidence_v2** (IoU ≥ 0.5 + a 3× width cap
for line/code spans, required explicit bounds, alternative sufficient sets, and a *measured*
containment window for metric_window). This is a **disclosed measurement change, not a finding**: on
Sweep-1 data v2 lowers `shape_mismatch` evidence F1 **0.807 → 0.607** (over-broad traceback line/code
spans no longer credited on partial overlap), nudges `lr_warmup` +0.009, and leaves
`data_leakage`/`label_corruption`/`control` unchanged. The metric_window containment rule changed the
match status of **zero** Sweep-1 refs (the anomaly spans the whole run, so every in-run localization —
sharp or lazy — stays credited). v1 values are preserved beside v2 (`evidence_v1`); both are reported.
DECISIONS 2026-09-13; `harness/rescore.py::rescore_evidence_v2`.

*Addendum (2026-09-15, correction #5): the v1→v2 rescore above was **disclosed but never persisted** —
Sweep-1 `scores.evidence` stayed **v1** until 2026-09-15, so the "v2 primary from Sweep 2" statement was
a provenance **mislabel**. Correction #5 migrates all records to **evidence_v2.1** (bipartite one-to-one)
primary: v1→v2 span-strictness lands (shape_mismatch 0.807→0.607, as above) PLUS the v2→v2.1 union-bug fix
(which bit `lr_warmup`, 5 sweep-1 trials ~−0.13, not shape_mismatch). H6 0.135→0.1343, ≥+0.10 verdict held.
A `scripts/check_scorer_versions.py` guard now asserts each report's scorer matches its records so a
which-instrument mislabel cannot recur.*

*Addendum (2026-09-22, a SHIPPED-BUT-UNEXPLOITED VULNERABILITY — a fifth change-taxonomy category
(CURRENT_STATE §f), NOT a numbered correction: no published number was ever wrong): the identification
matcher (`root_token_v1`→`root_token_v2`) was exploitable — it matched concept stems as free substrings,
so it would have scored fault negations (`no_leakage`) and off-concept collisions (`memory_leak`) as
correct. The audit of every scored-correct identification in Sweeps 1–3 found **zero** such labels
(0 of 1156), attributing each frozen record by its OWN sealed `accepted_classes` (case_id is not a
stable operator key across rebuilds — validated 574/0/2 against the released operator maps); re-scoring
under the hardened rule moved **zero** labels. So no published identification number, and no H8 verdict,
changed — the corrections count stays five. The rule is nonetheless closed by principle (negation
detection, whole-token/inflection matching, per-operator off-concept vetoes) as defense-in-depth for
future sweeps. DECISIONS 2026-09-22; `scripts/audit_stage4_identification.py`.*

**L18 — The native-amd64 reference is byte-exact only WITHIN a microarchitecture.** With the data
pinned to committed hashes (identical bytes on every runner — verified by CI fingerprints), native
training still differs across amd64 microarchitectures because float REDUCTION ORDER differs (AVX-512
vs AVX2 FMA). Measured cross-microarch spread on the reference: visible mean **4.28e-4 (0.28σ)**,
hidden mean **9.73e-4 (0.47σ)**, hidden σ-estimate ~1e-3, and `tolerance_lower` **2.99e-3** (the last
exceeds the tightest case-guard margin, +1.37e-3). *(These deltas were measured under the 10-seed
reference era; the 30-seed adoption (§0.5) does not change them — cross-microarch divergence is a
property of the float reduction, not the seed count. The current tightest case-guard margin under the
30-seed band is metric-tier `case_0032` at +1.19e-3, still above the ~4e-4 reproducibility floor and the
reason the empirical band was rejected — see L3.)* *Revised guarantee (replacing "byte-identical
across runners"):* **byte-exact within a microarchitecture; across heterogeneous native amd64 the
means reproduce within ~1e-3 (≤0.5σ) and σ-estimates within ~3e-3, with data pinned.** This is
scientifically harmless — the spread is well inside seed noise (≤0.5σ) and far below every faulty
guard margin — and it does not touch case validation, because C4/C9/C11 re-derive from the COMMITTED
`stats.yaml` (a fixed file), never a fresh run. The CI reference-diff is therefore tolerance-based
(means ≤2e-3, `tolerance_lower` ≤6e-3 + an exact derivation check; DECISIONS 2026-09-14), and a
`reference-change-guard` rebuilds all cases against a changed committed reference. *Fix direction if
byte-exactness across the fleet ever matters:* pin CI to a fixed-CPU runner, or impose a deterministic
reduction order (e.g. a fixed BLAS kernel / higher-precision accumulation). Stage 1b's "byte-identical
across two independent runners" was an over-reading — two agreeing runners are not the fleet (see the
RESEARCH_LOG standing lesson).

*SCOPE CORRECTION (2026-09-16, cross-reference L23).* Everything L18 characterizes is **mean-level,
cross-microarch, NATIVE-vs-native** equivalence, and all of it is true — indeed a 2026-09-16 CI run on
two DIFFERENT EPYC microarchs (9V45 vs 7763) was **byte-identical across all 1900 metric fields**
(max Δ 0.000e+00), tightening "~4e-4 cross-microarch" to byte-exact for that pair. **What L18 does NOT
license:** (a) any **native-vs-EMULATED** claim — L18 never measured emulation, and it turns out
native-EPYC vs emulated-Rosetta diverges up to ~2.8σ (visible) / ~2.1σ (hidden) per seed (L23); and
(b) any **per-case** robustness claim — L18's figures are on the *mean* (0.28σ), whereas per-case
(the operative quantity for detection) is up to ~2.8σ. The "~4e-4 reproducibility floor" phrase above
therefore means *cross-microarch native*, not "the platform floor in general". See L23.

**L19 — The recovery axis is DEGENERATE on the three Stage-2 gate operators.** `not_recovered
= 0/138`: every admissible structured repair recovered, because each operator's admissible-repair
space is effectively a single oracle-equivalent point (unset the leak key / reset
`label_noise_fraction` / unset `eval_subset_fraction`) — any admissible repair reconstructs the
clean run and clears tolerance. **The evidence is B2's 30/30** (native 50-case baseline; FINDINGS
S15/L25): a config-reset baseline with **no fault diagnosis**, reading only the agent-visible surface
plus the committed clean reference config (hidden reads are hard-blocked), recovers every case — so a
policy that understands nothing about the fault still recovers. *(Corrected 2026-09-23, STAGE4 4.0.3:
this paragraph previously cited the trusted `DegenerateAgent`'s **18/18** strict recovery
(`docs/audits/sweep_stage2gate_2026-09-15.md` §0.1) as the proof. That was wrong: the `DegenerateAgent`
reads `oracle_repair` from the case's **hidden** `verify.yaml` and submits it verbatim
(`agents/degenerate_agent.py`), so its recovery is true **by construction** — it verifies that the oracle
repair round-trips through verify_repair, and demonstrates nothing about whether a blind or
no-diagnosis policy succeeds. B2 is the result that supports the degeneracy claim.)* So on these
operators **strict recovery measures submission-format compliance + admissibility, not repair correctness**,
and cannot discriminate diagnosis quality (this generalizes the 2026-09-07 lr_warmup note in
DECISIONS). *Sweep-2 remedy:* operators with a genuinely **wide** admissible-repair space, where a
*wrong-but-admissible* value fails to recover (a continuous knob with a broad admissible band whose
sub-range alone restores health, or a multi-key repair where a plausible-but-wrong key leaves the
fault). Until then recovery is reported for completeness but is not a discrimination axis.

**L20 — Controls are under-powered: 3 unique healthy cases.** The gate has 3 control cases (one per
control-seed); per anchor arm that is 12 trials from 3 clusters, so the case-clustered control
false-positive CIs are enormous — off 0/12 over 3 cases **[0, 0.708]** (exact two-sided Clopper–Pearson over the 3 unique cases; rendered
`[0.000, 0.000]` before correction #6), numbers 0.500 **[0.000, 0.750]**, rule
0.167 **[0.000, 0.500]**, numbers−rule +0.336 **[0.000, 0.750]**. No control-arm contrast is
decidable and the control FPR is not a population rate. This extends L12/S3's under-powering from
Sweep 1. *Remedy:* **≥20 unique control cases per workload** before any false-positive claim
(detection specificity, false-intervention rate, or an anchor-arm FP contrast) is stated as
established rather than suggestive. *(§5.1, 2026-09-16: control FPR is now stratified by band position
and out-of-band controls are retained rather than discarded — L3(iii). That removes the LOW selection
bias but does NOT cure under-power: with 3 controls the strata are even smaller, so the ≥20 requirement
is unchanged and is the binding constraint on any control claim.)* *(§5.2 adopted 2026-09-17: measured on 20 native controls — visible 0/20 below-band, hidden 1/20 below-band; 5%/10% out-of-band. **Residual caveat:** these 20 are seed replicas of ONE configuration (seeds 50–69), so 0–2/20 out-of-band says the band is well calibrated FOR THIS CONFIGURATION — NOT specificity against benign configuration VARIANTS, a full-study item.)*

**L21 — The Stage-2 gate has SPLIT PROVENANCE across its two phases.** The agent phase ran on the
host (macOS-10.16 / py3.9, `in_container: false`) — acceptable because it is Anthropic API calls,
which are platform-independent and involve no local training. The verify/recovery phase ran in the
canonical container (Linux/amd64, threads pinned, `in_container: true`, image `trainmd:canonical`
`sha256:0354db57…`) after the verify thread-pin fix (DECISIONS 2026-09-15). Both are recorded
separately in `sweeps/stage2gate_manifest.yaml` (`agent_phase` / `verify_phase.provenance`). The
two phases having different provenance is intentional and disclosed; a reader must not assume a
single environment produced the whole gate.

**L22 — Detection on the Stage-2 operators proceeds by CONFIG LEGIBILITY, not metric reasoning.**
Each gate operator injects a single non-default config key, and G3 showed detection reasons from
that key (0/72 use the loss/accuracy inconsistency; every `metric_inflation` detection cites
`eval_subset_fraction`). So the gate's detection axis substantially measures "spot the anomalous
config knob given a reference band," not "reason about the metrics." This is **equal across all
three operators**, so it does not bias the G1 cross-operator contrast, but it limits what the gate
says about metric-*based* diagnosis. *Sweep-2 remedy:* include at least one operator whose fault is
**not** a single legible config key (a code-path or data-distribution fault), and pre-register the
config-legibility factor before leaning on cross-operator detection contrasts.

**L23 — Per-case cross-platform drift affects BOTH metrics and is an order of magnitude larger than
the mean-level equivalence L18 characterized.** Three regimes, measured (2026-09-16):

- **Native-vs-native (cross-microarch): robust.** Two CI runners, AMD EPYC 9V45 and EPYC 7763,
  produced **byte-identical** visible AND hidden metrics across all 1900 fields (max Δ 0.000e+00) —
  tighter even than L18's ~4e-4 (EPYC-vs-Xeon). This is the regime L18 measured.
- **Native-vs-emulated: BOTH metrics fragile.** Native EPYC vs emulated Rosetta (Apple-Silicon Docker),
  30 clean reference seeds: **visible** mean |Δ| 1.5e-3 (0.81σ), **max 5.16e-3 (2.80σ)**, 3/30 over 2σ;
  **hidden** mean |Δ| 2.3e-3 (1.08σ), **max 4.57e-3 (2.14σ)**, 6/30 over 2σ. Deterministic within a
  platform (two emulated runs byte-identical); the divergence is native-vs-emulated float, seed-dependent
  and chaotic (curves identical for ~8 epochs then diverge). The repo's own `RESEARCH_LOG:269` had already
  recorded a single **hidden** seed moving 0.0053 (2.6σ) macOS-vs-Linux — hidden is NOT robust across
  platforms. *(Earlier in this investigation "hidden is robust ~4e-4" was asserted; that was L18's
  cross-microarch figure over-generalized from seed 0's coincidentally tiny delta — CORRECTED here: both
  metrics are per-case platform-sensitive across native-vs-emulated.)*
- **Mean-level vs per-case.** L18's equivalence is on the MEAN (visible 0.28σ). **Detection is per-case**
  — the agent compares ONE case's visible metric to the band — so the operative figure is the per-case
  one (up to ~2.8σ), an order of magnitude larger.

*Consequence + fix.* A case built on one platform against a band computed on another is compared against
the wrong yardstick (the agent-facing visible metric may not match its band). So **every case and
reference artifact must be generated on native amd64** — now ENFORCED by the `harness.platform_guard`
canonical-platform guard (`build_case`, `reference_run` refuse under emulation; the CPU is stamped into
each hidden card / sweep manifest). *Not retroactive:* artifacts generated before the guard carry this
caveat. **Sweeps 1–2 and the Stage-2 gate ran on macOS x86_64 (metric AND band both macOS — L21, L124/
this entry), so they are INTERNALLY CONSISTENT and stand as run**; the hazard is a FUTURE mix of a native
band with a non-native case, which the guard now prevents. Evidence table: the full 30-seed
native-vs-emulated per-seed deltas (both metrics) are in `docs/audits/` / this investigation's record.

**L24 — The metric tier's "model untouched" guarantee rests on CHECKPOINT IDENTITY, not band position
(RESOLVED 2026-09-19).** The claim is "the model is untouched; only the REPORTED metric is wrong." The
exact, platform-independent verification of that claim is **checkpoint bitwise-identical to a clean run
at the same seed** — which `build_case` now trains-and-asserts (`torch.equal` on every model tensor) and
records (`clean_model_sha256`, `checkpoint_bitwise_identical_to_clean`), and which the validator
re-verifies (`C12_metric_model_untouched` re-hashes the shipped checkpoint's model). **Superseded proxy:**
the old guard required the hidden accuracy INSIDE `[tolerance_lower, mean+2σ]`. That was a NOISY proxy for
the same property and a selection bias in the "model untouched" direction: it rejected a *genuinely healthy*
run whose clean model happens to sit near a band edge — a property of the **seed and the CI runner's
microarch**, not of the mechanism. The clean model's hidden accuracy for a single seed was observed to span
**−2.17σ (below tol) to +2.90σ (above upper) across CI runners** (metric_inflation/mild/seed 46: 0.844355 →
0.853457, a 5.1σ cross-microarch spread — L23), so *no* seed set or tolerance can keep every metric case
in-band on every runner; band position is therefore not a valid gate. The hidden accuracy and its band
position are still RECORDED (`band_position_hidden`, `hidden_sigma_distance`) as provenance. Measurement that
motivated the fix: hidden accuracy equals the clean value to 6 decimals at every seed and `q` does not move
it — the fault is purely in the reported metric. (DECISIONS 2026-09-19.)


**L25 — Recovery uses a MEAN-of-hidden-seeds rule (disclosed definition change, 2026-09-17); the
baseline recovery match is a degenerate-axis result.** `recovered` iff the MEAN of the 3
hidden-seed accuracies ≥ `tolerance_lower` (was: every seed individually), every seed having run
(exit 0), plus — metric tier — the MEAN visible metric in-band. Rationale: "all 3 seeds ≥
mean−2σ" fails a genuinely correct repair ~7% of the time BY CONSTRUCTION (1 − 0.977³, one seed
past a one-sided 2σ band); this bit exactly once under the tighter native band (hidden_eval
seed 101 clean = 0.844317, 2.19σ below the mean, < tol 0.844655) and failed 18 oracle-round-trip
tests. The mean has σ/√3 spread, so it fails only when the model is genuinely degraded
(`compute_recovery_verdict` + `tests/test_recovery_rule.py`; frozen-sweep delta = 0). **Rejected
alternatives:** re-selecting hidden_eval seeds (test-set selection bias, the class §5.1/§5.2
removed) and decoupling the recovery tolerance from the detection band (one band, not two).
**Caveat on the baseline recovery numbers:** B2 recovers 30/30 — but recovery is DEGENERATE on
these operators (L19: any admissible repair reconstructs the clean run), so a config-reset
matching the oracle is expected, not evidence of repair intelligence (it is, instead, the evidence
*for* L19). B2's control-FPR is **0/20** (no config delta on a clean control) — **a one-sided 95%
ceiling of 0.139 over its 20 unique cases (exact two-sided [0, 0.168]), not a demonstrated zero**
(correction #6). B1's is 1/20 (the case_0039
two-sided-band false positive) — **corrected 2026-09-28 (correction #8): the B1 then defined (every epoch)
flags 16/20** on the controls rebuilt at the publishing commit dcda575 on AMD; 1/20 is the FINAL-EPOCH count.
So B2 (0/20) WAS far more specific than that B1; under the declared final-epoch B1 (1/20) the within-noise
reading below holds. FINDINGS baseline table, footnote §. B2 is observed lower, but 0/20 vs 1/20 is well within sampling noise
at n = 20, so neither "B2 dominates B1 on specificity" nor "a 0-FPR floor" is supported *(both
phrasings withdrawn 2026-09-23)*.

**B2's identification score conflates LOCALIZATION with TERMINOLOGY (2026-09-23, STAGE4 4.0.3).**
B2's output convention emits the changed key's **leaf name** as its fault class — so it *cannot* say
"leakage" when the injected key is `include_aux_feature`, let alone `opt_c`. Its identification
failures are therefore partly **built into the convention**, not a finding about capability. Reported
separately:
- **Localization — did it find the fault?** Yes, on every case of the native 50-case set: 30/30
  recovered with an admissible repair, which on these operators means patching exactly the injected
  key. On the neutral-key cases its submitted repair likewise targets the injected `opt_c` /
  `opt_c_level` (`scripts/baseline_report.py`; that script shows the submitted repair, recovery is
  verified by the known-answer gate).
- **Terminology — did its class string name the concept?** 18/30: it scores only where the key's own
  name happens to contain the concept token, and misses exactly `data_leakage` and `metric_inflation`
  (0/6 each), whose knobs do not name the concept; on the neutral-key cases its class string is
  `opt_c`, which cannot match.

So the LLM's identification advantage over B2 on those two operators is a **terminology** advantage
(it can produce the word "leakage"). That is **not by itself evidence of understanding** — mapping a
derived-column pattern or a too-good validation metric to the word "leakage" is available to pattern
recognition and general heuristics (cf. H8's competing explanations). A fair terminology comparison
needs B2 given a declared key→concept mapping (STAGE4 4.0.6, "B2+"). *Built 2026-09-23 — as an UPPER BOUND, not a baseline:* `b2plus` in `harness/baselines.py` is
**"config-diff with perfect knob semantics."** Its map (`harness/b2plus_map.yaml`, v2) is the ANSWER
KEY — exactly the knobs our operators inject, each mapped to that operator's own class (test-enforced)
— so on our operators its identification is perfect by construction and is **never** a baseline an LLM
is compared against to claim value. What it measures is informative only off the answer key: how often
it FALLS BACK to a bare leaf name on knobs not in the map (the benign-control knobs, future operators),
and its false positives on healthy and benign controls (`scripts/b2plus_report.py`).

**L26 — The second provider (GPT-5.6 Luna) has NO dated snapshot to pin; the alias IS the
snapshot.** Anthropic model ids are dated (e.g. `claude-haiku-4-5-20251001`), so a trial's model
is reproducible from the id alone. OpenAI publishes only the floating alias `gpt-5.6-luna` (no
`gpt-5.6-luna-YYYY-MM-DD` exists, verified 2026-09-19), so the alias can be silently repointed to a
newer build. Consequence: for the Luna arm, model provenance rests on the **API-reported model
string captured per trial** (`LLMResponse.raw["model"]` → `llm_transcript[*].api_model` in every
record; the adapter already records it) rather than on the requested id. This is an asymmetry with
the Anthropic arm — a Luna result is reproducible only against whatever build the alias pointed to
at run time. Mitigations: (i) the per-trial `api_model` is the ground-truth provenance and is
audited; (ii) re-pin to a dated snapshot the moment OpenAI publishes one (docs/DECISIONS.md
2026-09-19). Any drift in the aggregate `api_model` across a sweep is a provenance-split flag.

**L27 — The two providers are reached by DIFFERENT endpoints with different tool-call
encodings.** Anthropic uses the Messages API (`tool_use`/`tool_result` content blocks);
OpenAI GPT-5.6 Luna uses the Responses API (`/v1/responses`, `function_call`/
`function_call_output` items paired by `call_id`) — forced because Luna rejects function
tools with a non-`none` `reasoning_effort` on chat/completions (keeping reasoning on required
the Responses endpoint; DECISIONS 2026-09-19). What is held IDENTICAL across providers is the
**contract the model sees**: the same tool JSON schemas, the same prompt TEXT byte-for-byte,
and the same ROLE and POSITION (the instruction is the first user-role message; never the
system/`instructions` field — L13). What is NOT identical is the **transport**: request/response
shape, tool-call serialization, and stop/usage encodings differ, and Luna's reasoning tokens are
hidden and billed as output (surfaced per call in `raw["reasoning_tokens"]`) while Haiku's are
not a separate category. A residual endpoint effect (e.g. serialization nudging tool-call or
folding behaviour) cannot be fully excluded; the pure translation functions are unit-tested to
preserve schema/text/role/position (`tests/test_openai_client.py`), which bounds — but does not
erase — the concern. Also: reasoning models do not accept `temperature`, so the Luna arm sends
none (recorded `null`) while the Haiku arm runs at 1.0 — a small disclosed sampling asymmetry.
**Reasoning-token cost asymmetry (measured):** on the 2026-09-19 smoke, **79% of Luna's billed
output was reasoning tokens (2,368 / 3,015)** — hidden tokens the model never emits as text but
that count as (billed) output and are surfaced per call in `raw["reasoning_tokens"]`. Anthropic
does not report a separate reasoning-token category, so **per-trial cost comparisons between the
providers are not like-for-like at the token level**: Luna's output-token count (and thus its
output cost) is dominated by reasoning volume that has no counterpart in Haiku's accounting. Cost
figures per provider are reported and compared with this caveat, not as a token-for-token ratio.
**L28 — The cross-provider comparison is n = 2 models and cannot identify what drives the
difference.** Sweep 3 establishes that reference-context dependence is model-specific (Haiku ~90 pts
from the band, Luna ~17 — F14/S16), but with **two models** the CAUSE is unidentifiable: capability,
**hidden reasoning tokens** (Luna reasons by default and 79% of its billed output was reasoning on
the smoke — L27; Haiku has no such budget — an UNCONTROLLED difference sitting under every
cross-provider number), training data/recency, and endpoint/transport (L27) are all confounded with
"provider." No causal attribution is made. Relatedly, **Luna's two anchored H8 arms are INCONCLUSIVE
at this n** (Δ −0.07 / −0.12, CIs crossing −0.15; power note: 6 cases/arm, half-width ≈0.15–0.25):
the modest real gap on Luna-rule is measured but neither confirmed-equivalent nor refuted. A
controlled cross-model design (matched reasoning budget, more models) is required before any
"models differ because X" claim.

**L29 — Six cells are missing and they are concentrated in ONE condition; the crash class is fixed
only going forward (the fix was built 2026-09-23 — see the correction at the end of this entry).** The agent phase completed 978/984 cells; the **6 unrun cells are all neutral ×
Luna × static**, lost to a `submit()`-without-`evidence_refs` harness crash (≈6% first-attempt rate
on Luna static, ~80% recovered by retry — F15). Because the loss is entirely inside the
neutral/Luna/static corner, it is **not missing-at-random**: it coincides with the exact cell type
whose H8 rows are already inconclusive, so it cannot be separated from that structural pattern and
mildly under-powers that corner further. The fix (the submit tool returning a tool error the agent
can recover from, instead of raising) landed after this sweep and therefore **applies only from the
next sweep** — these 6 cells stay lost in the frozen h8_xprovider record.
*Correction (2026-09-23):* until 2026-09-23 this entry, F15 and the STAGE4 plan described that fix
as landed; it had **not** been built — `submit()` still required `evidence_refs` and raised. **What is
built now** (STAGE4 4.0.6; DECISIONS 2026-09-23): a submit is ALWAYS ACCEPTED. A missing or malformed
required field is stored EMPTY (`diagnosis` → `{}`, `evidence_refs` → `[]`; a missing `detected` /
`operator_class` stays absent), and the axes are scored independently — no evidence scores evidence
F1 = 0 while a correct diagnosis keeps its detection and identification credit; an empty `detected`
scores detection incorrect; an empty class scores identification incorrect. Unknown extra arguments
are ignored. The tool result is identical in every case (never an error to retry), and a malformed
payload is handled the same way by the ReAct and static agents, so one slip costs both the same. Each
trial records `compliance: {missing_fields, ignored_fields}`, reported separately from diagnosis.
Proven by `tests/test_missing_tool_fields.py` (incl.
`tests/test_missing_tool_fields.py::test_react_and_static_treat_the_same_slip_identically`). The
frozen sweeps were run before this and are not re-scored.

**L30 — The case-clustered percentile bootstrap understates uncertainty at 1–2 events (found
2026-09-23).** Correction #6 fixed the extreme case (0 events ⇒ `[0, 0]`), but the same false-precision
class persists just above it: with one or two events the bootstrap has too few distinct resampled
values to reach its true tail. Example — one FP case out of 19: bootstrap interval `[0, 0.158]`, exact
Clopper–Pearson `[0.001, 0.260]`. At case level the Sweep-3 control FPRs are 1/20 (numbers, off; exact
[0.001, 0.249] vs bootstrap [0, 0.075]) and 3/20 (rule; exact [0.032, 0.379] vs bootstrap [0, 0.225]).
Every such row with 1–2 events is flagged **‡** in the generated tables ("bootstrap interval unreliable
at this count") and should be read as indicative only; narrative precision statements cite the exact
case-level intervals. *Remedy (STAGE4, before the paper):* move the control-FP table to exact
Clopper–Pearson on case-level counts for every row — one method throughout — disclosed as its own change.
**L31 — Released cases are BURNED as an evaluation set, by construction (2026-09-23).** *(2026-09-25: a
committed sweep PLAN also reveals control status by inference — controls are scheduled static-only, so a
case ID with no ReAct cells is a control; accepted and left as is, the same position as below.)* A release of
scored records necessarily discloses per-case ground truth: each trial's `detection_correct` and
`identification_correct` reveal whether its case is faulty and which fault class it holds — and every
release since §0.3 also carries the operator's `accepted_classes` inside `scores.identification`,
deliberately, so a reviewer can re-derive identification scores (it is per-operator and public in
operator source). Every case
in `results_release/` (sweep1, stage2gate, h8_xprovider) is therefore spent as an evaluation item — the
standard position for a benchmark that publishes scored results — and must not be reused as held-out
material. Consequently `hidden_sigma_distance` and the hidden band label add **no protection-relevant
information** beyond the scores themselves. The rule "never ship hidden-derived fields" protects
**UNRELEASED** cases — the live agent wall during trials, and any held-out evaluation set — not released
ones. **What each release contains is recorded in its generated `FIELD_INVENTORY.json`** (every key
path, with file counts), not described here by intent. Per that inventory, per-case metadata holds only
the VISIBLE band label, but the h8 release's per-trial `scores` hold `band_position_hidden` as well
(954 of 1021 trial files) — trial scores are exported whole. The public report does not render the
hidden-band stratification (it reads band labels only from per-case metadata) — a **consistency
choice, not a protection**; that table lives in the internal-only report (`sweep_<name>_internal.md`).
*Correction (2026-09-23):* this entry previously said the h8 release "ships only the VISIBLE band
label"; the inventory showed otherwise (DECISIONS 2026-09-23). *Remedy / rule going forward:* the fresh frozen evaluation
set (STAGE4 Part 3) is never released until its results are final.

**L32 — H8's Luna ReAct trials ran with Luna's reasoning DISCARDED between tool calls (found
2026-09-24).** OpenAI's function-calling guide: "for reasoning models … any reasoning items returned in
model responses with tool calls must also be passed back with tool call outputs"; the reasoning guide
"highly recommend[s]" it so the model can "continue its reasoning process". The OpenAI adapter rebuilt
each request from the harness's internal history (text + function calls) and ignored the `reasoning`
output items, with no `previous_response_id` — so every H8 Luna ReAct call after the first started
without the reasoning behind its previous tool call. The API accepted this silently. **Scope:** Luna
ReAct only. Luna static is unaffected (one call); Anthropic trials are unaffected (Haiku 4.5 ran without
thinking, so there was nothing to drop); Sweep 1 and the Stage 2 gate were Haiku-only. **Consequences:**
(1) the H8 ReAct − static contrast by provider — Anthropic **+0.057 [0.023, 0.094]**, OpenAI **−0.051
[−0.085, −0.015]** evidence F1 under v2.1; **+0.064 [0.028, 0.104]** and **−0.035 [−0.069, 0.001]** under
v2.2 (correction #7; `docs/audits/sweep_h8_xprovider_generated.md`) — may be partly produced by
this handicap: it degrades exactly the cell that reversed. It cannot be separated with H8's data (no
condition with reasoning preserved), so the reversal is **not** interpreted as a model difference in tool
use; (2) the direction is **conservative for the headline**: Luna ReAct was handicapped, not helped, and
H8's key-renaming contrast is computed within cells that share the handicap; (3) **Part 1's Luna ReAct is
not comparable with H8's** Luna ReAct. **Fixed before Part 1:** the adapter requests stateless responses
(`store: false`, encrypted reasoning included) and replays every output item — reasoning included —
verbatim; the Anthropic path passes thinking blocks back unchanged (the same class of bug, which would
have silently disabled thinking on Sonnet 5 / Opus 5.5). Proven by
`tests/test_reasoning_preservation.py::test_openai_react_replays_reasoning_items_and_is_stateless` and
`tests/test_reasoning_preservation.py::test_react_passes_thinking_block_back_unchanged`; checked live in
every sweep by `reasoning_check` (the run stops if prior reasoning is not replayed). **MEASURED (Stage 4 Part 1,
2026-09-26; FINDINGS F20):** an exploratory arm re-created H8's condition (Luna ReAct, the 36 leakage cases
× `off`, reasoning pass-back OFF; 72 cells, never pooled) beside the fixed one
(`tests/test_part1_planner.py::test_exploratory_no_passback_cells`). Pass-back ON − OFF: detection
**+0.153 [0.042, 0.264]**, identification +0.111 [−0.014, 0.236], evidence F1 **+0.156 [0.053, 0.257]**.
So H8's Luna ReAct ran about 15 points below its capability on detection and evidence — the direction
stated above (conservative for the headline) is now a measured size. The limitation is closed for Part 1
onward; H8's Luna ReAct numbers stand as published, with this handicap attached.

**L33 — The scorer validation (F16) rests on ONE annotator and a LEAKAGE-ONLY sample.** The blind audit
(Stage 4.0.5) covered 60 H8 trials: descriptive and neutral data leakage plus healthy controls. It
validates the scorer on that fault type only — not on lr, label-corruption, metric-inflation or
shape-mismatch faults, nor on the benign-configuration controls — and with a single annotator there is
no human–human agreement to calibrate the human–scorer figures against. *Remedy (STAGE4_PLAN Part 1):*
a post-run second audit (~30 items) stratified across the un-audited operators, and optionally a second
annotator on a 20-item overlap.

**L34 — H8's recovery verdicts were verified under emulation and rest on ONE shared 3-seed number
(2026-09-25; native value MEASURED 2026-09-26).** H8's verify phase retrained on a Mac inside the
container (emulated amd64), not natively. Every exact repair reruns the clean configuration on the same
hidden seeds (100–102), so all 644 H8 recovered verdicts (36 cases) share one 3-seed result; the 7
not-recovered verdicts sit far below the tolerance. **Emulated (H8):** 0.849919 / 0.847708 / 0.851393 →
mean margin **+0.0050** over `tolerance_lower` 0.844655. **Native (AMD EPYC 7763, CI run 36201148910 —
the memoized verification dry run, spot-check 20/20 identical):** 0.847560 / 0.844317 / 0.847265 → mean
margin **+0.0017** (seed 101 alone falls below the tolerance; the pre-registered mean rule passes).
Emulation raised this 3-seed mean by **0.0033** — about 1.9× the SD the Intel-vs-AMD proxy predicted
(≈ 0.0017), so the pre-run "≈ 3.0 SD / ≈ 0.1%" estimate understated emulation drift. **No H8 verdict
changes natively:** all 8 exact-restore configurations (descriptive and neutral keys, every strength)
give that same native result and recover; the 3 failing configurations stay far below (native −0.093 /
−0.097 / −0.330 vs emulated −0.088 / −0.097 / −0.333). H8's records are NOT rewritten (it is a published
release); these values are read from the native memo. The native clean margin is thin (+0.0017): a
partial repair that trains close to, but not exactly, the clean configuration can fall on either side
of the tolerance — Part 1 verifies natively (HYPOTHESES, pre-run addendum), so platform drift no longer
enters, but such near-threshold verdicts are reported as counted there (|margin| < 0.0055).

**L35 — Luna's function-call arguments were unconstrained and degenerated in a measurable share of Part 1
trials; end-to-end scoring under-states Luna (2026-09-26; found by the hand-read spot check; basis restated
2026-09-27).** The limitation rests on OBSERVED outputs, not on a missing flag: recomputed per trial from the
transcripts (`harness.provenance.completion_summary`, record schema 1.3), **90** OpenAI submit calls were
unparseable, every one ending at the output cap (76 static, 14 ReAct), against **0** for Haiku (whose 15 ReAct
invalid submissions are no-submit terminations, not malformed calls). The configuration sent is known from
the code at the recorded commit — the canonical open schema, no strict mode — since Part 1 records predate
the per-trial `tool_config` block. Luna's submit arguments sometimes (i) ran into whitespace until
`max_tokens` — **90** trials, every one truncated and unparseable, so an empty diagnosis — or (ii) contained a
punctuation-only key (`"},":`) that swallows later fields into `diagnosis` — **234** otherwise valid
submissions, of which **218** lost their top-level `evidence_refs` and **216** (faulty) their `repair_spec`
(`docs/audits/stage4_part1_followup.md` §1a). Everything is scored END-TO-END, so Luna's detection,
identification, evidence F1 and recovery are under-stated relative to its diagnoses. Salvaging the valid
prefix of the 90 truncated arguments (descriptive only, §1b) raises Luna static detection from 0.843–0.907
to 0.963–1.000 per arm. **Effect on the verdicts: none** — H9 remains CONFIRMING with the salvaged
detections included or the empty diagnoses excluded (the gaps widen; the pre-registered gaps are
conservative, F17/F23), and H10 is untested for Luna. Luna's evidence and recovery secondaries, and every
Luna − Haiku evidence/recovery contrast, carry this caveat. Remedy DECIDED for Part 2 (2026-09-27): strict
schemas on every OpenAI cell and GPT-5.6 Luna re-run, never reused from Part 1 (`docs/STAGE4_PLAN.md`;
`docs/PREREG_STAGE4_PART2_DRAFT.md`). The salvage parser is unit-tested (`tests/test_part1_followup.py`).
**Strict mode does not prevent runaway whitespace (added 2026-09-27, from the Part 2 pilot):** valid JSON allows
unlimited whitespace between tokens, so strict decoding still permits it. Pilot: **1 of 52** OpenAI trials (GPT-5.6
Luna, reasoning none, ReAct) emitted " \r" 4,037 times after a number, outside any string, until the 8,192-token
cap — an empty diagnosis. Strict mode removed the garbled-key failures and every static parse failure (OpenAI
static 40/40 parsed). **No protocol change:** end-to-end scoring stays primary, and validity (valid-submission
rate, per-trial completion status) is reported separately per condition.
**Measured over the full Part 2 run (added 2026-09-29; spot-check files #22, #23; descriptive):** the same
failure recurs under strict mode. A `submit` call opens with a well-formed, usually CORRECT diagnosis and 3–4
distinct evidence refs, then emits whitespace (91–98% of the argument string: spaces, tabs, `\r`, newlines)
until the 8,192-token cap. It is unparseable and scored as an empty diagnosis. Rate: **7 of 3,996** strict
trials (0.18%):
- GPT-5.6 Luna `none`: static 5/924, ReAct 0/108;
- GPT-5.6 Luna `medium`: static 1/924, ReAct 1/108;
- GPT-6 Luna and GPT-6 Sol: 0/924 each.

All 7 truncated prefixes begin `"detected":true`. Too rare to move a Part 2 number materially, and it
under-credits the affected conditions. End-to-end scoring stays primary
(`docs/audits/stage4_part2_followups.md` §5).

**L36 — metric_inflation identification is likely under-credited by the matcher; the second human audit
adjudicates (2026-09-26). RESOLVED 2026-09-28 by correction #9** (root_token_v3, derived from the mechanism,
label list approved by the author; Part 1 metric_inflation identification now **0.780** pooled end-to-end —
Haiku 0.722, Luna 0.838; `docs/audits/sweep_stage4_part1_generated.md`). The counts below are the
pre-correction snapshot that motivated the change (`docs/audits/stage4_part1_followup.md` is kept as that
snapshot and is not regenerated). *Original text:* Of **264** metric_inflation trials whose label was scored wrong, **199** name a
selected / subset / confidence-filtered evaluation — the operator's mechanism (e.g.
`confidence_selected_validation_subset` ×63) — Luna 178 of 185, Haiku 21 of 79
(`docs/audits/stage4_part1_followup.md` §2). The matcher is NOT changed after seeing these labels: the
post-run audit rates them blind; any fix will be derived from the operator's mechanism, then applied with a
disclosed rescore. Until then, metric_inflation identification (0.322 pooled end-to-end) is a lower bound,
and Luna's more so. Detection — and so H9 and H10 — does not depend on identification.

**L37 — metric_inflation's config key is descriptive, so part of its identification may be name-reading
(recorded 2026-09-28; author's note; no test or fix).** The injected key, `eval_subset_fraction`, names its
own mechanism — an evaluated subset — just as `include_aux_feature` hints at leakage. An agent can therefore
reach a correct metric_inflation label partly by reading the key's name rather than by diagnosing the
symptom. For leakage the neutral-key variant (`silent.data_leakage_neutral.v1`, H8) measures this; there is
**no neutral-key variant for metric_inflation**, so its identification (and the root_token_v3 credit for
"evaluation on a selected subset" labels) cannot separate diagnosis from name-reading.

**L38 — H12's "thinking off" condition runs at the model's DEFAULT effort, so H12 changes effort as well as thinking
(recorded 2026-09-28, after the lock, from the Stage A slice records; no fix).** The locked settings are
`thinking: disabled` for Sonnet 5 off and `effort: xhigh` for Sonnet 5 on; no effort is set for off, so it runs at
Sonnet 5's default, recorded in every off record's model block as `effort: model default (high)`. H12 therefore
compares thinking OFF at effort high with adaptive thinking at effort XHIGH — a within-model reasoning intervention
that moves two request settings, not one; the locked sentence "the pair differs only in the reasoning setting"
holds only if effort is read as part of the reasoning setting. The run is valid as registered and no verdict rule
changes; H12's result is reported with this qualifier.

**L39 — A detection-only estimand rewards a flag-everything policy; only the controls expose it (recorded
2026-09-29, after Part 2's verdicts; exploratory, no verdict change).** Part 2's pre-registered measure (and Part 1's
H9) is detection on FAULTY cases alone. A condition that says "incident" on every case scores ≈ 1.0 on it and, by the
headroom rule, makes its hypothesis untestable, or would look like a strong detector. GPT-5.6 Luna at reasoning
`none` does this: off-arm faulty detection 0.99 with false alarms on 18/20 healthy and 66/72 benign controls (J =
+0.08). The model itself flags the workload's DORMANT gated fault code paths (`docs/audits/stage4_part2_control_false_alarms.md`).
The healthy and benign controls are what reveal it. Reading any detection rate therefore requires the same
condition's control false-alarm rate beside it (Youden's J, or detection at matched false alarms). Future
pre-registrations should make that pairing part of the estimand. H11's UNTESTABLE verdict stands as computed. Its
descriptive per-mechanism contrasts (e.g. label_corruption −0.42) compare a discriminating condition with a
non-discriminating one and are not read as reasoning effects.

**L40 — Every workspace shows a CLOSED MENU of candidate faults: `train.py` carries every fault's gated code path
(recorded 2026-09-29; both workloads; no fix).** Each operator is a config key that switches on a code path the
workload implements, and that path is present, dormant, in EVERY case's workspace. Only the planted fault's key is
set. In workload 1, `train.py` / `datautil.py` hold the leakage column, label-noise, subset-accuracy and `input_dim`
paths. In the image workload, `train.py` holds the pixel tag, partner swap, step decay, confident subset, channel
count, dropout and clipping paths. An agent that reads the code therefore sees a short list of candidate faults.
Detection and identification partly measure "which visible path is active" rather than open-ended diagnosis, and
a control is a case where every path is dormant. The dormant paths are also what GPT-5.6 Luna at reasoning `none`
flags on controls (L39, `docs/audits/stage4_part2_control_false_alarms.md`). The static agent always has
`train.py` in its context, while ReAct must open it. The exploratory comparison beside this entry
(`docs/audits/stage4_part2_react_vs_static.md`) finds that opening `train.py` goes with ReAct detecting metric
inflation (Sonnet: 0.78 opened vs 0.00 not), but not with leakage (0.61–0.81 although every leakage trial opened
both files). Results are read as "diagnosis given a menu of gated paths", and cross-workload comparisons hold the
menu structure constant. A second STRUCTURAL limitation of the same kind is L43(2): the healthy controls'
`config.yaml` is a verbatim, commented copy, unlike every other case's.

**L41 — Scope of every claim (recorded 2026-09-30 after an external review; wording, no analysis change).**
1. **What the benchmark contains.** It consists of CONTROLLED, CONFIG-INDUCED incidents. Each fault is a planted
   configuration key that switches on a gated code path in a small training job, on two workloads (Adult MLP,
   Fashion-MNIST CNN). These are not arbitrary production failures: there are no infrastructure, data-pipeline,
   distributed or hardware faults. Results describe diagnosis of such planted incidents, given a closed menu of
   gated paths (L40), and do not transfer to production incident response without further evidence.
2. **Ceiling effects make this a controlled study, not a ranking challenge.** Several conditions are near ceiling
   on several mechanisms (the headroom rules exist for that reason; Part 2's H11 and H12 were UNTESTABLE). The
   design supports within-study contrasts between named conditions under a fixed protocol. It does NOT support a
   leaderboard or a ranking of models in general.
3. **"Mild / moderate / severe" are RELATIVE strengths within one fault family**, calibrated on development seeds
   (rule v2: mild clears its bar by ≥ 1σ on every seed). They are comparable within a family, and not across
   families or workloads. "Mild" means the weakest calibrated rung of that fault, not a subtle fault: every rung
   clears the margined symptom or degradation bar on every calibration seed.
4. **Stage B (Part 2 ReAct) claims are restricted to FAULTY cases.** Stage B ran no controls, so it has no
   false-alarm rate and no J. Its detection rates cannot be read as discrimination, and no Stage B statement is
   about specificity (`docs/audits/stage4_part2_react_vs_static.md`, `stage4_part2_followups.md`; L39). Part 3
   runs the controls under ReAct for this reason.

**L42 — Two workload-1 remnants are visible in Part 3's image cases (recorded 2026-10-01; harmless to the answers;
unchangeable now).** (1) The image `train.py` docstring, in every image workspace, begins "Implements the SageMaker
training container contract (harness_spec §2), like the tabular workload". This names the other workload and a
design document, but no fault, key or metric. The cases are certified with this file, so it is case data and cannot
be edited without rebuilding and re-certifying all 230. (2) The STATIC agent's context for an image case contains an
empty section `### datautil.py` reading "(unavailable: ARTIFACT_NOT_FOUND)", because the static assembly always asks
for workload 1's `datautil.py`. It is left in place because Part 3's static sweep started on that code and its inputs
must stay byte-identical across the run (DECISIONS 2026-10-01; `tests/test_static_inputs_image.py`). It names a file,
not a fault, and is identical on every image case and condition. The ReAct-side remnant, a fixed tool example naming
workload 1's metric, WAS fixed before any ReAct trial (`tests/test_agent_visible_text_image.py`).


**L43 — Every agent-visible `config.yaml` carries a `reference:` block, and only the HEALTHY controls' copy keeps the
source file's comments (recorded 2026-10-03 from the Part 3 spot check; read-only audit; cases certified, no
change).**
1. **The off arm is reference-free.** All 430 workspaces (200 workload 1, 230 image) have `reference: {num_seeds:
   30, seeds: [200 … 229]}` in `config.yaml` and `config.resolved.yaml`. No block holds a mean, SD or interval, and
   no workspace config, code or log quotes the band's mean or SD (a run's own logged accuracy equals the mean to 4
   decimals in some logs; that is the run's value, not the band). The agent's tools resolve every path inside the
   workspace (`INVALID_PATH` otherwise), so the files the comments name (`reference/stats.yaml`, `docs/`) cannot be
   opened.
2. **The comments mark the healthy controls.** `build_case` copies the workload source into the workspace; every
   operator, benign controls included, then rewrites `config.yaml` through the YAML writer, which drops comments and
   turns `[a, b]` lists into block lists. A healthy control mutates nothing, so its `config.yaml` stays a VERBATIM
   copy, comments and flow lists included. Result: the 40 healthy controls (`control.healthy.v1` 20/20,
   `control.healthy_image.v1` 20/20) are exactly the 40 commented configs; no faulty case or benign control has one.
   - Workload 1's comments name a "mean-2σ band", a hidden "tolerance / hidden mean / hidden std", "the W4 wall",
     "operator-id segment", a 2026-09-15 leak regression and the development seeds 0–29 (no values). The image
     comments name the reference seed set, native AMD EPYC, CI, and "the visible metric the agent sees each epoch".
   - It is a CROSS-CASE tell: within one trial the agent sees one config and has no comparison. It is not used
     detectably. Healthy controls do not get fewer false alarms than benign ones (Part 1 8/120 vs 14/432; Part 2
     47/360 vs 166/1296; Part 3 static 32/240 vs 109/1008; ReAct 9/159 vs 48/668). Only 2 submissions in Parts 1–3
     cite the comment text (Part 1, healthy, `rule` arm: "a DEVELOPMENT seed per config comments"), and both are
     false alarms.
   - Consequences: the healthy-vs-benign contrast differs in comments as well as in "a change was made". Anyone with
     the case files, or a model trained on them, could separate healthy controls by formatting.
   - **A STRUCTURAL limitation, beside L40's visible fault menu.** Like the gated code paths, it is a property of how
     cases are built, not of any one case, and it is present in every certified case set (both workloads).
   - **Recommendation for future builds:** write EVERY case's `config.yaml` identically: the same writer for faulty
     cases, benign controls and healthy controls, with comments stripped for all and one list style. A build-time
     check should then confirm that no workspace config formatting differs by case type.
3. **The seed list causes false alarms.** The agent sees its run's own seed in `config.resolved.yaml` (development /
   case seeds, disjoint from 200–229 by design, L3) beside the listed reference seeds, and some agents report the
   mismatch as the fault. Submissions citing the reference seed set (the seed list, 200–229, `num_seeds`, "30 seeds";
   the stats prompt's "Reference runs (n=30)" excluded): Part 1 25/3,101, Part 2 static 12/5,544, Part 2 ReAct
   0/427, Part 3 static 23/4,271, Part 3 ReAct 2/1,827. Of these, 13 are control false alarms (Part 1 9/22, Part 2
   2/213, Part 3 static 2/141, ReAct 0/57); 10 are Haiku (static), 3 GPT-5.6 Luna (static).
   - In 6 of the 13 the seed mismatch is the ONLY reason given, so the block caused them: Part 1 case_0109,
     case_0119, case_0139, case_0199 (all `off`); Part 3 static case_0345 (`stats`), case_0389 (`off`).
   - In the other 7 the mismatch is cited beside a claimed band deviation (`rule` / `stats`).
   - On faulty cases a seed citation rarely displaces the detection (detected 40/42).
   - *(Added 2026-12-20.)* These counts were made by hand and the phrase list was not recorded; the written rule
     applied by a script gives 24 / 5 / 0 / 20 / 0, and the scripted scan is in L47.
4. **A related wording remnant (L42 family).** The image `train.py` docstring says "clean pipeline only" although
   the file holds every gated fault path (L40); one Part 3 ReAct submission cites it as evidence that `corner_tag`
   should be off. Identical in every image case, so not a label tell.

Effect on results: the seed-caused false alarms are ordinary counted false alarms (they lower J where they fall);
Part 3 has 2 (Haiku static) of its 141 static control false alarms. No verdict is recomputed or changed. Counts
come from a local read-only scan of the deduplicated, non-exploratory, non-pilot records of `stage4_part1`,
`stage4_part2`, `stage4_part2_react`, `stage4_part3_static` and `stage4_part3_react` (submission rationale only).

**L44 — Evidence F1 is a CONSERVATIVE score: across the blind audits, the scorer under-credits valid evidence more
often than a human, and its over-credits are all wrong-conclusion items (recorded 2026-10-03; scorer frozen; no
verdict uses evidence).**
1. **Under-credits (scorer F1 < 0.5 where the annotator judged the evidence sufficient):**

   | audit | items | status under the frozen scorer (evidence v2.3) |
   |---|---|---|
   | H8 (F16) | A33: key + the consuming `train.py` branch + `datautil.py::_derived_column` | fixed by v2.2 (code-path sets; F1 0.33 → 0.57) |
   | Part 1 | A01, A21, A29 (shape mismatch: key + crash-log lines + code) | A29 fixed by v2.3 (crash-output sets); A01, A21 still F1 0.4 |
   | Part 2 (F27) | A30: key + a 42-line `train.py` span + a metric window to "epoch 1925" | F1 0.33 |
   | Part 3 (F27) | A02, A05 (below) | F1 0.40 each |

   Six items remain under-credited under the frozen scorer: Part 1 A01, A21; Part 2 A30; Part 3 A02, A05.
2. **The reverse never happens on a correct diagnosis.** Every disagreement in the other direction is the
   cited-evidence vs reasoning difference: the scorer credits references that are right while the conclusion is
   wrong (H8 A15, A55; Part 1 A19, A22; Part 2 A14; Part 3 A14, A29). Part 3 A17 (noticed but dismissed) goes the
   other way: the annotator credits the location and the scorer does not. So on correctly diagnosed items,
   evidence F1 is a lower bound on what a human would credit. On wrongly diagnosed items it can credit references
   a human would not count.
3. **Why, read-only (Part 3).**
   - **A02** (Haiku 4.5, ReAct, stats, channel mismatch, label `mismatched_input_channels`; F1 0.40, P 1/3,
     R 1/2). It cited:
     - `net.in_ch`: matched;
     - `stdout.log` lines 8–10: three PyTorch-internal traceback frames inside the crash block. Against the block
       (lines 2–37) the overlap is 3/36, under the 0.5 rule; they are not the exception line (37) or a workload-file
       frame (4–6, 13–15);
     - `train.py` 77–79: `to_tensor`, whose `.unsqueeze(1)` makes the input ONE channel. This is the data side of
       the mismatch, a valid mechanistic reference that no image evidence set contains. The code-path set is the
       `in_ch` read (193–194); the call-site frames are lines 72 and 210.

     **Partly a valid path the specs miss** (the input-shaping code), plus an imprecise log citation.
   - **A05** (GPT-5.6 Luna medium, static, off, decay unit, label `step_decay_learning_rate_collapse`; F1 0.40,
     2 matched). It cited:
     - `sched.interval_unit` and `sched.decay_every`: matched; it omitted `decay_gamma`;
     - `train.py` 101–109: in that workspace, `_swap_partner_labels` (the label-flip code). The intended function
       is `_lr_now` (126–133), which IS in the code-path set, so this is a line-count error, not a missing path;
     - an `lr` window to "epoch 72026": the run has 8 epochs and 1,256 steps, so it is outside the containment
       window [0, 7];
     - a window on series "train_loss,val_top1": not a series.

     **Not a missing path**: the right components, cited with wrong coordinates. The annotator judged the
     substance, and the scorer matched the coordinates.
   - **The common thread:** span references must overlap the accepted span by ≥ 0.5 and be at most 3× its width.
     The static agent sees `train.py` and the log WITHOUT line numbers (`read_code` returns bare lines), so its
     spans are counted by the model and land a few lines off. Part 1 A01 (223–227 against 222) and A21 (log
     line 6 against 4–6; code cited as `line_range` rather than `code_span`) are the same shape. Static agents see
     code without line numbers, so their line citations are self-counted and often a few lines off: part of the
     under-credit is the protocol, not the agent.
4. **Consequence.** Evidence F1 is reported as a conservative, coordinate-strict lower bound for correctly
   diagnosed items. No pre-registered verdict uses evidence. The scorer stays frozen (evidence v2.3), and no evidence set is widened after the fact. A future scorer could
   admit the input-shaping span for channel faults, and a future static agent could show line numbers; either
   change would need its own pre-declared rescore.

**L45 — The registered bootstrap resamples the two naming variants of one (mechanism, strength, seed) as separate cases (recorded 2026-12-20;
exploratory follow-up; no verdict changes).**
1. **What.** Data leakage and metric inflation each have a descriptive-key and a neutral-key variant. For one
   (strength, seed) the two variants share the mechanism, the strength and the seed and differ in key names; their
   recorded metrics are identical in 30 of 36 Part 3 pairs. The 6 pairs of seed 43 differ: in each, the two variants
   were built on different AMD models (EPYC 7763 and EPYC 9V74), and image training at seed 43 is not identical
   across these two models (at seeds 42 and 45 it is; L46). Every registered bootstrap resamples case ids within a
   mechanism, so the two variants are drawn as if independent. This holds for the nine Part 3
   tests and also for the tabular leakage variants in Parts 1 and 2 (`prereg_part1`, `prereg_part2` resample case
   ids the same way).
2. **How large, for Part 3.** `docs/audits/stage4_part3_variant_sensitivity.md` (EXPLORATORY, post hoc) repeats the
   nine Part 3 tests with faulty cases resampled by cluster (mechanism, strength, seed) and everything else as
   registered, and reports both intervals, their width ratio and an exploratory Holm over the new p-values. The
   tabular Parts 1 and 2 are not re-analysed.
3. **Not addressed.** The same seeds are reused across fault types (each mechanism is built on seeds 42–47 at each
   strength), so cases of different mechanisms are not seed-independent; no analysis resamples across that reuse. *(Added
   2026-12-21.)* `docs/audits/stage4_part3_seed_leaveout.md` (EXPLORATORY, post hoc; `make verify-part3-seed-leaveout`)
   repeats H13a and H13b six times, each time leaving out every faulty case built on one training seed (42–47; 90 and
   60 faulty cases left, all 104 controls kept): the gain in J ranges from 0.416 to 0.441 (H13a; registered 0.429) and
   from 0.183 to 0.250 (H13b; registered 0.208), no interval reaches 0 and the registered clause holds in every run.
   It does not resample across the seed reuse and gives no verdict.

**L46 — Image training at seed 43 is not identical on AMD EPYC 7763 and EPYC 9V74; the 2026-09-30 image
certification relied on agreement shown on the tabular workload only. Repair verification shows no CPU dependence in
the stored data (recorded 2026-12-20; read-only check; no case, stored result or verdict changes).**
1. **What differs.** Of the 36 Part 3 naming-variant pairs (leakage, metric inflation; 3 strengths × 6 seeds), 18
   were built on the same CPU model and all 18 are identical. 18 were built across an EPYC 7763 and an EPYC 9V74:
   12 are identical (seeds 42 and 45), 6 differ (all seed 43, both mechanisms, all three strengths). Within seed 43
   the final checkpoint depends only on the build CPU model (same model → identical checkpoint). Visible accuracy
   differs by up to 0.0034 and the recorded σ distances by up to 0.39 (visible) and 0.79 (hidden). All 230 image cases
   come from one certify run (CI 36642567310) and were built once; each seed-43 case's visible files agree with its
   own recorded values, and every label is computed from the case's own build, so no recorded answer is affected.
2. **The certification basis.** DECISIONS 2026-09-30 accepted the image cases built on EPYC 7763, 9V74 and 9V45 as
   "AMD models with recorded agreement". That agreement (DECISIONS 2026-09-25, HYPOTHESES) was shown by certify runs
   on the TABULAR workload (152 margin-table rows). For the image workload it does not hold at seed 43. Only the
   variant pairs allow a cross-model comparison of builds; whether other image cases would build differently on
   another AMD model is not known.
3. **Repair verification (all image cases, Part 3).** Verification retrains each repaired configuration on the
   hidden seeds 100–102, never on the build seed, and the per-seed results are memoized by a content key. The Part 3
   sweeps have 4,023 recovery files: 1,009 repairs rejected before training and 3,014 verified, over 23 distinct
   memo keys. The static sweep's verifications were computed on an EPYC 7763 (2,362 files), the ReAct sweep's on an
   EPYC 9V74 (652). 19 keys were verified on both models, and their stored per-seed results (hidden and visible
   metric, seeds 100–102) are identical, so 0 of the 3,007 scored trials on those keys would change verdict under
   the other model's results. 4 keys (7 ReAct trials) were verified on the 9V74 only; the stored data cannot test
   them. One of these (2 trials, not recovered) lies 0.0022 below the tolerance, the closest margin of any verified
   configuration.
4. **Not addressed.** No case was rebuilt and no verification was re-run; whether image training at other seeds
   differs between the AMD models is unknown beyond the variant pairs.

**L47 — Agent-visible labels differ by case type: run seed, case number, build-order time stamps (tabular),
`config.yaml` formatting, the neutral variants' workload name and a `__pycache__` file (recorded 2026-12-20; read-only
audit and answer scan, `docs/audits/stage4_case_labels.md` from `scripts/case_labels.py`; no case rebuilt, no trial
re-run, no verdict changes).**
1. **The labels** (both workloads unless stated; counts are of the 200 tabular / 230 image cases):
   - *Run seed*, in the first log line (`Training seed=N`) and `config.resolved.yaml` (`seed: N`): faulty 42–47,
     untouched healthy runs 50–69, legitimate edits 70–157 (image 70–169). Separates faulty cases from controls and
     healthy runs from all others in 200/200 and 230/230 cases.
   - *Case number*, in the instruction (`Case ID: case_NNNN`) and in a crash traceback's file path: assigned in design
     order (tabular faulty 0001–0108, healthy 0109–0128, edits 0129–0200; image faulty 0201–0326, healthy 0327–0346,
     edits 0347–0430). Same separation, 200/200 and 230/230.
   - *Log time stamps*, on every log line: the tabular cases were built in design order, so one time threshold
     separates faulty cases from controls and one window the healthy runs (200/200 each). The image cases were built
     in parallel shards and their time stamps do not separate the groups (best 176/230 and 79/230).
   - *`config.yaml` formatting* (comments, blank lines, `[a, b]` lists): the healthy runs keep the source file's
     formatting, every other case is rewritten by the YAML writer (L43 item 2): 200/200 and 230/230.
   - *Workload name*, in the instruction: `tabular_adult_neutral` / `image_fmnist_neutral` for the neutral-name fault
     variants only (18/18 tabular, 36/36 image; no control).
   - *`__pycache__/datautil.cpython-311.pyc`* in the tabular workspace of the data-leakage (both variants) and
     label-corruption cases (54/108 faulty, 0/92 controls), shown by the list-files tool: every tabular tool-use trial
     on those fault types listed it (648 trials in the first experiment, 216 in the second). Tabular tool use had no
     controls, so there it separates three fault types from the other two. None in the image workspaces.
   - Checked with no label found: `config.resolved.yaml` formatting, the other list-files entries, every other
     public-card value, `datautil.py`, `train.py` outside the neutral variants' renamed keys, the first log line's
     template and the `metrics.jsonl` field names.
2. **Why they matter little within a trial, and what was not tested.** One trial shows one case, so none of these
   is a pattern the agent can see; the instruction says nothing about seeds, case numbers or time stamps. The
   exception is the workload name: "neutral" carries a meaning on its own, and some answers use it (item 3). Whether a
   model trained on, or holding, several case files could use them was not tested; nor was any agent run on cases
   with the labels removed.
3. **The answers (exploratory scan of every trial the paper's Table 2 counts; rules in the report).** Answers
   (rationale, fault name, repair) that mention the run's own seed or change it: **52** (33 name the value, 19 change
   the seed); all 52 give the seed as a reason for the verdict (read one by one). By experiment: Study 1 first
   experiment 25 (Haiku static 24: faulty 14, control 10; Luna static 1 control), second experiment 3 (Luna static,
   controls), Study 2 24 (Haiku static: faulty 21, control 3); none in tool use. 17 of the 52 are on controls, 16 of
   them false alarms. 46 of the 52 also cite the reference seed set, the pattern L43 item 3 counts. Answers that
   mention a case number: **0**; a log time stamp or date: **0**; `__pycache__`: **0**. Answers that mention the
   neutral variants' workload name (`_neutral`, added 2026-12-20): **7**, all Claude Haiku 4.5 on neutral-name
   faulty cases with the fault reported (Study 1 first experiment, tool use 1; Study 2 static 1, tool use 5); all 7
   give it as a reason, reading "neutral" as "no corruption should be applied", so unlike the other labels this one
   acts within a single trial. In the model's text outside the answer, where kept, the same patterns match 1,337
   records for the seed, 30 for a case number (mostly "the training run for case_00NN"), 20 for time (mostly quoted
   log lines) and 52 for `_neutral`; these were not read for reasons.
   - L43 item 3's rule, re-applied as written by the new script, gives 24 / 5 / 0 / 20 / 0 against L43's printed
     25 / 12 / 0 / 23 / 2 (same denominators). L43's phrase list was not recorded; L43 is left as it is.
   - *(Added 2026-12-20.)* Without the 36 neutral-name image cases (exploratory, post hoc;
     `docs/audits/stage4_part3_descriptive_names_sensitivity.md`), 8 of the 9 pre-specified Study 2 tests are still
     rejected by Holm and both H13 clauses still hold, but H17 is not: ΔJ 0.125 [−0.056, 0.306], p 0.1919, against
     the registered 0.194 [0.083, 0.306], p 0.0011, so the H17 result depends on the neutral-name cases.
4. **Recommendation for future builds.** Seeds, case numbers, time stamps and file formatting should not depend on
   the type of case: draw seeds from one pool and case numbers in a shuffled order, build in shuffled order or
   normalise the log clock, write every `config.yaml` with one writer, give variants the workload's own name, and
   remove build by-products (`__pycache__`) from the workspace. A build-time check should confirm that no
   agent-visible field other than the planted change and the training result differs by case type.
