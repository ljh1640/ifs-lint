"""Shared helpers for the test suite."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ifs_lint.checks import CheckOptions, run_checks  # noqa: E402
from ifs_lint.grammar import parse_file, parse_text  # noqa: E402
from ifs_lint.model import build_model  # noqa: E402


@pytest.fixture
def bfile(tmp_path):
    """Write a buildfile into a temporary directory and return its path."""
    def _write(text: str, name: str = "buildfile") -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
    return _write


def lint_text(tmp_path, text: str, **kwargs):
    """Parse, model and check *text*; returns (model, findings)."""
    path = tmp_path / "buildfile"
    path.write_text(text, encoding="utf-8")
    document = parse_file(str(path))
    model = build_model(
        document,
        cwd=str(tmp_path),
        processor=kwargs.pop("processor", "aarch64le"),
        root=kwargs.pop("root", None),
        qnx_target=kwargs.pop("qnx_target", None),
        search_paths=kwargs.pop("search_paths", None),
        host_fs=kwargs.pop("host_fs", True),
        variables=kwargs.pop("variables", None),
    )
    return model, run_checks(model, CheckOptions(**kwargs))


def codes(findings) -> list:
    return [f.code for f in findings]
