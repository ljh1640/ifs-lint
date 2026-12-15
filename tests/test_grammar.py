"""Parser behaviour that the QNX 8.0 mkifs documentation specifies."""
from __future__ import annotations

from ifs_lint.grammar import parse_text


def test_attribute_line_applies_to_following_entries():
    doc = parse_text("[uid=7]\nfile1\n[uid=6] file2\n")
    first, second = [e for e in doc.entries if e.target]
    assert first.value("uid") == "7"
    assert second.value("uid") == "6"


def test_boolean_attributes_toggle_in_order():
    doc = parse_text("[+optional]\na\n[-optional] b\n")
    a, b = [e for e in doc.entries if e.target]
    assert a.flag("optional") is True
    assert b.flag("optional") is False


def test_inline_file_keeps_its_lines_and_braces_are_not_content():
    doc = parse_text("[+script] .script = {\n    display_msg hello\n    ksh &\n}\n")
    entry = doc.entries[0]
    assert entry.target == ".script"
    assert entry.inline is not None
    assert entry.inline.lines == ["    display_msg hello", "    ksh &"]


def test_comment_needs_a_space_before_the_hash():
    doc = parse_text("foo#bar  # real comment\n")
    assert doc.entries[0].target == "foo#bar"


def test_comment_inside_inline_file_is_kept_verbatim():
    doc = parse_text("[+script] s = {\n    ## not a buildfile comment\n}\n")
    assert "## not a buildfile comment" in doc.entries[0].inline.text


def test_line_continuation_joins_physical_lines():
    doc = parse_text("[uid=0 \\\n gid=0] file\n")
    entry = doc.entries[0]
    assert entry.value("uid") == "0"
    assert entry.value("gid") == "0"


def test_quoted_attribute_value_may_contain_spaces():
    doc = parse_text('[filter="gzip -9"] data.gz = data\n')
    entry = doc.entries[0]
    assert entry.value("filter") == "gzip -9"
    assert entry.target == "data.gz"
    assert entry.host == "data"


def test_bootstrap_entry_keeps_its_arguments():
    doc = parse_text("startup-rpi5 -v -u reg -a -W 5000\n")
    entry = doc.entries[0]
    assert entry.target == "startup-rpi5"
    assert entry.args == "-v -u reg -a -W 5000"


def test_unterminated_inline_file_is_reported():
    doc = parse_text("[+script] s = {\n    ksh\n")
    assert any(d.code == "IFSL020" for d in doc.diagnostics)


def test_include_is_processed_in_place(tmp_path):
    (tmp_path / "extra.build").write_text("[uid=3] included\n")
    (tmp_path / "buildfile").write_text("[+include] extra.build\nmain\n")
    from ifs_lint.grammar import parse_file

    doc = parse_file(str(tmp_path / "buildfile"))
    # the [+include] line itself stays in the document; the included
    # buildfile's entries are spliced in at that position
    targets = [e.target for e in doc.entries]
    assert targets == ["extra.build", "included", "main"]


def test_circular_include_is_reported(tmp_path):
    (tmp_path / "a.build").write_text("[+include] b.build\n")
    (tmp_path / "b.build").write_text("[+include] a.build\n")
    from ifs_lint.grammar import parse_file

    doc = parse_file(str(tmp_path / "a.build"))
    assert any(d.code == "IFSL023" for d in doc.diagnostics)


def test_conditional_attribute_prefix_is_accepted():
    doc = parse_text("[?+bigendian]\nfoo\n")
    token = doc.entries[0].tokens[0]
    assert token.conditional is True
    assert token.name == "bigendian"
