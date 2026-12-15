"""Checks that turn a buildfile model into findings.

Every rule below is tied to something the QNX SDP 8.0 documentation states,
and the reference is printed with each finding so the reader can verify the
rule instead of trusting this tool.  Rules are deliberately conservative:
a finding that cannot be proven from the buildfile is reported at a lower
severity rather than as an error.
"""
from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set

from . import attributes as attrs_mod
from .grammar import AttrToken, Document, Entry
from .model import (
    DEFAULT_BOOT_PATH,
    ImageNode,
    Model,
    _to_number,
    _parse_addr_space,
)

__all__ = ["Finding", "Rule", "RULES", "CheckOptions", "run_checks"]

MKIFS_URL = attrs_mod.MKIFS_DOC
BUILDING_URL = (
    "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/"
    "topic/buildfiles/buildfile.html"
)

ERROR, WARN, INFO = "error", "warn", "info"
_SEVERITY_ORDER = {ERROR: 0, WARN: 1, INFO: 2}


@dataclass
class Rule:
    code: str
    name: str
    severity: str
    summary: str
    reference: str = MKIFS_URL


RULES: Dict[str, Rule] = {}


def _rule(code: str, name: str, severity: str, summary: str, reference: str = MKIFS_URL) -> Rule:
    rule = Rule(code=code, name=name, severity=severity, summary=summary, reference=reference)
    RULES[code] = rule
    return rule


_rule("IFSL001", "unknown-attribute", ERROR,
      "Attribute name is not part of the QNX 8.0 mkifs attribute set.")
_rule("IFSL002", "attribute-needs-sign-or-value", ERROR,
      "A boolean attribute needs '+' or '-', a value attribute needs '='.")
_rule("IFSL003", "invalid-attribute-value", ERROR,
      "An attribute value is outside the documented form.")
_rule("IFSL004", "image-attribute-on-entry", INFO,
      "An image-wide attribute is attached to a single file entry, so it "
      "changes the whole image, not that file.")
_rule("IFSL005", "split-attribute-groups", ERROR,
      "Attributes must share one pair of brackets: [uid=0 gid=0], not [uid=0] [gid=0].")
_rule("IFSL006", "duplicate-target-path", ERROR,
      "Two entries define the same target path and +dupignore is not enabled.")
_rule("IFSL007", "host-file-not-found", ERROR,
      "mkifs cannot find a host file the buildfile asks for.")
_rule("IFSL008", "absolute-host-path", WARN,
      "An absolute host path ties the image to one machine; -r roots and "
      "search= keep the build reproducible.", MKIFS_URL + "#mkifs__r")
_rule("IFSL009", "backslash-path", WARN,
      "QNX recommends forward slashes even on Windows hosts; backslashes can "
      "change how a path is interpreted.", MKIFS_URL + "#mkifs__path_syntax")
_rule("IFSL010", "link-target-not-in-image", WARN,
      "A symbolic link points at a target this image does not contain.")
_rule("IFSL011", "link-without-target", ERROR,
      "type=link needs 'name=target'.")
_rule("IFSL012", "script-command-not-in-image", WARN,
      "The startup script runs a command that is neither an internal procnto "
      "command nor a file in this image.", MKIFS_URL + "#mkifs__ScriptFiles")
_rule("IFSL013", "script-command-blocks-boot", INFO,
      "A long-running program runs in the foreground without '&'; if it does "
      "not daemonize, the rest of the script never runs.",
      MKIFS_URL + "#mkifs__ScriptFiles")
_rule("IFSL014", "unknown-script-modifier", ERROR,
      "A script modifier is not one of argv0, cpu, critical, external, pri, "
      "session.", MKIFS_URL + "#mkifs__ScriptFiles")
_rule("IFSL015", "internal-command-shadowed", INFO,
      "A file in the image has the name of an internal procnto command; the "
      "script needs +external to reach it.", MKIFS_URL + "#mkifs__ScriptFiles")
_rule("IFSL016", "image-load-address-mismatch", ERROR,
      "The [image=] start address disagrees with IMAGE_LOAD_ADDR in the "
      "directory's Makefile.", MKIFS_URL + "#mkifs__image")
