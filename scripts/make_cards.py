#!/usr/bin/env python3
"""Generate the five 1600x1050 GBS Playbook 22 cards from the measured benchmark JSON."""
import json, os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "cards")
os.makedirs(OUT, exist_ok=True)
R = json.load(open(os.path.join(ROOT, "benchmarks", "measured_results.json")))
B, A, P = R["baseline_video_first"], R["audio_first_locked"], R["reduction_percent"]

W, H = 1600, 1050
BG = (8, 10, 12)
PANEL = (16, 22, 24)
EMERALD = (16, 185, 129)
EMERALD_LT = (110, 231, 183)
CHROME = (214, 222, 226)
MUTED = (140, 156, 160)
WHITE = (240, 246, 244)

def font(size, bold=False, mono=False):
    if mono:
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono%s.ttf" % ("-Bold" if bold else "")
    else:
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else "")
    return ImageFont.truetype(path, size)

def base(kicker):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(8 + 6 * t), int(10 + 14 * t), int(12 + 12 * t)))
    d.rectangle([0, 0, W, 10], fill=EMERALD)
    d.rectangle([0, H - 10, W, H], fill=EMERALD)
    d.text((80, 60), "GBS PLAYBOOK 22 // SVEN", font=font(30, True, True), fill=EMERALD_LT)
    d.text((W - 80, 60), kicker, font=font(28, False, True), fill=MUTED, anchor="ra")
    d.text((80, H - 70), "github.com/BenFrohman/audio-first-media-pipeline  |  Apache-2.0  |  Benjamin Stanley Frohman",
           font=font(24, False, True), fill=MUTED)
    return img, d

def title(d, text, y=130, size=76):
    d.text((80, y), text, font=font(size, True), fill=WHITE)

