#!/usr/bin/env python3
"""Unit tests for scripts/four_gate_preflight.py (4-Gate Anti-Loop Media Pipeline).

Author: Benjamin Stanley Frohman
License: Apache-2.0
"""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import four_gate_preflight as fgp  # noqa: E402

EXAMPLE_DIR = os.path.join(ROOT, "examples", "four_gate")
EXAMPLE_MANIFEST = os.path.join(EXAMPLE_DIR, "four_gate_manifest.json")
SCRIPT = os.path.join(ROOT, "scripts", "four_gate_preflight.py")


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class FourGateTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="four-gate-")
        self.dir = os.path.join(self.tmp, "four_gate")
        shutil.copytree(EXAMPLE_DIR, self.dir)
        shutil.copy(os.path.join(ROOT, "examples", "sample_script.txt"), os.path.join(self.tmp, "sample_script.txt"))
        shutil.copy(os.path.join(ROOT, "examples", "sample_audio_metrics.json"), os.path.join(self.tmp, "sample_audio_metrics.json"))
        shutil.copy(os.path.join(ROOT, "examples", "pronunciation_map.json"), os.path.join(self.tmp, "pronunciation_map.json"))
        self.manifest_path = os.path.join(self.dir, "four_gate_manifest.json")
        with open(self.manifest_path, encoding="utf-8") as fh:
            self.manifest = json.load(fh)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_manifest(self, manifest, reseal=True):
        m = copy.deepcopy(manifest)
        if reseal:
            m.pop("manifest_sha256", None)
            m["manifest_sha256"] = fgp.manifest_digest(m)
        with open(self.manifest_path, "w", encoding="utf-8") as fh:
            fh.write(fgp.canonical_json(m))

    def run_check(self):
        return fgp.run_preflight(self.manifest_path)

    def gate(self, report, key):
        return next(g for g in report["gates"] if g["gate"] == key)

    def cli(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, cwd=ROOT)


class TestPassingManifest(FourGateTestCase):
    def test_example_manifest_passes_all_four_gates(self):
        rep = fgp.run_preflight(EXAMPLE_MANIFEST)
        self.assertTrue(rep["all_gates_verified"], rep)
        self.assertEqual(rep["gates_verified"], 4)
        self.assertIsNone(rep["next_gate"])
        self.assertEqual([g["status"] for g in rep["gates"]], ["verified"] * 4)

    def test_gate1_records_locked_hashes_and_loudness(self):
        rep = self.run_check()
        d = self.gate(rep, "gate1")["details"]
        self.assertEqual(d["transcript_word_error_rate"], 0.0)
        self.assertAlmostEqual(d["integrated_lufs"], -14.1)
        self.assertLessEqual(d["true_peak_dbfs"], -1.5)
        self.assertEqual(len(d["audio_lock_sha256"]), 64)

    def test_report_is_deterministic(self):
        a = fgp.canonical_json(self.run_check())
        b = fgp.canonical_json(self.run_check())
        self.assertEqual(a, b)

    def test_seal_is_deterministic_and_idempotent(self):
        out1 = os.path.join(self.tmp, "s1.json")
        out2 = os.path.join(self.tmp, "s2.json")
        fgp.seal_manifest(self.manifest_path, None, out1)
        fgp.seal_manifest(out1, self.dir, out2)
        with open(out1, "rb") as f1, open(out2, "rb") as f2, open(self.manifest_path, "rb") as f0:
            self.assertEqual(f1.read(), f2.read())
            f2.seek(0)
            self.assertEqual(f0.read(), f2.read())


class TestManifestIntegrity(FourGateTestCase):
    def test_edited_manifest_without_reseal_is_locked(self):
        m = copy.deepcopy(self.manifest)
        m["project"] = "edited after sealing"
        self.write_manifest(m, reseal=False)
        rep = self.run_check()
        self.assertFalse(rep["all_gates_verified"])
        self.assertTrue(any("integrity digest mismatch" in f for f in rep["manifest_findings"]))

    def test_unsealed_manifest_is_locked(self):
        m = copy.deepcopy(self.manifest)
        m.pop("manifest_sha256")
        self.write_manifest(m, reseal=False)
        rep = self.run_check()
        self.assertFalse(rep["all_gates_verified"])
        self.assertTrue(any("manifest_sha256 missing" in f for f in rep["manifest_findings"]))

    def test_wrong_schema_is_locked(self):
        m = copy.deepcopy(self.manifest)
        m["schema"] = "other/9.9"
        self.write_manifest(m)
        rep = self.run_check()
        self.assertFalse(rep["all_gates_verified"])