_rule("IFSL017", "processor-mismatch", WARN,
      "The bootfile CPU in [virtual=] disagrees with PROCESSOR in the "
      "Makefile.", MKIFS_URL + "#mkifs__virtual")
_rule("IFSL018", "zlib-compressed-bootable-image", ERROR,
      "A zlib-compressed IFS is not bootable (docs: compress=1).",
      MKIFS_URL + "#mkifs__compress")
_rule("IFSL019", "not-bootable", INFO,
      "No [virtual=] attribute, so mkifs builds a plain (non-bootable) IFS.")
_rule("IFSL020", "inline-file-unterminated", ERROR,
      "An inline file is missing its closing brace.")
_rule("IFSL021", "unparsable-line", ERROR, "The line is not valid buildfile syntax.")
_rule("IFSL022", "case-conflicting-targets", WARN,
      "Two target paths differ only by case, which collides on case-insensitive "
      "hosts and confuses readers.")
_rule("IFSL023", "include-problem", ERROR,
      "An included buildfile is missing or includes itself.",
      MKIFS_URL + "#mkifs__include")
_rule("IFSL024", "search-directory-missing", WARN,
      "A search= directory does not exist on this host.", MKIFS_URL + "#mkifs__search")
_rule("IFSL025", "perms-on-link", INFO,
      "Permission bits do not apply to a symbolic link node.")
_rule("IFSL026", "empty-script", WARN,
      "A file is marked +script but has no commands.")
_rule("IFSL027", "merged-scripts", INFO,
      "Several +script files are merged into the first one's name, in buildfile order.",
      MKIFS_URL + "#mkifs__script")
_rule("IFSL028", "image-exceeds-max-size", ERROR,
      "The image is larger than the maxsize given in [image=].",
      MKIFS_URL + "#mkifs__image")
_rule("IFSL029", "bootstrap-incomplete", WARN,
      "A bootable image's bootstrap list is missing the startup or the kernel.",
      BUILDING_URL)
_rule("IFSL030", "duplicate-image-attribute", WARN,
      "An image-wide attribute is set more than once; the last setting wins.")
_rule("IFSL031", "deprecated-attribute", WARN,
      "The attribute is documented as not implemented or superseded.",
      MKIFS_URL + "#mkifs__physical")


@dataclass
class Finding:
    code: str
    severity: str
    message: str
    path: str
    line: int
    hint: str = ""
    extra: Dict[str, object] = field(default_factory=dict)

    @property
    def rule(self) -> Rule:
        return RULES[self.code]

    def as_dict(self) -> Dict[str, object]:
        return {
            "code": self.code,
            "rule": self.rule.name,
            "severity": self.severity,
            "message": self.message,
            "path": self.path,
            "line": self.line,
            "hint": self.hint,
            "reference": self.rule.reference,
            **({"extra": self.extra} if self.extra else {}),
        }


@dataclass
class CheckOptions:
    strict: bool = False
    ignore: Sequence[str] = ()
    disabled: Set[str] = field(default_factory=set)
    allow_external_commands: Sequence[str] = ()
    host_fs: bool = True
    max_findings: int = 500


class _Context:
    def __init__(self, model: Model, options: CheckOptions) -> None:
        self.model = model
        self.options = options
        self.findings: List[Finding] = []

    # -- emission --------------------------------------------------------
    def emit(
        self,
        code: str,
        message: str,
        line: int,
        *,
        path: Optional[str] = None,
        hint: str = "",
        severity: Optional[str] = None,
        extra: Optional[Dict[str, object]] = None,
    ) -> None:
        rule = RULES[code]
        if code in self.options.disabled:
            return
        level = severity or rule.severity
        if self.options.strict and level == WARN and rule.severity == WARN:
            level = ERROR
        target = path or self.model.document.path
        if _ignored(code, message, self.options.ignore):
            return
        self.findings.append(
            Finding(
                code=code,
                severity=level,
                message=message,
                path=target,
                line=line,
                hint=hint,
                extra=extra or {},
            )
        )