def wrap(d, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def para(d, text, x, y, fnt, width, fill=CHROME, lh=1.35):
    for line in wrap(d, text, fnt, width):
        d.text((x, y), line, font=fnt, fill=fill)
        y += int(fnt.size * lh)
    return y

# Card 1: cover
img, d = base("AUDIO-FIRST")
title(d, "Audio-First", 250, 130)
title(d, "Media Pipeline", 400, 130)
para(d, "Lock the script, pronunciations, and narration audio before any full video render. One verified audio lock, then one full render and one final visual QA pass.", 80, 600, font(40), 1400)
# Size the pill from the measured ink bounds of its label so the border never
# touches or clips the text, with generous horizontal and vertical padding.
PILL_TEXT = "3 stages  |  audio-only gate  |  SHA-256 lock"
PILL_FONT = font(32, True, True)
PILL_PAD_X, PILL_PAD_Y = 40, 30
_bx0, _by0, _bx1, _by1 = d.textbbox((0, 0), PILL_TEXT, font=PILL_FONT)
pill_left, pill_top = 80, 800
pill_right = pill_left + 2 * PILL_PAD_X + (_bx1 - _bx0)
pill_bottom = pill_top + 2 * PILL_PAD_Y + (_by1 - _by0)
assert pill_right <= W - 80, "cover pill exceeds the card margin"
d.rounded_rectangle([pill_left, pill_top, pill_right, pill_bottom], 20, fill=PANEL, outline=EMERALD, width=3)
d.text((pill_left + PILL_PAD_X - _bx0, pill_top + PILL_PAD_Y - _by0), PILL_TEXT, font=PILL_FONT, fill=EMERALD_LT)
img.save(os.path.join(OUT, "card_01_cover.png"))

# Card 2: three stages
img, d = base("THE PIPELINE")
title(d, "Three stages to a locked render", 130, 68)
stages = [
    ("STAGE 1", "Script & Pronunciation Lock", "lint-script checks the spoken-duration budget, flags unmapped acronyms such as USB-C, UCIe, LAN, and API, and flags risky punctuation pauses."),
    ("STAGE 2", "Fast Audio-Only Gate", "check-audio measures -14.0 LUFS +/- 1.0 LU, true peak <= -1.5 dBFS, clipping, duration, acronym silence gaps, and an optional transcript diff. It writes audio_lock.json."),
    ("STAGE 3", "Render Unlock + Final Visual QA", "verify-render-unlock exits 0 only when the lock is true and the script and audio SHA-256 hashes still match. Then one full render and one final visual QA pass."),
]
y = 270
for tag, head, body in stages:
    d.rounded_rectangle([80, y, W - 80, y + 210], 22, fill=PANEL, outline=(30, 60, 52), width=2)
    d.text((120, y + 30), tag, font=font(30, True, True), fill=EMERALD)
    d.text((300, y + 24), head, font=font(42, True), fill=WHITE)
    para(d, body, 300, y + 90, font(30), 1160, CHROME)
    y += 235
img.save(os.path.join(OUT, "card_02_stages.png"))

# Card 3: measured results
img, d = base("MEASURED RESULTS")
title(d, "Measured: video-first vs audio-first", 130, 66)
para(d, "Same synthetic 60 s 1080p24 task, 48 kHz narration, 2 script revisions (3 iterations).", 80, 225, font(30), 1400, MUTED)
cols = [80, 820, 1110, 1380]
hy = 300
for x, h in zip(cols, ["Metric", "Video-first", "Audio-first", "Reduction"]):
    d.text((x, hy), h, font=font(32, True), fill=EMERALD_LT)
rows = [
    ("Wall-clock time (s)", "%.2f" % B["wall_seconds"], "%.2f" % A["wall_seconds"], "%.1f%%" % P["wall_seconds"]),
    ("CPU time (s)", "%.2f" % B["cpu_seconds"], "%.2f" % A["cpu_seconds"], "%.1f%%" % P["cpu_seconds"]),
    ("Encoded video frames", str(B["encoded_video_frames"]), str(A["encoded_video_frames"]), "%.1f%%" % P["encoded_video_frames"]),
    ("Video output bytes", "{:,}".format(B["video_output_bytes"]), "{:,}".format(A["video_output_bytes"]), "%.1f%%" % P["video_output_bytes"]),
    ("Full render + QA passes", str(B["full_video_render_qa_passes"]), str(A["full_video_render_qa_passes"]), "%.1f%%" % P["full_video_render_qa_passes"]),
]
y = 360
for i, row in enumerate(rows):
    if i % 2 == 0:
        d.rectangle([70, y - 10, W - 70, y + 62], fill=PANEL)
    for x, val in zip(cols, row):
        d.text((x, y), val, font=font(34, x == cols[3], True), fill=EMERALD_LT if x == cols[3] else CHROME)
    y += 80
para(d, "Directly measured by scripts/benchmark_pipeline.py. No cloud cost or token figures are estimated.", 80, y + 30, font(28), 1400, MUTED)
img.save(os.path.join(OUT, "card_03_measured_results.png"))

# Card 4: why audio-first
img, d = base("WHY IT WORKS")
title(d, "Fix narration in audio, render once", 130, 68)
points = [
    "Pronunciation, acronym pauses, loudness, clipping, and pacing are audible before any picture exists.",
    "Each failed audio check costs one audio-only retry, not another full 1080p render and visual review.",
    "The SHA-256 audio lock ties the render to the exact script and audio that passed the gate.",
    "Any later edit to the script or audio locks the render again until the gate passes.",
    "With N revisions, full render and QA passes drop from N + 1 to 1.",
]
y = 280
for p in points:
    d.ellipse([90, y + 14, 114, y + 38], fill=EMERALD)
    y = para(d, p, 150, y, font(38), 1340, CHROME, 1.3) + 30
img.save(os.path.join(OUT, "card_04_why_audio_first.png"))

# Card 5: quickstart
img, d = base("QUICKSTART")
title(d, "Try it in 30 seconds", 130, 72)
lines = [
    "git clone https://github.com/BenFrohman/",
    "    audio-first-media-pipeline.git",
    "cd audio-first-media-pipeline",
    "bash examples/dry_run.sh",
    "",
    "python3 scripts/audio_first_gate.py lint-script \\",
    "    examples/sample_script.txt --target-seconds 60",
    "python3 scripts/benchmark_pipeline.py --duration 60 \\",
    "    --output-dir benchmarks",
]
d.rounded_rectangle([80, 260, W - 80, 800], 22, fill=PANEL, outline=EMERALD, width=3)
y = 290
for ln in lines:
    d.text((120, y), ln, font=font(34, False, True), fill=EMERALD_LT if ln.startswith(("git", "bash", "python3", "cd")) else CHROME)
    y += 54
para(d, "Copy skill/SKILL.md into your Grok Bot to enforce the audio lock before every full video render.", 80, 840, font(32), 1440, CHROME)
img.save(os.path.join(OUT, "card_05_quickstart.png"))
print("cards written to", OUT)