class TestGate1AudioFirst(FourGateTestCase):
    def test_edited_script_locks_gate1_and_blocks_later_gates(self):
        with open(os.path.join(self.tmp, "sample_script.txt"), "a", encoding="utf-8") as fh:
            fh.write("Extra line.\n")
        rep = self.run_check()
        self.assertFalse(rep["all_gates_verified"])
        self.assertEqual(self.gate(rep, "gate1")["status"], "locked")
        self.assertEqual(rep["first_locked_gate"], "gate1")
        self.assertEqual(rep["gates_verified"], 0)
        self.assertEqual(rep["next_gate"], "gate1")
        self.assertEqual(self.gate(rep, "gate2")["status"], "verified-but-blocked")

    def test_pronunciation_not_locked_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate1"]["pronunciation_locked"] = False
        self.write_manifest(m)
        rep = self.run_check()
        self.assertEqual(self.gate(rep, "gate1")["status"], "locked")

    def test_missing_transcript_diff_fails(self):
        lock_path = os.path.join(self.dir, "sample_audio_lock.json")
        with open(lock_path, encoding="utf-8") as fh:
            lock = json.load(fh)
        lock["transcript_diff"] = None
        lock.pop("lock_sha256")
        lock["lock_sha256"] = hashlib.sha256(fgp.canonical_json(lock).encode("utf-8")).hexdigest()
        with open(lock_path, "w", encoding="utf-8") as fh:
            fh.write(fgp.canonical_json(lock))
        rep = self.run_check()
        g1 = self.gate(rep, "gate1")
        self.assertEqual(g1["status"], "locked")
        self.assertTrue(any("no transcript diff" in f for f in g1["findings"]))

    def test_changed_transcript_fails(self):
        with open(os.path.join(self.dir, "sample_whisper_transcript.txt"), "a", encoding="utf-8") as fh:
            fh.write("changed\n")
        rep = self.run_check()
        self.assertTrue(any("transcript SHA-256 mismatch" in f for f in self.gate(rep, "gate1")["findings"]))

    def test_tampered_audio_lock_fails_integrity(self):
        lock_path = os.path.join(self.dir, "sample_audio_lock.json")
        with open(lock_path, encoding="utf-8") as fh:
            lock = json.load(fh)
        lock["metrics"]["integrated_lufs"] = -14.0
        with open(lock_path, "w", encoding="utf-8") as fh:
            fh.write(fgp.canonical_json(lock))
        rep = self.run_check()
        self.assertTrue(any("integrity digest mismatch" in f for f in self.gate(rep, "gate1")["findings"]))

    def test_changed_pronunciation_map_fails(self):
        with open(os.path.join(self.tmp, "pronunciation_map.json"), "a", encoding="utf-8") as fh:
            fh.write("\n")
        rep = self.run_check()
        self.assertTrue(any("pronunciation map SHA-256 mismatch" in f for f in self.gate(rep, "gate1")["findings"]))