def _ignored(code: str, message: str, patterns: Sequence[str]) -> bool:
    for pattern in patterns:
        if ":" in pattern:
            rule_part, _, needle = pattern.partition(":")
            if rule_part.strip() == code and needle.strip().lower() in message.lower():
                return True
        elif pattern.strip() == code:
            return True
    return False


# ---------------------------------------------------------------------------
# Entry level checks
# ---------------------------------------------------------------------------
def _check_attributes(ctx: _Context) -> None:
    model = ctx.model
    seen_image: Dict[str, AttrToken] = {}
    for entry in model.document.entries:
        # ---- split groups: [uid=0] [gid=0] file -----------------------
        if re.search(r"\]\s+\[", entry.raw.lstrip()):
            ctx.emit(
                "IFSL005",
                "attributes are split across two bracket groups; combine them "
                "into one group",
                entry.line,
                hint="[uid=0 gid=0] file",
            )
        for token in entry.tokens:
            attr = attrs_mod.lookup(token.name)
            if attr is None:
                suggestion = attrs_mod.suggest(token.name, list(attrs_mod.ATTRIBUTES) +
                                               list(attrs_mod.SCRIPT_MODIFIERS))
                hint = (
                    f"did you mean {', '.join('[' + s + ']' for s in suggestion)}?"
                    if suggestion
                    else "see docs/qnx-buildfile-reference.md for the full list"
                )
                ctx.emit(
                    "IFSL001",
                    f"[{token.raw}] is not a QNX 8.0 buildfile attribute",
                    token.line,
                    hint=hint,
                )
                continue
            # ---- sign / form ------------------------------------------
            if attr.kind == "bool" and token.sign is None:
                ctx.emit(
                    "IFSL002",
                    f"[{token.raw}] needs '+' or '-' (boolean attribute)",
                    token.line,
                    hint=f"[+{token.name}] or [-{token.name}]",
                )
                continue
            if attr.kind == "value" and token.sign is not None:
                ctx.emit(
                    "IFSL002",
                    f"[{token.raw}] is a value attribute; write {token.name}=…",
                    token.line,
                )
                continue
            if token.value is not None and attr.value_kind:
                problems = attrs_mod.validate_value(attr, token.value)
                for problem in problems:
                    ctx.emit(
                        "IFSL003",
                        f"[{token.raw}]: {problem}",
                        token.line,
                        hint=attr.doc,
                    )
            if attr.name == "physical":
                ctx.emit(
                    "IFSL031",
                    "[physical=] is documented as not implemented; use [virtual=]",
                    token.line,
                )
            if attr.scope == "image" and entry.target is not None:
                if token.name in {"virtual", "physical"}:
                    continue
                if any(t.name in {"virtual", "physical"} for t in entry.tokens):
                    continue
                ctx.emit(
                    "IFSL004",
                    f"[{token.name}] is image wide, but it is attached to the "
                    f"entry {entry.target!r}",
                    token.line,
                    severity=INFO,
                )
    # duplicate image attribute detection across attrs-only lines
    values: Dict[str, List[AttrToken]] = {}
    for entry in model.document.entries:
        if entry.target is not None:
            continue
        for token in entry.tokens:
            if token.value is not None:
                values.setdefault(token.name, []).append(token)
    for name, tokens in values.items():
        attr = attrs_mod.lookup(name)
        if attr is None or attr.scope != "image":
            continue
        distinct = {t.value for t in tokens}
        if len(distinct) > 1:
            ctx.emit(
                "IFSL030",
                f"[{name}=] is set {len(distinct)} times with different values; "
                "the last one wins",
                tokens[-1].line,
                hint=", ".join(sorted(v or "" for v in distinct)),
            )


def _check_search_paths(ctx: _Context) -> None:
    model = ctx.model
    for entry in model.document.entries:
        for token in entry.tokens:      # only the line that writes search=
            if token.name != "search" or not token.value:
                continue
            for piece in token.value.split(":"):
                if not piece or "$" in piece:
                    continue
                candidate = (
                    piece if os.path.isabs(piece) else os.path.join(model.cwd, piece)
                )
                if not os.path.isdir(candidate):
                    ctx.emit(
                        "IFSL024",
                        f"search directory {piece!r} does not exist",
                        token.line,
                    )


