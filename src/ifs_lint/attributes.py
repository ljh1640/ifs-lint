"""The QNX 8.0 ``mkifs``/``mkefs`` buildfile attribute registry.

Every entry below is taken from the QNX SDP 8.0 Utilities Reference for
``mkifs`` (https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/
topic/m/mkifs.html, page updated 2026-11-05) and the Building Embedded
Systems guide's buildfile chapters.  The registry is what turns a buildfile
from "text that happens to compile" into something that can be checked
before a licensed ``mkifs`` run.

Field meanings
--------------
name        attribute name as written in the buildfile
kind        "bool"   -> ``[+name]`` / ``[-name]`` (also ``?+name``)
            "value"  -> ``[name=value]``
scope       "image"  -> applies to the image as a whole
            "entry"  -> applies to the file entry it is attached to
            "both"   -> meaningful in either position
value_kind  how the value is validated (see ``validators``)
doc         one-line meaning, paraphrased from the QNX documentation
"""
from __future__ import annotations

import re
from typing import Callable, Dict, Iterable, List, Optional

__all__ = [
    "Attribute",
    "ATTRIBUTES",
    "BOOLEAN_ATTRIBUTES",
    "SCRIPT_MODIFIERS",
    "INTERNAL_SCRIPT_COMMANDS",
    "lookup",
    "suggest",
]

MKIFS_DOC = (
    "https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/"
    "topic/m/mkifs.html"
)


