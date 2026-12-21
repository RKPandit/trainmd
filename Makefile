.PHONY: verify-part3-verdicts verify-part3-sensitivity verify-part3-variant-sensitivity verify-part2-false-alarm-recount verify-part3-names-sensitivity verify-part3-seed-leaveout paper-exhibits paper-exhibits-check docker-verify-native docker-verify-export docker-qualify-benign docker-b2plus-report data reference build-case verify-repair run-agent smoke score verify validate validate-all clean test \
	image image-digest docker-data docker-reference docker-build-case docker-validate-all \
	docker-gate-known-answer docker-audit-index docker-test docker-sweep docker-shell \
	docker-build-all-cases docker-case-margins \
	certify restore-cases restore-image-cases sweep-run sweep-verify sweep-report doctor

WORKLOAD ?= tabular_adult
WORKLOAD_DIR := workloads/$(WORKLOAD)

# train.py refuses to run unless every BLAS/OpenMP pool is pinned to 1 (a
# determinism guard — see docs/DECISIONS.md). The container sets these via ENV;
# host targets that train must set them too. Prefix training recipes with this.
THREAD_CAPS := OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

# ---------------------------------------------------------------------------
# Targets — all commands run through `uv run` so they use the locked
# environment regardless of which shell is active.
# ---------------------------------------------------------------------------

data:
	uv run python $(WORKLOAD_DIR)/data_prep.py --workload-dir $(WORKLOAD_DIR)

reference: data
	$(THREAD_CAPS) uv run python -m harness.reference_run --workload-dir $(WORKLOAD_DIR)

OPERATOR ?= silent.lr_warmup.v1
STRENGTH ?= moderate
SEED ?= 42

build-case: data
	$(THREAD_CAPS) uv run python -m harness.build_case \
		--workload $(WORKLOAD) \
		--operator $(OPERATOR) \
		--strength $(STRENGTH) \
		--seed $(SEED)

CASE ?= cases/case_0001
SPEC ?= repair_spec.yaml

verify-repair:
	$(THREAD_CAPS) uv run python -m harness.evaluator.verify_repair \
		--case $(CASE) \
		--spec $(SPEC)

AGENT ?= stub_oracle

run-agent:
	$(THREAD_CAPS) uv run python -m harness.run_agent \
		--case $(CASE) \
		--agent $(AGENT)

SMOKE_MODEL ?= claude-haiku-4-5-20251001

smoke: build-case
	$(THREAD_CAPS) uv run --extra llm python -m harness.run_agent \
		--case $(CASE) \
		--model $(SMOKE_MODEL) \
		--provider anthropic

TRIAL ?= trial.yaml

score:
	uv run python -m harness.scoring \
		--case $(CASE) \
		--trial $(TRIAL)

verify:
	$(THREAD_CAPS) uv run python -m harness.scoring --verify \
		--case $(CASE) \
		--trial $(TRIAL)

validate:
	uv run python -m harness.validate_case --case $(CASE)

validate-all:
	uv run python -m harness.validate_case --all

# G1 hardening gates (free — no paid trials).
# Fast by default (skips recovery reruns); FULL=1 runs recovery.
gate-known-answer:
	uv run python -m harness.gate_known_answer $(if $(FULL),--full,--fast)

audit-index:
	uv run python -m harness.audit_index

test:
	$(THREAD_CAPS) uv run --extra test python -m pytest tests/

clean:
	rm -rf $(WORKLOAD_DIR)/reference/runs
	rm -rf $(WORKLOAD_DIR)/.data
	rm -rf $(WORKLOAD_DIR)/.hidden_data

# ---------------------------------------------------------------------------
# Canonical container (Stage 1) — linux/amd64, Python 3.11, deps frozen.
# The container is the DEFAULT for anything that produces a committed artifact
# (reference stats, built cases). `docker-<target>` mirrors the host target but
# runs inside the pinned image with the repo mounted at /work. On an arm64 host
# these run under qemu (a dev convenience); the canonical numbers are CI's
# native-amd64 output. See docs/DECISIONS.md and README quickstart.
# ---------------------------------------------------------------------------
IMAGE ?= trainmd:canonical
PLATFORM := linux/amd64
# Image ref by digest once built (RepoDigests), else the image Id.
IMAGE_DIGEST = $(shell docker inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{else}}{{.Id}}{{end}}' $(IMAGE) 2>/dev/null)
# Run as the HOST user so bind-mount writes work on both macOS (Docker Desktop)
# and Linux CI (workspace owned by the runner uid). The image venv is
# world-readable, so any uid can run python; HOME points somewhere writable.
DOCKER_USER := $(shell id -u):$(shell id -g)
DOCKER_RUN = docker run --rm --platform $(PLATFORM) --user $(DOCKER_USER) -e HOME=/tmp \
	-e TRAINMD_IN_CONTAINER=1 -e TRAINMD_IMAGE_DIGEST="$(IMAGE_DIGEST)" \
	-v "$(PWD)":/work -w /work $(IMAGE)
