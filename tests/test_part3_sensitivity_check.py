"""`scripts/part3_sensitivity.py --check`: byte-match against the committed report (exit 0), a diff on mismatch
(exit 1), and exit 2 when a release is missing — the same contract as scripts/rebuild_part3_verdicts.py."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("part3_sensitivity", ROOT / "scripts" / "part3_sensitivity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def world(tmp_path, monkeypatch):
    mod = _load()
    for n in mod.p3.PART3_SWEEPS:
        (tmp_path / "results_release" / n / "trials").mkdir(parents=True)
    out = tmp_path / "committed.md"
    out.write_text("# report\n\nvalue 0.551\n")
    monkeypatch.setattr(mod, "ROOT", tmp_path)          # OUT is printed relative to ROOT
    monkeypatch.setattr(mod, "OUT", out)
    return mod, tmp_path, out


def _run(mod, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["part3_sensitivity.py", *args])
    return mod.main()


def test_check_passes_on_a_byte_match(world, monkeypatch, capsys):
    mod, root, out = world
    monkeypatch.setattr(mod, "build", lambda r: (out.read_text(), []))
    assert _run(mod, monkeypatch, "--release-root", str(root), "--check") == 0
    assert "OK" in capsys.readouterr().out


def test_check_fails_with_a_diff_when_one_byte_differs(world, monkeypatch, capsys):
    mod, root, out = world
    monkeypatch.setattr(mod, "build", lambda r: (out.read_text().replace("0.551", "0.552"), []))
    assert _run(mod, monkeypatch, "--release-root", str(root), "--check") == 1
    err = capsys.readouterr().err
    assert "-value 0.551" in err and "+value 0.552" in err and "FAIL" in err


def test_check_never_writes(world, monkeypatch):
    mod, root, out = world
    before = out.read_text()
    monkeypatch.setattr(mod, "build", lambda r: ("something else\n", []))
    _run(mod, monkeypatch, "--release-root", str(root), "--check")
    assert out.read_text() == before


def test_a_missing_release_exits_2(tmp_path, monkeypatch, capsys):
    mod = _load()
    monkeypatch.setattr(mod, "build", lambda r: pytest.fail("must not build without the releases"))
    assert _run(mod, monkeypatch, "--release-root", str(tmp_path), "--check") == 2
    assert "no release" in capsys.readouterr().err
