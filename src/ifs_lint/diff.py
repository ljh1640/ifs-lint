"""Compare two buildfiles: what changed in the image, the boot order and the script.

BSP trees move: a new board revision, a driver swap, a permission fix.  The
interesting question is not "does this buildfile lint" but "what did this image
change compared with the one that booted last week".  ``compare`` answers that
from the two buildfiles alone, without needing either image on disk.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .model import ImageNode, Model

__all__ = ["Difference", "compare_models", "render_diff_text", "render_diff_json"]


@dataclass
class Difference:
    kind: str                      # image-attribute | node | bootstrap | script
    change: str                    # added | removed | changed
    key: str
    detail: str = ""
    old: Optional[str] = None
    new: Optional[str] = None


def _node_fingerprint(node: ImageNode) -> str:
    parts = [node.kind]
    if node.link_target:
        parts.append(f"-> {node.link_target}")
    if node.perms:
        parts.append(f"perms={node.perms}")
    if node.uid is not None or node.gid is not None:
        parts.append(f"owner={node.uid or '*'}:{node.gid or '*'}")
    if node.arguments:
        parts.append(f"args={node.arguments}")
    if node.origin != "explicit":
        parts.append(node.origin)
    return " ".join(parts)


def _node_map(model: Model) -> Dict[str, ImageNode]:
    # later definitions win, exactly like mkifs duplicate handling
    out: Dict[str, ImageNode] = {}
    for node in model.nodes:
        out[node.path] = node
    return out


def compare_models(old: Model, new: Model) -> List[Difference]:
    diffs: List[Difference] = []

    for key in sorted(set(old.image_values) | set(new.image_values)):
        before = old.image_values.get(key)
        after = new.image_values.get(key)
        if before != after:
            diffs.append(
                Difference(
                    kind="image-attribute",
                    change="changed" if before and after else ("added" if after else "removed"),
                    key=key,
                    old=before,
                    new=after,
                )
            )

    old_nodes = _node_map(old)
    new_nodes = _node_map(new)
    for path in sorted(set(old_nodes) - set(new_nodes)):
        diffs.append(
            Difference("node", "removed", path, old=_node_fingerprint(old_nodes[path]))
        )
    for path in sorted(set(new_nodes) - set(old_nodes)):
        diffs.append(
            Difference("node", "added", path, new=_node_fingerprint(new_nodes[path]))
        )
    for path in sorted(set(old_nodes) & set(new_nodes)):
        before = _node_fingerprint(old_nodes[path])
        after = _node_fingerprint(new_nodes[path])
        if before != after:
            diffs.append(
                Difference("node", "changed", path, old=before, new=after)
            )
        else:
            size_before = old_nodes[path].size
            size_after = new_nodes[path].size
            if (
                size_before is not None
                and size_after is not None
                and size_before != size_after
            ):
                diffs.append(
                    Difference(
                        "node",
                        "changed",
                        path,
                        old=f"{size_before} bytes",
                        new=f"{size_after} bytes",
                        detail="size",
                    )
                )

    old_boot = [(c.command, c.arguments) for c in old.boot_commands]
    new_boot = [(c.command, c.arguments) for c in new.boot_commands]
    if old_boot != new_boot:
        for index in range(max(len(old_boot), len(new_boot))):
            before = old_boot[index] if index < len(old_boot) else None
            after = new_boot[index] if index < len(new_boot) else None
            if before != after:
                diffs.append(
                    Difference(
                        "bootstrap",
                        "changed" if before and after else ("added" if after else "removed"),
                        f"#{index + 1}",
                        old=_fmt_boot(before),
                        new=_fmt_boot(after),
                    )
                )

    old_script: List[Tuple[str, str, bool]] = []
    for unit in old.scripts:
        for command in unit.commands:
            old_script.append((command.command, command.arguments, command.background))
    new_script: List[Tuple[str, str, bool]] = []
    for unit in new.scripts:
        for command in unit.commands:
            new_script.append((command.command, command.arguments, command.background))
    old_counter = _count(old_script)
    new_counter = _count(new_script)
    for key in sorted(set(old_counter) | set(new_counter)):
        before = old_counter.get(key, 0)
        after = new_counter.get(key, 0)
        if before != after:
            diffs.append(
                Difference(
                    "script",
                    "added" if after > before else "removed",
                    _fmt_script(key),
                    old=str(before) if before else None,
                    new=str(after) if after else None,
                )
            )
    return diffs


def _count(items: Sequence[Tuple[str, str, bool]]) -> Dict[Tuple[str, str, bool], int]:
    out: Dict[Tuple[str, str, bool], int] = {}
    for item in items:
        out[item] = out.get(item, 0) + 1
    return out


def _fmt_boot(item: Optional[Tuple[str, str]]) -> Optional[str]:
    if item is None:
        return None
    return (item[0] + " " + item[1]).strip()


def _fmt_script(item: Tuple[str, str, bool]) -> str:
    command, arguments, background = item
    return f"{command} {arguments}{' &' if background else ''}".strip()


def render_diff_text(
    old: Model, new: Model, diffs: Sequence[Difference], *, colour: bool = True
) -> str:
    from .report import _paint

    lines: List[str] = []
    lines.append(_paint(f"- {old.document.path}", "red", colour))
    lines.append(_paint(f"+ {new.document.path}", "green", colour))
    lines.append("")
    if not diffs:
        lines.append("the two buildfiles describe the same image")
        return "\n".join(lines)
    for kind in ("image-attribute", "node", "bootstrap", "script"):
        group = [d for d in diffs if d.kind == kind]
        if not group:
            continue
        lines.append(_paint(f"{kind} ({len(group)})", "bold", colour))
        for diff in group:
            marker = {"added": "+", "removed": "-", "changed": "~"}.get(diff.change, "?")
            colour_name = {"added": "green", "removed": "red"}.get(diff.change, "yellow")
            head = _paint(f"  {marker} {diff.key}", colour_name, colour)
            if diff.old is not None or diff.new is not None:
                head += f"  {diff.old or '(absent)'} -> {diff.new or '(absent)'}"
            lines.append(head)
        lines.append("")
    counts = {c: sum(1 for d in diffs if d.change == c) for c in ("added", "removed", "changed")}
    lines.append(
        f"{counts['added']} added, {counts['removed']} removed, {counts['changed']} changed"
    )
    return "\n".join(lines)


def render_diff_json(
    old: Model, new: Model, diffs: Sequence[Difference]
) -> str:
    return json.dumps(
        {
            "old": old.document.path,
            "new": new.document.path,
            "summary": {
                "added": sum(1 for d in diffs if d.change == "added"),
                "removed": sum(1 for d in diffs if d.change == "removed"),
                "changed": sum(1 for d in diffs if d.change == "changed"),
            },
            "differences": [
                {
                    "kind": d.kind,
                    "change": d.change,
                    "key": d.key,
                    "old": d.old,
                    "new": d.new,
                    "detail": d.detail,
                }
                for d in diffs
            ],
        },
        indent=2,
        ensure_ascii=False,
    )
