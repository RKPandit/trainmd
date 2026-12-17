"""Adult is prepared from the vendored, sha256-pinned OpenML cache — never the network (DECISIONS 2026-12-17).

The nightly went red from 2026-10-20 because `fetch_openml` got a non-JSON answer from OpenML. These tests run
the REAL `data_prep.prepare()` with every socket blocked and assert the six prepared splits match the committed
data pin (`reference/data_manifest.yaml`), and that a tampered, incomplete or unpinned cache is refused.
"""
from __future__ import annotations

import importlib.util
import shutil
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ADULT = ROOT / "workloads" / "tabular_adult"
ARFF = "openml/openml.org/data/v1/download/1595261.gz"


def _load_data_prep():
    spec = importlib.util.spec_from_file_location("adult_data_prep", ADULT / "data_prep.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def no_network(monkeypatch):
    def _blocked(*a, **k):
        raise OSError("network access attempted during offline Adult data prep")
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)


def _workload_copy(tmp: Path) -> Path:
    """The files data_prep reads, under a temp workload dir (the cache copied, so tests may tamper with it)."""
    wl = tmp / "tabular_adult"
    (wl / "reference").mkdir(parents=True)
    shutil.copy2(ADULT / "data_split.yaml", wl / "data_split.yaml")
    shutil.copy2(ADULT / "reference" / "data_manifest.yaml", wl / "reference" / "data_manifest.yaml")
    shutil.copytree(ADULT / "openml_cache", wl / "openml_cache")
    return wl


def test_prepare_reproduces_the_pinned_splits_with_the_network_blocked(tmp_path, no_network):
    dp = _load_data_prep()
    wl = _workload_copy(tmp_path)
    dp.prepare(wl, force=True)          # raises SystemExit if any split differs from the committed pin
    for f in ("X_train.npy", "y_train.npy", "X_val.npy", "y_val.npy"):
        assert (wl / ".data" / f).is_file()
    for f in ("X_test.npy", "y_test.npy"):
        assert (wl / ".hidden_data" / f).is_file()


def test_every_vendored_file_is_pinned_and_verifies():
    dp = _load_data_prep()
    assert dp.verify_openml_cache(ADULT) == ADULT / "openml_cache"
    pinned = (ADULT / "openml_cache" / "SHA256SUMS").read_text().split()
    assert ARFF in pinned


def test_a_tampered_cache_file_is_refused(tmp_path, no_network):
    dp = _load_data_prep()
    wl = _workload_copy(tmp_path)
    p = wl / "openml_cache" / ARFF
    p.write_bytes(p.read_bytes() + b"\0")
    with pytest.raises(SystemExit, match="sha256 mismatch"):
        dp.prepare(wl, force=True)


def test_a_missing_cache_file_is_refused_not_downloaded(tmp_path, no_network):
    dp = _load_data_prep()
    wl = _workload_copy(tmp_path)
    (wl / "openml_cache" / ARFF).unlink()
    with pytest.raises(SystemExit, match="missing"):
        dp.prepare(wl, force=True)


def test_an_unpinned_cache_file_is_refused(tmp_path):
    dp = _load_data_prep()
    wl = _workload_copy(tmp_path)
    (wl / "openml_cache" / "openml" / "openml.org" / "extra.gz").write_bytes(b"x")
    with pytest.raises(SystemExit, match="unpinned file"):
        dp.verify_openml_cache(wl)


def test_no_pin_file_is_refused(tmp_path):
    dp = _load_data_prep()
    wl = _workload_copy(tmp_path)
    (wl / "openml_cache" / "SHA256SUMS").unlink()
    with pytest.raises(SystemExit, match="refusing to fetch Adult from the network"):
        dp.verify_openml_cache(wl)
