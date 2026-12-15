"""The attribute registry and its value validators."""
from __future__ import annotations

import pytest

from ifs_lint import attributes as A


def test_every_registered_attribute_has_a_documentation_url():
    for attr in A.ATTRIBUTES.values():
        assert attr.url.startswith("https://qnx.com/developers/docs/8.0/")
        assert attr.doc


def test_boolean_and_value_attributes_are_separated():
    assert "script" in A.BOOLEAN_ATTRIBUTES
    assert "type" in A.VALUE_ATTRIBUTES
    assert "compress" not in A.BOOLEAN_ATTRIBUTES  # it is documented both ways


@pytest.mark.parametrize(
    "kind,value,valid",
    [
        ("perms", "0755", True),
        ("perms", "*", True),
        ("perms", "u+rw,go+r", True),
        ("perms", "rwxr", False),
        ("file_type", "link", True),
        ("file_type", "symlink", False),
        ("addr_space", "0x80000", True),
        ("addr_space", "0x80000-0x90000,64m=1m%4", True),
        ("addr_space", "eighty", False),
        ("mtime", "2026-12-15-09:00:00", True),
        ("mtime", "2026-12-15", False),
        ("sha256", "a" * 64, True),
        ("sha256", "a" * 63, False),
        ("autoso", "list", True),
        ("autoso", "maybe", False),
        ("ifs_csa", "crc32c", True),
        ("ifs_csa", "md5", False),
        ("pri", "10r", True),
        ("pri", "high", False),
        ("cpu", "*", True),
    ],
)
def test_validators(kind, value, valid):
    pool = list(A.ATTRIBUTES.values()) + list(A.SCRIPT_MODIFIERS.values())
    attr = next(a for a in pool if a.value_kind == kind)
    problems = A.validate_value(attr, value)
    assert bool(problems) is (not valid), problems


def test_suggestions_find_a_likely_typo():
    assert "keeplinked" in A.suggest("keeplink")
    assert "optional" in A.suggest("optinal")


def test_internal_commands_match_the_documented_set():
    assert A.INTERNAL_SCRIPT_COMMANDS == {
        "display_msg",
        "procmgr_symlink",
        "reopen",
        "waitfor",
    }


def test_markdown_table_lists_every_attribute():
    table = A.as_markdown_table()
    for name in A.ATTRIBUTES:
        assert f"`{name}`" in table
