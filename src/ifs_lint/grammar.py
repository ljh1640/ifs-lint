"""Parser for QNX 8.0 ``mkifs`` buildfiles.

The grammar is line oriented and stateful: an attribute written on a line of
its own stays in effect for every following entry, exactly as the QNX SDP 8.0
Utilities Reference describes.  The parser therefore keeps the running
attribute list and hands each entry the list that was in effect on its line,
so the model can re-apply them in order (later settings win).

What this module understands
----------------------------
* ``#`` comments (only when the ``#`` is at the start of the line or preceded
  by whitespace, as the documentation requires)
* backslash line continuation outside inline files
* attribute groups ``[...]``, including quoted values such as ``filter="gzip -9"``
  and the conditional ``?+name`` form
* file specifications: ``path``, ``target=host``, ``target={ inline }`` and the
  bootstrap form ``binary arg arg`` (arguments are kept verbatim)
* the ``+include`` attribute, with the same in-place, cycle-detecting
  behaviour the documentation specifies
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import attributes as attrs_mod

__all__ = [
    "AttrToken",
    "InlineFile",
    "Entry",
    "Document",
    "Diagnostic",
    "parse_file",
    "parse_text",
]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass
class Diagnostic:
    """A parse-time problem.  Rule-level checks live in :mod:`checks`."""

    code: str
    message: str
    path: str
    line: int
    hint: str = ""

    def as_dict(self) -> Dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "line": self.line,
            "hint": self.hint,
        }


@dataclass
class AttrToken:
    """One token inside a ``[...]`` group."""

    raw: str
    name: str
    sign: Optional[str] = None      # '+', '-' or None for value attributes
    value: Optional[str] = None
    conditional: bool = False       # written as '?+name' / '?name=value'
    line: int = 0
    column: int = 0

    @property
    def is_bool(self) -> bool:
        return self.sign is not None

    @property
    def enabled(self) -> bool:
        return self.sign != "-"

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return self.raw


@dataclass
class InlineFile:
    """Contents of a ``target = { ... }`` block, braces excluded."""

    lines: List[str] = field(default_factory=list)
    start_line: int = 0

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def unescaped_lines(self) -> List[str]:
        out = []
        for line in self.lines:
            line = line.replace("\\}", "}").replace("\\\\", "\\")
            out.append(line)
        return out


@dataclass
class Entry:
    """One file specification (or a bare attribute-setting line)."""

    line: int
    tokens: List[AttrToken] = field(default_factory=list)
    pending: List[AttrToken] = field(default_factory=list)
    target: Optional[str] = None        # target path as written
    host: Optional[str] = None          # host path when written target=host
    inline: Optional[InlineFile] = None
    args: str = ""                      # bootstrap arguments
    source: str = ""                    # buildfile that carried the entry
    raw: str = ""                       # original line, for reports

    @property
    def is_attrs_only(self) -> bool:
        return self.target is None and not self.tokens_without_owner

    @property
    def tokens_without_owner(self) -> List[AttrToken]:
        return self.tokens

    @property
    def all_tokens(self) -> List[AttrToken]:
        """Attributes in effect for this entry, in application order."""
        return self.pending + self.tokens

    def attr_map(self) -> Dict[str, AttrToken]:
        """Fold the ordered tokens into ``name -> last token``."""
        folded: Dict[str, AttrToken] = {}
        for token in self.all_tokens:
            folded[token.name] = token
        return folded

    def get(self, name: str) -> Optional[AttrToken]:
        return self.attr_map().get(name)

    def value(self, name: str) -> Optional[str]:
        token = self.get(name)
        return token.value if token and token.is_bool is False else None

    def flag(self, name: str, default: bool = False) -> bool:
        token = self.get(name)
        if token is None or token.sign is None:
            return default
        return token.enabled


@dataclass
class Document:
    path: str
    entries: List[Entry] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)
    includes: List[str] = field(default_factory=list)
    lines: List[str] = field(default_factory=list)

    def image_tokens(self, name: str) -> List[AttrToken]:
        out = []
        for entry in self.entries:
            if entry.target is None:
                for token in entry.tokens:
                    if token.name == name:
                        out.append(token)
        return out

    def last_image_value(self, name: str) -> Optional[str]:
        token = None
        for entry in self.entries:
            if entry.target is not None:
                continue
            for tok in entry.tokens:
                if tok.name == name:
                    token = tok
        return token.value if token and token.value is not None else None


# ---------------------------------------------------------------------------
# Low level scanners
# ---------------------------------------------------------------------------
def _strip_comment(line: str) -> str:
    """Remove a trailing ``#`` comment, respecting quotes and ``[]`` groups."""
    in_quote = False
    in_bracket = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and not in_bracket:
            i += 2
            continue
        if ch == '"' and not in_bracket:
            in_quote = not in_quote
        elif ch == "[" and not in_quote:
            in_bracket = True
        elif ch == "]" and not in_quote:
            in_bracket = False
        elif ch == "#" and not in_quote and not in_bracket:
            if i == 0 or line[i - 1] in " \t":
                return line[:i]
        i += 1
    return line


