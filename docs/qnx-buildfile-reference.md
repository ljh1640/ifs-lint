# QNX 8.0 buildfile reference

Everything in this chapter is taken from the QNX SDP 8.0 documentation set. It exists because the QNX manual is the authority and this tool should never be the only place a rule comes from: each finding names the section below that justifies it.

Source: QNX SDP 8.0 Utilities Reference, `mkifs` (https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html) and the Building Embedded Systems guide, *OS Image Buildfiles* chapter.

## Line forms

A buildfile is a line-oriented list of file specifications. Each line is `[attributes] file_specification`, and both halves are optional:

| form | meaning |
| --- | --- |
| `path` | copy the host file, landing at `mount` + `prefix` + `path` |
| `target=host` | copy `host` to the target path `target` |
| `target={ … }` | create the file from the lines between the braces |
| `binary arg arg` | bootstrap section: the binary and its arguments |
| `[attribute]` alone | set the attribute for every following entry |

An attribute on the same line as a file applies to that file only; an attribute on a line of its own stays in effect until it is changed. Attributes must share one pair of brackets — `[uid=0 gid=0] file` is correct, `[uid=0] [gid=0] file` is not.

## Attribute set

| Attribute | Form | Scope | Meaning |
| --- | --- | --- | --- |
| `autolink` | `+autolink` / `-autolink` | image | Rename a shared object to its SONAME and add the version-less symlink (on by default). |
| `autoso` | `autoso=…` | entry | Detect shared objects that included binaries need but the buildfile lacks: none (default), list, add. |
| `big_pages` | `+big_pages` / `-big_pages` | entry | Let mkifs pick a page size from pagesizes to align binaries. |
| `bigendian` | `+bigendian` / `-bigendian` | image | Byte order of the image filesystem (normally taken from the bootfile). |
| `cd` | `cd=…` | entry | Change to this host directory before opening the host file. |
| `chain` | `chain=…` | image | Address at which the OS finds the next image filesystem. |
| `cksum` | `cksum=…` | entry | Expected cksum(1) value of the host file; a mismatch aborts the build. |
| `compress` | `compress=…` | image | Compress the image: +compress/-compress, or compress=1 (zlib), 2 (LZO), 3 (UCL8). |
| `dperms` | `dperms=…` | entry | Access permissions of a directory created by the buildfile (default *). |
| `drop` | `drop=…` | entry | Filename patterns to exclude while a host directory is imported recursively. |
| `dupignore` | `+dupignore` / `-dupignore` | entry | Ignore a second entry for a target path that is already defined (off by default; a duplicate is otherwise an error). |
| `filter` | `filter=…` | entry | Run the host file through a program and put its standard output in the image. |
| `followlink` | `+followlink` / `-followlink` | entry | Resolve symbolic links found on the host and include their targets (on by default). |
| `gid` | `gid=…` | entry | Group ID of the target file: a number, or * for the host file's ID. |
| `ifs_csa` | `ifs_csa=…` | image | Inject an IFS checksum array so the boot loader and startup-verifier can check image integrity: none (default) or crc32c. |
| `image` | `image=…` | image | Base address and size limits of the image filesystem: [start][-end][,max][=total][%align]. |
| `include` | `+include` / `-include` | entry | Process the named file as part of the buildfile instead of adding it to the image. |
| `keeplinked` | `+keeplinked` / `-keeplinked` | entry | Keep the linker artifact of a relocated bootstrap binary as binary.sym on the host for debug symbol lookup. |
| `keepsection` | `keepsection=…` | entry | Sections that must not be stripped from the ELF file. |
| `linker` | `linker=…` | entry | printf-like macro expansion that tells mkifs how to build the linker command line for relocatable objects. |
| `module` | `module=…` | entry | Add an optional kernel module (for example contextid) to procnto. |
| `mount` | `mount=…` | image | Mount point of the image filesystem (default /). |
| `mtime` | `mtime=…` | entry | Timestamp of the target file: * (host timestamp) or YYYY-MM-DD-HH:MM:SS in UTC. |
| `optional` | `+optional` / `-optional` | entry | A missing host file is a warning (+optional) or an error (-optional, the default). |
| `page_align` | `+page_align` / `-page_align` | entry | Align a data file (or +raw file) on a page boundary. |
| `pagesizes` | `pagesizes=…` | entry | Page sizes the hardware supports, used as alignment hints when big_pages is on. |
| `perms` | `perms=…` | entry | Access permissions of the target file: an octal number, *, or a symbolic mode string. |
| `phys_align` | `phys_align=…` | entry | Align an object on a physical address boundary: size[,group]. |
| `physical` | `physical=…` | image | Legacy form of virtual; documented as not currently implemented. Use virtual. |
| `prefix` | `prefix=…` | image | Prefix added to relative target names; defaults to proc/boot for a bootable image and to empty otherwise. |
| `ram` | `ram=…` | image | Base address and size limits of the read/write memory the image occupies; required together with image= for ROM/flash images. |
| `raw` | `+raw` / `-raw` | entry | Keep debug and source-version information in the binary (mkifs strips them by default). |
| `script` | `+script` / `-script` | entry | Treat the file as a startup script that procnto runs after it has initialized.  Multiple script files are merged in buildfile order. |
| `search` | `search=…` | both | Colon-separated host directories searched for files that are not found relative to the working directory. |
| `sha256` | `sha256=…` | entry | Expected SHA-256 of the host file. |
| `sha512` | `sha512=…` | entry | Expected SHA-512 of the host file. |
| `type` | `type=…` | entry | Type of the node in the image: file (default), link, fifo, dir. |
| `uid` | `uid=…` | entry | User ID of the target file: a number, or * for the host file's ID. |
| `virtual` | `virtual=…` | image | Build a bootable image: [cpu,]bootfile [filter_args].  The bootstrap section. |

