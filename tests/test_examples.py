"""The example fixtures shipped with the tool.

`examples/qemu-aarch64` is a realistic bootable image and must stay clean;
`examples/broken` exists to fire one finding of each kind.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ifs_lint.checks import CheckOptions, run_checks
from ifs_lint.grammar import parse_file
from ifs_lint.model import build_model

ROOT = Path(__file__).resolve().parents[1]


def _run(path: Path):
    document = parse_file(str(path))
    model = build_model(document, cwd=str(path.parent), processor="aarch64le")
    return model, run_checks(model, CheckOptions())


def test_good_example_has_no_errors_or_warnings():
    model, findings = _run(ROOT / "examples" / "qemu-aarch64" / "buildfile")
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warn"]
    assert not errors, [f.message for f in errors]
    assert not warnings, [f.message for f in warnings]
    assert model.bootable
    assert model.prefix == "proc/boot"
    assert any(node.kind == "script" for node in model.nodes)


def test_broken_example_fires_the_expected_rules():
    _, findings = _run(ROOT / "examples" / "broken" / "buildfile")
    codes = {f.code for f in findings}
    for expected in (
        "IFSL001", "IFSL002", "IFSL003", "IFSL005", "IFSL006", "IFSL007",
        "IFSL010", "IFSL011", "IFSL012", "IFSL014", "IFSL016", "IFSL018",
        "IFSL024",
    ):
        assert expected in codes, expected


def test_unterminated_fixture_reports_ifsl020():
    _, findings = _run(ROOT / "examples" / "broken" / "unterminated.build")
    assert "IFSL020" in {f.code for f in findings}
