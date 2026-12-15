# Architecture

```
buildfile ──▶ grammar.py ──▶ Document ──▶ model.py ──▶ Model ──▶ checks.py ──▶ Findings
                              (entries)    (image model)            (31 rules)      │
                                                                                    ▼
                                                              report.py: text / json / sarif / html
                                                              diff.py:   compare two models
```

The layering is deliberate: **only `grammar.py` sees text, and only `model.py`
sees the host filesystem.** Every rule therefore works on a structured image
and can be reasoned about (and tested) without a buildfile parser in the way.

## `grammar.py` — the QNX grammar

`mkifs` buildfiles are line oriented and *stateful*: an attribute written on a
line of its own applies to every following entry until it is changed. The
parser keeps the running attribute list (`_Parser.pending`) and hands each
entry the list that was in effect on its line, so `Entry.all_tokens` is a
faithful, ordered view. Later settings win, which is exactly how `[+optional]`
/ `[-optional]` pairs behave.

Details the parser implements because the documentation specifies them:

| behaviour | source |
| --- | --- |
| `#` starts a comment only at the start of a line or after whitespace | "There must be a space between a buildfile command and the pound sign." |
| inline files run from `target = {` to a line containing only `}` | "The contents of the inline file can't be on the same line as an opening or closing brace." |
| a backslash continues a line outside inline files | "another backslash, or a newline, which allows breaking up lines" |
| quoted values keep spaces (`[filter="gzip -9"]`) | examples in the attribute reference |
| `?+attr` sets the attribute only if it is not already set | "A question mark before an attribute makes the setting conditional." |
| `[+include]` splices a buildfile in place and circular inclusion is an error | "A(A) and A(B(C(B))) aren't valid" |

## `model.py` — the image

`build_model()` turns entries into `ImageNode`s, `ScriptUnit`s and a bootstrap
list. This is where QNX semantics live that no text search can express:

- `prefix` defaults to `proc/boot` when the buildfile declares `virtual=` or
  `physical=`, and to the empty string otherwise;
- absolute targets (`/usr/bin`) ignore the prefix; `mount` is prepended;
- a host *directory* as a source is imported recursively, with `drop=`
  patterns applied by file name;
- `autolink` adds the version-less `.so` name unless it is already defined;
- host files are looked up in mkifs's order — `cwd`, `search=`, then the
  `-r`/`$QNX_TARGET` layout (`{processor}/sbin`, `…/usr/bin`, `…/lib/dll`, …);
- `${VAR}` references are expanded from `--define`, `--qnx-target` and
  `--processor`, and *unresolved* variables are reported as such instead of
  silently becoming an empty path.

`parse_script()` implements the QNX startup-script dialect: leading
`VAR=value` tokens are environment assignments (`PATH=` is captured, because
command lookup depends on it), `&` marks a background command, and a line
starting with `#` is a comment.

## `checks.py` — the rules

Each rule is registered with a code, a name, a default severity and a link to
the QNX documentation. Rules only read the model. The set is chosen so that
every rule maps to something the documentation states, for example:

| rule | documentation basis |
| --- | --- |
| `IFSL005` split attribute groups | "the following is incorrect: `[uid=0] [gid=0] [perms=0666] file1`" |
| `IFSL006` duplicate target | duplicate handling of `+dupignore`, including which entry wins |
| `IFSL012` script command not in image | "its executable must be available when the script is executed" |
| `IFSL016` load address | the BSP Makefile's own comment that `IMAGE_LOAD_ADDR` must match `[image=]` |
| `IFSL018` zlib cannot boot | "An IFS compressed using zlib is not bootable" |

Severity is conservative on purpose: something that cannot be proven from the
buildfile is `info`, not `error`, and `--strict` promotes warnings for teams
that want the stronger gate.

## `report.py` and `diff.py` — output

- **text** — grouped by file, with hints and optional reference links;
- **json** — one object per buildfile with a summary; stable keys for scripts;
- **sarif 2.1.0** — rule metadata with `helpUri`, so GitHub code scanning links
  each alert back to the QNX documentation;
- **html** — a single self-contained file: the image tree, bootstrap order,
  script resolution and findings;
- **compare** — added/removed/changed nodes, image attributes, bootstrap lines
  and script commands between two buildfiles.

## Tests

`tests/` contains 88 tests: the grammar behaviours above, every validator, the
model rules (prefix, mount, imports, autolink, script PATH, `-r` layout,
unresolved variables), each check firing on its own fault and staying quiet on
a correct buildfile, the CLI contract (exit codes, all four formats, config
file) and the two example fixtures.

```bash
python -m pytest -q
```