def _split_bracket_group(text: str, start: int) -> Tuple[str, int]:
    """Read a ``[...]`` group starting at *start*; return (inner, next_index)."""
    assert text[start] == "["
    i = start + 1
    in_quote = False
    buf = []
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            buf.append(text[i : i + 2])
            i += 2
            continue
        if ch == '"':
            in_quote = not in_quote
            buf.append(ch)
            i += 1
            continue
        if ch == "]" and not in_quote:
            return "".join(buf), i + 1
        buf.append(ch)
        i += 1
    return "".join(buf), i  # unterminated; caller reports


def _split_tokens(inner: str) -> List[str]:
    """Split an attribute group on whitespace, keeping quoted values whole."""
    tokens = []
    buf = []
    in_quote = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch == "\\" and i + 1 < len(inner):
            buf.append(inner[i + 1])
            i += 2
            continue
        if ch == '"':
            in_quote = not in_quote
            i += 1
            continue
        if ch.isspace() and not in_quote:
            if buf:
                tokens.append("".join(buf))
                buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        tokens.append("".join(buf))
    return tokens


def _make_token(raw: str, line: int, column: int) -> AttrToken:
    conditional = raw.startswith("?")
    body = raw[1:] if conditional else raw
    if body[:1] in "+-":
        return AttrToken(
            raw=raw,
            name=body[1:],
            sign=body[0],
            conditional=conditional,
            line=line,
            column=column,
        )
    if "=" in body:
        name, _, value = body.partition("=")
        return AttrToken(
            raw=raw,
            name=name.strip(),
            value=value,
            conditional=conditional,
            line=line,
            column=column,
        )
    return AttrToken(raw=raw, name=body, line=line, column=column)


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].replace('\\"', '"')
    return text


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
class _Parser:
    def __init__(
        self,
        path: str,
        text: str,
        *,
        cwd: str,
        include_stack: Optional[List[str]] = None,
    ) -> None:
        self.path = path
        self.text = text
        self.cwd = cwd
        self.include_stack = include_stack or []
        self.doc = Document(path=path, lines=text.splitlines())
        self.pending: List[AttrToken] = []

    # -- helpers ---------------------------------------------------------
    def error(self, code: str, message: str, line: int, hint: str = "") -> None:
        self.doc.diagnostics.append(
            Diagnostic(code=code, message=message, path=self.path, line=line, hint=hint)
        )

    def _resolve_include(self, name: str) -> Optional[str]:
        candidates = []
        if os.path.isabs(name):
            candidates.append(name)
        else:
            candidates.append(os.path.join(self.cwd, name))
            for token in reversed(self.pending):
                if token.name == "search" and token.value:
                    for piece in token.value.split(":"):
                        if piece:
                            candidates.append(os.path.join(piece, name))
            candidates.append(os.path.join(os.path.dirname(self.cwd), name))
        for candidate in candidates:
            if os.path.isfile(candidate):
                return os.path.normpath(candidate)
        return None

    # -- main loop -------------------------------------------------------
    def parse(self) -> Document:
        lines = self.text.splitlines()
        i = 0
        # logical line continuation is resolved first, outside inline blocks
        while i < len(lines):
            lineno = i + 1
            raw = lines[i]
            stripped = raw.strip()

            # ---- inline file body -------------------------------------
            inline = getattr(self, "_open_inline", None)
            if inline is not None:
                if stripped == "}":
                    self._open_inline = None
                    i += 1
                    continue
                inline.lines.append(raw)
                i += 1
                continue

            # ---- normal line ------------------------------------------
            logical = _strip_comment(raw)
            while logical.rstrip().endswith("\\") and i + 1 < len(lines):
                logical = logical.rstrip()[:-1] + lines[i + 1]
                i += 1
            text = logical.strip()
            i += 1
            if not text:
                continue
            self._parse_line(text, lineno)

        if getattr(self, "_open_inline", None) is not None:
            self.error(
                "IFSL020",
                "inline file opened with '{' is never closed",
                self._open_inline.start_line,
                hint="the closing brace must be alone on its own line",
            )
        return self.doc

    def _parse_line(self, text: str, lineno: int) -> None:
        tokens: List[AttrToken] = []
        idx = 0
        groups = 0
        while idx < len(text) and text[idx] == "[":
            inner, nxt = _split_bracket_group(text, idx)
            groups += 1
            if nxt <= idx:
                self.error("IFSL021", "unterminated '[' attribute group", lineno)
                break
            for raw_token in _split_tokens(inner):
                tokens.append(_make_token(raw_token, lineno, idx))
            idx = nxt
            while idx < len(text) and text[idx] in " \t":
                idx += 1
        rest = text[idx:].strip()

        if groups and not rest:
            entry = Entry(line=lineno, tokens=tokens, source=self.path, raw=text)
            self.doc.entries.append(entry)
            self._apply_pending(tokens)
            return

        if not rest:
            self.error("IFSL021", "empty statement", lineno)
            return

        # ---- target = { inline } --------------------------------------
        if rest.endswith("{"):
            head = rest[:-1].rstrip()
            if head.endswith("="):
                target = _unquote(head[:-1])
                inline = InlineFile(start_line=lineno)
                entry = Entry(
                    line=lineno,
                    tokens=tokens,
                    pending=list(self.pending),
                    target=target,
                    inline=inline,
                    source=self.path,
                    raw=text,
                )
                self.doc.entries.append(entry)
                self._open_inline = inline
                return
            self.error(
                "IFSL021",
                "'{' must follow 'target =' on the same line",
                lineno,
            )
            return

        # ---- target = host -------------------------------------------
        if "=" in rest:
            lhs, _, rhs = rest.partition("=")
            target = _unquote(lhs)
            host = _unquote(rhs)
            if not target:
                self.error("IFSL021", "assignment without a target name", lineno)
                return
            entry = Entry(
                line=lineno,
                tokens=tokens,
                pending=list(self.pending),
                target=target,
                host=host,
                source=self.path,
                raw=text,
            )
            self.doc.entries.append(entry)
            self._maybe_include(entry)
            return

        # ---- bare path (may carry bootstrap arguments) ---------------
        parts = rest.split(None, 1)
        target = _unquote(parts[0])
        args = parts[1] if len(parts) > 1 else ""
        entry = Entry(
            line=lineno,
            tokens=tokens,
            pending=list(self.pending),
            target=target,
            host=target,
            args=args,
            source=self.path,
            raw=text,
        )
        self.doc.entries.append(entry)
        self._maybe_include(entry)

    def _apply_pending(self, tokens: List[AttrToken]) -> None:
        for token in tokens:
            if token.name in attrs_mod.ATTRIBUTES and token.is_bool:
                # keep only the newest setting of a boolean attribute
                self.pending = [
                    t for t in self.pending if not (t.name == token.name and t.is_bool)
                ]
            self.pending.append(token)

    def _maybe_include(self, entry: Entry) -> None:
        token = entry.get("include")
        if token is None or token.sign is None or not token.enabled:
            return
        assert entry.target is not None
        resolved = self._resolve_include(entry.target)
        if resolved is None:
            self.error(
                "IFSL023",
                f"included buildfile {entry.target!r} was not found",
                entry.line,
                hint="mkifs searches the current directory, then search= paths, "
                "then <root>/boot/build",
            )
            return
        if resolved in self.include_stack or resolved == os.path.normpath(self.path):
            self.error(
                "IFSL023",
                f"circular include of {entry.target!r}",
                entry.line,
            )
            return
        self.doc.includes.append(resolved)
        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as exc:  # pragma: no cover - unreadable file
            self.error("IFSL023", f"cannot read {resolved}: {exc}", entry.line)
            return
        child = _Parser(
            resolved,
            text,
            cwd=os.path.dirname(resolved) or ".",
            include_stack=self.include_stack + [os.path.normpath(self.path)],
        )
        child.pending = list(self.pending)
        child_doc = child.parse()
        self.doc.entries.extend(child_doc.entries)
        self.doc.diagnostics.extend(child_doc.diagnostics)
        self.doc.includes.extend(child_doc.includes)


def parse_text(
    text: str, *, path: str = "<stdin>", cwd: Optional[str] = None
) -> Document:
    parser = _Parser(path, text, cwd=cwd or os.getcwd())
    return parser.parse()


def parse_file(path: str) -> Document:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    return parse_text(text, path=path, cwd=os.path.dirname(os.path.abspath(path)))