class TestGate2StillsBeforeMotion(FourGateTestCase):
    def test_unverified_hands_locks_gate2(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate2"]["stills"][1]["checks"]["hands"] = "not-checked"
        m["gates"]["gate2"]["stills_manifest_sha256"] = fgp.stills_manifest_digest(m["gates"]["gate2"]["stills"])
        self.write_manifest(m)
        rep = self.run_check()
        g2 = self.gate(rep, "gate2")
        self.assertEqual(g2["status"], "locked")
        self.assertTrue(any("hands not verified" in f for f in g2["findings"]))
        self.assertEqual(rep["gates_verified"], 1)
        self.assertEqual(rep["next_gate"], "gate2")

    def test_changed_still_file_fails_hash(self):
        with open(os.path.join(self.dir, "stills", "kf_01_open.fixture"), "a", encoding="utf-8") as fh:
            fh.write("edit\n")
        rep = self.run_check()
        self.assertTrue(any("SHA-256 mismatch" in f for f in self.gate(rep, "gate2")["findings"]))

    def test_stills_list_changed_after_lock_fails_manifest_digest(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate2"]["stills"].pop()
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("stills manifest digest mismatch" in f for f in self.gate(rep, "gate2")["findings"]))

    def test_empty_stills_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate2"]["stills"] = []
        self.write_manifest(m)
        rep = self.run_check()
        self.assertEqual(self.gate(rep, "gate2")["status"], "locked")


class TestGate3BatchedSplice(FourGateTestCase):
    def test_second_splice_pass_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["splice_passes"] = 2
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("splice_passes must be exactly 1" in f for f in self.gate(rep, "gate3")["findings"]))

    def test_full_rerender_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["full_rerender_passes"] = 1
        self.write_manifest(m)
        rep = self.run_check()
        self.assertEqual(self.gate(rep, "gate3")["status"], "locked")

    def test_unbatched_defect_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["defects"][0]["batched_into_splice_pass"] = 2
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("not batched" in f for f in self.gate(rep, "gate3")["findings"]))

    def test_duplicate_master_export_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["exports"].append(copy.deepcopy(m["gates"]["gate3"]["exports"][0]))
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("exactly one master_1080p" in f for f in self.gate(rep, "gate3")["findings"]))

    def test_missing_preview_export_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["exports"] = [m["gates"]["gate3"]["exports"][0]]
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("exactly one preview_720p" in f for f in self.gate(rep, "gate3")["findings"]))

    def test_changed_export_fails_hash(self):
        with open(os.path.join(self.dir, "exports", "preview_720p.fixture"), "a", encoding="utf-8") as fh:
            fh.write("edit\n")
        rep = self.run_check()
        self.assertTrue(any("SHA-256 mismatch" in f for f in self.gate(rep, "gate3")["findings"]))


class TestGate4OverlaysCleanRoom(FourGateTestCase):
    def test_baked_overlay_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate4"]["overlays"][0]["baked_into_generative_video"] = True
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("baked_into_generative_video" in f for f in self.gate(rep, "gate4")["findings"]))

    def test_generative_overlay_method_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate4"]["overlays"][1]["applied_as"] = "generative-retry"
        self.write_manifest(m)
        rep = self.run_check()
        self.assertEqual(self.gate(rep, "gate4")["status"], "locked")

    def test_bot_preflight_not_clean_room_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate4"]["bot_preflight"][2]["clean_room"] = False
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("clean_room" in f for f in self.gate(rep, "gate4")["findings"]))

    def test_missing_owner_signoff_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate4"].pop("owner_signoff")
        self.write_manifest(m)
        rep = self.run_check()
        self.assertTrue(any("owner_signoff missing" in f for f in self.gate(rep, "gate4")["findings"]))
        self.assertEqual(rep["gates_verified"], 3)

    def test_owner_signoff_not_independent_fails(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate4"]["owner_signoff"]["independent"] = False
        self.write_manifest(m)
        rep = self.run_check()
        self.assertEqual(self.gate(rep, "gate4")["status"], "locked")


class TestCli(FourGateTestCase):
    def test_cli_pass_exit_zero(self):
        p = self.cli("check", "--manifest", EXAMPLE_MANIFEST)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("FOUR-GATE PREFLIGHT: PASS", p.stdout)

    def test_cli_locked_exit_one_and_json(self):
        m = copy.deepcopy(self.manifest)
        m["gates"]["gate3"]["review_passes"] = 3
        self.write_manifest(m)
        p = self.cli("check", "--manifest", self.manifest_path, "--json")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rep = json.loads(p.stdout)
        self.assertFalse(rep["all_gates_verified"])

    def test_cli_missing_manifest_exit_two(self):
        p = self.cli("check", "--manifest", os.path.join(self.tmp, "nope.json"))
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