## Script modifiers

Inside a `+script` file, a line may begin with a bracket group that changes how the command runs:

| Modifier | Form | Meaning |
| --- | --- | --- |
| `argv0` | `argv0=…` | argv[0] of the command that follows. |
| `cpu` | `cpu=…` | CPU index (or *) the process is bound to. |
| `critical` | `+critical` / `-critical` | mkifs__ScriptFiles |
| `external` | `+external` / `-external` | mkifs__ScriptFiles |
| `pri` | `pri=…` | Priority, optionally followed by a scheduling policy letter. |
| `session` | `+session` / `-session` | mkifs__ScriptFiles |

## Internal script commands

The process manager interprets these itself, so they need no file in the image: `display_msg`, `procmgr_symlink`, `reopen`, `waitfor`.
Everything else in a script must be an executable that already exists in the image, or on a filesystem mounted before that line runs.

## Image layout rules the model reproduces

1. `prefix` defaults to `proc/boot` for a bootable image (one with `virtual=` or `physical=`) and to the empty string otherwise.
2. A target path beginning with `/` is absolute and ignores `prefix`.
3. `mount` defaults to `/` and is prepended to the prefixed path.
4. A host *directory* named as a source is imported recursively; `drop=` patterns exclude files by name during that import.
5. `autolink` (on by default) adds the version-less name of a shared object as a symbolic link, unless that name is already defined.
6. A second entry for the same target path is an error unless one side sets `+dupignore`.

## Where mkifs looks for a host file

1. the current directory (or `cd=` if given),
2. each directory of `search=`,
3. for a bare name, `-r` root paths: `root/{processor}/sbin`, `…/usr/sbin`, `…/boot/sys`, `…/bin`, `…/usr/bin`, `…/lib`, `…/lib/dll`, `…/usr/lib`,
4. the same layout under `$QNX_TARGET`.

`ifs-lint` follows the same order, which is why `--root` and `--qnx-target` change which files it can vouch for.
