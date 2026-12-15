# Rule reference

Each rule names the documentation that justifies it. `ifs-lint rules` prints this list; `ifs-lint explain <attribute>` explains a single attribute.

| code | level | check | what it means |
| --- | --- | --- | --- |
| `IFSL001` | error | unknown-attribute | Attribute name is not part of the QNX 8.0 mkifs attribute set. |
| `IFSL002` | error | attribute-needs-sign-or-value | A boolean attribute needs '+' or '-', a value attribute needs '='. |
| `IFSL003` | error | invalid-attribute-value | An attribute value is outside the documented form. |
| `IFSL004` | info | image-attribute-on-entry | An image-wide attribute is attached to a single file entry, so it changes the whole image, not that file. |
| `IFSL005` | error | split-attribute-groups | Attributes must share one pair of brackets: [uid=0 gid=0], not [uid=0] [gid=0]. |
| `IFSL006` | error | duplicate-target-path | Two entries define the same target path and +dupignore is not enabled. |
| `IFSL007` | error | host-file-not-found | mkifs cannot find a host file the buildfile asks for. |
| `IFSL008` | warn | absolute-host-path | An absolute host path ties the image to one machine; -r roots and search= keep the build reproducible. |
| `IFSL009` | warn | backslash-path | QNX recommends forward slashes even on Windows hosts; backslashes can change how a path is interpreted. |
| `IFSL010` | warn | link-target-not-in-image | A symbolic link points at a target this image does not contain. |
| `IFSL011` | error | link-without-target | type=link needs 'name=target'. |
| `IFSL012` | warn | script-command-not-in-image | The startup script runs a command that is neither an internal procnto command nor a file in this image. |
| `IFSL013` | info | script-command-blocks-boot | A long-running program runs in the foreground without '&'; if it does not daemonize, the rest of the script never runs. |
| `IFSL014` | error | unknown-script-modifier | A script modifier is not one of argv0, cpu, critical, external, pri, session. |
| `IFSL015` | info | internal-command-shadowed | A file in the image has the name of an internal procnto command; the script needs +external to reach it. |
| `IFSL016` | error | image-load-address-mismatch | The [image=] start address disagrees with IMAGE_LOAD_ADDR in the directory's Makefile. |
| `IFSL017` | warn | processor-mismatch | The bootfile CPU in [virtual=] disagrees with PROCESSOR in the Makefile. |
| `IFSL018` | error | zlib-compressed-bootable-image | A zlib-compressed IFS is not bootable (docs: compress=1). |
| `IFSL019` | info | not-bootable | No [virtual=] attribute, so mkifs builds a plain (non-bootable) IFS. |
| `IFSL020` | error | inline-file-unterminated | An inline file is missing its closing brace. |
| `IFSL021` | error | unparsable-line | The line is not valid buildfile syntax. |
| `IFSL022` | warn | case-conflicting-targets | Two target paths differ only by case, which collides on case-insensitive hosts and confuses readers. |
| `IFSL023` | error | include-problem | An included buildfile is missing or includes itself. |
| `IFSL024` | warn | search-directory-missing | A search= directory does not exist on this host. |
| `IFSL025` | info | perms-on-link | Permission bits do not apply to a symbolic link node. |
| `IFSL026` | warn | empty-script | A file is marked +script but has no commands. |
| `IFSL027` | info | merged-scripts | Several +script files are merged into the first one's name, in buildfile order. |
| `IFSL028` | error | image-exceeds-max-size | The image is larger than the maxsize given in [image=]. |
| `IFSL029` | warn | bootstrap-incomplete | A bootable image's bootstrap list is missing the startup or the kernel. |
| `IFSL030` | warn | duplicate-image-attribute | An image-wide attribute is set more than once; the last setting wins. |
| `IFSL031` | warn | deprecated-attribute | The attribute is documented as not implemented or superseded. |

## Levels

- **error** — the image mkifs would build is wrong, or mkifs would stop.
- **warning** — the image builds, but something is likely to bite: a file that will be missing, a link that will dangle, a script command that will not be found.
- **info** — a fact worth knowing about the image; never fails a run unless you pass `--strict`.

## Suppressing a rule

```
ifs-lint check images/rpi5.build --ignore IFSL012:ssh
ifs-lint check images/rpi5.build --disable IFSL010
```

or in `.ifslint.json` next to the buildfile:

```json
{
  "disable": ["IFSL010"],
  "ignore": ["IFSL012:from-the-disk"],
  "allow_external_commands": ["ntoarm-safe"],
  "processor": "aarch64le",
  "search_paths": ["../install"]
}
```
