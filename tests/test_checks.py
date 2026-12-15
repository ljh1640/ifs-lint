"""Each check fires on its own fault and stays quiet on a correct buildfile."""
from __future__ import annotations

from conftest import codes, lint_text

BOOT = "[virtual=aarch64le,elf] .boot = {\n    startup-board -v\n    procnto-smp-instr -v\n}\n"


def test_clean_buildfile_has_no_findings(tmp_path):
    _, findings = lint_text(tmp_path, BOOT + "libc.so\n", host_fs=False)
    assert codes(findings) == []


def test_unknown_attribute_with_suggestion(tmp_path):
    _, findings = lint_text(tmp_path, "[+keeplink] foo\n", host_fs=False)
    finding = findings[0]
    assert finding.code == "IFSL001"
    assert "keeplinked" in finding.hint


def test_boolean_written_without_sign(tmp_path): 
    _, findings = lint_text(tmp_path, "[optional] foo\n", host_fs=False)
    assert "IFSL002" in codes(findings)


def test_invalid_value(tmp_path):
    _, findings = lint_text(tmp_path, "[perms=rwxr] foo\n", host_fs=False)
    assert "IFSL003" in codes(findings)


def test_split_attribute_groups(tmp_path):
    _, findings = lint_text(tmp_path, "[uid=0] [gid=0] foo\n", host_fs=False)
    assert "IFSL005" in codes(findings)


def test_duplicate_target_is_an_error_unless_dupignore(tmp_path):
    _, findings = lint_text(tmp_path, "libc.so\nlibc.so\n", host_fs=False)
    assert [f for f in findings if f.code == "IFSL006" and f.severity == "error"]

    _, findings = lint_text(tmp_path, "[+dupignore]\nlibc.so\nlibc.so\n", host_fs=False)
    assert all(f.severity != "error" for f in findings)


def test_missing_project_file_is_an_error(tmp_path):
    _, findings = lint_text(tmp_path, "app = build/app\n")
    assert [f for f in findings if f.code == "IFSL007" and f.severity == "error"]


def test_optional_missing_file_is_a_warning(tmp_path):
    _, findings = lint_text(tmp_path, "[+optional] app = build/app\n")
    assert [f for f in findings if f.code == "IFSL007" and f.severity == "warn"]


def test_link_without_target(tmp_path):
    _, findings = lint_text(tmp_path, "[type=link] /bin/sh\n", host_fs=False)
    assert "IFSL011" in codes(findings)


def test_relative_link_target_must_exist_in_the_image(tmp_path):
    _, findings = lint_text(tmp_path, "[type=link] /opt/data=datadir\n", host_fs=False)
    assert [f for f in findings if f.code == "IFSL010" and f.severity == "warn"]


def test_script_command_must_be_in_the_image(tmp_path):
    text = "[+script] .script = {\n    slogger2\n    ksh &\n}\n"
    _, findings = lint_text(tmp_path, text, host_fs=False)
    assert {c for c in codes(findings) if c == "IFSL012"} == {"IFSL012"}


def test_script_command_found_through_path(tmp_path):
    text = BOOT + "[+script] .script = {\n    PATH=/proc/boot\n    ksh &\n}\nksh\n"
    _, findings = lint_text(tmp_path, text, host_fs=False)
    assert "IFSL012" not in codes(findings)


def test_allow_external_silences_the_script_check(tmp_path):
    text = "[+script] .script = {\n    from-the-disk &\n}\n"
    _, findings = lint_text(
        tmp_path, text, host_fs=False, allow_external_commands=["from-the-disk"]
    )
    assert "IFSL012" not in codes(findings)


def test_unknown_script_modifier(tmp_path):
    text = "[+script] .script = {\n    [prio=5] ksh &\n}\nksh\n"
    _, findings = lint_text(tmp_path, text, host_fs=False)
    assert "IFSL014" in codes(findings)
    assert "pri" in findings[0].hint