def _check_host_files(ctx: _Context) -> None:
    model = ctx.model
    if model.variable_host_files:
        names = sorted({(n.entry.host or n.entry.target or '') for n in model.variable_host_files if n.entry})
        ctx.emit(
            "IFSL007",
            f"{len(model.variable_host_files)} host file reference(s) use a ${{VAR}} "
            "this run could not resolve, so their presence was not checked",
            model.variable_host_files[0].entry.line if model.variable_host_files[0].entry else 1,
            severity=INFO,
            hint="pass --qnx-target DIR or --define K=V; examples: " + ", ".join(names[:3]),
            extra={"count": len(model.variable_host_files)},
        )
    informational: List[ImageNode] = []
    for node in model.missing_host_files:
        entry = node.entry
        line = entry.line if entry else 1
        host = entry.host if entry and entry.host else entry.target if entry else ""
        if entry is not None and entry.flag("optional"):
            ctx.emit(
                "IFSL007",
                f"optional host file {host!r} is missing; mkifs warns and "
                "leaves the node out of the image",
                line,
                severity=WARN,
            )
            continue
        project_local = bool(host) and ("/" in host or "\\" in host or host.startswith("."))
        if project_local or model.host_surface:
            ctx.emit(
                "IFSL007",
                f"host file {host!r} was not found",
                line,
                hint="searched the buildfile directory, search= paths, then "
                "-r/<root>/{processor}/{sbin,bin,lib}",
            )
        else:
            informational.append(node)
    if informational:
        sample = ", ".join(sorted({n.basename for n in informational})[:6])
        ctx.emit(
            "IFSL007",
            f"{len(informational)} host file(s) are not on this machine, so the "
            "image contents could not be verified (no QNX_TARGET and no -r root "
            "were given)",
            informational[0].entry.line if informational[0].entry else 1,
            severity=INFO,
            hint=f"examples: {sample}" + ("…" if len(informational) > 6 else ""),
            extra={"count": len(informational)},
        )

    for node in model.nodes:
        if node.host is None or node.entry is None:
            continue
        raw_host = node.entry.host or node.entry.target or ""
        if os.path.isabs(raw_host):
            ctx.emit(
                "IFSL008",
                f"absolute host path {raw_host!r} makes the image specific to "
                "this machine",
                node.entry.line,
                severity=INFO,
            )
        if "\\" in raw_host:
            ctx.emit(
                "IFSL009",
                f"host path {raw_host!r} contains a backslash",
                node.entry.line,
            )
        if node.kind == "link" and node.perms:
            ctx.emit("IFSL025", "perms= has no effect on a symbolic link", node.entry.line)


def _check_structure(ctx: _Context) -> None:
    model = ctx.model
    by_path: Dict[str, List[ImageNode]] = {}
    for node in model.nodes:
        by_path.setdefault(node.path, []).append(node)

    for path, nodes in by_path.items():
        explicit = [n for n in nodes if n.origin == "explicit"]
        if len(explicit) < 2:
            continue
        entries = [n.entry for n in explicit if n.entry is not None]
        flags = [e.flag("dupignore") for e in entries]
        if all(flags):
            ctx.emit(
                "IFSL006",
                f"{path} is defined {len(explicit)} times with +dupignore; the "
                "first definition is used",
                entries[0].line,
                severity=INFO,
            )
        elif any(flags):
            ctx.emit(
                "IFSL006",
                f"{path} is defined {len(explicit)} times; the entry without "
                "+dupignore is the one that is kept",
                entries[-1].line,
                severity=INFO,
            )
        else:
            ctx.emit(
                "IFSL006",
                f"{path} is defined {len(explicit)} times and none of the "
                "entries sets +dupignore, which makes mkifs stop with an error",
                entries[-1].line,
                hint="add +dupignore, or remove one of the entries",
            )

    seen: Dict[str, str] = {}
    for node in model.nodes:
        if node.kind in ("link",):
            continue
        lowered = node.path.lower()
        if lowered in seen and seen[lowered] != node.path:
            ctx.emit(
                "IFSL022",
                f"{node.path} and {seen[lowered]} differ only by case",
                node.entry.line if node.entry else 1,
            )
        else:
            seen[lowered] = node.path


