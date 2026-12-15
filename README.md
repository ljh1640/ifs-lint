# ifs-lint

**A linter, image model and boot-time verifier for QNX 8.0 `mkifs` buildfiles.**

[demo video](https://youtu.be/JkyO4Jq-k10) ·
[HTML report example](https://ljh1640.github.io/ifs-lint/report-example.html) ·
[tutorial](docs/tutorial.md) ·
[Devpost project](https://devpost.com/software/ifs-lint)

`mkifs` fails quietly. A typo in an attribute, a path that only exists on the
build machine, a `[type=link]` whose target was never added, a startup script
that runs a driver that is not in the image — mkifs builds an image, the board
comes up, and then it just stops with nothing on the console. The
`mkifs` diagnostics that would explain it appear only on a machine with a
licensed QNX SDP, and only after the whole image has been assembled.

`ifs-lint` reads the buildfile the way `mkifs` does — the same attribute set,
the same stateful attribute rules, the same host-file search order — and tells
you what the image will contain and where it will break, in a second, on any
host, with no QNX licence and no target hardware.

```
$ ifs-lint check examples/broken/buildfile
examples/broken/buildfile
  ERROR IFSL016 examples/broken/buildfile:1
        [image=0x80000] does not match IMAGE_LOAD_ADDR = 0x200000 in the Makefile
  ERROR IFSL018 examples/broken/buildfile:1
        compress=1 (zlib) cannot be used for a bootable image
   WARN IFSL012 examples/broken/buildfile:47
        startup script runs 'ksh', which is not in this image and is not an internal
        command
…
11 error(s), 4 warning(s), 1 info  — problems
```

Every finding carries the QNX documentation section that justifies it
(`--show-reference`), so a rule is never a matter of opinion.

---

![the HTML report: 11 errors, 4 warnings, 1 info, 12 image nodes](docs/report-screenshot.png)

## What it does

| | |
| --- | --- |
| **`check`** | Parse a buildfile with the real QNX grammar and run 31 rules over it: unknown or misspelled attributes, invalid values, split `[uid=0] [gid=0]` groups, duplicate target paths, missing host files, dangling links, invalid script modifiers, zlib-compressed bootable images, `[image=]` that disagrees with the BSP Makefile's `IMAGE_LOAD_ADDR`, and more. |
| **Boot verification** | The startup script is parsed and every command is resolved against the image: internal `procnto` command, a node in the image, or a command that will not be found at boot. This is the check that catches a board that hangs at startup. |
| **`manifest`** | The image `mkifs` would produce: node tree with types, owners and sizes, the bootstrap order, and the script with each command resolved to the executable it will run. Text, JSON or a standalone HTML report. |
| **`compare`** | What changed between two buildfiles — node by node, boot order, script. Useful when a BSP moves from one board revision to another, or when a driver swap changes 50 files and you want to see which. |
| **`explain` / `attributes`** | The QNX 8.0 attribute set with its documentation links, from the command line. |
| **CI** | `--format sarif` produces SARIF 2.1.0 for GitHub code scanning; `--format json` for any other pipeline; exit code 1 on error, and `--strict` turns warnings into failures. |

### The boot verifier, in one example

```qnx
[+script] .script = {
    display_msg "Starting"
    devc-serpl011 -b115200      # serial driver: provides /dev/ser1
    reopen /dev/ser1            # ...but "reopen" here is an internal command
    ksh &                       # ksh runs only if it is in the image
}
```

```
$ ifs-lint check board.build
  WARN IFSL012 :5  startup script runs 'ksh', which is not in this image
                   and is not an internal command
```

QNX's own documentation says it plainly: *"In order to run a command, its
executable must be available when the script is executed."* A missing
executable in a startup script is a boot-time failure that no compiler and no
mkifs exit code will tell you about.

## Install

```bash
pip install .            # or: pipx install .
ifs-lint --version
```

No dependencies outside the Python standard library; Python 3.9+.

From a checkout, without installing:

```bash
PYTHONPATH=src python3 -m ifs_lint check images/rpi5.build
```

## Quick start

```bash
# lint one buildfile, with the QNX documentation link on every finding
ifs-lint check images/rpi5.build --show-reference

# lint a whole BSP tree at once
ifs-lint check . --root ~/qnx800/target/qnx

# see the image it builds, as an HTML report you can open in a browser
ifs-lint manifest images/rpi5.build --format html --out image.html

# what changed between the two board revisions?
ifs-lint compare images/rpi4.build ../bsp_rpi5/images/rpi5.build

# CI: fail the job on any error, upload SARIF
ifs-lint check images/rpi5.build --format sarif --out ifs-lint.sarif
```

### Options that change what can be verified

| flag | effect |
| --- | --- |
| `--qnx-target DIR` | point at `$QNX_TARGET` so files under it resolve |
| `--root DIR` / `-r DIR` | mkifs `-r` search root (repeatable) |
| `--processor CPU` | default processor for `-r` layouts (`aarch64le`, `x86_64`) |
| `--search-path DIR` | extra host directory to search |
| `--define K=V` | value for a `${VAR}` in the buildfile |
| `--no-host-fs` | do not touch host files (structure only, reproducible anywhere) |
| `--strict` | warnings fail the run |
| `--ignore CODE[:TEXT]` | suppress one rule, optionally only where the text matches |
| `--config FILE` | JSON config (`.ifslint.json` is picked up automatically) |

## QNX connection (what to look at)

This is a host-based developer tool for QNX 8.0 (hackathon category:
**Developer Tooling & Host Tools**). The QNX-specific substance is in the
model and the rules, not in the README:

- **The attribute set** — `src/ifs_lint/attributes.py` holds all 39 `mkifs`
  attributes with their documented form, scope and value rules, each with a
  link into the QNX 8.0 Utilities Reference. `validate_value()` implements the
  documented forms for permissions, address spaces, `mtime`, `sha256/512`,
  `autoso`, `ifs_csa`, `phys_align` and the rest.
- **The image model** — `src/ifs_lint/model.py` reproduces the QNX layout
  rules: `prefix` defaults to `proc/boot` for a bootable image, absolute
  targets ignore the prefix, `mount` prepends, host directories are imported
  recursively with `drop=` patterns, `autolink` adds the version-less
  `libfoo.so` link, and host files are searched in mkifs's order (`cwd`,
  `search=`, `-r` roots with `{processor}/sbin|bin|lib…`, `$QNX_TARGET`).
- **The boot model** — `parse_script()` and `Model.resolve_command()` implement
  the QNX startup-script semantics: internal commands (`display_msg`,
  `procmgr_symlink`, `reopen`, `waitfor`), the six documented script
  modifiers, `PATH=` taken from the script itself, and `&` backgrounding.
- **Buildfile artefacts in the repository** — `examples/qemu-aarch64/buildfile`
  is a complete bootable aarch64 QEMU image description; `examples/broken/`
  contains one fault per rule. `tests/` pins the behaviour of both.
- **Validated against published QNX 8.0 buildfiles** —
  `docs/corpus-report.md` is generated by `tools/scan_corpus.py`, which clones
  the public QNX BSPs (`qnx/bsp_raspberrypi-bcm2711-rpi4`,
  `qnx/bsp_raspberrypi-bcm2712-rpi5`) and lints their real image buildfiles.
  Current result: **2 buildfiles, 667 image nodes, 0 errors, 0 warnings**, three
  informational notes about links to runtime paths. No QNX source is copied
  into this repository.

## Build and run instructions

- **QNX version** — QNX SDP 8.0 (QNX Everywhere). Attribute set and grammar
  from the SDP 8.0 documentation, page updated 2026-11-05.
- **Target** — any QNX 8.0 target whose image is described by an `mkifs`
  buildfile: QEMU (`aarch64le`, `x86_64`) or hardware (the RPi4/RPi5 BSPs above
  are used as the corpus). No target hardware is needed to run the tool.
- **Toolchain** — this is a host tool: Python 3.9+ standard library only, on
  Linux, macOS or Windows. It does not need `mkifs`, the QNX SDP, or a QNX
  compiler. When an SDP *is* installed, `--qnx-target` and `--root` let the
  checks that need real binaries (file presence, image size, script resolution
  by file) run against it.
- **Install and run** —
  `pip install . && ifs-lint check <buildfile>`; tests with
  `python -m pytest` (88 tests).

## How it works

```
buildfile ──▶ grammar.py ──▶ Document ──▶ model.py ──▶ Model ──▶ checks.py ──▶ Findings
               (QNX grammar)   (entries)    (image model)  (nodes,        (31 rules)
                                                            scripts,
                                                            boot order)   ──▶ report.py
                                                                              text/json/
                                                                              sarif/html
```

`grammar.py` is line oriented and stateful, because buildfile attributes are:
an attribute on its own line applies to every following entry. `model.py`
folds that state into nodes, scripts and a bootstrap list; `checks.py` only
sees the model, never the raw text, which keeps the rules free of string
matching. See `docs/architecture.md`.

## Limitations, stated plainly

- `ifs-lint` is not `mkifs`. It models the documented behaviour; it does not
  assemble a filesystem, strip ELF sections, run the linker for bootstrap
  binaries, or verify checksums of files it cannot read.
- It cannot prove an image boots. It can prove that a command in the startup
  script has no executable in the image, which is one of the ways an image does
  *not* boot.
- Without `--qnx-target`/`--root` the tool cannot know whether a binary from
  the SDP exists; it says so (`IFSL007`, info) instead of guessing.
- The checks that involve the host filesystem are only as complete as the host
  filesystem you give it.

## Tutorial

`docs/tutorial.md` is a 15-minute walkthrough: read an image before building
it, break a startup script on purpose, get the rule's documentation, point the
tool at a real BSP, and compare two board revisions.

## Licence

MIT — see `LICENSE`.
