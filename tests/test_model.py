"""Image model: prefix/mount rules, imports, autolink and script parsing."""
from __future__ import annotations

from conftest import lint_text


def test_prefix_defaults_to_proc_boot_only_for_bootable_images(tmp_path):
    model, _ = lint_text(
        tmp_path,
        "[virtual=aarch64le,elf] .boot = {\n    startup-x\n    procnto-smp-instr\n}\nlibc.so\n",
        host_fs=False,
    )
    assert model.bootable is True
    assert model.prefix == "proc/boot"
    assert any(n.path == "/proc/boot/libc.so" for n in model.nodes)


def test_plain_image_has_no_prefix(tmp_path):
    model, _ = lint_text(tmp_path, "libc.so\n", host_fs=False)
    assert model.bootable is False
    assert model.prefix == ""
    assert any(n.path == "/libc.so" for n in model.nodes)


def test_absolute_targets_ignore_prefix(tmp_path):
    model, _ = lint_text(
        tmp_path,
        "[virtual=aarch64le,elf] .boot = {\n    startup-x\n    procnto-smp-instr\n}\n[type=dir] /etc\n",
        host_fs=False,
    )
    assert any(n.path == "/etc" and n.kind == "dir" for n in model.nodes)


def test_mount_and_prefix_combine(tmp_path):
    model, _ = lint_text(
        tmp_path,
        '[mount=/ifs prefix=""]\n[type=dir] /ifs/bin\n', host_fs=False
    )
    assert model.mount == "/ifs"
    assert any(n.path == "/ifs/bin" for n in model.nodes)


def test_directory_import_brings_in_the_files_below_it(tmp_path):
    (tmp_path / "tree").mkdir()
    (tmp_path / "tree" / "a.txt").write_text("a")
    (tmp_path / "tree" / "b.log").write_text("b")
    model, _ = lint_text(tmp_path, "[drop=*.log] bin = tree\n")
    paths = {n.path for n in model.nodes}
    assert "/bin/a.txt" in paths
    assert "/bin/b.log" not in paths
    assert any(n.kind == "dir" and n.path == "/bin" for n in model.nodes)


def test_autolink_adds_the_version_less_name(tmp_path):
    model, _ = lint_text(tmp_path, "libc.so.6\nlibz.so\n", host_fs=False)
    paths = {n.path for n in model.nodes}
    assert "/libc.so" in paths
    assert "/libz.so" in paths


def test_autolink_can_be_disabled(tmp_path):
    model, _ = lint_text(tmp_path, "[-autolink]\nlibc.so.6\n", host_fs=False)
    paths = {n.path for n in model.nodes}
    assert "/libc.so" not in paths


def test_script_path_is_taken_from_the_script_itself(tmp_path):
    model, _ = lint_text(
        tmp_path,
        "[+script] .script = {\n    PATH=/opt/bin:/bin\n    tool\n}\nbin/tool\n",
        host_fs=False,
    )
    unit = model.scripts[0]
    assert unit.path_env == ["/opt/bin", "/bin"]
    assert model.resolve_command("tool", unit.path_env) is not None


def test_bootstrap_line_with_environment_prefix(tmp_path):
    model, _ = lint_text(
        tmp_path,
        "[virtual=aarch64le,elf] .boot = {\n"
        "    startup-board -v\n"
        "    PATH=/proc/boot LD_LIBRARY_PATH=/lib procnto-smp-instr -v\n"
        "}\n",
        host_fs=False,
    )
    assert [c.command for c in model.boot_commands] == ["startup-board", "procnto-smp-instr"]


def test_host_file_resolution_uses_the_root_layout(tmp_path):
    root = tmp_path / "install"
    (root / "aarch64le" / "bin").mkdir(parents=True)
    (root / "aarch64le" / "bin" / "myapp").write_text("x")
    model, findings = lint_text(tmp_path, "myapp\n", root=str(root))
    node = next(n for n in model.nodes if n.path.endswith("myapp"))
    assert node.host is not None
    assert not [f for f in findings if f.code == "IFSL007"]


def test_variable_expansion_and_unresolved_variables(tmp_path):
    model, findings = lint_text(
        tmp_path,
        "[perms=0644] /etc/hosts = ${QNX_TARGET}/etc/hosts\n"
        "[perms=0644] /etc/issue = ${PROJECT}/issue\n",
        variables={"QNX_TARGET": "/nonexistent"},
    )
    unresolved = [f for f in findings if f.code == "IFSL007" and f.extra.get("count")]
    assert unresolved, "an unresolved ${PROJECT} reference should be reported"
    assert "PROJECT" in unresolved[0].hint
