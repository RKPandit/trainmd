"""Image cases refuse to build until the CI stale-reference guard watches the image reference (author, 2026-09-28)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from harness import reference_guard as rg

ROOT = Path(__file__).resolve().parent.parent


def test_tabular_workloads_are_guarded_including_the_symlinked_neutral_one():
    assert rg.unguarded_files(ROOT, "tabular_adult") == []
    assert rg.unguarded_files(ROOT, "tabular_adult_neutral") == []          # reference/ is a symlink to tabular_adult


def test_image_workloads_are_guarded():
    # Lifted in Part 3 step 4 (DECISIONS 2026-09-29): the guard's pattern now watches the image reference.
    assert rg.unguarded_files(ROOT, "image_fmnist") == []
    assert rg.unguarded_files(ROOT, "image_fmnist_neutral") == []            # reference/ is a symlink to image_fmnist
    rg.require_reference_guard(ROOT, "image_fmnist")


def test_dropping_a_workload_from_the_guard_pattern_restores_the_refusal(tmp_path):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    new = 'workloads/(tabular_adult|image_fmnist)/reference/(stats|data_manifest)\\.yaml'
    assert new in ci
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        ci.replace(new, 'workloads/tabular_adult/reference/(stats|data_manifest)\\.yaml'))
    shutil.copytree(ROOT / "workloads" / "image_fmnist" / "reference", tmp_path / "workloads" / "image_fmnist" / "reference")
    assert rg.unguarded_files(tmp_path, "image_fmnist", ci_root=tmp_path) == [
        "workloads/image_fmnist/reference/stats.yaml", "workloads/image_fmnist/reference/data_manifest.yaml"]
    with pytest.raises(SystemExit, match="refusing to build image_fmnist cases"):
        rg.require_reference_guard(tmp_path, "image_fmnist", ci_root=tmp_path)


def test_a_symlinked_workload_directory_is_judged_at_its_real_path(tmp_path):
    """Regression (nightly red 2026-09-27 → ): tests build cases in a temp project whose workloads/<name> is a SYMLINK
    to the repo workload. The resolved reference lies outside the temp root, and `relative_to` raised ValueError — so
    every such build crashed before training. The guard now judges the real workload's repo-relative path."""
    (tmp_path / "workloads").mkdir()
    (tmp_path / "workloads" / "tabular_adult").symlink_to(ROOT / "workloads" / "tabular_adult")
    assert rg.unguarded_files(tmp_path, "tabular_adult") == []
    rg.require_reference_guard(tmp_path, "tabular_adult")
    # The refusal still fires for a symlinked workload whose REAL workload the pattern does not watch.
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        ci.replace('workloads/(tabular_adult|image_fmnist)/reference/(stats|data_manifest)\\.yaml',
                   'workloads/image_fmnist/reference/(stats|data_manifest)\\.yaml'))
    with pytest.raises(SystemExit, match="refusing to build tabular_adult cases"):
        rg.require_reference_guard(tmp_path, "tabular_adult", ci_root=tmp_path)


def test_a_reference_outside_any_workloads_dir_is_refused_not_crashed(tmp_path):
    (tmp_path / "elsewhere" / "reference").mkdir(parents=True)
    (tmp_path / "workloads" / "w").mkdir(parents=True)
    (tmp_path / "workloads" / "w" / "reference").symlink_to(tmp_path / "elsewhere" / "reference")
    with pytest.raises(SystemExit, match="not a `workloads/<name>/reference` directory"):
        rg.unguarded_files(tmp_path, "w")


def test_build_case_calls_the_precondition_first():
    src = (ROOT / "harness" / "build_case.py").read_text()
    i = src.index("def build_case(")
    body = src[i:]
    assert body.index("require_reference_guard(project_root, workload_name)") < body.index("_get_operator(operator_id)")
