"""Prepare the Adult dataset for the tabular_adult workload.

NOTE: In later milestones, training runs execute inside no-network containers
(SageMaker contract, harness_spec §2). Data preparation always happens
*outside* the workspace container; the prepared .npy files are mounted into
/opt/ml/input/data/<channel>/.  This script is the offline data-preparation
step and is never called from inside the workspace image.

Visible data (.data/) is mounted into the workspace.  Hidden holdout data
(.hidden_data/) is mounted ONLY into the evaluator container — the workspace
never sees it.

NO NETWORK (DECISIONS 2026-12-17): Adult is read from the vendored, sha256-pinned
scikit-learn OpenML cache in ``openml_cache/`` (see its README). Every cached file
is verified against ``openml_cache/SHA256SUMS`` before ``fetch_openml`` runs, and
scikit-learn only downloads a file that is absent from its cache — so a verified
cache means no download is possible.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.datasets import fetch_openml
from sklearn.preprocessing import StandardScaler


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


_VISIBLE_FILES = [
    "X_train.npy",
    "y_train.npy",
    "X_val.npy",
    "y_val.npy",
]

_HIDDEN_FILES = [
    "X_test.npy",
    "y_test.npy",
]


def _verify_manifest(base_dir: Path, manifest_path: Path, expected: list[str]) -> bool:
    """Return True if all files exist and match their recorded checksums."""
    try:
        manifest = json.loads(manifest_path.read_text())
        return all(
            (base_dir / fname).exists()
            and sha256_file(base_dir / fname) == manifest["files"][fname]
            for fname in expected
        )
    except (KeyError, json.JSONDecodeError, FileNotFoundError):
        return False


def _assert_pinned_data(workload_dir: Path, data_dir: Path, hidden_dir: Path) -> None:
    """Assert the prepared splits match the committed data PIN, or fail loudly.

    The per-run manifest.json only proves self-consistency (data matches a hash it
    just wrote). This checks the freshly prepared bytes against the tracked
    reference/data_manifest.yaml so a silent OpenML/sklearn drift becomes a LOUD
    failure at data-prep time instead of a mysterious reference/stats.yaml diff
    downstream. Skips only if the pin file is absent (bootstrap), printing a warning.
    """
    pin_path = workload_dir / "reference" / "data_manifest.yaml"
    if not pin_path.exists():
        print(f"WARNING: no data pin at {pin_path}; skipping provenance check.")
        return
    pin = yaml.safe_load(pin_path.read_text())
    # str() so a YAML-numeric hash (all-digit, no a-f) compares correctly.
    expected = {k: str(v) for k, v in (pin.get("files", {}) or {}).items()}
    actual = {}
    for fname in _VISIBLE_FILES:
        actual[fname] = sha256_file(data_dir / fname)
    for fname in _HIDDEN_FILES:
        actual[fname] = sha256_file(hidden_dir / fname)
    mismatches = [
        f"  {f}: expected {expected.get(f, '<missing>')[:12]}… got {actual[f][:12]}…"
        for f in actual
        if expected.get(f) != actual[f]
    ]
    if mismatches:
        raise SystemExit(
            "\nFATAL: prepared data does NOT match the committed pin "
            f"({pin_path}).\n"
            + "\n".join(mismatches)
            + "\n\n  The Adult fetch/encode/split did not reproduce the canonical "
            "dataset the committed reference was built from — the source data "
            "drifted (OpenML version, sklearn encoding, or split logic).\n"
            "  Do NOT train on drifted data. Investigate the drift; only update "
            "reference/data_manifest.yaml from a verified-canonical fetch, with "
            "disclosure (it supersedes the reference and every case).\n"
        )
    print(f"Data provenance PIN verified against {pin_path.name} "
          f"({len(actual)} splits).")


OPENML_CACHE_DIRNAME = "openml_cache"


def verify_openml_cache(workload_dir: Path) -> Path:
    """Verify the vendored OpenML cache against its committed SHA256SUMS; return its data_home.

    Fails loudly if the pin file is absent, if any pinned file is missing or differs, or if
    the cache holds an UNPINNED file (scikit-learn would read whatever is there).
    """
    cache = workload_dir / OPENML_CACHE_DIRNAME
    sums = cache / "SHA256SUMS"
    if not sums.is_file():
        raise SystemExit(f"FATAL: no vendored OpenML cache pin at {sums} — refusing to fetch Adult from the network.")
    pinned = {}
    for line in sums.read_text().splitlines():
        if line.strip():
            digest, rel = line.split(maxsplit=1)
            pinned[rel.strip()] = digest
    # Dotfiles (e.g. a Finder .DS_Store) are never read by scikit-learn; everything else must be pinned.
    present = {str(p.relative_to(cache)) for p in (cache / "openml").rglob("*")
               if p.is_file() and not p.name.startswith(".")}
    problems = [f"  missing: {rel}" for rel in sorted(set(pinned) - present)]
    problems += [f"  unpinned file in cache: {rel}" for rel in sorted(present - set(pinned))]
    problems += [f"  sha256 mismatch: {rel}" for rel in sorted(set(pinned) & present)
                 if sha256_file(cache / rel) != pinned[rel]]
    if problems:
        raise SystemExit(f"FATAL: vendored OpenML cache {cache} does not match {sums.name}:\n" + "\n".join(problems)
                         + "\n  Do NOT re-fetch from the network to repair it; restore the committed cache.")
    print(f"Vendored OpenML cache verified ({len(pinned)} files, {sums.name}).")
    return cache


def prepare(workload_dir: Path, force: bool = False) -> Path:
    """Load (vendored cache, no network), preprocess, and save Adult dataset splits.

    Returns the path to the visible data directory.
    """
    split_cfg_path = workload_dir / "data_split.yaml"
    with open(split_cfg_path) as f:
        split_cfg = yaml.safe_load(f)

    data_dir = workload_dir / ".data"
    hidden_dir = workload_dir / ".hidden_data"
    visible_manifest = data_dir / "manifest.json"
    hidden_manifest = hidden_dir / "manifest.json"

    # ------------------------------------------------------------------
    # Fast path: reuse existing data if both manifests verify
    # ------------------------------------------------------------------
    if not force and visible_manifest.exists() and hidden_manifest.exists():
        vis_ok = _verify_manifest(data_dir, visible_manifest, _VISIBLE_FILES)
        hid_ok = _verify_manifest(hidden_dir, hidden_manifest, _HIDDEN_FILES)
        if vis_ok and hid_ok:
            print("Data already prepared; checksums verified.")
            _assert_pinned_data(workload_dir, data_dir, hidden_dir)
            return data_dir

    data_dir.mkdir(parents=True, exist_ok=True)
    hidden_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Load from the vendored, pinned OpenML cache (pinned version) — never the network
    # ------------------------------------------------------------------
    data_home = verify_openml_cache(workload_dir)
    print(
        f"Loading Adult from the vendored OpenML cache "
        f"(name={split_cfg['openml_name']!r}, version={split_cfg['openml_version']})..."
    )
    dataset = fetch_openml(
        name=split_cfg["openml_name"],
        version=split_cfg["openml_version"],
        as_frame=True,
        parser="auto",
        data_home=str(data_home),
    )

    df: pd.DataFrame = dataset.frame.copy()
    target_col = dataset.target.name

    # ------------------------------------------------------------------
    # Clean: drop rows with any missing value
    # ------------------------------------------------------------------
    n_before = len(df)
    df = df.dropna().reset_index(drop=True)
    n_after = len(df)
    if n_before != n_after:
        print(
            f"  Dropped {n_before - n_after} rows with missing values "
            f"({n_before} -> {n_after})."
        )

    # ------------------------------------------------------------------
    # Encode target: >50K -> 1, <=50K -> 0
    # ------------------------------------------------------------------
    target_str = df[target_col].astype(str).str.strip().str.rstrip(".")
    y = (target_str == ">50K").astype(np.float32).values

    # ------------------------------------------------------------------
    # Encode features: one-hot categoricals, keep numerics
    # ------------------------------------------------------------------
    X_df = df.drop(columns=[target_col])
    cat_cols = X_df.select_dtypes(include=["category", "object"]).columns.tolist()
    num_cols = X_df.select_dtypes(include=["number"]).columns.tolist()

    X_cat = pd.get_dummies(X_df[cat_cols], dtype=np.float32)
    X_num = X_df[num_cols].astype(np.float32)

    # Deterministic column order
    X_combined = pd.concat([X_num, X_cat], axis=1)
    X_combined = X_combined[sorted(X_combined.columns)]
    X = X_combined.values

    print(
        f"  Features: {X.shape[1]} "
        f"({len(num_cols)} numeric, "
        f"{X_cat.shape[1]} one-hot from {len(cat_cols)} categoricals)"
    )
    print(f"  Target balance: {y.mean():.3f} positive")

    # ------------------------------------------------------------------
    # Deterministic split (seed independent of training seeds)
    # ------------------------------------------------------------------
    rng = np.random.RandomState(split_cfg["prep_seed"])
    n = len(X)
    indices = rng.permutation(n)

    n_holdout = int(n * split_cfg["holdout_fraction"])
    n_val = int(n * split_cfg["val_fraction"])
    n_train = n - n_val - n_holdout

    train_idx = indices[:n_train]
    val_idx = indices[n_train : n_train + n_val]
    holdout_idx = indices[n_train + n_val :]

    X_train, y_train = X[train_idx], y[train_idx]
    X_val, y_val = X[val_idx], y[val_idx]
    X_holdout, y_holdout = X[holdout_idx], y[holdout_idx]

    # ------------------------------------------------------------------
    # Standardize (fit on train only — no data leakage)
    # ------------------------------------------------------------------
    scaler = StandardScaler()
    X_train = scaler.fit_transform(X_train).astype(np.float32)
    X_val = scaler.transform(X_val).astype(np.float32)
    X_holdout = scaler.transform(X_holdout).astype(np.float32)

    print(
        f"  Splits: train={len(X_train)}, val={len(X_val)}, "
        f"evaluation={len(X_holdout)}"
    )

    # ------------------------------------------------------------------
    # Save visible data (workspace-mounted)
    # ------------------------------------------------------------------
    np.save(data_dir / "X_train.npy", X_train)
    np.save(data_dir / "y_train.npy", y_train)
    np.save(data_dir / "X_val.npy", X_val)
    np.save(data_dir / "y_val.npy", y_val)

    vis_files = {f: sha256_file(data_dir / f) for f in _VISIBLE_FILES}
    vis_manifest = {
        "n_features": int(X.shape[1]),
        "n_train": len(X_train),
        "n_val": len(X_val),
        "files": vis_files,
    }
    visible_manifest.write_text(json.dumps(vis_manifest, indent=2) + "\n")
    print(f"  Visible manifest written to {visible_manifest}")

    # ------------------------------------------------------------------
    # Save hidden data (evaluator-only, never workspace-mounted)
    # ------------------------------------------------------------------
    np.save(hidden_dir / "X_test.npy", X_holdout)
    np.save(hidden_dir / "y_test.npy", y_holdout)

    hid_files = {f: sha256_file(hidden_dir / f) for f in _HIDDEN_FILES}
    hid_manifest = {
        "n_samples": len(X_holdout),
        "files": hid_files,
    }
    hidden_manifest.write_text(json.dumps(hid_manifest, indent=2) + "\n")
    print(f"  Hidden manifest written to {hidden_manifest}")

    # Provenance PIN: fail loudly if the fresh fetch/encode/split drifted from the
    # canonical dataset the committed reference was built from.
    _assert_pinned_data(workload_dir, data_dir, hidden_dir)

    return data_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare Adult dataset")
    parser.add_argument(
        "--workload-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Path to the workload directory (default: script's parent dir)",
    )
    parser.add_argument("--force", action="store_true", help="Force re-preparation")
    args = parser.parse_args()
    prepare(args.workload_dir, force=args.force)