# Paid trials need the API key passed through (the only run-time network egress).
DOCKER_RUN_LLM = docker run --rm --platform $(PLATFORM) --user $(DOCKER_USER) -e HOME=/tmp \
	-e TRAINMD_IN_CONTAINER=1 -e TRAINMD_IMAGE_DIGEST="$(IMAGE_DIGEST)" \
	-e ANTHROPIC_API_KEY -v "$(PWD)":/work -w /work $(IMAGE)

image:
	docker build --platform $(PLATFORM) -t $(IMAGE) .

image-digest:
	@echo "image:  $(IMAGE)"
	@echo "digest: $(IMAGE_DIGEST)"
	@echo "committed:"; cat docker/IMAGE_DIGEST 2>/dev/null || echo "  (docker/IMAGE_DIGEST not written yet)"

# Adult is read from the vendored, pinned OpenML cache (DECISIONS 2026-12-17), so its prep runs with the container's
# network DISABLED — any download attempt fails the step. image_fmnist still downloads its checksum-verified sources.
DATA_NETWORK = $(if $(filter tabular_adult,$(WORKLOAD)),--network none,)
docker-data:
	docker run --rm --platform $(PLATFORM) --user $(DOCKER_USER) -e HOME=/tmp $(DATA_NETWORK) \
		-e TRAINMD_IN_CONTAINER=1 -e TRAINMD_IMAGE_DIGEST="$(IMAGE_DIGEST)" \
		-v "$(PWD)":/work -w /work $(IMAGE) python $(WORKLOAD_DIR)/data_prep.py --workload-dir $(WORKLOAD_DIR)

# The neutral-key workload family (tabular_adult_neutral) shares tabular_adult's
# generated data + committed reference; link the (gitignored) data dirs after data prep.
link-neutral-workload:
	ln -sfn ../tabular_adult/.data workloads/tabular_adult_neutral/.data
	ln -sfn ../tabular_adult/.hidden_data workloads/tabular_adult_neutral/.hidden_data
	ln -sfn ../image_fmnist/.data workloads/image_fmnist_neutral/.data
	ln -sfn ../image_fmnist/.hidden_data workloads/image_fmnist_neutral/.hidden_data

# REF_ARGS lets the 30-seed candidate workflow pass --num-seeds 30 (STAGE3_PLAN §0.5);
# the default (empty) path uses config.reference.num_seeds (10), so canonical CI is unchanged.
REF_ARGS ?=
docker-reference:
	$(DOCKER_RUN) python -m harness.reference_run --workload-dir $(WORKLOAD_DIR) $(REF_ARGS)

docker-build-case:
	$(DOCKER_RUN) python -m harness.build_case \
		--workload $(WORKLOAD) --operator $(OPERATOR) --strength $(STRENGTH) --seed $(SEED)

docker-validate-all:
	$(DOCKER_RUN) python -m harness.validate_case --all $(VALIDATE_ARGS)

docker-gate-known-answer:
	$(DOCKER_RUN) python -m harness.gate_known_answer $(if $(FULL),--full,--fast) $(if $(GATE_SUBSET),--subset)

docker-audit-index:
	$(DOCKER_RUN) python -m harness.audit_index

docker-test:
	$(DOCKER_RUN) python -m pytest --fail-on-all-skipped-file tests/

# Fast lane (every push): all tests NOT marked slow_integration (no training).
docker-test-fast:
	$(DOCKER_RUN) python -m pytest --fail-on-all-skipped-file -m "not slow_integration" tests/

# Real-case lane (build-and-certify, after ALL cases are built): the tests that need hidden ground
# truth — skipped in the fast lane — must all RUN here (--fail-on-skip).
REAL_CASE_TESTS := tests/test_control_scoring.py tests/test_gate_known_answer.py tests/test_trusted_agents.py
docker-test-real-cases:
	$(DOCKER_RUN) python -m pytest --fail-on-skip -p no:cacheprovider $(REAL_CASE_TESTS)

