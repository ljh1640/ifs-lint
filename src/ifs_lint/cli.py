"""Command line interface for ifs-lint."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Sequence

from . import __version__
from . import attributes as attrs_mod
from .checks import CheckOptions, RULES, run_checks
from .diff import compare_models, render_diff_json, render_diff_text
from .grammar import parse_file
from .model import build_model
from .report import (
    render_html,
    render_json,
    render_manifest_json,
    render_manifest_text,
    render_sarif,
    render_text,
    summarise,
)

DEFAULT_CONFIG = ".ifslint.json"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _load_config(path: Optional[str], explicit: bool) -> Dict[str, object]:
    candidate = path
    if candidate is None:
        if os.path.isfile(DEFAULT_CONFIG):
            candidate = DEFAULT_CONFIG
        else:
            return {}
    elif not os.path.isfile(candidate):
        if explicit:
            raise SystemExit(f"ifs-lint: config file not found: {candidate}")
        return {}
    try:
        with open(candidate, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"ifs-lint: cannot read config {candidate}: {exc}")
    if not isinstance(data, dict):
        raise SystemExit(f"ifs-lint: config {candidate} must be a JSON object")
    return data


def _collect_buildfiles(paths: Sequence[str], recursive: bool = True) -> List[str]:
    found: List[str] = []
    for path in paths:
        if os.path.isdir(path):
            for root, _dirs, files in os.walk(path):
                for name in sorted(files):
                    if name.endswith(".build") or name.endswith(".bld"):
                        found.append(os.path.join(root, name))
                if not recursive:
                    break
        elif os.path.isfile(path):
            found.append(path)
        else:
            raise SystemExit(f"ifs-lint: no such file or directory: {path}")
    return found


def _build(path: str, args: argparse.Namespace, config: Dict[str, object]) -> "tuple":
    document = parse_file(path)
    processor = args.processor or str(config.get("processor") or "aarch64le")
    search_paths: List[str] = list(args.search_path or [])
    search_paths.extend(str(p) for p in (config.get("search_paths") or []))
    model = build_model(
        document,
        cwd=os.path.dirname(os.path.abspath(path)),
        processor=processor,
        root=args.root,
        qnx_target=args.qnx_target,
        search_paths=search_paths,
        host_fs=not args.no_host_fs,
        variables=dict(vars(args).get("define") or {}),
    )
    options = CheckOptions(
        strict=bool(getattr(args, "strict", False)),
        ignore=list(getattr(args, "ignore", None) or []) + list(config.get("ignore") or []),
        disabled=set(getattr(args, "disable", None) or []) | set(config.get("disable") or []),
        allow_external_commands=list(getattr(args, "allow_external", None) or [])
        + list(config.get("allow_external_commands") or []),
        host_fs=not args.no_host_fs,
    )
    return model, options


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def cmd_check(args: argparse.Namespace) -> int:
    config = _load_config(args.config, bool(args.config))
    buildfiles = _collect_buildfiles(args.paths)
    if not buildfiles:
        print("ifs-lint: no buildfiles found", file=sys.stderr)
        return 2

    all_findings = []
    all_results = []
    for path in buildfiles:
        model, options = _build(path, args, config)
        findings = run_checks(model, options)
        all_findings.extend(findings)
        all_results.append(
            {
                "buildfile": path,
                "processor": model.processor,
                "nodes": len(model.nodes),
                "bootable": model.bootable,
                "findings": [f.as_dict() for f in findings],
            }
        )

    summary = summarise(all_findings, files=len(buildfiles))
    colour = (not args.no_colour) and sys.stdout.isatty()
    if args.format == "json":
        payload: Dict[str, object] = {"summary": summary.as_dict(), "buildfiles": all_results}
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif args.format == "sarif":
        text = render_sarif(all_findings)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text)
        else:
            print(text)
    else:
        text = render_text(
            all_findings,
            summary,
            colour=colour,
            show_reference=args.show_reference,
            quiet=args.quiet,
        )
        print(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text)

    if summary.errors:
        return 1
    if args.strict and summary.warnings:
        return 1
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    config = _load_config(args.config, bool(args.config))
    path = args.path
    model, _options = _build(path, args, config)
    if args.format == "json":
        text = render_manifest_json(model)
    elif args.format == "html":
        from .checks import CheckOptions as _C

        findings = run_checks(model, _C(host_fs=not args.no_host_fs))
        text = render_html(model, findings, summarise(findings, files=1))
    else:
        text = render_manifest_text(model)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    config = _load_config(args.config, bool(args.config))
    old_model, _ = _build(args.old, args, config)
    new_model, _ = _build(args.new, args, config)
    diffs = compare_models(old_model, new_model)
    if args.format == "json":
        text = render_diff_json(old_model, new_model, diffs)
    else:
        colour = (not args.no_colour) and sys.stdout.isatty()
        text = render_diff_text(old_model, new_model, diffs, colour=colour)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    name = args.name
    attr = attrs_mod.lookup(name) or attrs_mod.SCRIPT_MODIFIERS.get(name)
    if attr is None:
        suggestion = attrs_mod.suggest(name)
        message = f"ifs-lint: unknown attribute {name!r}"
        if suggestion:
            message += f" (did you mean {', '.join(suggestion)}?)"
        print(message, file=sys.stderr)
        return 2
    form = (
        f"+{attr.name} / -{attr.name}"
        if attr.kind == "bool"
        else f"{attr.name}=<{attr.value_kind or 'value'}>"
    )
    print(f"[{form}]  ({attr.scope} scope)")
    print()
    print(attr.doc)
    if attr.notes:
        print()
        print(f"note: {attr.notes}")
    print()
    print(f"reference: {attr.url}")
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    if args.format == "json":
        print(
            json.dumps(
                {
                    code: {
                        "name": rule.name,
                        "severity": rule.severity,
                        "summary": rule.summary,
                        "reference": rule.reference,
                    }
                    for code, rule in sorted(RULES.items())
                },
                indent=2,
            )
        )
        return 0
    print(f"{'code':<8} {'level':<6} {'check':<32} meaning")
    for code, rule in sorted(RULES.items()):
        print(f"{code:<8} {rule.severity:<6} {rule.name:<32} {rule.summary}")
    return 0


def cmd_attributes(args: argparse.Namespace) -> int:
    if args.markdown:
        print(attrs_mod.as_markdown_table())
        return 0
    for name in sorted(attrs_mod.ATTRIBUTES):
        attr = attrs_mod.ATTRIBUTES[name]
        form = f"+/-{name}" if attr.kind == "bool" else f"{name}=…"
        print(f"{form:<24} {attr.scope:<6} {attr.doc}")
    print()
    print("script modifiers:", ", ".join(sorted(attrs_mod.SCRIPT_MODIFIERS)))
    return 0


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------
def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", "-r", action="append", metavar="DIR",
                        help="mkifs -r search root (may be repeated)")
    parser.add_argument("--qnx-target", metavar="DIR",
                        help="path to $QNX_TARGET, used to resolve binaries")
    parser.add_argument("--processor", metavar="CPU", default=None,
                        help="default processor (aarch64le, x86_64, …)")
    parser.add_argument("--search-path", action="append", metavar="DIR",
                        help="extra host directory to search for files")
    parser.add_argument("--define", action="append", metavar="K=V", default=[],
                        help="value for a ${VAR} reference")
    parser.add_argument("--no-host-fs", action="store_true",
                        help="do not touch host files (sizes and imports skipped)")
    parser.add_argument("--config", metavar="FILE", help="JSON config file")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ifs-lint",
        description="Lint QNX 8.0 mkifs buildfiles and print the image they describe.",
    )
    parser.add_argument("--version", action="version", version=f"ifs-lint {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="check one or more buildfiles")
    check.add_argument("paths", nargs="+")
    _add_common(check)
    check.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    check.add_argument("--out", metavar="FILE")
    check.add_argument("--strict", action="store_true",
                       help="treat warnings as errors")
    check.add_argument("--ignore", action="append", metavar="CODE[:TEXT]",
                       help="suppress a rule, optionally only for matching text")
    check.add_argument("--disable", action="append", metavar="CODE")
    check.add_argument("--allow-external", action="append", metavar="COMMAND",
                       help="a script command that comes from a mounted filesystem")
    check.add_argument("--no-colour", "--no-hint-colour", dest="no_colour",
                       action="store_true")
    check.add_argument("--quiet", action="store_true", help="hide hints")
    check.add_argument("--show-reference", action="store_true",
                       help="print the QNX documentation link with each finding")
    check.set_defaults(func=cmd_check)

    manifest = sub.add_parser("manifest", help="print the image the buildfile builds")
    manifest.add_argument("path")
    _add_common(manifest)
    manifest.add_argument("--format", choices=["text", "json", "html"], default="text")
    manifest.add_argument("--out", metavar="FILE")
    manifest.set_defaults(func=cmd_manifest)

    compare = sub.add_parser(
        "compare", help="show what changed between two buildfiles"
    )
    compare.add_argument("old")
    compare.add_argument("new")
    _add_common(compare)
    compare.add_argument("--format", choices=["text", "json"], default="text")
    compare.add_argument("--out", metavar="FILE")
    compare.add_argument("--no-colour", dest="no_colour", action="store_true")
    compare.set_defaults(func=cmd_compare)

    explain = sub.add_parser("explain", help="explain an attribute or script modifier")
    explain.add_argument("name")
    explain.set_defaults(func=cmd_explain)

    rules = sub.add_parser("rules", help="list the checks")
    rules.add_argument("--format", choices=["text", "json"], default="text")
    rules.set_defaults(func=cmd_rules)

    attributes = sub.add_parser("attributes", help="list the QNX 8.0 attribute set")
    attributes.add_argument("--markdown", action="store_true")
    attributes.set_defaults(func=cmd_attributes)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "define", None):
        variables = {}
        for item in args.define:
            key, _, value = item.partition("=")
            variables[key] = value
        args.define = variables
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
