# Tutorial: find out why a QNX image does not boot, in 15 minutes

A QNX board that hangs at startup usually gives you one line of console output
and no error. This tutorial uses `ifs-lint` to find the cause from the
buildfile alone, then walks through the QNX rules you will use most: the
attribute set, the image layout, the startup script and the bootstrap section.

No QNX licence, SDP or target hardware is needed — the tutorial uses the
buildfiles that ship in this repository plus two buildfiles published by QNX.

**What you need:** Python 3.9 or newer, `git`.

---

## Step 1 — Install

```bash
git clone https://github.com/ljh1640/ifs-lint
cd ifs-lint
pip install .
ifs-lint --version
```

Expected:

```
ifs-lint 0.1.0
```

Without installing, `PYTHONPATH=src python3 -m ifs_lint …` does the same thing.

---

## Step 2 — Read the image before you build it

A buildfile is a description of an image; `manifest` prints that image.

```bash
ifs-lint manifest examples/qemu-aarch64/buildfile | head -30
```

Expected (abridged):

```
buildfile   examples/qemu-aarch64/buildfile
processor   aarch64le
mount       /
prefix      proc/boot
bootable    yes
image       0x1400000
virtual     aarch64le,elf

nodes       19
```

The important line is `prefix  proc/boot`. QNX makes it `proc/boot`
automatically for a bootable image, so the entry `libc.so` becomes
`/proc/boot/libc.so` — **not** `/libc.so`. Most "file not found at boot"
problems start here.

---

## Step 3 — Verify the startup script

A startup script runs before anything else. Every command in it must be an
internal `procnto` command or a file that is already in the image.

```bash
ifs-lint manifest examples/qemu-aarch64/buildfile | sed -n '/startup script/,$p'
```

Expected:

```
startup script
  /proc/boot/.script  (PATH=/proc/boot : /sbin : /bin : /usr/bin : /usr/sbin : /usr/libexec)
      19  display_msg  ->  internal (procnto)
      22  procmgr_symlink  ->  internal (procnto)
      24  slogger2  ->  /proc/boot/slogger2
      25  pipe  ->  /proc/boot/pipe
      26  devc-pty  ->  /proc/boot/devc-pty
      27  random  ->  /proc/boot/random
      30  ksh &  ->  /proc/boot/ksh
```

`internal (procnto)` means the process manager interprets it itself. Anything
else shows the node it will execute. A line that says `NOT IN IMAGE` is a
command that will fail at boot — that is what `IFSL012` reports.

---

## Step 4 — Break the image on purpose

Copy the example and remove one program from the image:

```bash
cp -r examples/qemu-aarch64 /tmp/demo && cd /tmp/demo
sed -i '/^ksh$/d' buildfile
ifs-lint check buildfile
```

Expected:

```
/tmp/demo/buildfile
  WARN IFSL012 :30  startup script runs 'ksh', which is not in this image
                    and is not an internal command
        hint: add the binary to the image, or mount the filesystem that
              provides it before this line
```

Nothing else complains. `mkifs` would build that image without a warning, and
the console would simply stop where `ksh` should have started.

> **Exercise 1.** Remove `procnto-smp-instr` from the bootstrap section and
> run `ifs-lint check buildfile`. Which rule fires, and why is that failure
> worse than a missing `ksh`?

---

## Step 5 — Get the rule's source

Every finding points into the QNX documentation:

```bash
ifs-lint check buildfile --show-reference
```

```
  WARN IFSL012 :30  …
        ref:  https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/
              topic/m/mkifs.html#mkifs__ScriptFiles
```

That section says: *"In order to run a command, its executable must be
available when the script is executed."* The rule is not this tool's opinion.

---

## Step 6 — The whole rule set at once

`examples/broken/buildfile` contains one fault per rule:

```bash
ifs-lint check examples/broken/buildfile --no-colour | grep -E "IFSL0"
```

Expected codes include `IFSL001` (unknown attribute), `IFSL005` (split bracket
groups), `IFSL006` (duplicate target), `IFSL011` (link with no target),
`IFSL012` (script command not in image), `IFSL014` (unknown script modifier),
`IFSL016` (`[image=]` against `IMAGE_LOAD_ADDR`) and `IFSL018` (zlib on a
bootable image).

Two of them deserve a closer look.

**Attributes share one pair of brackets.** `[uid=0] [gid=0] file` looks
reasonable and is wrong:

```bash
ifs-lint explain uid
```

The second group is not an attribute of the file at all; QNX documents the
combined form `[uid=0 gid=0 perms=0666] file1`.

**A zlib image cannot boot.** `[compress=1]` is zlib, and the reference says
plainly that an IFS compressed with zlib is not bootable. `ifs-lint` reports
`IFSL018` when `compress=1` meets `[virtual=]`. `compress=3` (UCL8, the
default) is fine.

---

## Step 7 — Point it at a real QNX BSP

The public QNX BSPs are the best test set; the tool clones them for you:

```bash
python3 tools/scan_corpus.py --out /tmp/corpus.md
cat /tmp/corpus.md
```

Expected summary:

```
2 buildfiles, 667 image nodes, 0 errors, 0 warnings, 6 info.
```

Three of those six notes are `IFSL010` — `/tmp -> /dev/shmem` style links whose
target appears at runtime, which is why the rule is `info` and not `warning`.

Now point it at the BSP you are actually working on, with the SDP installed:

```bash
ifs-lint check ~/bsp/images/*.build \
  --root ~/qnx800/target/qnx \
  --processor aarch64le \
  --show-reference
```

With `--root`, the checks that need real binaries switch on: files that are not
on disk become errors, image sizes are compared against `image=…,maxsize`, and
script commands can be resolved through the SDP search paths.

> **Exercise 2.** Run the same command without `--root`. Which finding changes
> severity, and why is that the honest answer?

---

## Step 8 — Compare two board revisions

`compare` answers "what changed in this image":

```bash
ifs-lint compare path/to/rpi4.build path/to/rpi5.build | head -20
```

Expected:

```
- …/rpi4.build
+ …/rpi5.build

node (50)
  - /sbin/devc-serminiuart  file owner=0:0 -> (absent)
  + /sbin/gpio-rp1  (absent) -> file owner=0:0
  …
```

Use it before flashing a new BSP: if a driver you rely on moved, or a
permission changed, it is visible here instead of on the board.

---

## Step 9 — Put it in CI

```bash
ifs-lint check images/rpi5.build --format sarif --out ifs-lint.sarif
```

Upload that file with `github/codeql-action/upload-sarif@v3` and each finding
appears in the repository's code scanning view, with the QNX reference as its
help link. For a stricter gate, add `--strict`, which treats warnings as
errors.

---

## Where to go next

- `docs/qnx-buildfile-reference.md` — the QNX 8.0 attribute set this tool
  implements, with documentation links.
- `docs/rule-reference.md` — every rule, its severity and what it means.
- `docs/architecture.md` — how the parser, the image model and the rules fit
  together.
- `ifs-lint rules`, `ifs-lint explain <attribute>`, `ifs-lint attributes`.