def _check_links(ctx: _Context) -> None:
    model = ctx.model
    script_paths = _runtime_paths(model)
    paths = model.path_set
    for node in model.nodes:
        if node.kind != "link":
            continue
        line = node.entry.line if node.entry else 1
        target = (node.link_target or "").strip()
        if not target:
            ctx.emit(
                "IFSL011",
                f"symbolic link {node.path} has no target; write "
                f"[type=link] {os.path.basename(node.path)}=<target>",
                line,
            )
            continue
        resolved = (
            target
            if target.startswith("/")
            else os.path.normpath(os.path.join(os.path.dirname(node.path), target))
        )
        if resolved in paths or resolved in script_paths:
            continue
        severity = WARN if not target.startswith("/") else INFO
        ctx.emit(
            "IFSL010",
            f"{node.path} -> {target}: the target is not a node of this image",
            line,
            severity=severity,
            hint="it may be created at runtime by a driver or another filesystem; "
            "otherwise the link dangles",
        )


def _runtime_paths(model: Model) -> Set[str]:
    """Paths that the startup script itself creates (procmgr_symlink, mounts)."""
    made: Set[str] = set()
    for unit in model.scripts:
        for command in unit.commands:
            if command.command == "procmgr_symlink" and command.arguments:
                for piece in command.arguments.split():
                    if piece.startswith("/"):
                        made.add(piece)
    return made


def _check_scripts(ctx: _Context) -> None:
    model = ctx.model
    units = model.scripts
    if len(units) > 1:
        names = ", ".join(os.path.basename(u.node.path) for u in units)
        ctx.emit(
            "IFSL027",
            f"{len(units)} +script files are merged into one script ({names})",
            units[0].node.entry.line if units[0].node.entry else 1,
            severity=INFO,
        )
    internal_files = {
        node.basename
        for node in model.nodes
        if node.kind in ("file", "script") and node.basename in attrs_mod.INTERNAL_SCRIPT_COMMANDS
    }
    used_internal = {
        command.command
        for unit in units
        for command in unit.commands
        if command.is_internal
    }
    for name in sorted(internal_files - used_internal):
        ctx.emit(
            "IFSL015",
            f"the image contains a file named {name!r}, which is also an "
            "internal procnto command; the script will run the internal one",
            1,
            severity=INFO,
        )

    for unit in units:
        entry_line = unit.node.entry.line if unit.node.entry else 1
        if not unit.commands:
            ctx.emit(
                "IFSL026",
                f"{unit.node.path} is marked +script but contains no commands",
                entry_line,
            )
        for index, command in enumerate(unit.commands):
            for token in command.modifiers:
                modifier = attrs_mod.SCRIPT_MODIFIERS.get(token.name)
                if modifier is None:
                    suggestion = attrs_mod.suggest(token.name, list(attrs_mod.SCRIPT_MODIFIERS))
                    ctx.emit(
                        "IFSL014",
                        f"[{token.raw}] is not a script modifier",
                        command.line,
                        hint=("did you mean " + ", ".join(suggestion) + "?") if suggestion
                        else "valid: argv0= cpu= critical external pri= session",
                    )
                    continue
                if modifier.kind == "bool" and token.sign is None:
                    ctx.emit("IFSL014", f"[{token.raw}] needs '+' or '-'", command.line)
                if modifier.kind == "value" and token.value is not None:
                    for problem in attrs_mod.validate_value(modifier, token.value):
                        ctx.emit(
                            "IFSL014",
                            f"[{token.raw}]: {problem}",
                            command.line,
                        )
            if command.is_internal:
                continue
            node = model.resolve_command(command.command, unit.path_env)
            if node is None:
                if command.command in set(ctx.options.allow_external_commands):
                    continue
                ctx.emit(
                    "IFSL012",
                    f"startup script runs {command.command!r}, which is not in "
                    "this image and is not an internal command",
                    command.line,
                    hint="add the binary to the image, or mount the filesystem "
                    "that provides it before this line",
                )
                continue
            if not command.background and index + 1 < len(unit.commands):
                # only shells are certain to stay in the foreground; resource
                # managers detach on their own, so flagging them would be noise
                if command.command in {"ksh", "sh", "bash", "esh", "osh"} and not command.arguments:
                    ctx.emit(
                        "IFSL013",
                        f"{command.command!r} starts an interactive shell in the foreground; "
                        "the following lines run only after it exits",
                        command.line,
                        severity=WARN,
                    )


