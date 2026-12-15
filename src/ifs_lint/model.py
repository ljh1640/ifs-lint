"""Turn a parsed buildfile into the image it describes.

The QNX ``mkifs`` manual defines a handful of rules that only make sense once
you look at the whole image: the default ``prefix`` depends on whether the
image is bootable, relative names land under ``mount``/``prefix``, a host
directory import pulls in every file below it, ``+script`` files are merged in
order, and a bootable image starts a bootstrap binary list.  This module
reproduces those rules so that checks and the manifest can work on a real
image model instead of on raw text.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import attributes as attrs_mod
from .grammar import AttrToken, Document, Entry, _split_bracket_group, _split_tokens, _make_token, _strip_comment

__all__ = [
    "ImageNode",
    "ScriptCommand",
    "ScriptUnit",
    "BootCommand",
    "Model",
    "build_model",
]

#: Directory layout mkifs searches under a ``-r`` root (docs: -r rootdir).
ROOT_LAYOUT = (
    "{processor}/sbin",
    "{processor}/usr/sbin",
    "{processor}/boot/sys",
    "{processor_base}/boot/sys",
    "{processor}/bin",
    "{processor}/usr/bin",
    "{processor}/lib",
    "{processor}/lib/dll",
    "{processor}/usr/lib",
)

DEFAULT_BOOT_PATH = [
    "/proc/boot",
    "/sbin",
    "/bin",
    "/usr/bin",
    "/usr/sbin",
    "/usr/libexec",
]

_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_VAR_REF = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?")


@dataclass
class ImageNode:
    """One node that will exist in the image filesystem."""

    path: str                       # full target path, e.g. /proc/boot/ksh
    kind: str = "file"              # file | dir | link | fifo | script | boot
    host: Optional[str] = None      # resolved host path, if any
    size: Optional[int] = None
    uid: Optional[str] = None
    gid: Optional[str] = None
    perms: Optional[str] = None
    link_target: Optional[str] = None
    entry: Optional[Entry] = None
    arguments: str = ""             # bootstrap command line arguments
    origin: str = "explicit"        # explicit | import | autolink

    @property
    def basename(self) -> str:
        return os.path.basename(self.path.rstrip("/"))

    def as_dict(self) -> Dict[str, object]:
        return {
            "path": self.path,
            "kind": self.kind,
            "host": self.host,
            "size": self.size,
            "uid": self.uid,
            "gid": self.gid,
            "perms": self.perms,
            "link_target": self.link_target,
            "arguments": self.arguments,
            "line": self.entry.line if self.entry else None,
            "origin": self.origin,
        }


@dataclass
class ScriptCommand:
    line: int
    command: str
    arguments: str = ""
    background: bool = False
    modifiers: List[AttrToken] = field(default_factory=list)
    raw: str = ""

    @property
    def is_internal(self) -> bool:
        return self.command in attrs_mod.INTERNAL_SCRIPT_COMMANDS


@dataclass
class ScriptUnit:
    node: ImageNode
    commands: List[ScriptCommand] = field(default_factory=list)
    path_env: List[str] = field(default_factory=list)


@dataclass
class BootCommand:
    line: int
    command: str
    arguments: str = ""


@dataclass
class Model:
    document: Document
    cwd: str
    processor: str
    root: Optional[str] = None
    qnx_target: Optional[str] = None
    nodes: List[ImageNode] = field(default_factory=list)
    scripts: List[ScriptUnit] = field(default_factory=list)
    boot_commands: List[BootCommand] = field(default_factory=list)
    image_values: Dict[str, str] = field(default_factory=dict)
    bootable: bool = False
    prefix: str = ""
    mount: str = "/"
    makefile_vars: Dict[str, str] = field(default_factory=dict)
    missing_host_files: List[ImageNode] = field(default_factory=list)
    variable_host_files: List[ImageNode] = field(default_factory=list)
    host_surface: bool = False

    # -- lookups ---------------------------------------------------------
    @property
    def path_set(self) -> set:
        return {node.path for node in self.nodes}

    def nodes_at(self, path: str) -> List[ImageNode]:
        return [node for node in self.nodes if node.path == path]

    @property
    def total_size(self) -> int:
        return sum(node.size or 0 for node in self.nodes)

    def resolve_command(self, command: str, search_paths: Sequence[str]) -> Optional[ImageNode]:
        """Return the image node that *command* would execute, if any."""
        if "/" in command:
            target = command if command.startswith("/") else "/" + command
            for node in self.nodes:
                if node.path == target:
                    return node
            return None
        for directory in search_paths:
            candidate = os.path.join(directory, command)
            for node in self.nodes:
                if node.path == candidate:
                    return node
        # a bare name may also be a bootstrap binary such as procnto-smp-instr
        for node in self.nodes:
            if node.kind == "boot" and node.basename == command:
                return node
        return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _processor_base(processor: str) -> str:
    return processor[:-2] if processor.endswith(("le", "be")) else processor


def _expand_vars(value: str, variables: Dict[str, str]) -> str:
    def repl(match: "re.Match[str]") -> str:
        return variables.get(match.group(1), match.group(0))

    return _VAR_REF.sub(repl, value)


def unexpanded(value: Optional[str], variables: Dict[str, str]) -> bool:
    """True when *value* still holds a ${VAR} this run cannot resolve."""
    if not value:
        return False
    for name in _VAR_REF.findall(value):
        if not variables.get(name):
            return True
    return False


def _join_target(mount: str, prefix: str, name: str) -> str:
    if name.startswith("/"):
        base = name
    else:
        base = "/" + "/".join(p for p in (prefix, name) if p)
    mount = mount.rstrip("/")
    if not mount:
        return os.path.normpath(base)
    if base == mount or base.startswith(mount + "/"):
        return os.path.normpath(base)
    return os.path.normpath(mount + base)


def _parse_addr_space(value: str) -> Dict[str, Optional[str]]:
    out: Dict[str, Optional[str]] = {"start": None, "end": None, "max": None, "total": None, "align": None}
    if not value:
        return out
    rest = value
    align = None
    if "%" in rest:
        rest, _, align = rest.partition("%")
        out["align"] = align.strip()
    if "=" in rest:
        rest, _, total = rest.partition("=")
        out["total"] = total.strip()
    if "," in rest:
        rest, _, maximum = rest.partition(",")
        out["max"] = maximum.strip()
    if "-" in rest:
        start, _, end = rest.partition("-")
        out["start"] = start.strip() or None
        out["end"] = end.strip() or None
    else:
        out["start"] = rest.strip() or None
    return out


def _to_number(token: Optional[str]) -> Optional[int]:
    if not token:
        return None
    token = token.strip()
    multiplier = 1
    if token[-1:].lower() in ("k", "m", "g"):
        multiplier = {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[token[-1].lower()]
        token = token[:-1]
    try:
        return int(token, 0) * multiplier
    except ValueError:
        return None


def parse_script(
    lines: Iterable[str],
    *,
    first_line: int = 0,
    path_env: List[str],
) -> List[ScriptCommand]:
    """Parse the body of a ``+script`` file into commands."""
    commands: List[ScriptCommand] = []
    for offset, raw in enumerate(lines):
        text = raw.rstrip()
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        tokens: List[AttrToken] = []
        idx = 0
        while idx < len(text) and text[idx] in " \t":
            idx += 1
        while idx < len(text) and text[idx] == "[":
            inner, nxt = _split_bracket_group(text, idx)
            if nxt <= idx:
                break
            for piece in _split_tokens(inner):
                tokens.append(_make_token(piece, first_line + offset, idx))
            idx = nxt
            while idx < len(text) and text[idx] in " \t":
                idx += 1
        body = text[idx:].strip()
        if not body:
            continue
        background = body.endswith("&")
        if background:
            body = body[:-1].strip()
        fields = body.split()
        # leading VAR=value tokens are environment assignments, not a command
        while fields and _ENV_ASSIGN.match(fields[0]):
            name, _, value = fields[0].partition("=")
            if name == "PATH" and value:
                path_env[:] = [p for p in value.split(":") if p]
            fields.pop(0)
        if not fields:
            continue
        commands.append(
            ScriptCommand(
                line=first_line + offset,
                command=fields[0],
                arguments=" ".join(fields[1:]),
                background=background,
                modifiers=tokens,
                raw=text.strip(),
            )
        )
    return commands


def _read_makefile_vars(directory: str, depth: int = 1) -> Dict[str, str]:
    """Read simple ``KEY = value`` assignments from a QNX-style Makefile."""
    out: Dict[str, str] = {}
    candidate = os.path.join(directory, "Makefile")
    if not os.path.isfile(candidate):
        return out
    assignment = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:+?]?=\s*(.+?)\s*$")
    try:
        with open(candidate, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.lstrip().startswith("#"):
                    continue
                match = assignment.match(line)
                if match:
                    out.setdefault(match.group(1), match.group(2).strip())
    except OSError:  # pragma: no cover
        return out
    return out


# ---------------------------------------------------------------------------
# Model construction
# ---------------------------------------------------------------------------
def build_model(
    document: Document,
    *,
    cwd: Optional[str] = None,
    processor: str = "aarch64le",
    root: Optional[str] = None,
    qnx_target: Optional[str] = None,
    search_paths: Optional[Sequence[str]] = None,
    host_fs: bool = True,
    variables: Optional[Dict[str, str]] = None,
    import_depth: int = 3,
    import_limit: int = 4000,
) -> Model:
    cwd = cwd or os.path.dirname(os.path.abspath(document.path)) or os.getcwd()
    variables = dict(variables or {})
    variables.setdefault("QNX_TARGET", qnx_target or "")
    variables.setdefault("PROCESSOR", processor)

    model = Model(
        document=document,
        cwd=cwd,
        processor=processor,
        root=root,
        qnx_target=qnx_target,
    )
    model.host_surface = bool(root or qnx_target)

    # ---- image level attributes ---------------------------------------
    # An image-wide attribute is global to the build no matter which line
    # carries it: the bootstrap section normally writes it on the line of the
    # bootfile entry itself, e.g. [virtual=aarch64le,elf +compress] .boot = {
    for entry in document.entries:
        for token in entry.all_tokens:
            if token.value is None:
                continue
            attr = attrs_mod.lookup(token.name)
            if attr is None or attr.scope != "image":
                continue
            model.image_values[token.name] = _expand_vars(token.value, variables)

    virtual_value = model.image_values.get("virtual") or model.image_values.get("physical")
    model.bootable = bool(virtual_value)
    prefix_value = model.image_values.get("prefix")
    if prefix_value is None:
        model.prefix = "proc/boot" if model.bootable else ""
    else:
        model.prefix = prefix_value.strip("/")
    mount_value = model.image_values.get("mount")
    model.mount = (mount_value or "/").strip() or "/"

    model.makefile_vars = _read_makefile_vars(cwd)

    # ---- entries -------------------------------------------------------
    search_from_attrs: List[str] = list(search_paths or [])
    for entry in document.entries:
        if entry.target is None:
            token = entry.get("search")
            if token and token.value:
                search_from_attrs = [p for p in token.value.split(":") if p]
            continue
        nodes = _nodes_for_entry(
            model,
            entry,
            search_from_attrs,
            variables,
            host_fs=host_fs,
            import_depth=import_depth,
            import_limit=import_limit,
        )
        model.nodes.extend(nodes)

    # ---- scripts -------------------------------------------------------
    script_nodes = [node for node in model.nodes if node.kind == "script"]
    merged_paths: List[str] = []
    for node in script_nodes:
        lines: List[str] = []
        first_line = node.entry.line if node.entry else 0
        if node.entry is not None and node.entry.inline is not None:
            lines = node.entry.inline.unescaped_lines()
        elif node.host and os.path.isfile(node.host):
            try:
                with open(node.host, "r", encoding="utf-8", errors="replace") as handle:
                    lines = handle.read().splitlines()
            except OSError:  # pragma: no cover
                lines = []
            first_line = 1
        path_env: List[str] = []
        commands = parse_script(lines, first_line=first_line, path_env=path_env)
        unit_paths = path_env or list(DEFAULT_BOOT_PATH)
        model.scripts.append(ScriptUnit(node=node, commands=commands, path_env=unit_paths))
        merged_paths.extend(unit_paths)

    # ---- bootstrap -----------------------------------------------------
    for node in model.nodes:
        if node.kind != "boot" or node.entry is None or node.entry.inline is None:
            continue
        for offset, line in enumerate(node.entry.inline.unescaped_lines()):
            text = _strip_comment(line).strip()
            if not text or text.startswith("#"):
                continue
            fields = text.split()
            while fields and _ENV_ASSIGN.match(fields[0]):
                fields.pop(0)
            if not fields:
                continue
            model.boot_commands.append(
                BootCommand(
                    line=node.entry.inline.start_line + 1 + offset,
                    command=fields[0],
                    arguments=" ".join(fields[1:]),
                )
            )

    # ---- synthesise autolink version-less names -----------------------
    _apply_autolink(model)
    return model


def _nodes_for_entry(
    model: Model,
    entry: Entry,
    search_paths: Sequence[str],
    variables: Dict[str, str],
    *,
    host_fs: bool,
    import_depth: int,
    import_limit: int,
) -> List[ImageNode]:
    assert entry.target is not None
    tokens = entry.attr_map()
    include_token = tokens.get("include")
    if include_token is not None and include_token.sign == "+":
        # [+include] adds the file to the buildfile stream, not to the image
        return []
    type_token = tokens.get("type")
    type_value = type_token.value if type_token and type_token.value else None

    name = _expand_vars(entry.target, variables)
    path = _join_target(model.mount, model.prefix, name)

    # --- symbolic link --------------------------------------------------
    if type_value == "link":
        return [
            ImageNode(
                path=path,
                kind="link",
                # a bare path with type=link names a link whose target was
                # never written; only "target=link_target" carries one
                link_target=(
                    (entry.host or "").strip()
                    if entry.host is not None and entry.host != entry.target
                    else ""
                ),
                uid=_value(tokens, "uid"),
                gid=_value(tokens, "gid"),
                perms=_value(tokens, "perms"),
                entry=entry,
            )
        ]
    if type_value == "dir":
        return [ImageNode(path=path, kind="dir", entry=entry, perms=_value(tokens, "perms"))]

    # --- inline file ----------------------------------------------------
    if entry.inline is not None:
        kind = "boot" if tokens.get("virtual") or tokens.get("physical") else "file"
        if entry.flag("script"):
            kind = "script"
        text = entry.inline.text
        return [
            ImageNode(
                path=path,
                kind=kind,
                host=None,
                size=len(text.encode("utf-8")),
                uid=_value(tokens, "uid"),
                gid=_value(tokens, "gid"),
                perms=_value(tokens, "perms"),
                entry=entry,
                origin="explicit",
            )
        ]

    # --- host file or directory import ----------------------------------
    host_value = entry.host if entry.host is not None else entry.target
    cd_value = _value(tokens, "cd")
    base_dir = os.path.join(model.cwd, _expand_vars(cd_value, variables)) if cd_value else model.cwd
    unresolved_variable = unexpanded(host_value, variables)
    resolved = (
        _resolve_host(model, host_value, base_dir, search_paths)
        if host_fs and not unresolved_variable
        else None
    )

    if type_value == "fifo":
        return [ImageNode(path=path, kind="fifo", entry=entry)]

    if resolved and os.path.isdir(resolved):
        nodes = [
            ImageNode(
                path=path,
                kind="dir",
                host=resolved,
                entry=entry,
                perms=_value(tokens, "perms"),
            )
        ]
        drop_patterns = _drop_patterns(tokens)
        nodes.extend(
            _import_directory(
                model,
                resolved,
                path,
                entry,
                tokens,
                drop_patterns,
                depth=import_depth,
                limit=import_limit,
            )
        )
        return nodes

    kind = "script" if entry.flag("script") else "file"
    node = ImageNode(
        path=path,
        kind=kind,
        host=resolved,
        size=os.path.getsize(resolved) if resolved and os.path.isfile(resolved) else None,
        uid=_value(tokens, "uid"),
        gid=_value(tokens, "gid"),
        perms=_value(tokens, "perms"),
        entry=entry,
        arguments=entry.args,
    )
    if resolved is None and host_fs:
        if unresolved_variable:
            model.variable_host_files.append(node)
        else:
            model.missing_host_files.append(node)
    return [node]


def _value(tokens: Dict[str, AttrToken], name: str) -> Optional[str]:
    token = tokens.get(name)
    if token is None:
        return None
    return token.value if token.value is not None else ("+" if token.enabled else "-")


def _drop_patterns(tokens: Dict[str, AttrToken]) -> List[str]:
    token = tokens.get("drop")
    if token is None or not token.value:
        return []
    return [piece for piece in token.value.split("|") if piece]


def _import_directory(
    model: Model,
    host_root: str,
    target_root: str,
    entry: Entry,
    tokens: Dict[str, AttrToken],
    drop_patterns: Sequence[str],
    *,
    depth: int,
    limit: int,
) -> List[ImageNode]:
    """Reproduce a recursive host directory import (bounded)."""
    import fnmatch

    out: List[ImageNode] = []
    host_root = os.path.abspath(host_root)
    for dirpath, dirnames, filenames in os.walk(host_root):
        relative = os.path.relpath(dirpath, host_root)
        level = 0 if relative == "." else relative.count(os.sep) + 1
        if level >= depth:
            dirnames[:] = []
        dirnames.sort()
        for name in sorted(filenames):
            if any(fnmatch.fnmatchcase(name, pattern) for pattern in drop_patterns):
                continue
            host_path = os.path.join(dirpath, name)
            rel = os.path.relpath(host_path, host_root)
            target = os.path.join(target_root, rel)
            out.append(
                ImageNode(
                    path=os.path.normpath(target),
                    kind="file",
                    host=host_path,
                    size=os.path.getsize(host_path) if os.path.isfile(host_path) else None,
                    uid=_value(tokens, "uid"),
                    gid=_value(tokens, "gid"),
                    perms=_value(tokens, "perms"),
                    entry=entry,
                    origin="import",
                )
            )
            if len(out) >= limit:
                return out
    return out


def _resolve_host(
    model: Model, host_value: str, base_dir: str, search_paths: Sequence[str]
) -> Optional[str]:
    if not host_value:
        return None
    candidate = host_value
    if os.path.isabs(candidate):
        return candidate if os.path.exists(candidate) else None
    local = os.path.join(base_dir, candidate)
    if os.path.exists(local):
        return os.path.normpath(local)
    for directory in search_paths:
        option = os.path.join(directory, candidate)
        if os.path.exists(option):
            return os.path.normpath(option)
    # mkifs then searches the -r roots / QNX_TARGET default paths, for bare
    # names and for relative paths that carry a directory component alike
    if not os.path.isabs(candidate):
        bases: List[str] = []
        if model.root:
            bases.append(model.root)
        if model.qnx_target:
            bases.append(model.qnx_target)
        for base in bases:
            for layout in ROOT_LAYOUT:
                option = os.path.join(
                    base,
                    layout.format(
                        processor=model.processor,
                        processor_base=_processor_base(model.processor),
                    ),
                    candidate,
                )
                if os.path.exists(option):
                    return os.path.normpath(option)
    return None


def _apply_autolink(model: Model) -> None:
    """Add the version-less symlink mkifs creates for shared objects."""
    last_sign: Optional[str] = None
    for entry in model.document.entries:
        for token in entry.all_tokens:
            if token.name == "autolink" and token.sign is not None:
                last_sign = token.sign
    if last_sign == "-":
        return
    existing = {node.path for node in model.nodes}
    extra: List[ImageNode] = []
    pattern = re.compile(r"^(?P<base>.+?)\.so(?:\.(?P<version>\d+(?:\.\d+)*))?$")
    for node in model.nodes:
        if node.kind != "file":
            continue
        match = pattern.match(node.basename)
        if not match or match.group("version") is None:
            continue
        link_name = os.path.join(os.path.dirname(node.path), match.group("base") + ".so")
        if link_name in existing:
            continue
        existing.add(link_name)
        extra.append(
            ImageNode(
                path=link_name,
                kind="link",
                link_target=node.basename,
                entry=node.entry,
                origin="autolink",
            )
        )
    model.nodes.extend(extra)
