"""Output formats: terminal text, JSON, SARIF 2.1.0 and a standalone HTML report."""
from __future__ import annotations

import html
import json
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

from . import attributes as attrs_mod
from .checks import Finding, RULES
from .model import ImageNode, Model

__all__ = [
    "Summary",
    "summarise",
    "render_text",
    "render_json",
    "render_sarif",
    "render_manifest_text",
    "render_manifest_json",
    "render_html",
]

_COLOURS = {
    "error": "\033[31m",
    "warn": "\033[33m",
    "info": "\033[36m",
    "dim": "\033[2m",
    "bold": "\033[1m",
    "reset": "\033[0m",
}

_SEVERITY_LABEL = {"error": "ERROR", "warn": " WARN", "info": " INFO"}


@dataclass
class Summary:
    errors: int = 0
    warnings: int = 0
    infos: int = 0
    files: int = 0

    @property
    def total(self) -> int:
        return self.errors + self.warnings + self.infos

    def as_dict(self) -> Dict[str, int]:
        return {
            "errors": self.errors,
            "warnings": self.warnings,
            "infos": self.infos,
            "files": self.files,
            "total": self.total,
        }


def summarise(findings: Sequence[Finding], files: int = 1) -> Summary:
    summary = Summary(files=files)
    for finding in findings:
        if finding.severity == "error":
            summary.errors += 1
        elif finding.severity == "warn":
            summary.warnings += 1
        else:
            summary.infos += 1
    return summary


def _paint(text: str, colour: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"{_COLOURS.get(colour, '')}{text}{_COLOURS['reset']}"


def render_text(
    findings: Sequence[Finding],
    summary: Summary,
    *,
    colour: bool = True,
    show_reference: bool = False,
    quiet: bool = False,
) -> str:
    lines: List[str] = []
    current = None
    for finding in findings:
        if finding.path != current:
            current = finding.path
            lines.append("")
            lines.append(_paint(current, "bold", colour))
        label = _SEVERITY_LABEL.get(finding.severity, finding.severity)
        colour_name = finding.severity
        head = _paint(f"{label}", colour_name, colour)
        location = f"{finding.path}:{finding.line}"
        lines.append(f"  {head} {finding.code} {_paint(location, 'dim', colour)}")
        lines.append(f"        {finding.message}")
        if finding.hint and not quiet:
            lines.append(_paint(f"        hint: {finding.hint}", "dim", colour))
        if show_reference:
            lines.append(_paint(f"        ref:  {finding.rule.reference}", "dim", colour))
    lines.append("")
    verdict = "clean" if summary.errors == 0 and summary.warnings == 0 else "problems"
    counts = (
        f"{summary.errors} error(s), {summary.warnings} warning(s), "
        f"{summary.infos} info"
    )
    if summary.errors or summary.warnings:
        lines.append(_paint(f"{counts}  — {verdict}", "bold", colour))
    else:
        lines.append(_paint(f"{counts}  — clean", "bold", colour))
    return "\n".join(lines)


def render_json(
    results: Sequence[Dict[str, object]],
    summary: Summary,
    *,
    tool_version: str = "0.1.0",
) -> str:
    payload = {
        "tool": {"name": "ifs-lint", "version": tool_version, "target": "QNX 8.0 mkifs"},
        "summary": summary.as_dict(),
        "results": list(results),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def render_sarif(
    findings: Sequence[Finding],
    *,
    tool_version: str = "0.1.0",
) -> str:
    used = sorted({f.code for f in findings})
    rules = []
    for code in used:
        rule = RULES[code]
        rules.append(
            {
                "id": code,
                "name": rule.name,
                "shortDescription": {"text": rule.summary},
                "helpUri": rule.reference,
                "defaultConfiguration": {
                    "level": {"error": "error", "warn": "warning", "info": "note"}[
                        rule.severity
                    ]
                },
                "properties": {"tags": ["qnx", "mkifs", "buildfile"]},
            }
        )
    results = []
    for finding in findings:
        results.append(
            {
                "ruleId": finding.code,
                "level": {"error": "error", "warn": "warning", "info": "note"}[
                    finding.severity
                ],
                "message": {"text": finding.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": finding.path},
                            "region": {"startLine": max(1, finding.line)},
                        }
                    }
                ],
                "help": {"text": finding.rule.reference},
            }
        )
    payload = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ifs-lint",
                        "version": tool_version,
                        "informationUri": "https://github.com/ljh1640/ifs-lint",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(payload, indent=2)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------