# Slow lane (PR to main + nightly): the training tests (marked slow_integration).
docker-test-slow:
	$(DOCKER_RUN) python -m pytest --fail-on-all-skipped-file -m "slow_integration and not image_native" tests/

# Sweep: pass args via SWEEP_ARGS, e.g. make docker-sweep SWEEP_ARGS="report --name sweep1".
SWEEP_ARGS ?= report --name sweep1
docker-sweep:
	$(DOCKER_RUN_LLM) python -m harness.sweep $(SWEEP_ARGS)

# Reproducible analysis pipeline (STAGE3_PLAN §0.3). NAME=<sweep>.
# report: regenerate the deterministic machine report from records (needs results/ + cases/, local).
# export-release: write the sanitized, committed records release. rebuild-tables: reproduce the
# report FROM THE RELEASE ONLY and byte-match the committed one (the external-reviewer path, CI).
NAME ?= stage2gate
report:
	python -m harness.sweep report --name $(NAME)
export-release:
	python scripts/export_release.py --sweep $(NAME)
rebuild-tables:
	python scripts/rebuild_tables.py --sweep $(NAME)
# Verify a release LOCALLY — new releases (Stage 4 on) are exported locally, never committed
# (DECISIONS 2026-09-23): the same rebuild_tables byte-match CI runs for the committed releases.
verify-release:
	python scripts/rebuild_tables.py --sweep $(NAME)
# The Part 3 pre-registered verdicts span both Part 3 sweeps: rebuild them from the two local releases alone and
# byte-match docs/audits/stage4_part3_verdicts.md (the external-reviewer path for the verdicts).
verify-part3-verdicts:
	python scripts/rebuild_part3_verdicts.py
verify-part3-sensitivity:
	python scripts/part3_sensitivity.py --check
verify-part3-variant-sensitivity:
	python scripts/part3_variant_sensitivity.py --check
verify-part2-false-alarm-recount:
	python scripts/part2_false_alarm_recount.py --check
verify-part3-names-sensitivity:
	python scripts/part3_names_sensitivity.py --check
verify-part3-seed-leaveout:
	python scripts/part3_seed_leaveout.py --check
# Paper exhibits (presentation only): tables, figure data and numbers.json from the releases + committed reports,
# then the vector PDFs in the figure script's OWN locked environment (paper/render_figures.py.lock; pyproject.toml,
# uv.lock and the image are untouched). PAPER_DATA = the checkout holding the local Stage 4 results_release/.
PAPER_DATA ?= .
paper-exhibits:
	uv run python -m paper.exhibits.build --data-root $(PAPER_DATA)
	uv run --locked --script paper/render_figures.py
# Fails if any rebuilt table, figure data file or numbers.json differs from the committed one (PDF bytes are not
# compared: they can differ between machines; the plotted values are in the figure data files).
paper-exhibits-check:
	uv run python -m paper.exhibits.build --data-root $(PAPER_DATA) --check
# Blind human-audit sheet + sealed key, LOCAL ONLY (gitignored; never commit): audit/local/$(NAME)/
audit-sheet:
	python scripts/build_audit_pack.py --sweep $(NAME)

docker-shell:
	docker run --rm -it --platform $(PLATFORM) -e TRAINMD_IN_CONTAINER=1 \
		-v "$(PWD)":/work -w /work $(IMAGE) bash

# Build the entire registry-driven case design (currently 33 cases) from a fresh
# checkout, in-container, against the current reference (regenerate it first for a
# canonical build). Cases are generated, NOT committed — the one command a stranger runs.
docker-build-all-cases:
	$(DOCKER_RUN) python scripts/build_all_cases.py

# Per-case margin report: faulty_value vs the current tolerance, flag < 2x std.
# MARGIN_ARGS lets the candidate workflow pass --stats <candidate stats.yaml> (STAGE3_PLAN §0.5).
MARGIN_ARGS ?=
docker-case-margins:
	$(DOCKER_RUN) python scripts/case_margins.py $(MARGIN_ARGS)

# Per-seed clearance of every positive-symptom rung on BOTH halves of its tier
# contract, under the current band (structural margin rule, operators/margins.py).
docker-margin-report:
	$(DOCKER_RUN) python scripts/margin_report.py

# Native calibration sweep for data_leakage mild's p (authoritative on amd64).
docker-calibrate-data-leakage:
	$(DOCKER_RUN) python scripts/calibrate_data_leakage.py

