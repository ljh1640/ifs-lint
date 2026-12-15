#!/usr/bin/env python3
"""Regenerate the reference chapters from the code.

The attribute table and the rule list are the two places where documentation
and code drift apart, so both are generated from their single source of truth:

    python3 tools/gen_docs.py

writes docs/qnx-buildfile-reference.md and docs/rule-reference.md.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ifs_lint import attributes as A  # noqa: E402
from ifs_lint.checks import RULES  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DOC_SOURCE = (
    "QNX SDP 8.0 Utilities Reference, `mkifs` "
    "(https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/"
    "topic/m/mkifs.html) and the Building Embedded Systems guide, "
    "*OS Image Buildfiles* chapter."
)


def attributes_doc() -> str:
    lines = [
        "# QNX 8.0 buildfile reference",
        "",
        "Everything in this chapter is taken from the QNX SDP 8.0 documentation "
        "set. It exists because the QNX manual is the authority and this tool "
        "should never be the only place a rule comes from: each finding names "
        "the section below that justifies it.",
        "",
        f"Source: {DOC_SOURCE}",
        "",
        "## Line forms",
        "",
        "A buildfile is a line-oriented list of file specifications. Each line is "
        "`[attributes] file_specification`, and both halves are optional:",
        "",
        "| form | meaning |",
        "| --- | --- |",
        "| `path` | copy the host file, landing at `mount` + `prefix` + `path` |",
        "| `target=host` | copy `host` to the target path `target` |",
        "| `target={ … }` | create the file from the lines between the braces |",
        "| `binary arg arg` | bootstrap section: the binary and its arguments |",
        "| `[attribute]` alone | set the attribute for every following entry |",
        "",
        "An attribute on the same line as a file applies to that file only; an "
        "attribute on a line of its own stays in effect until it is changed. "
        "Attributes must share one pair of brackets — `[uid=0 gid=0] file` is "
        "correct, `[uid=0] [gid=0] file` is not.",
        "",
        "## Attribute set",
        "",
        A.as_markdown_table(),
        "",
        "## Script modifiers",
        "",
        "Inside a `+script` file, a line may begin with a bracket group that "
        "changes how the command runs:",
        "",
        "| Modifier | Form | Meaning |",
        "| --- | --- | --- |",
    ]
    for name in sorted(A.SCRIPT_MODIFIERS):
        modifier = A.SCRIPT_MODIFIERS[name]
        form = f"`+{name}` / `-{name}`" if modifier.kind == "bool" else f"`{name}=…`"
        lines.append(f"| `{name}` | {form} | {modifier.doc} |")
    lines += [
        "",
        "## Internal script commands",
        "",
        "The process manager interprets these itself, so they need no file in the "
        "image: " + ", ".join(f"`{c}`" for c in sorted(A.INTERNAL_SCRIPT_COMMANDS)) + ".",
        "Everything else in a script must be an executable that already exists in "
        "the image, or on a filesystem mounted before that line runs.",
        "",
        "## Image layout rules the model reproduces",
        "",
        "1. `prefix` defaults to `proc/boot` for a bootable image (one with "
        "`virtual=` or `physical=`) and to the empty string otherwise.",
        "2. A target path beginning with `/` is absolute and ignores `prefix`.",
        "3. `mount` defaults to `/` and is prepended to the prefixed path.",
        "4. A host *directory* named as a source is imported recursively; `drop=` "
        "patterns exclude files by name during that import.",
        "5. `autolink` (on by default) adds the version-less name of a shared "
        "object as a symbolic link, unless that name is already defined.",
        "6. A second entry for the same target path is an error unless one side "
        "sets `+dupignore`.",
        "",
        "## Where mkifs looks for a host file",
        "",
        "1. the current directory (or `cd=` if given),",
        "2. each directory of `search=`,",
        "3. for a bare name, `-r` root paths: `root/{processor}/sbin`, "
        "`…/usr/sbin`, `…/boot/sys`, `…/bin`, `…/usr/bin`, `…/lib`, "
        "`…/lib/dll`, `…/usr/lib`,",
        "4. the same layout under `$QNX_TARGET`.",
        "",
        "`ifs-lint` follows the same order, which is why `--root` and "
        "`--qnx-target` change which files it can vouch for.",
        "",
    ]
    return "\n".join(lines)


def rules_doc() -> str:
    lines = [
        "# Rule reference",
        "",
        "Each rule names the documentation that justifies it. `ifs-lint rules` "
        "prints this list; `ifs-lint explain <attribute>` explains a single "
        "attribute.",
        "",
        "| code | level | check | what it means |",
        "| --- | --- | --- | --- |",
    ]
    for code, rule in sorted(RULES.items()):
        lines.append(f"| `{code}` | {rule.severity} | {rule.name} | {rule.summary} |")
    lines += [
        "",
        "## Levels",
        "",
        "- **error** — the image mkifs would build is wrong, or mkifs would stop.",
        "- **warning** — the image builds, but something is likely to bite: a file "
        "that will be missing, a link that will dangle, a script command that will "
        "not be found.",
        "- **info** — a fact worth knowing about the image; never fails a run "
        "unless you pass `--strict`.",
        "",
        "## Suppressing a rule",
        "",
        "```",
        "ifs-lint check images/rpi5.build --ignore IFSL012:ssh",
        "ifs-lint check images/rpi5.build --disable IFSL010",
        "```",
        "",
        "or in `.ifslint.json` next to the buildfile:",
        "",
        "```json",
        "{",
        '  "disable": ["IFSL010"],',
        '  "ignore": ["IFSL012:from-the-disk"],',
        '  "allow_external_commands": ["ntoarm-safe"],',
        '  "processor": "aarch64le",',
        '  "search_paths": ["../install"]',
        "}",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    with open(os.path.join(ROOT, "docs", "qnx-buildfile-reference.md"), "w",
              encoding="utf-8") as handle:
        handle.write(attributes_doc())
    with open(os.path.join(ROOT, "docs", "rule-reference.md"), "w",
              encoding="utf-8") as handle:
        handle.write(rules_doc())
    print("docs regenerated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
