#!/usr/bin/env python3
"""benchmark_pipeline.py - clean-room before/after benchmark for the Audio-First Media Pipeline.

Runs two workflows head to head on one identical synthetic task: a 1080p24 video with a
48 kHz narration track, revised twice (3 iterations total):

  iteration 1  initial draft
  iteration 2  acronym-pause fix
  iteration 3  word-pronunciation fix

Baseline (video-first loop)
  Every iteration synthesizes the narration, renders a full 1080p master, renders a 720p
  preview, and runs a QA pass (loudness measurement plus a full visual decode of the master).
  = 3 full video render + QA passes.

Audio-first locked pipeline
  Every iteration synthesizes the narration and runs the audio-only gate
  (audio_first_gate.py lint-script + check-audio with real FFmpeg ebur128 / astats /
  silencedetect measurement). Only after the final audio_lock.json is locked and
  verify-render-unlock exits 0 does it render one 1080p master, one 720p preview, and one
  final QA pass. = 1 full video render + QA pass.

Recorded measurements (directly measured, never estimated):
  wall-clock seconds, CPU seconds (this process plus all child processes),
  encoded video frames, video output bytes written, and full render + QA pass counts.

No cloud cost or token figures are computed or extrapolated.

Usage:
  python3 scripts/benchmark_pipeline.py --duration 60 --output-dir benchmarks
  python3 scripts/benchmark_pipeline.py --duration 3 --output-dir /tmp/bench-smoke

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: Apache-2.0
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(HERE, "audio_first_gate.py")
EXAMPLES = os.path.join(ROOT, "examples")

FPS = 24
AUDIO_RATE = 48000

REVISIONS = [
    ("iteration_1_initial_draft", "sample_script_draft_v1.txt"),
    ("iteration_2_acronym_pause_fix", "sample_script_draft_v2.txt"),
    ("iteration_3_word_pronunciation_fix", "sample_script.txt"),
]


def run(cmd, check=True):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError("command failed (%d): %s\n%s" % (proc.returncode, " ".join(cmd), proc.stderr[-2000:]))
    return proc


def cpu_seconds():
    me = resource.getrusage(resource.RUSAGE_SELF)
    kids = resource.getrusage(resource.RUSAGE_CHILDREN)
    return me.ru_utime + me.ru_stime + kids.ru_utime + kids.ru_stime


def ffprobe_frames(path):
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
             "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", path])
    return int(p.stdout.strip())


def ffmpeg_version():
    p = run(["ffmpeg", "-version"])
    return p.stdout.splitlines()[0].strip()


class Counters:
    def __init__(self):
        self.video_outputs = []
        self.passes = 0
        self.audio_gate_runs = 0
        self.steps = []

    def add_video(self, path):
        self.video_outputs.append(path)

    def frames(self):
        return sum(ffprobe_frames(p) for p in self.video_outputs)

    def video_bytes(self):
        return sum(os.path.getsize(p) for p in self.video_outputs)


def synth_narration(duration, out, seed):
    # Deterministic synthetic narration-like signal (band-limited, syllable-rate modulated noise),
    # loudness-normalized to the -14 LUFS streaming target.
    raw = out + ".raw.wav"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
         "anoisesrc=color=pink:amplitude=0.3:duration=%s:sample_rate=%d:seed=%d" % (duration, AUDIO_RATE, seed),
         "-af", "tremolo=f=3.5:d=0.7,highpass=f=120,lowpass=f=5000", "-ac", "1", raw, "-y"])
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", raw, "-af", "loudnorm=I=-14:TP=-2.0:LRA=11",
         "-ar", str(AUDIO_RATE), "-c:a", "pcm_s16le", out, "-y"])
    os.remove(raw)


def synth_picture(duration, out):
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc2=size=1920x1080:rate=%d:duration=%s" % (FPS, duration),
         "-f", "lavfi", "-i", "gradients=size=1920x1080:rate=%d:duration=%s" % (FPS, duration),
         "-filter_complex", "[0:v][1:v]blend=all_mode=overlay:all_opacity=0.35,format=yuv420p",
         "-c:v", "ffv1", "-level", "3", out, "-y"])


def render_master(picture, audio, out):
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", picture, "-i", audio,
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", str(AUDIO_RATE),
         "-shortest", "-movflags", "+faststart", out, "-y"])


def render_preview(master, out):
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", master, "-vf", "scale=1280:720",
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out, "-y"])


def qa_pass(master):
    # Loudness / true-peak measurement of the delivered master ...
    run(["ffmpeg", "-hide_banner", "-nostats", "-i", master, "-af", "ebur128=peak=true", "-f", "null", "-"])
    # ... plus a full visual decode of every frame (the machine side of a visual review pass).
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", master, "-map", "0:v:0", "-f", "null", "-"])


def audio_gate(script, audio, pron, target, lock_out):
    lint = run([sys.executable, GATE, "lint-script", script, "--pronunciation-map", pron], check=False)
    chk = run([sys.executable, GATE, "check-audio", "--script", script, "--audio", audio,
               "--pronunciation-map", pron, "--target-seconds", str(target), "--out", lock_out], check=False)
    return lint.returncode, chk.returncode


def baseline(work, picture, duration, pron):
    c = Counters()
    for i, (label, script_name) in enumerate(REVISIONS, 1):
        d = os.path.join(work, "baseline_%d" % i)
        os.makedirs(d, exist_ok=True)
        audio = os.path.join(d, "narration.wav")
        synth_narration(duration, audio, seed=100 + i)
        master = os.path.join(d, "master_1080p.mp4")
        preview = os.path.join(d, "preview_720p.mp4")
        render_master(picture, audio, master)
        render_preview(master, preview)
        qa_pass(master)
        c.add_video(master)
        c.add_video(preview)
        c.passes += 1
        c.steps.append({"iteration": label, "script": script_name,
                        "work": ["narration synthesis", "1080p master render", "720p preview render",
                                 "QA pass (loudness + full visual decode)"]})
    return c


def audio_first(work, picture, duration, pron):
    c = Counters()
    final_lock = None
    final_audio = None
    final_script = None
    gates = []
    for i, (label, script_name) in enumerate(REVISIONS, 1):
        d = os.path.join(work, "audio_first_%d" % i)
        os.makedirs(d, exist_ok=True)
        script = os.path.join(EXAMPLES, script_name)
        audio = os.path.join(d, "narration.wav")
        synth_narration(duration, audio, seed=100 + i)
        lock = os.path.join(d, "audio_lock.json")
        lint_rc, chk_rc = audio_gate(script, audio, pron, duration, lock)
        c.audio_gate_runs += 1
        with open(lock, encoding="utf-8") as fh:
            locked = json.load(fh).get("locked") is True
        gates.append({"iteration": label, "script": script_name, "lint_exit": lint_rc,
                      "check_audio_exit": chk_rc, "locked": locked})
        c.steps.append({"iteration": label, "script": script_name,
                        "work": ["narration synthesis", "lint-script", "check-audio (audio only, no video encode)"]})
        final_lock, final_audio, final_script = lock, audio, script
    v = run([sys.executable, GATE, "verify-render-unlock", "--lock", final_lock, "--script", final_script,
             "--audio", final_audio], check=False)
    unlocked = v.returncode == 0
    c.render_unlocked = unlocked
    c.gates = gates
    if not unlocked:
        raise RuntimeError("audio-first pipeline: final audio lock did not unlock the render:\n" + v.stdout)
    d = os.path.join(work, "audio_first_final")
    os.makedirs(d, exist_ok=True)
    master = os.path.join(d, "master_1080p.mp4")
    preview = os.path.join(d, "preview_720p.mp4")
    render_master(picture, final_audio, master)
    render_preview(master, preview)
    qa_pass(master)
    c.add_video(master)
    c.add_video(preview)
    c.passes += 1
    c.steps.append({"iteration": "final_after_audio_lock", "script": REVISIONS[-1][1],
                    "work": ["verify-render-unlock", "1080p master render", "720p preview render",
                             "final QA pass (loudness + full visual decode)"]})
    return c


def pct_reduction(base, new):
    if base == 0:
        return None
    return round((base - new) / base * 100.0, 1)


def timed(fn, *args):
    w0 = time.perf_counter()
    c0 = cpu_seconds()
    result = fn(*args)
    cpu = cpu_seconds() - c0
    wall = time.perf_counter() - w0
    return result, wall, cpu


def fmt(x, nd=2):
    return ("%." + str(nd) + "f") % x


BT = chr(96)


def markdown(res):
    b = res["baseline_video_first"]
    a = res["audio_first_locked"]
    r = res["reduction_percent"]
    env = res["environment"]
    t = res["task"]
    L = []
    L.append("# Measured Results: Video-First Loop vs Audio-First Locked Pipeline")
    L.append("")
    L.append("Clean-room before/after benchmark produced by " + BT + "scripts/benchmark_pipeline.py" + BT + ". "
             "Every number below was measured directly on the machine described under Environment; "
             "nothing is estimated or extrapolated.")
    L.append("")
    L.append("## Task")
    L.append("")
    L.append("- Synthetic %s video, %d fps, %.0f s duration, %d Hz mono narration track"
             % (t["resolution"], t["fps"], t["duration_seconds"], t["audio_sample_rate_hz"]))
    L.append("- %d script iterations: %s" % (len(t["iterations"]), "; ".join(t["iterations"])))
    L.append("- Baseline (video-first loop): narration synthesis + 1080p master + 720p preview + QA pass "
             "(loudness measurement and full visual decode) on every iteration")
    L.append("- Audio-first locked pipeline: narration synthesis + lint-script + check-audio on every "
             "iteration, then verify-render-unlock, then one 1080p master + 720p preview + final QA pass")
    L.append("- Encoder settings: libx264 preset medium, CRF 20 (master) / CRF 23 (preview), AAC audio")
    L.append("")
    L.append("## Results")
    L.append("")
    L.append("| Metric | Baseline (video-first) | Audio-first locked | Reduction |")
    L.append("| --- | ---: | ---: | ---: |")
    L.append("| Wall-clock time (s) | %s | %s | %s%% |" % (fmt(b["wall_seconds"]), fmt(a["wall_seconds"]), fmt(r["wall_seconds"], 1)))
    L.append("| CPU time (s) | %s | %s | %s%% |" % (fmt(b["cpu_seconds"]), fmt(a["cpu_seconds"]), fmt(r["cpu_seconds"], 1)))
    L.append("| Encoded video frames | %d | %d | %s%% |" % (b["encoded_video_frames"], a["encoded_video_frames"], fmt(r["encoded_video_frames"], 1)))
    L.append("| Video output bytes written | %d | %d | %s%% |" % (b["video_output_bytes"], a["video_output_bytes"], fmt(r["video_output_bytes"], 1)))
    L.append("| Full video render + QA passes | %d | %d | %s%% |" % (b["full_video_render_qa_passes"], a["full_video_render_qa_passes"], fmt(r["full_video_render_qa_passes"], 1)))
    L.append("")
    L.append("Machine-readable copy: [measured_results.json](measured_results.json).")
    L.append("")
    L.append("## Audio gate outcomes per iteration (audio-first pipeline)")
    L.append("")
    L.append("| Iteration | Script | lint-script exit | check-audio exit | locked |")
    L.append("| --- | --- | ---: | ---: | --- |")
    for g in a["audio_gate_iterations"]:
        L.append("| %s | %s%s%s | %d | %d | %s |" % (g["iteration"], BT, g["script"], BT, g["lint_exit"],
                                                   g["check_audio_exit"], "true" if g["locked"] else "false"))
    L.append("")
    L.append("Final verify-render-unlock: %s." % ("exit 0, render unlocked" if a["render_unlocked"] else "render stayed locked"))
    L.append("")
    L.append("## Scaling with the number of revisions")
    L.append("")
    L.append("With N script or pronunciation revisions there are N + 1 iterations. The video-first loop runs "
             "N + 1 full render + QA passes; the audio-first pipeline runs 1. The share of full review passes "
             "removed is N / (N + 1): 50% for 1 revision, 66.7% for 2 revisions, 75% for 3 revisions.")
    L.append("")
    L.append("## What is and is not measured")
    L.append("")
    L.append("- Measured directly: wall-clock seconds, CPU seconds (benchmark process plus child processes), "
             "encoded video frames (counted with ffprobe), video output bytes written, and full render + QA pass counts.")
    L.append("- Not measured: cloud spend, model tokens, or human review time. No such figures are estimated here. "
             "Wall-clock and CPU numbers depend on the hardware, encoder settings, and duration, so re-run the "
             "benchmark on your own machine; frame, byte, and pass counts follow from the workflow structure.")
    L.append("- The narration is a deterministic synthetic signal, and the QA pass is the machine side of review "
             "(loudness measurement plus a full decode of every frame).")
    L.append("")
    L.append("## Environment")
    L.append("")
    L.append("- Timestamp (UTC): %s" % env["timestamp_utc"])
    L.append("- Python: %s" % env["python_version"])
    L.append("- FFmpeg: %s" % env["ffmpeg_version"])
    L.append("- CPU count: %s" % env["cpu_count"])
    L.append("- Platform: %s" % env["platform"])
    L.append("")
    L.append("## Reproduce")
    L.append("")
    L.append(BT * 3 + "bash")
    L.append("python3 scripts/benchmark_pipeline.py --duration %s --output-dir benchmarks" % ("%g" % t["duration_seconds"]))
    L.append(BT * 3)
    L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duration", type=float, default=15.0, help="task duration in seconds (default 15; use 60 for the published benchmark)")
    ap.add_argument("--output-dir", default="benchmarks")
    ap.add_argument("--work-dir", help="scratch directory for media (default: a temporary directory that is removed)")
    ap.add_argument("--keep-work", action="store_true", help="keep the scratch media files")
    args = ap.parse_args(argv)

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            print("error: %s is required for the benchmark" % tool, file=sys.stderr)
            return 2
    pron = os.path.join(EXAMPLES, "pronunciation_map.json")
    for _, name in REVISIONS:
        if not os.path.isfile(os.path.join(EXAMPLES, name)):
            print("error: missing examples/%s" % name, file=sys.stderr)
            return 2

    tmp_created = args.work_dir is None
    work = args.work_dir or tempfile.mkdtemp(prefix="afp-benchmark-")
    os.makedirs(work, exist_ok=True)
    try:
        picture = os.path.join(work, "picture_source_1080p.mkv")
        synth_picture(args.duration, picture)

        b, b_wall, b_cpu = timed(baseline, work, picture, args.duration, pron)
        a, a_wall, a_cpu = timed(audio_first, work, picture, args.duration, pron)

        base = {
            "wall_seconds": round(b_wall, 3),
            "cpu_seconds": round(b_cpu, 3),
            "encoded_video_frames": b.frames(),
            "video_output_bytes": b.video_bytes(),
            "full_video_render_qa_passes": b.passes,
            "video_outputs": [os.path.relpath(p, work) for p in b.video_outputs],
            "steps": b.steps,
        }
        af = {
            "wall_seconds": round(a_wall, 3),
            "cpu_seconds": round(a_cpu, 3),
            "encoded_video_frames": a.frames(),
            "video_output_bytes": a.video_bytes(),
            "full_video_render_qa_passes": a.passes,
            "audio_gate_runs": a.audio_gate_runs,
            "render_unlocked": a.render_unlocked,
            "audio_gate_iterations": a.gates,
            "video_outputs": [os.path.relpath(p, work) for p in a.video_outputs],
            "steps": a.steps,
        }
        reduction = {k: pct_reduction(base[k], af[k]) for k in
                     ("wall_seconds", "cpu_seconds", "encoded_video_frames", "video_output_bytes",
                      "full_video_render_qa_passes")}
        res = {
            "schema": "audio-first-benchmark/1.0",
            "task": {
                "resolution": "1920x1080",
                "fps": FPS,
                "duration_seconds": args.duration,
                "audio_sample_rate_hz": AUDIO_RATE,
                "iterations": [r[0] for r in REVISIONS],
                "revisions": len(REVISIONS) - 1,
            },
            "baseline_video_first": base,
            "audio_first_locked": af,
            "reduction_percent": reduction,
            "environment": {
                "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "python_version": platform.python_version(),
                "ffmpeg_version": ffmpeg_version(),
                "cpu_count": os.cpu_count(),
                "platform": platform.platform(),
            },
            "measurement_notes": [
                "All values are measured directly during this run.",
                "CPU seconds include the benchmark process and all child processes (FFmpeg and gate subprocesses).",
                "No cloud cost or token figures are computed or extrapolated.",
            ],
        }
        os.makedirs(args.output_dir, exist_ok=True)
        with open(os.path.join(args.output_dir, "measured_results.json"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(res, indent=2, sort_keys=True) + "\n")
        with open(os.path.join(args.output_dir, "MEASURED_RESULTS.md"), "w", encoding="utf-8") as fh:
            fh.write(markdown(res))
        print(markdown(res))
        return 0
    finally:
        if tmp_created and not args.keep_work:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
