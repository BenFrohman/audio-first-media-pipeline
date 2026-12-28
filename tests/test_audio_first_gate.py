#!/usr/bin/env python3
"""Unit tests for scripts/audio_first_gate.py and scripts/benchmark_pipeline.py.

Run: python3 -m unittest discover -s tests -v

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: Apache-2.0
"""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "scripts", "audio_first_gate.py")
BENCH = os.path.join(ROOT, "scripts", "benchmark_pipeline.py")
EX = os.path.join(ROOT, "examples")
SCRIPT = os.path.join(EX, "sample_script.txt")
PRON = os.path.join(EX, "pronunciation_map.json")
METRICS = os.path.join(EX, "sample_audio_metrics.json")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import audio_first_gate as gate  # noqa: E402

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def run_cli(*args):
    proc = subprocess.run([sys.executable, GATE, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="afp-test-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def metrics_variant(self, name, **changes):
        data = read_json(METRICS)
        for k, v in changes.items():
            if v is None:
                data.pop(k, None)
            else:
                data[k] = v
        p = self.path(name)
        write_json(p, data)
        return p

    def locked(self, lock_name="audio_lock.json", metrics=METRICS, script=SCRIPT):
        lock = self.path(lock_name)
        rc, out, err = run_cli("check-audio", "--script", script, "--metrics-json", metrics,
                               "--pronunciation-map", PRON, "--target-seconds", "60", "--out", lock)
        return rc, lock, out + err


class LintScriptTests(TempDirCase):
    def test_sample_script_passes_with_map(self):
        rc, out, err = run_cli("lint-script", SCRIPT, "--pronunciation-map", PRON, "--target-seconds", "60")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("STAGE 1 PASS", out)
        for term in ("USB-C", "UCIe", "LAN", "API"):
            self.assertIn(term, out)

    def test_unmapped_acronym_fails(self):
        p = self.path("draft.txt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(Path(SCRIPT).read_text(encoding="utf-8") + "It also supports HDMI output and PCIe expansion.\n")
        rc, out, err = run_cli("lint-script", p, "--pronunciation-map", PRON, "--target-seconds", "60")
        self.assertEqual(rc, 1)
        self.assertIn("HDMI", out)
        self.assertIn("PCIe", out)
        self.assertIn("no pronunciation map entry", out)

    def test_risky_punctuation_pause_warns(self):
        pron = gate.load_pronunciation_map(PRON)
        text = Path(SCRIPT).read_text(encoding="utf-8") + "Connect USB-C, UCIe in order.\n"
        res = gate.lint_script(text, pron, 60)
        codes = [w["code"] for w in res["warnings"]]
        self.assertIn("risky_punctuation_pause", codes)
        self.assertTrue(res["risky_punctuation_pauses"])
        # warnings alone do not fail unless --fail-on-warnings
        self.assertTrue(res["passed"])
        p = self.path("pause.txt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        rc, _, _ = run_cli("lint-script", p, "--pronunciation-map", PRON, "--target-seconds", "60", "--fail-on-warnings")
        self.assertEqual(rc, 1)

    def test_duration_budget_too_short_and_too_long(self):
        pron = gate.load_pronunciation_map(PRON)
        short = gate.lint_script("Short line.", pron, 60)
        self.assertFalse(short["passed"])
        self.assertIn("duration_budget", [e["code"] for e in short["errors"]])
        long_text = Path(SCRIPT).read_text(encoding="utf-8") * 3
        longr = gate.lint_script(long_text, pron, 60)
        self.assertFalse(longr["passed"])

    def test_pronunciation_map_applied_to_spoken_form(self):
        pron = gate.load_pronunciation_map(PRON)
        res = gate.lint_script(Path(SCRIPT).read_text(encoding="utf-8"), pron, 60)
        self.assertIn("U S B C", res["spoken_form"])
        self.assertIn("U C I E", res["spoken_form"])
        self.assertNotIn("UCIe", res["spoken_form"])

    def test_json_output_and_out_file(self):
        outp = self.path("lint.json")
        rc, out, err = run_cli("lint-script", SCRIPT, "--pronunciation-map", PRON, "--target-seconds", "60",
                               "--json", "--out", outp)
        self.assertEqual(rc, 0, err)
        data = json.loads(out)
        self.assertEqual(data["word_count"], 147)
        self.assertEqual(read_json(outp)["script"]["sha256"], gate.sha256_file(SCRIPT))

    def test_missing_script_is_usage_error(self):
        rc, _, err = run_cli("lint-script", self.path("nope.txt"))
        self.assertEqual(rc, 2)
        self.assertIn("error", err)


class CheckAudioMetricsTests(TempDirCase):
    def test_passing_metrics_write_locked_artifact(self):
        rc, lock, out = self.locked()
        self.assertEqual(rc, 0, out)
        data = read_json(lock)
        self.assertIs(data["locked"], True)
        self.assertEqual(data["script"]["sha256"], gate.sha256_file(SCRIPT))
        self.assertEqual(data["audio"]["sha256"], gate.sha256_file(METRICS))
        self.assertTrue(gate.verify_lock_integrity(data))

    def test_lock_file_is_deterministic(self):
        rc1, l1, _ = self.locked("a.json")
        rc2, l2, _ = self.locked("b.json")
        self.assertEqual((rc1, rc2), (0, 0))
        with open(l1, "rb") as fa, open(l2, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())

    def test_loudness_too_quiet_fails(self):
        m = self.metrics_variant("quiet.json", integrated_lufs=-18.0)
        rc, lock, out = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        self.assertIs(read_json(lock)["locked"], False)
        self.assertIn("integrated_loudness_lufs", out)

    def test_loudness_too_loud_fails(self):
        m = self.metrics_variant("loud.json", integrated_lufs=-12.4)
        rc, _, _ = self.locked(metrics=m)
        self.assertEqual(rc, 1)

    def test_loudness_edges_pass(self):
        for i, v in enumerate((-15.0, -13.0)):
            m = self.metrics_variant("edge%d.json" % i, integrated_lufs=v)
            rc, _, out = self.locked("edge%d_lock.json" % i, metrics=m)
            self.assertEqual(rc, 0, out)

    def test_true_peak_too_high_fails(self):
        m = self.metrics_variant("peak.json", true_peak_dbfs=-1.0)
        rc, _, out = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        self.assertIn("true_peak_dbfs", out)

    def test_clipped_samples_fail(self):
        m = self.metrics_variant("clip.json", clipped_samples=12)
        rc, _, out = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        self.assertIn("clipped_samples", out)

    def test_duration_outside_window_fails(self):
        m = self.metrics_variant("short.json", duration_seconds=42.0)
        rc, _, out = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        self.assertIn("duration_seconds", out)

    def test_long_silence_gap_around_acronym_fails(self):
        sil = read_json(METRICS)["silences"]
        sil[1] = {"start": 7.6, "end": 8.62, "duration": 1.02}
        m = self.metrics_variant("gap.json", silences=sil)
        rc, _, out = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        self.assertIn("gap too long", out)

    def test_transcript_diff_pass_and_fail(self):
        good = self.path("good.txt")
        with open(good, "w", encoding="utf-8") as fh:
            fh.write(Path(SCRIPT).read_text(encoding="utf-8"))
        lock = self.path("g.json")
        rc, out, err = run_cli("check-audio", "--script", SCRIPT, "--metrics-json", METRICS, "--pronunciation-map", PRON,
                               "--target-seconds", "60", "--transcript", good, "--out", lock)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(read_json(lock)["transcript_diff"]["word_error_rate"], 0.0)
        bad = self.path("bad.txt")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("Meet the new Nimbus dock hub. One cable connects your laptop. Thank you for watching today.")
        rc, out, err = run_cli("check-audio", "--script", SCRIPT, "--metrics-json", METRICS, "--pronunciation-map", PRON,
                               "--target-seconds", "60", "--transcript", bad, "--out", self.path("b.json"))
        self.assertEqual(rc, 1)
        self.assertIn("transcript_word_error_rate", out)

    def test_stage1_failure_blocks_lock(self):
        p = self.path("unmapped.txt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(Path(SCRIPT).read_text(encoding="utf-8") + "It also supports HDMI output.\n")
        rc, lock, _ = self.locked(script=p)
        self.assertEqual(rc, 1)
        self.assertIs(read_json(lock)["locked"], False)

    def test_dry_run_without_out_writes_nothing(self):
        before = set(os.listdir(self.tmp))
        proc = subprocess.run([sys.executable, GATE, "check-audio", "--script", SCRIPT, "--metrics-json", METRICS,
                               "--pronunciation-map", PRON, "--target-seconds", "60", "--dry-run"],
                              cwd=self.tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(before, set(os.listdir(self.tmp)))

    def test_missing_audio_input_is_usage_error(self):
        rc, _, err = run_cli("check-audio", "--script", SCRIPT)
        self.assertEqual(rc, 2)


class VerifyRenderUnlockTests(TempDirCase):
    def verify(self, lock, script=SCRIPT, metrics=METRICS, audio=None):
        args = ["verify-render-unlock", "--lock", lock, "--script", script]
        if audio:
            args += ["--audio", audio]
        elif metrics:
            args += ["--metrics-json", metrics]
        return run_cli(*args)

    def test_unlock_when_locked_and_hashes_match(self):
        rc, lock, _ = self.locked()
        self.assertEqual(rc, 0)
        rc, out, err = self.verify(lock)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("RENDER UNLOCKED", out)

    def test_missing_lock_blocks_render(self):
        rc, out, _ = self.verify(self.path("missing.json"))
        self.assertNotEqual(rc, 0)
        self.assertIn("RENDER LOCKED", out)

    def test_script_tamper_blocks_render(self):
        rc, lock, _ = self.locked()
        tampered = self.path("tampered.txt")
        with open(tampered, "w", encoding="utf-8") as fh:
            fh.write(Path(SCRIPT).read_text(encoding="utf-8").replace("this spring", "this summer"))
        rc, out, _ = self.verify(lock, script=tampered)
        self.assertNotEqual(rc, 0)
        self.assertIn("script SHA-256 mismatch", out)

    def test_audio_metrics_tamper_blocks_render(self):
        rc, lock, _ = self.locked()
        changed = self.metrics_variant("changed.json", true_peak_dbfs=-1.9)
        rc, out, _ = self.verify(lock, metrics=changed)
        self.assertNotEqual(rc, 0)
        self.assertIn("SHA-256 mismatch", out)

    def test_failed_audio_lock_blocks_render(self):
        m = self.metrics_variant("clip.json", clipped_samples=3)
        rc, lock, _ = self.locked(metrics=m)
        self.assertEqual(rc, 1)
        rc, out, _ = self.verify(lock, metrics=m)
        self.assertNotEqual(rc, 0)
        self.assertIn("not locked", out)

    def test_edited_lock_file_blocks_render(self):
        rc, lock, _ = self.locked()
        data = read_json(lock)
        data["metrics"]["integrated_lufs"] = -14.0
        write_json(lock, data)
        rc, out, _ = self.verify(lock)
        self.assertNotEqual(rc, 0)
        self.assertIn("integrity", out)

    def test_no_audio_argument_blocks_render(self):
        rc, lock, _ = self.locked()
        rc, out, _ = self.verify(lock, metrics=None)
        self.assertNotEqual(rc, 0)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
class RealAudioTests(TempDirCase):
    def synth(self, name, duration=60, gain_db=0.0, clip=False):
        p = self.path(name)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "anoisesrc=color=pink:amplitude=0.3:duration=%s:sample_rate=48000:seed=7" % duration,
                        "-af", "tremolo=f=3.5:d=0.7,highpass=f=120,lowpass=f=5000", "-ac", "1", p, "-y"], check=True)
        norm = self.path("norm_" + name)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", p, "-af",
                        "loudnorm=I=-14:TP=-2.0:LRA=11", "-ar", "48000", norm, "-y"], check=True)
        if gain_db or clip:
            g = self.path("g_" + name)
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", norm, "-af",
                            "volume=%sdB" % (gain_db if not clip else 12), "-c:a", "pcm_s16le", g, "-y"], check=True)
            return g
        return norm

    def test_real_audio_measured_with_ffmpeg_locks(self):
        audio = self.synth("voice.wav")
        lock = self.path("audio_lock.json")
        rc, out, err = run_cli("check-audio", "--script", SCRIPT, "--audio", audio, "--pronunciation-map", PRON,
                               "--target-seconds", "60", "--out", lock)
        self.assertEqual(rc, 0, out + err)
        data = read_json(lock)
        self.assertEqual(data["metrics_source"], "ffmpeg")
        self.assertEqual(data["audio"]["sha256"], gate.sha256_file(audio))
        rc, out, err = run_cli("verify-render-unlock", "--lock", lock, "--script", SCRIPT, "--audio", audio)
        self.assertEqual(rc, 0, out + err)

    def test_real_audio_too_quiet_fails(self):
        audio = self.synth("quiet.wav", gain_db=-8.0)
        rc, out, err = run_cli("check-audio", "--script", SCRIPT, "--audio", audio, "--pronunciation-map", PRON,
                               "--target-seconds", "60", "--out", self.path("l.json"))
        self.assertEqual(rc, 1, out + err)
        self.assertIn("[FAIL] integrated_loudness_lufs", out)

    def test_real_clipped_audio_fails(self):
        audio = self.synth("clip.wav", clip=True)
        rc, out, err = run_cli("check-audio", "--script", SCRIPT, "--audio", audio, "--pronunciation-map", PRON,
                               "--target-seconds", "60", "--out", self.path("l.json"))
        self.assertEqual(rc, 1, out + err)
        self.assertTrue("[FAIL] clipped_samples" in out or "[FAIL] true_peak_dbfs" in out, out)

    def test_real_audio_tamper_blocks_render(self):
        audio = self.synth("voice.wav")
        lock = self.path("audio_lock.json")
        rc, _, _ = run_cli("check-audio", "--script", SCRIPT, "--audio", audio, "--pronunciation-map", PRON,
                           "--target-seconds", "60", "--out", lock)
        self.assertEqual(rc, 0)
        with open(audio, "ab") as fh:
            fh.write(b"\x00\x00")
        rc, out, _ = run_cli("verify-render-unlock", "--lock", lock, "--script", SCRIPT, "--audio", audio)
        self.assertNotEqual(rc, 0)
        self.assertIn("audio SHA-256 mismatch", out)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
class BenchmarkSmokeTests(TempDirCase):
    def test_benchmark_smoke_three_seconds(self):
        outdir = self.path("bench")
        proc = subprocess.run([sys.executable, BENCH, "--duration", "3", "--output-dir", outdir,
                               "--work-dir", self.path("work")],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=900)
        self.assertEqual(proc.returncode, 0, proc.stdout[-3000:] + proc.stderr[-3000:])
        res = read_json(os.path.join(outdir, "measured_results.json"))
        b = res["baseline_video_first"]
        a = res["audio_first_locked"]
        self.assertEqual(b["full_video_render_qa_passes"], 3)
        self.assertEqual(a["full_video_render_qa_passes"], 1)
        self.assertGreater(b["encoded_video_frames"], a["encoded_video_frames"])
        self.assertGreater(b["video_output_bytes"], a["video_output_bytes"])
        self.assertGreater(b["wall_seconds"], 0)
        self.assertGreater(a["cpu_seconds"], 0)
        self.assertTrue(a["render_unlocked"])
        self.assertTrue(os.path.isfile(os.path.join(outdir, "MEASURED_RESULTS.md")))
        self.assertIn("environment", res)


if __name__ == "__main__":
    unittest.main()