class Attribute:
    __slots__ = ("name", "kind", "scope", "value_kind", "doc", "anchor", "notes")

    def __init__(
        self,
        name: str,
        kind: str,
        scope: str,
        value_kind: Optional[str],
        doc: str,
        anchor: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> None:
        self.name = name
        self.kind = kind
        self.scope = scope
        self.value_kind = value_kind
        self.doc = doc
        self.anchor = anchor or f"mkifs__{name}"
        self.notes = notes

    @property
    def url(self) -> str:
        return f"{MKIFS_DOC}#{self.anchor}"

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Attribute {self.name} {self.kind} {self.scope}>"


def _a(name, kind, scope, value_kind, doc=None, anchor=None, notes=None) -> Attribute:
    # boolean attributes have no value kind, so the fourth positional
    # argument of those call sites is the description itself
    if doc is None:
        doc = value_kind
        value_kind = None
    return Attribute(name, kind, scope, value_kind, doc, anchor, notes)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
_ATTRS: List[Attribute] = [
    # --- linkage / symbol handling -----------------------------------------
    _a("autolink", "bool", "image",
       "Rename a shared object to its SONAME and add the version-less "
       "symlink (on by default).",
       notes="Turned off with [-autolink] for image filesystems that must "
             "carry the exact host names."),
    _a("keeplinked", "bool", "entry",
       "Keep the linker artifact of a relocated bootstrap binary as "
       "binary.sym on the host for debug symbol lookup."),
    _a("keepsection", "value", "entry", "section_list",
       "Sections that must not be stripped from the ELF file."),
    _a("linker", "value", "entry", "linker_spec",
       "printf-like macro expansion that tells mkifs how to build the "
       "linker command line for relocatable objects."),
    _a("module", "value", "entry", "module_name",
       "Add an optional kernel module (for example contextid) to procnto."),
    _a("raw", "bool", "entry",
       "Keep debug and source-version information in the binary "
       "(mkifs strips them by default)."),
    # --- image layout ------------------------------------------------------
    _a("image", "value", "image", "addr_space",
       "Base address and size limits of the image filesystem: "
       "[start][-end][,max][=total][%align]."),
    _a("ram", "value", "image", "addr_space",
       "Base address and size limits of the read/write memory the image "
       "occupies; required together with image= for ROM/flash images."),
    _a("chain", "value", "image", "addr",
       "Address at which the OS finds the next image filesystem."),
    _a("virtual", "value", "image", "virtual_spec",
       "Build a bootable image: [cpu,]bootfile [filter_args].  The bootstrap "
       "section."),
    _a("physical", "value", "image", "virtual_spec",
       "Legacy form of virtual; documented as not currently implemented. "
       "Use virtual.",
       notes="deprecated"),
    _a("compress", "either", "image", "compress_spec",
       "Compress the image: +compress/-compress, or compress=1 (zlib), "
       "2 (LZO), 3 (UCL8)."),
    _a("bigendian", "bool", "image",
       "Byte order of the image filesystem (normally taken from the "
       "bootfile)."),
    _a("ifs_csa", "value", "image", "ifs_csa",
       "Inject an IFS checksum array so the boot loader and startup-verifier "
       "can check image integrity: none (default) or crc32c."),
    _a("mount", "value", "image", "path",
       "Mount point of the image filesystem (default /)."),
    _a("prefix", "value", "image", "path",
       "Prefix added to relative target names; defaults to proc/boot for a "
       "bootable image and to empty otherwise."),
    # --- ownership and permission -----------------------------------------
    _a("uid", "value", "entry", "id",
       "User ID of the target file: a number, or * for the host file's ID."),
    _a("gid", "value", "entry", "id",
       "Group ID of the target file: a number, or * for the host file's ID."),
    _a("perms", "value", "entry", "perms",
       "Access permissions of the target file: an octal number, *, or a "
       "symbolic mode string."),
    _a("dperms", "value", "entry", "perms",
       "Access permissions of a directory created by the buildfile (default "
       "*)."),
    _a("mtime", "value", "entry", "mtime",
       "Timestamp of the target file: * (host timestamp) or "
       "YYYY-MM-DD-HH:MM:SS in UTC."),
    # --- file entry shaping ------------------------------------------------
    _a("type", "value", "entry", "file_type",
       "Type of the node in the image: file (default), link, fifo, dir."),
    _a("script", "bool", "entry",
       "Treat the file as a startup script that procnto runs after it has "
       "initialized.  Multiple script files are merged in buildfile order."),
    _a("optional", "bool", "entry",
       "A missing host file is a warning (+optional) or an error "
       "(-optional, the default)."),
    _a("followlink", "bool", "entry",
       "Resolve symbolic links found on the host and include their targets "
       "(on by default)."),
    _a("dupignore", "bool", "entry",
       "Ignore a second entry for a target path that is already defined "
       "(off by default; a duplicate is otherwise an error)."),
    _a("include", "bool", "entry",
       "Process the named file as part of the buildfile instead of adding it "
       "to the image."),
    _a("drop", "value", "entry", "pattern_list",
       "Filename patterns to exclude while a host directory is imported "
       "recursively."),
    _a("filter", "value", "entry", "filter_spec",
       "Run the host file through a program and put its standard output in "
       "the image."),
    _a("cksum", "value", "entry", "cksum",
       "Expected cksum(1) value of the host file; a mismatch aborts the "
       "build."),
    _a("sha256", "value", "entry", "sha256",
       "Expected SHA-256 of the host file."),
    _a("sha512", "value", "entry", "sha512",
       "Expected SHA-512 of the host file."),
    _a("autoso", "value", "entry", "autoso",
       "Detect shared objects that included binaries need but the buildfile "
       "lacks: none (default), list, add."),
    # --- lookup ------------------------------------------------------------
    _a("search", "value", "both", "search_path",
       "Colon-separated host directories searched for files that are not "
       "found relative to the working directory."),
    _a("cd", "value", "entry", "path",
       "Change to this host directory before opening the host file."),
    # --- alignment ---------------------------------------------------------
    _a("page_align", "bool", "entry",
       "Align a data file (or +raw file) on a page boundary."),
    _a("phys_align", "value", "entry", "phys_align",
       "Align an object on a physical address boundary: size[,group]."),
    _a("big_pages", "bool", "entry",
       "Let mkifs pick a page size from pagesizes to align binaries."),
    _a("pagesizes", "value", "entry", "size_list",
       "Page sizes the hardware supports, used as alignment hints when "
       "big_pages is on."),
]

ATTRIBUTES: Dict[str, Attribute] = {a.name: a for a in _ATTRS}
BOOLEAN_ATTRIBUTES = {a.name for a in _ATTRS if a.kind == "bool"}
VALUE_ATTRIBUTES = {a.name for a in _ATTRS if a.kind == "value"}

#: Modifiers that may appear in a script line, e.g. ``[pri=10r cpu=2] foo``.
SCRIPT_MODIFIERS: Dict[str, Attribute] = {
    "argv0": _a("argv0", "value", "entry", "string",
                 "argv[0] of the command that follows.", "mkifs__ScriptFiles"),
    "cpu": _a("cpu", "value", "entry", "cpu",
              "CPU index (or *) the process is bound to.", "mkifs__ScriptFiles"),
    "critical": _a("critical", "bool", "entry",
                   "Start the process as a critical process.", "mkifs__ScriptFiles"),
    "external": _a("external", "bool", "entry",
                   "Look the command up on the target filesystem instead of "
                   "using the procnto internal command of that name.",
                   "mkifs__ScriptFiles"),
    "pri": _a("pri", "value", "entry", "pri",
              "Priority, optionally followed by a scheduling policy letter.",
              "mkifs__ScriptFiles"),
    "session": _a("session", "bool", "entry",
                  "Make the process a session leader.", "mkifs__ScriptFiles"),
}

#: Commands procnto interprets itself; they need no file in the image.
INTERNAL_SCRIPT_COMMANDS = {
    "display_msg",
    "procmgr_symlink",
    "reopen",
    "waitfor",
}


def lookup(name: str) -> Optional[Attribute]:
    return ATTRIBUTES.get(name)


def suggest(name: str, candidates: Optional[Iterable[str]] = None) -> List[str]:
    """Return close spellings of *name* (difflib, cheap and dependency free)."""
    import difflib

    pool = list(candidates if candidates is not None else ATTRIBUTES.keys())
    return difflib.get_close_matches(name, pool, n=3, cutoff=0.72)


# ---------------------------------------------------------------------------
# Value validators.  Each returns a list of problem strings (empty = valid).
# ---------------------------------------------------------------------------
_OCTAL = re.compile(r"^(0?[0-7]{1,4}|0o[0-7]{1,4})$")
_SYMBOLIC_PERMS = re.compile(
    r"^([ugoa]*[-+=]([rwxstg]*|u|g|o))(,[ugoa]*[-+=]([rwxstg]*|u|g|o))*$"
)
_SIZE = re.compile(r"^\d+(?:\.\d+)?[kKmMgG]?$")
_ADDR_SPACE = re.compile(
    r"^(?:0[xX][0-9a-fA-F]+|\d+[kKmMgG]?)?"
    r"(?:-(?:0[xX][0-9a-fA-F]+|\d+[kKmMgG]?))?"
    r"(?:,(?:0[xX][0-9a-fA-F]+|\d+[kKmMgG]?))?"
    r"(?:=(?:0[xX][0-9a-fA-F]+|\d+[kKmMgG]?))?"
    r"(?:%\d+)?$"
)
_MTIME = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{2}:\d{2}:\d{2}$")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX128 = re.compile(r"^[0-9a-fA-F]{128}$")


def _v_path(value: str) -> List[str]:
    if value == "":
        return []  # [prefix=""] is explicitly documented
    if "\\" in value:
        return ["uses backslashes; QNX recommends forward slashes even on Windows"]
    return []


def _v_id(value: str) -> List[str]:
    if value == "*" or value == "":
        return []
    if not value.isdigit():
        return [f"{value!r} is neither a numeric ID nor *"]
    return []


def _v_perms(value: str) -> List[str]:
    if value in ("*", ""):
        return []
    if _OCTAL.match(value) or _SYMBOLIC_PERMS.match(value):
        return []
    return [f"{value!r} is not an octal mode, *, or a symbolic mode string"]


def _v_file_type(value: str) -> List[str]:
    allowed = {"file", "link", "fifo", "dir"}
    if value not in allowed:
        return [f"{value!r} is not one of {', '.join(sorted(allowed))}"]
    return []


def _v_addr_space(value: str) -> List[str]:
    if not _ADDR_SPACE.match(value):
        return [
            f"{value!r} is not of the form "
            "[start][-end][,max][=total][%align] with optional k/m/g suffix"
        ]
    return []


def _v_compress(value: str) -> List[str]:
    if value in ("1", "2", "3", "zlib", "lzo", "ucl8", "none"):
        return []
    return [f"{value!r} is not 1 (zlib), 2 (LZO) or 3 (UCL8)"]


def _v_autoso(value: str) -> List[str]:
    if value in ("n", "l", "a", "none", "list", "add"):
        return []
    return [f"{value!r} is not none, list or add (n/l/a)"]


def _v_ifs_csa(value: str) -> List[str]:
    if value in ("none", "crc32c"):
        return []
    return [f"{value!r} is not none or crc32c"]


def _v_size_list(value: str) -> List[str]:
    bad = [s for s in value.split(",") if not _SIZE.match(s.strip())]
    if bad:
        return [f"{b!r} is not a size" for b in bad]
    return []


def _v_phys_align(value: str) -> List[str]:
    parts = [p.strip() for p in value.split(",")]
    problems = []
    if parts and parts[0] and not _SIZE.match(parts[0]):
        problems.append(f"{parts[0]!r} is not a size")
    for extra in parts[1:]:
        if extra != "group":
            problems.append(f"{extra!r} is not a recognised option (group)")
    return problems


def _v_search_path(value: str) -> List[str]:
    problems = []
    for piece in value.split(":"):
        if piece == "":
            problems.append("empty path element in a colon-separated list")
    return problems


def _v_mtime(value: str) -> List[str]:
    if value == "*" or _MTIME.match(value):
        return []
    return [f"{value!r} is not * or YYYY-MM-DD-HH:MM:SS"]


def _v_virtual(value: str) -> List[str]:
    if not value.strip():
        return ["virtual= needs a bootfile name"]
    first = value.split()[0]
    return [] if first else ["virtual= needs a bootfile name"]


def _v_hex64(value: str) -> List[str]:
    return [] if _HEX64.match(value) else ["not a 64-character hex digest"]


def _v_hex128(value: str) -> List[str]:
    return [] if _HEX128.match(value) else ["not a 128-character hex digest"]


def _v_pri(value: str) -> List[str]:
    m = re.match(r"^(\d+)([frs]?)$", value)
    if m and 0 <= int(m.group(1)) <= 255:
        return []
    return [f"{value!r} is not priority[policy], e.g. 10r"]


def _v_cpu(value: str) -> List[str]:
    if value == "*" or value.isdigit():
        return []
    return [f"{value!r} is not a CPU index or *"]


def _v_linker(value: str) -> List[str]:
    return []  # free-form macro expansion; only the [] form matters


def _v_text(_value: str) -> List[str]:
    return []


VALIDATORS: Dict[str, Callable[[str], List[str]]] = {
    "path": _v_path,
    "id": _v_id,
    "perms": _v_perms,
    "file_type": _v_file_type,
    "addr_space": _v_addr_space,
    "addr": _v_text,
    "cksum": _v_text,
    "compress_spec": _v_compress,
    "autoso": _v_autoso,
    "ifs_csa": _v_ifs_csa,
    "size_list": _v_size_list,
    "phys_align": _v_phys_align,
    "search_path": _v_search_path,
    "mtime": _v_mtime,
    "virtual_spec": _v_virtual,
    "sha256": _v_hex64,
    "sha512": _v_hex128,
    "section_list": _v_text,
    "linker_spec": _v_linker,
    "module_name": _v_text,
    "filter_spec": _v_text,
    "pattern_list": _v_text,
    "string": _v_text,
    "pri": _v_pri,
    "cpu": _v_cpu,
}


def validate_value(attr: Attribute, value: str) -> List[str]:
    fn = VALIDATORS.get(attr.value_kind or "text", _v_text)
    return fn(value)


def as_markdown_table() -> str:
    """Render the registry as the reference table used in docs/."""
    rows = ["| Attribute | Form | Scope | Meaning |", "| --- | --- | --- | --- |"]
    for a in sorted(_ATTRS, key=lambda x: x.name):
        form = (
            f"`+{a.name}` / `-{a.name}`"
            if a.kind == "bool"
            else f"`{a.name}=…`"
        )
        rows.append(f"| `{a.name}` | {form} | {a.scope} | {a.doc} |")
    return "\n".join(rows)