# B2+ = UPPER BOUND (config-diff with perfect knob semantics): fallback + control false positives.
docker-b2plus-report:
	$(DOCKER_RUN) python scripts/b2plus_report.py

# Benign-configuration change qualification (STAGE4 4.0.6): native amd64 only (CI task=benign-qualify).
docker-qualify-benign:
	$(DOCKER_RUN) python scripts/qualify_benign.py

# B2 config-delta baseline on the neutral-key cases (detect+recover, identify 0/6).
docker-baseline-report:
	$(DOCKER_RUN) python scripts/baseline_report.py

# ---------------------------------------------------------------------------
# Operator convenience workflows (scripts/*.sh — set -euo pipefail, actionable
# errors, idempotent). See README quickstart.
# ---------------------------------------------------------------------------

# Refuse a sweep target unless NAME was passed on the command line (the NAME
# default above is for the report/export/rebuild targets; a paid sweep must be
# named explicitly so a forgotten NAME never spends on the wrong plan).
require-name:
	@[ "$(origin NAME)" = "command line" ] || { \
	  echo "error: NAME=<name> is required (e.g. NAME=h8_xprovider)" >&2; exit 1; }
.PHONY: require-name

# Dispatch build-and-certify on main, print run id + URL, poll to PASS/FAIL.
# Fails up front if SWEEP_BUNDLE_KEY is not a repo secret. GATE_SCOPE=subset|full.
certify:
	bash scripts/certify.sh

# Full local restore of built cases from the latest green certify run
# (download → decrypt with $$SWEEP_BUNDLE_KEY → extract → data → validate).
# RUN_ID=<id> restores that run's bundle; EXPECT_CASES=<n> overrides the expected count
# (default: CURRENT_STATE case_count). A bundle with the wrong count is refused before the swap.
restore-cases:
	RUN_ID="$(RUN_ID)" EXPECT_CASES="$(EXPECT_CASES)" bash scripts/restore_cases.sh

# Part 3: add the 230 certified image cases (image-certify run IMAGE_RUN=<id>; default latest) to workload 1's.
restore-image-cases:
	IMAGE_RUN="$(IMAGE_RUN)" bash scripts/restore_image_cases.sh

# Paid agents phase (both API keys + caffeinate). MAX_COST caps spend (default $5;
# a real sweep exceeds it, so pass MAX_COST= explicitly). NAME=<name> required.
MAX_COST ?= 5
sweep-run: require-name
	bash scripts/sweep_agents.sh "$(NAME)" "$(MAX_COST)"

# Free recovery/verify phase, in the canonical container. NAME=<name> required.
# VERIFY_MEMO=require reads the NATIVE memo (scripts/verify_native.sh) and never trains locally.
VERIFY_MEMO ?= off
sweep-verify: require-name
	docker run --rm --platform $(PLATFORM) --user $(DOCKER_USER) -e HOME=/tmp \
	  -e TRAINMD_IN_CONTAINER=1 -e TRAINMD_IMAGE_DIGEST="$(IMAGE_DIGEST)" -e TRAINMD_VERIFY_MEMO=$(VERIFY_MEMO) \
	  -v "$(PWD)":/work -w /work $(IMAGE) python -m harness.sweep run --name "$(NAME)" --phase verify

# Native memoized verification (CI, AuthenticAMD): train each distinct config once + fresh spot-check.
docker-verify-native:
	docker run --rm --platform $(PLATFORM) --user $(DOCKER_USER) -e HOME=/tmp \
	  -e TRAINMD_IN_CONTAINER=1 -e TRAINMD_IMAGE_DIGEST="$(IMAGE_DIGEST)" -e GITHUB_RUN_ID \
	  -v "$(PWD)":/work -w /work $(IMAGE) python -m harness.verify_memo run --jobs "$(JOBS)" --out-dir "$(OUT)"

# Local: the distinct repaired configurations of a finished agents phase (for scripts/verify_native.sh).
docker-verify-export: require-name
	$(DOCKER_RUN) python -m harness.verify_memo export --sweep "$(NAME)" --out "$(OUT)"

# Report → docs/audits/sweep_<name>_<date>.md. NAME=<name> required.
sweep-report: require-name
	uv run python -m harness.sweep report --name "$(NAME)"

# One-shot read-only health check (see scripts/doctor.sh).
doctor:
	bash scripts/doctor.sh