def test_zlib_compression_cannot_boot(tmp_path):
    _, findings = lint_text(tmp_path, "[compress=1]\n" + BOOT, host_fs=False)
    assert "IFSL018" in codes(findings)


def test_image_address_must_match_the_makefile(tmp_path):
    (tmp_path / "Makefile").write_text("IMAGE_LOAD_ADDR = 0x200000\nPROCESSOR = aarch64\n")
    _, findings = lint_text(tmp_path, "[image=0x80000]\n" + BOOT, host_fs=False)
    assert "IFSL016" in codes(findings)


def test_processor_mismatch(tmp_path):
    (tmp_path / "Makefile").write_text("PROCESSOR = x86_64\n")
    _, findings = lint_text(tmp_path, BOOT, host_fs=False)
    assert "IFSL017" in codes(findings)


def test_bootstrap_without_kernel(tmp_path):
    text = "[virtual=aarch64le,elf] .boot = {\n    startup-board -v\n}\n"
    _, findings = lint_text(tmp_path, text, host_fs=False)
    assert "IFSL029" in codes(findings)


def test_non_bootable_image_is_only_info(tmp_path):
    _, findings = lint_text(tmp_path, "libc.so\n", host_fs=False)
    info = [f for f in findings if f.code == "IFSL019"]
    assert info and info[0].severity == "info"


def test_case_conflicting_targets(tmp_path):
    _, findings = lint_text(tmp_path, "[type=dir] /etc\n[type=dir] /Etc\n", host_fs=False)
    assert "IFSL022" in codes(findings)


def test_search_directory_that_does_not_exist(tmp_path):
    _, findings = lint_text(tmp_path, "[search=nope]\nlibc.so\n", host_fs=False)
    assert codes(findings).count("IFSL024") == 1


def test_ignore_suppresses_one_rule(tmp_path):
    _, findings = lint_text(tmp_path, "[perms=rwxr] foo\n", host_fs=False, ignore=["IFSL003"])
    assert "IFSL003" not in codes(findings)


def test_ignore_with_text_only_suppresses_the_matching_finding(tmp_path):
    text = "[type=link] /a\n[type=link] /b\n"
    _, findings = lint_text(tmp_path, text, host_fs=False, ignore=["IFSL011:/a"])
    assert len([f for f in findings if f.code == "IFSL011"]) == 1


def test_strict_turns_warnings_into_errors(tmp_path):
    _, findings = lint_text(tmp_path, "[search=nope]\nlibc.so\n", host_fs=False, strict=True)
    assert [f for f in findings if f.code == "IFSL024"][0].severity == "error"


def test_image_larger_than_maxsize(tmp_path):
    (tmp_path / "big.bin").write_bytes(b"0" * 4096)
    text = "[image=0x100000,1024]\nbig.bin\n"
    _, findings = lint_text(tmp_path, text)
    assert "IFSL028" in codes(findings)


def test_compare_reports_node_and_boot_changes(tmp_path):
    from ifs_lint.diff import compare_models

    old_text = BOOT + "libc.so\nlibz.so\n"
    new_text = "[virtual=aarch64le,elf] .boot = {\n    startup-board -v\n    procnto-smp-instr -v\n    dumper\n}\nlibc.so\n[perms=0755] /proc/boot/app\n"
    old_model, _ = lint_text(tmp_path, old_text, host_fs=False)
    new_path = tmp_path / "new.build"
    new_path.write_text(new_text)
    from ifs_lint.grammar import parse_file
    from ifs_lint.model import build_model

    new_model = build_model(parse_file(str(new_path)), cwd=str(tmp_path), host_fs=False)
    diffs = compare_models(old_model, new_model)
    kinds = {d.kind for d in diffs}
    assert "node" in kinds and "bootstrap" in kinds
    assert any(d.key == "/proc/boot/libz.so" and d.change == "removed" for d in diffs)
    assert any(d.key == "/proc/boot/app" and d.change == "added" for d in diffs)
