"""Command line behaviour: exit codes and output formats."""
from __future__ import annotations

import json

import pytest

from ifs_lint.cli import main

GOOD = """[virtual=aarch64le,elf] .boot = {
    startup-board -v
    procnto-smp-instr -v
}
libc.so
"""

BAD = "[perms=rwxr] foo\n"


@pytest.fixture
def good_file(tmp_path):
    path = tmp_path / "good.build"
    path.write_text(GOOD)
    return str(path)


@pytest.fixture
def bad_file(tmp_path):
    path = tmp_path / "bad.build"
    path.write_text(BAD)
    return str(path)


def test_clean_buildfile_exits_zero(good_file, capsys):
    assert main(["check", good_file, "--no-host-fs"]) == 0
    assert "clean" in capsys.readouterr().out


def test_errors_exit_one(bad_file, capsys):
    assert main(["check", bad_file, "--no-host-fs"]) == 1
    assert "IFSL003" in capsys.readouterr().out


def test_strict_makes_warnings_fail(tmp_path, capsys):
    path = tmp_path / "warn.build"
    path.write_text("[search=nope]\nlibc.so\n")
    assert main(["check", str(path), "--no-host-fs"]) == 0
    capsys.readouterr()
    assert main(["check", str(path), "--no-host-fs", "--strict"]) == 1


def test_json_report_shape(good_file, capsys):
    main(["check", good_file, "--no-host-fs", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["errors"] == 0
    assert payload["buildfiles"][0]["buildfile"].endswith("good.build")


def test_sarif_report_is_valid_sarif(bad_file, capsys):
    main(["check", bad_file, "--no-host-fs", "--format", "sarif"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == "2.1.0"
    run = payload["runs"][0]
    assert run["tool"]["driver"]["name"] == "ifs-lint"
    result = run["results"][0]
    assert result["ruleId"] == "IFSL003"
    assert result["locations"][0]["physicalLocation"]["region"]["startLine"] == 1


def test_out_file_is_written(bad_file, tmp_path):
    target = tmp_path / "out.sarif"
    main(["check", bad_file, "--no-host-fs", "--format", "sarif", "--out", str(target)])
    assert json.loads(target.read_text())["runs"]


def test_manifest_html_contains_the_tree(good_file, capsys):
    main(["manifest", good_file, "--no-host-fs", "--format", "html"])
    html = capsys.readouterr().out
    assert "/proc/boot/" in html
    assert "libc.so" in html
    assert "<table>" in html


def test_manifest_json(good_file, capsys):
    main(["manifest", good_file, "--no-host-fs", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["bootable"] is True
    assert any(node["path"] == "/proc/boot/libc.so" for node in payload["nodes"])


def test_rules_and_explain(capsys):
    assert main(["rules"]) == 0
    assert "IFSL012" in capsys.readouterr().out
    assert main(["explain", "virtual"]) == 0
    out = capsys.readouterr().out
    assert "bootable" in out.lower()
    assert main(["explain", "prio"]) == 2


def test_attributes_markdown(capsys):
    assert main(["attributes", "--markdown"]) == 0
    assert "| `virtual` |" in capsys.readouterr().out


def test_config_file_supplies_ignores(tmp_path, bad_file, capsys):
    config = tmp_path / "cfg.json"
    config.write_text(json.dumps({"disable": ["IFSL003"]}))
    assert main(["check", bad_file, "--no-host-fs", "--config", str(config)]) == 0