def _human_size(size: Optional[int]) -> str:
    if size is None:
        return "-"
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def render_manifest_text(model: Model) -> str:
    doc = model.document
    lines: List[str] = []
    lines.append(f"buildfile   {doc.path}")
    lines.append(f"processor   {model.processor}")
    lines.append(f"mount       {model.mount}")
    lines.append(f"prefix      {model.prefix or '(none)'}")
    lines.append(f"bootable    {'yes' if model.bootable else 'no'}")
    for key in ("image", "ram", "compress", "virtual", "ifs_csa", "chain"):
        if key in model.image_values:
            lines.append(f"{key:<11} {model.image_values[key]}")
    if model.makefile_vars:
        for key in ("IMAGE_LOAD_ADDR", "PROCESSOR", "BOARD"):
            if key in model.makefile_vars:
                lines.append(f"makefile    {key} = {model.makefile_vars[key]}")

    lines.append("")
    lines.append(f"nodes       {len(model.nodes)}")
    lines.append(f"size        {_human_size(model.total_size)} (from files present on this host)")

    by_dir: Dict[str, List[ImageNode]] = {}
    for node in model.nodes:
        by_dir.setdefault(os.path.dirname(node.path) or "/", []).append(node)
    for directory in sorted(by_dir):
        lines.append("")
        lines.append(directory)
        for node in sorted(by_dir[directory], key=lambda n: n.basename):
            marker = {"dir": "/", "link": "@", "fifo": "|", "script": "*", "boot": "+"}.get(
                node.kind, " "
            )
            detail = ""
            if node.kind == "link":
                detail = f" -> {node.link_target}"
            elif node.arguments:
                detail = f"  [{node.arguments}]"
            lines.append(
                f"  {marker} {node.basename:<34} {_human_size(node.size):>10}{detail}"
            )

    if model.boot_commands:
        lines.append("")
        lines.append("bootstrap (runs before the process manager)")
        for index, command in enumerate(model.boot_commands, 1):
            lines.append(f"  {index}. {command.command} {command.arguments}".rstrip())

    if model.scripts:
        lines.append("")
        lines.append("startup script")
        for unit in model.scripts:
            lines.append(f"  {unit.node.path}  (PATH={' : '.join(unit.path_env)})")
            for command in unit.commands:
                if command.is_internal:
                    where = "internal (procnto)"
                else:
                    resolved = model.resolve_command(command.command, unit.path_env)
                    where = resolved.path if resolved else "NOT IN IMAGE"
                background = " &" if command.background else ""
                lines.append(
                    f"    {command.line:>4}  {command.command}{background}"
                    f"  ->  {where}"
                )
    return "\n".join(lines)


