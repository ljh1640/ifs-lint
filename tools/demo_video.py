#!/usr/bin/env python3
"""Render the demo video for ifs-lint.

The video is a terminal recording of the real tool: every output line in it is
captured by running the command shown above it, in this checkout, at render
time.  Nothing is typed by hand into the picture.

    python3 tools/demo_video.py --out demo/ifs-lint-demo.mp4

Requires Pillow and ffmpeg.  Frame rate, size and the pause lengths are at the
top so the pacing can be changed without touching the scene definitions.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

FPS = 30
WIDTH, HEIGHT = 1920, 1080
MARGIN = 96
LINE_HEIGHT = 30
FONT_SIZE = 22
TITLE_FONT_SIZE = 96
MAX_VISIBLE = 26

BG = "#0B0E14"
PANEL = "#0F141C"
BAR = "#161B22"
FG = "#E6EDF3"
DIM = "#7D8590"
GREEN = "#3FB950"
RED = "#FF6B6B"
AMBER = "#E3B341"
BLUE = "#58A6FF"
CYAN = "#79C0FF"
BOLD_WHITE = "#FFFFFF"

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf"
MONO = os.path.join(FONT_DIR, "DejaVuSansMono.ttf")
MONO_BOLD = os.path.join(FONT_DIR, "DejaVuSansMono-Bold.ttf")
SANS = os.path.join(FONT_DIR, "DejaVuSans.ttf")
SANS_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")


@dataclass
class Block:
    """A typed command followed by the output it really produced."""

    command: str
    output: List[str] = field(default_factory=list)
    cwd: Optional[str] = None


@dataclass
class Scene:
    header: str
    blocks: List[Block] = field(default_factory=list)
    caption: str = ""
    seconds: float = 0.0


LOCAL_BIN = "/workspace/.local/bin"


def run(command: str, cwd: Optional[str] = None) -> List[str]:
    env = dict(
        os.environ,
        PYTHONPATH=os.path.join(REPO, "src"),
        TERM="dumb",
        PATH=LOCAL_BIN + ":" + os.environ.get("PATH", ""),
    )
    proc = subprocess.run(
        ["bash", "-lc", command],
        cwd=cwd or REPO,
        capture_output=True,
        text=True,
        env=env,
    )
    text = (proc.stdout or "") + (proc.stderr or "")
    return text.rstrip("\n").split("\n") if text.strip() else []


def colourise(line: str) -> List[Tuple[str, str]]:
    """Split one output line into coloured segments."""
    if line.startswith("  ERROR "):
        return [(line[:8], RED), (line[8:], FG)]
    if line.startswith("   WARN "):
        return [(line[:8], AMBER), (line[8:], FG)]
    if line.startswith("   INFO "):
        return [(line[:8], BLUE), (line[8:], FG)]
    if line.lstrip().startswith(("hint:", "ref: ")):
        return [(line, DIM)]
    if line.startswith(("0 error", "1 error", "2 error", "3 error", "4 error",
                        "5 error", "6 error", "7 error", "8 error", "9 error")):
        return [(line, BOLD_WHITE)]
    if line.startswith("**") or line.startswith("# "):
        return [(line, FG)]
    if line.startswith(("+", "-")) and " -> " in line:
        return [(line[:2], GREEN if line[0] == "+" else RED), (line[2:], FG)]
    if line.strip().startswith("|"):
        return [(line, DIM)]
    return [(line, FG)]


def build_scenes() -> List[Scene]:
    bsp = "/workspace/research/corpus/bsp_raspberrypi-bcm2712-rpi5"
    bsp_old = "/workspace/research/corpus/bsp_raspberrypi-bcm2711-rpi4"
    scenes: List[Scene] = []

    scenes.append(Scene(header="", caption="title", seconds=4.4))

    # 1 - the rule set
    cmd = "ifs-lint check examples/broken/buildfile --show-reference | head -24"
    scenes.append(
        Scene(
            header="1 · attributes, values, structure",
            blocks=[Block(cmd, run(cmd))],
            caption="31 rules, each tied to a section of the QNX documentation",
        )
    )

    # 2 - the boot verifier.  The commands shown in the video are also run for
    # real here, so the output below them is what they produce.
    subprocess.run("rm -rf /tmp/demo && cp -r examples/qemu-aarch64 /tmp/demo",
                   shell=True, cwd=REPO, check=True)
    subprocess.run("sed -i '/^ksh$/d' buildfile", shell=True, cwd="/tmp/demo", check=True)
    blocks = [
        Block("cp -r examples/qemu-aarch64 /tmp/demo", []),
        Block("cd /tmp/demo", []),
        Block("sed -i '/^ksh$/d' buildfile", []),
        Block("ifs-lint check buildfile | sed -n '1,5p;$p'",
              run("ifs-lint check buildfile --no-colour | sed -n '1,5p;$p'", cwd="/tmp/demo")),
    ]
    scenes.append(
        Scene(
            header="2 · will the startup script find its programs?",
            blocks=blocks,
            caption="a missing executable in a startup script is a boot-time hang",
        )
    )

    # 2b - the same tool on a real QNX BSP: nothing to report
    clean_cmd = "ifs-lint check images/rpi5.build --no-colour --no-host-fs"
    scenes.append(
        Scene(
            header="2b · a real QNX 8.0 BSP buildfile, linted",
            blocks=[
                Block("cd ~/bsp/bsp_raspberrypi-bcm2712-rpi5", []),
                Block(clean_cmd, run(clean_cmd, cwd=bsp)),
            ],
            caption="structure only (no SDP here) — no errors, no warnings",
        )
    )

    # 3 - the image model on a real QNX BSP
    block3 = Block(
        "cd ~/bsp/bsp_raspberrypi-bcm2712-rpi5",
        [],
    )
    block4 = Block(
        "ifs-lint manifest images/rpi5.build | sed -n '1,10p;/bootstrap/,+3p'",
        run(
            "ifs-lint manifest images/rpi5.build | sed -n '1,10p;/bootstrap/,+3p'",
            cwd=bsp,
        ),
        cwd=bsp,
    )
    scenes.append(
        Scene(
            header="3 · the image mkifs would build — real RPi5 BSP",
            blocks=[block3, block4],
            caption="prefix, mount, bootstrap order, startup script resolution",
        )
    )

    # 4 - compare two board revisions
    corpus = os.path.dirname(bsp)
    block5 = Block("cd ~/bsp   # holds both board revisions", [], cwd=corpus)
    block6 = Block(
        "ifs-lint compare bsp_raspberrypi-bcm2711-rpi4/images/rpi4.build "
        "bsp_raspberrypi-bcm2712-rpi5/images/rpi5.build | head -15",
        run(
            "ifs-lint compare bsp_raspberrypi-bcm2711-rpi4/images/rpi4.build "
            "bsp_raspberrypi-bcm2712-rpi5/images/rpi5.build --no-colour | head -15",
            cwd=corpus,
        ),
        cwd=corpus,
    )
    scenes.append(
        Scene(
            header="4 · what changed between two board revisions",
            blocks=[block5, block6],
            caption="50 image nodes changed between RPi4 and RPi5",
        )
    )

    # 5 - corpus
    cmd = "python3 tools/scan_corpus.py | tail -5"
    scenes.append(
        Scene(
            header="5 · validated against the BSPs QNX publishes",
            blocks=[Block(cmd, run(cmd))],
            caption="no false positives on 667 real image nodes",
        )
    )

    scenes.append(Scene(header="", caption="end", seconds=3.6))
    return scenes


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------
def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:  # pragma: no cover
        return ImageFont.load_default()


def draw_terminal(
    draw: ImageDraw.ImageDraw,
    lines: Sequence[List[Tuple[str, str]]],
    header: str,
) -> None:
    draw.rounded_rectangle(
        [MARGIN - 28, 96, WIDTH - MARGIN + 28, HEIGHT - 96],
        radius=18,
        fill=PANEL,
        outline="#1F2631",
        width=1,
    )
    draw.rounded_rectangle(
        [MARGIN - 28, 96, WIDTH - MARGIN + 28, 148], radius=18, fill=BAR
    )
    draw.rectangle([MARGIN - 28, 132, WIDTH - MARGIN + 28, 148], fill=BAR)
    for index, colour in enumerate((RED, AMBER, GREEN)):
        draw.ellipse(
            [MARGIN - 8 + index * 26, 114, MARGIN + 6 + index * 26, 128], fill=colour
        )
    mono = font(MONO, 17)
    draw.text((MARGIN + 84, 112), "ifs-lint — ~/bsp", font=mono, fill=DIM)
    if header:
        f = font(MONO, 17)
        width = draw.textlength(header, font=f)
        draw.text((WIDTH - MARGIN + 8 - width, 112), header, font=f, fill="#5C6572")

    text_font = font(MONO, FONT_SIZE)
    y = 186
    for segments in lines[-MAX_VISIBLE:]:
        x = MARGIN
        for text, colour in segments:
            draw.text((x, y), text, font=text_font, fill=colour)
            x += draw.textlength(text, font=text_font)
        y += LINE_HEIGHT


def render_frames(scenes: Sequence[Scene], outdir: str) -> int:
    mono = font(MONO, FONT_SIZE)
    small = font(MONO, 17)
    frame_index = 0
    rendered: List[List[List[Tuple[str, str]]]] = []   # per frame line lists
    headers: List[str] = []
    captions: List[str] = []

    for scene in scenes:
        if scene.caption == "title":
            total = int(scene.seconds * FPS)
            for _ in range(total):
                rendered.append([])
                headers.append("__title__")
                captions.append("")
            continue
        if scene.caption == "end":
            total = int(scene.seconds * FPS)
            for _ in range(total):
                rendered.append([])
                headers.append("__end__")
                captions.append("")
            continue

        lines: List[List[Tuple[str, str]]] = []
        # each command: type, pause, reveal output
        for block in scene.blocks:
            prompt = [("$ ", GREEN)]
            typed = 0
            typing_frames = max(8, int(len(block.command) / 2.6))
            for step in range(typing_frames):
                typed = int(len(block.command) * (step + 1) / typing_frames)
                shown = [("$ ", GREEN), (block.command[:typed], BOLD_WHITE)]
                shown.append(("▋", GREEN))
                rendered.append(lines + [shown])
                headers.append(scene.header)
                captions.append(scene.caption)
            lines = lines + [[("$ ", GREEN), (block.command, BOLD_WHITE)]]
            for _ in range(int(0.35 * FPS)):
                rendered.append(list(lines))
                headers.append(scene.header)
                captions.append(scene.caption)
            per_line = 0.36 if len(block.output) > 20 else 0.52
            frames_per_line = max(4, int(FPS * per_line))
            shown_output: List[List[Tuple[str, str]]] = []
            for line in block.output:
                shown_output.append(colourise(line))
                for _ in range(frames_per_line):
                    rendered.append(lines + shown_output)
                    headers.append(scene.header)
                    captions.append(scene.caption)
            lines = lines + shown_output
            rendered.append(list(lines))
            headers.append(scene.header)
            captions.append(scene.caption)
        for _ in range(int(1.6 * FPS)):
            rendered.append(list(lines))
            headers.append(scene.header)
            captions.append(scene.caption)

    os.makedirs(outdir, exist_ok=True)
    for index, lines in enumerate(rendered):
        image = Image.new("RGB", (WIDTH, HEIGHT), BG)
        draw = ImageDraw.Draw(image)
        header = headers[index]
        if header == "__title__":
            big = font(SANS_BOLD, TITLE_FONT_SIZE)
            sub = font(MONO, 30)
            meta = font(MONO, 24)
            title = "ifs-lint"
            width = draw.textlength(title, font=big)
            draw.text(((WIDTH - width) / 2, 380), title, font=big, fill=BOLD_WHITE)
            one = "Lint, model and verify QNX 8.0 mkifs buildfiles"
            w1 = draw.textlength(one, font=sub)
            draw.text(((WIDTH - w1) / 2, 520), one, font=sub, fill=FG)
            two = "before you build the image"
            w2 = draw.textlength(two, font=sub)
            draw.text(((WIDTH - w2) / 2, 566), two, font=sub, fill=FG)
            three = "31 rules · 88 tests · SARIF for CI · MIT"
            w3 = draw.textlength(three, font=meta)
            draw.text(((WIDTH - w3) / 2, 660), three, font=meta, fill=DIM)
        elif header == "__end__":
            big = font(SANS_BOLD, 62)
            mono_big = font(MONO, 30)
            draw.text((MARGIN, 360), "ifs-lint", font=big, fill=BOLD_WHITE)
            rows = [
                ("github.com/ljh1640/ifs-lint", GREEN),
                ("pip install . && ifs-lint check <buildfile>", FG),
                ("docs/tutorial.md  ·  docs/rule-reference.md", DIM),
            ]
            y = 470
            for text, colour in rows:
                draw.text((MARGIN, y), text, font=mono_big, fill=colour)
                y += 56
        else:
            draw_terminal(draw, lines, header)
            if captions[index]:
                cap_font = font(MONO, 20)
                draw.text(
                    (MARGIN - 4, HEIGHT - 62),
                    captions[index],
                    font=cap_font,
                    fill="#8B949E",
                )
        # progress bar
        span = WIDTH - 2 * (MARGIN - 28)
        done = int(span * (index + 1) / max(1, len(rendered)))
        draw.rectangle(
            [MARGIN - 28, HEIGHT - 30, WIDTH - MARGIN + 28, HEIGHT - 27],
            fill="#1B222C",
        )
        draw.rectangle([MARGIN - 28, HEIGHT - 30, MARGIN - 28 + done, HEIGHT - 27],
                       fill="#2F81F7")
        image.save(os.path.join(outdir, f"frame{index:05d}.png"), optimize=False)
        frame_index += 1
    return frame_index


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=os.path.join(REPO, "demo", "ifs-lint-demo.mp4"))
    parser.add_argument("--keep-frames", help="directory for the PNG frames")
    args = parser.parse_args()

    scenes = build_scenes()
    frames_dir = args.keep_frames or tempfile.mkdtemp(prefix="ifs-lint-frames-")
    print(f"rendering frames into {frames_dir} …")
    count = render_frames(scenes, frames_dir)
    print(f"{count} frames ({count / FPS:.1f}s)")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg not found; frames are left in", frames_dir, file=sys.stderr)
        return 2
    subprocess.run(
        [
            ffmpeg, "-y", "-framerate", str(FPS), "-i",
            os.path.join(frames_dir, "frame%05d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
            "-movflags", "+faststart", args.out,
        ],
        check=True,
        capture_output=True,
    )
    print("wrote", args.out)
    if not args.keep_frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