def _check_image(ctx: _Context) -> None:
    model = ctx.model
    if not model.bootable:
        ctx.emit(
            "IFSL019",
            "no [virtual=] attribute: mkifs builds a plain IFS that cannot be booted",
            1,
            severity=INFO,
        )
    else:
        commands = [c.command for c in model.boot_commands]
        if not commands:
            ctx.emit(
                "IFSL029",
                "[virtual=] is set but the bootstrap list is empty",
                1,
            )
        else:
            if not any(c.startswith("startup-") for c in commands):
                ctx.emit(
                    "IFSL029",
                    "the bootstrap list has no startup-* binary",
                    model.boot_commands[0].line,
                )
            if not any(c.startswith("procnto") for c in commands):
                ctx.emit(
                    "IFSL029",
                    "the bootstrap list has no procnto-* kernel",
                    model.boot_commands[0].line,
                )

    compress = model.image_values.get("compress")
    if model.bootable and compress in ("1", "zlib"):
        ctx.emit(
            "IFSL018",
            f"compress={compress} (zlib) cannot be used for a bootable image",
            1,
        )

    # ---- [image=] against the Makefile --------------------------------
    image_value = model.image_values.get("image")
    if image_value:
        parts = _parse_addr_space(image_value)
        start = _to_number(parts.get("start"))
        makefile_addr = _to_number(model.makefile_vars.get("IMAGE_LOAD_ADDR"))
        if start is not None and makefile_addr is not None and start != makefile_addr:
            ctx.emit(
                "IFSL016",
                f"[image={parts.get('start')}] does not match IMAGE_LOAD_ADDR = "
                f"{model.makefile_vars.get('IMAGE_LOAD_ADDR')} in the Makefile",
                1,
                hint="the BSP Makefile documents that these two values must match",
            )
        maximum = _to_number(parts.get("max"))
        if maximum is not None and any(n.size is not None for n in model.nodes):
            if model.total_size > maximum:
                ctx.emit(
                    "IFSL028",
                    f"estimated image size {model.total_size} bytes exceeds the "
                    f"maxsize {maximum} bytes given in [image=]",
                    1,
                )

    # ---- [virtual=] CPU against PROCESSOR ----------------------------
    virtual = model.image_values.get("virtual")
    if virtual:
        cpu = virtual.split(",")[0].strip()
        if "," in virtual and not cpu.startswith(("/", "$")):
            expected = model.makefile_vars.get("PROCESSOR") or model.processor
            normalise = lambda s: s[:-2] if s.endswith(("le", "be")) else s
            if normalise(cpu) != normalise(expected):
                ctx.emit(
                    "IFSL017",
                    f"[virtual={cpu},…] builds a {cpu} image but PROCESSOR is "
                    f"{expected}",
                    1,
                )


def _check_parse_diagnostics(ctx: _Context) -> None:
    for diagnostic in ctx.model.document.diagnostics:
        ctx.emit(
            diagnostic.code if diagnostic.code in RULES else "IFSL021",
            diagnostic.message,
            diagnostic.line,
            path=diagnostic.path,
            hint=diagnostic.hint,
            severity=ERROR,
        )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def run_checks(model: Model, options: Optional[CheckOptions] = None) -> List[Finding]:
    options = options or CheckOptions()
    ctx = _Context(model, options)
    _check_parse_diagnostics(ctx)
    _check_attributes(ctx)
    _check_search_paths(ctx)
    _check_host_files(ctx)
    _check_structure(ctx)
    _check_links(ctx)
    _check_scripts(ctx)
    _check_image(ctx)
    findings = sorted(
        ctx.findings,
        key=lambda f: (_SEVERITY_ORDER.get(f.severity, 9), f.path, f.line, f.code),
    )
    return findings[: options.max_findings]