def render_manifest_json(model: Model) -> str:
    payload = {
        "buildfile": model.document.path,
        "processor": model.processor,
        "mount": model.mount,
        "prefix": model.prefix,
        "bootable": model.bootable,
        "image_attributes": model.image_values,
        "makefile": model.makefile_vars,
        "total_size": model.total_size,
        "nodes": [node.as_dict() for node in model.nodes],
        "bootstrap": [
            {"line": c.line, "command": c.command, "arguments": c.arguments}
            for c in model.boot_commands
        ],
        "scripts": [
            {
                "path": unit.node.path,
                "path_env": unit.path_env,
                "commands": [
                    {
                        "line": c.line,
                        "command": c.command,
                        "arguments": c.arguments,
                        "background": c.background,
                        "resolved": (
                            model.resolve_command(c.command, unit.path_env).path
                            if model.resolve_command(c.command, unit.path_env)
                            else None
                        ),
                    }
                    for c in unit.commands
                ],
            }
            for unit in model.scripts
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
_CSS = """
:root { color-scheme: light dark; --bg:#0f1115; --fg:#e7e9ee; --dim:#99a0ad;
  --card:#171a21; --line:#262b36; --err:#ff6b6b; --warn:#f0b429; --info:#4aa8ff;
  --ok:#3ddc97; }
@media (prefers-color-scheme: light) {
  :root { --bg:#f7f8fa; --fg:#12151b; --dim:#5b6472; --card:#fff;
    --line:#e3e6ec; --err:#c92a2a; --warn:#a4760a; --info:#1c6fd0; --ok:#12855c; }
}
* { box-sizing: border-box; }
body { margin:0; padding:32px; background:var(--bg); color:var(--fg);
  font:15px/1.55 "Inter", "SF Pro Text", system-ui, -apple-system, sans-serif; }
h1 { font-size:24px; margin:0 0 4px; letter-spacing:-.01em; }
h2 { font-size:15px; text-transform:uppercase; letter-spacing:.09em;
  color:var(--dim); margin:34px 0 12px; font-weight:600; }
.sub { color:var(--dim); font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  font-size:13px; }
.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:12px; margin-top:22px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:16px 18px; }
.card .n { font-size:26px; font-weight:650; font-variant-numeric:tabular-nums; }
.card .k { color:var(--dim); font-size:12px; text-transform:uppercase;
  letter-spacing:.08em; }
.err .n { color:var(--err); } .warn .n { color:var(--warn); }
.info .n { color:var(--info); } .ok .n { color:var(--ok); }
table { width:100%; border-collapse:collapse; background:var(--card);
  border:1px solid var(--line); border-radius:12px; overflow:hidden; }
th,td { text-align:left; padding:9px 12px; border-bottom:1px solid var(--line);
  vertical-align:top; font-size:13.5px; }
th { color:var(--dim); font-weight:600; font-size:11.5px; text-transform:uppercase;
  letter-spacing:.07em; }
tr:last-child td { border-bottom:none; }
code, .mono { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12.5px; }
.pill { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px;
  font-weight:650; letter-spacing:.04em; }
.pill.error { background:rgba(255,107,107,.15); color:var(--err); }
.pill.warn { background:rgba(240,180,41,.15); color:var(--warn); }
.pill.info { background:rgba(74,168,255,.15); color:var(--info); }
.tree { background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:16px 18px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  font-size:12.5px; max-height:520px; overflow:auto; white-space:pre; }
.dim { color:var(--dim); }
footer { margin-top:26px; color:var(--dim); font-size:12px; }
"""


def render_html(
    model: Model,
    findings: Sequence[Finding],
    summary: Summary,
    *,
    tool_version: str = "0.1.0",
) -> str:
    doc = model.document
    esc = html.escape
    rows = []
    for finding in findings:
        rows.append(
            "<tr>"
            f"<td><span class='pill {finding.severity}'>{finding.severity}</span></td>"
            f"<td class='mono'>{esc(finding.code)}</td>"
            f"<td class='mono'>{finding.line}</td>"
            f"<td>{esc(finding.message)}"
            + (f"<div class='dim mono'>{esc(finding.hint)}</div>" if finding.hint else "")
            + "</td>"
            f"<td class='mono dim'>{esc(finding.rule.name)}</td>"
            "</tr>"
        )
    if not rows:
        rows.append("<tr><td colspan='5'>No findings.</td></tr>")

    tree_lines: List[str] = []
    by_dir: Dict[str, List[ImageNode]] = {}
    for node in model.nodes:
        by_dir.setdefault(os.path.dirname(node.path) or "/", []).append(node)
    for directory in sorted(by_dir):
        tree_lines.append(f"{directory}/")
        for node in sorted(by_dir[directory], key=lambda n: n.basename):
            marker = {"dir": "d", "link": "l", "fifo": "p", "script": "s", "boot": "b"}.get(
                node.kind, "-"
            )
            suffix = f" -> {node.link_target}" if node.kind == "link" else ""
            tree_lines.append(
                f"  [{marker}] {node.basename:<32} {_human_size(node.size):>9}{suffix}"
            )

    boot_html = ""
    if model.boot_commands:
        items = "".join(
            f"<tr><td class='mono'>{i}</td><td class='mono'>{esc(c.command)}</td>"
            f"<td class='mono dim'>{esc(c.arguments)}</td></tr>"
            for i, c in enumerate(model.boot_commands, 1)
        )
        boot_html = (
            "<h2>Bootstrap order</h2><table><tr><th>#</th><th>Binary</th>"
            f"<th>Arguments</th></tr>{items}</table>"
        )

    script_rows = []
    for unit in model.scripts:
        for command in unit.commands:
            if command.is_internal:
                state = "<span class='dim'>internal (procnto)</span>"
            else:
                resolved = model.resolve_command(command.command, unit.path_env)
                state = (
                    f"<span class='mono'>{esc(resolved.path)}</span>"
                    if resolved
                    else "<span class='pill error'>missing</span>"
                )
            script_rows.append(
                f"<tr><td class='mono'>{command.line}</td>"
                f"<td class='mono'>{esc(command.command)}"
                f"{' &amp;' if command.background else ''}</td>"
                f"<td>{state}</td></tr>"
            )
    script_html = (
        "<h2>Startup script resolution</h2><table><tr><th>Line</th><th>Command</th>"
        f"<th>Executable in image</th></tr>{''.join(script_rows)}</table>"
        if script_rows
        else ""
    )

    image_attrs = "".join(
        f"<tr><td class='mono'>{esc(k)}</td><td class='mono'>{esc(v)}</td></tr>"
        for k, v in model.image_values.items()
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ifs-lint report — {esc(os.path.basename(doc.path))}</title>
<style>{_CSS}</style></head><body>
<h1>ifs-lint report</h1>
<div class="sub">{esc(doc.path)} · QNX 8.0 mkifs buildfile · processor {esc(model.processor)}</div>
<div class="grid">
  <div class="card err"><div class="n">{summary.errors}</div><div class="k">errors</div></div>
  <div class="card warn"><div class="n">{summary.warnings}</div><div class="k">warnings</div></div>
  <div class="card info"><div class="n">{summary.infos}</div><div class="k">info</div></div>
  <div class="card"><div class="n">{len(model.nodes)}</div><div class="k">image nodes</div></div>
  <div class="card ok"><div class="n">{_human_size(model.total_size)}</div>
    <div class="k">sized files</div></div>
</div>
<h2>Findings</h2>
<table><tr><th>Level</th><th>Rule</th><th>Line</th><th>Message</th><th>Check</th></tr>
{''.join(rows)}</table>
{boot_html}
{script_html}
<h2>Image attributes</h2>
<table><tr><th>Attribute</th><th>Value</th></tr>{image_attrs or '<tr><td colspan=2>none</td></tr>'}</table>
<h2>Image tree</h2>
<div class="tree">{esc(chr(10).join(tree_lines))}</div>
<footer>ifs-lint {esc(tool_version)} · rules and references: docs/rule-reference.md ·
attribute set: QNX SDP 8.0 Utilities Reference, mkifs</footer>
</body></html>
"""
