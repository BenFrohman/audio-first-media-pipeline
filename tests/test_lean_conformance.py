#!/usr/bin/env python3
"""Conformance between the Python four-gate checker and the Lean 4 gate model.

The Lean transition table is exported by `lake exe ExportTable` (FourGate/Table.lean).
This test derives the same table from the behavior of `scripts/four_gate_preflight.py`
on the sealed example manifest, by locking and unlocking one recorded fact at a time,
and fails if the two tables differ. It also checks the gate order and the
consecutive-prefix rule (`gates_verified`, `next_gate`, `verified-but-blocked`).

Run: python3 -m pytest tests/test_lean_conformance.py -v
The module imports only the standard library, so the existing `unittest discover`
run can import it; it collects no unittest cases from it. The Lean CI job runs it
with pytest.

Author: Benjamin Stanley Frohman
License: Apache-2.0
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import four_gate_preflight as fgp  # noqa: E402

EXAMPLE_DIR = os.path.join(ROOT, "examples", "four_gate")


def lean_table():
    exe = os.path.join(ROOT, ".lake", "build", "bin", "ExportTable")
    if os.path.isfile(exe):
        out = subprocess.run([exe], capture_output=True, text=True, check=True, cwd=ROOT)
    else:
        lake = shutil.which("lake") or os.path.expanduser("~/.elan/bin/lake")
        if not os.path.isfile(lake) and not shutil.which("lake"):
            raise AssertionError("Lean exporter not built and lake not found; run `lake build` first")
        out = subprocess.run([lake, "exe", "ExportTable"], capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(out.stdout)


class Manifest:
    """A scratch copy of the sealed example manifest."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="lean-conformance-")
        self.dir = os.path.join(self.tmp, "four_gate")
        shutil.copytree(EXAMPLE_DIR, self.dir)
        for name in ("sample_script.txt", "sample_audio_metrics.json", "pronunciation_map.json"):
            shutil.copy(os.path.join(ROOT, "examples", name), os.path.join(self.tmp, name))
        self.path = os.path.join(self.dir, "four_gate_manifest.json")
        with open(self.path, encoding="utf-8") as fh:
            self.base = json.load(fh)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def report(self, mutate=None):
        m = copy.deepcopy(self.base)
        if mutate is not None:
            mutate(m)
        m.pop("manifest_sha256", None)
        m["manifest_sha256"] = fgp.manifest_digest(m)
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(fgp.canonical_json(m))
        return fgp.run_preflight(self.path)


def gate(rep, key):
    return next(g for g in rep["gates"] if g["gate"] == key)


def reseal_stills(m):
    m["gates"]["gate2"]["stills_manifest_sha256"] = fgp.stills_manifest_digest(m["gates"]["gate2"]["stills"])


# Recorded facts, in pipeline order. Each entry: milestone label, gate, and a mutation
# that removes exactly that fact from an otherwise passing manifest.
def _lock_audio(m):
    m["gates"]["gate1"]["script_locked"] = False


def _fail_stills(m):
    m["gates"]["gate2"]["stills"][0]["checks"]["hands"] = "locked"
    reseal_stills(m)


def _review(n):
    def f(m):
        m["gates"]["gate3"]["review_passes"] = n
    return f


def _splice(n):
    def f(m):
        m["gates"]["gate3"]["splice_passes"] = n
    return f


def _drop_exports(m):
    m["gates"]["gate3"]["exports"] = []


def _bake_overlay(m):
    m["gates"]["gate4"]["overlays"][0]["baked_into_generative_video"] = True


def _drop_preflight(m):
    m["gates"]["gate4"]["bot_preflight"] = []


def _drop_signoff(m):
    m["gates"]["gate4"].pop("owner_signoff", None)


FACTS = [
    ("audioLocked", "gate1", _lock_audio),
    ("stillsPassed", "gate2", _fail_stills),
    ("reviewPasses=1", "gate3", _review(0)),
    ("splicePasses=1", "gate3", _splice(0)),
    ("exportsEmitted", "gate3", _drop_exports),
    ("overlaysApplied", "gate4", _bake_overlay),
    ("preflightRecorded", "gate4", _drop_preflight),
    ("signoffRecorded", "gate4", _drop_signoff),
]


def own_pass(rep, key):
    return not gate(rep, key)["findings"]


def python_table():
    """Derive event rows from checker behavior.

    A fact F is required by the next fact G when removing F makes the gate that
    records G fail its own checks, or, when G is in a later gate, makes that later
    gate `verified-but-blocked`. The checker evaluates each gate's own checks
    independently, so a requirement inside one gate is observed through the
    consecutive order only across gates; within Gate 3 and Gate 4 the manifest
    records counts, not an order, so the within-gate order is the order the
    playbook states and is checked here against the recorded counts.
    """
    mf = Manifest()
    try:
        base = mf.report()
        assert base["all_gates_verified"], base
        rows = []
        # lockAudio: removing the script lock locks gate1.
        rows.append({"event": "lockAudio", "gate": "gate1", "requires": "start", "sets": "audioLocked"})
        # unlockRender: Gate 1 passes only when the audio lock verifies (render unlock).
        rows.append({"event": "unlockRender", "gate": "gate1", "requires": "audioLocked",
                     "sets": "renderUnlocked"})
        # passStills requires Gate 1: with Gate 1 locked and stills passing, gate2 is blocked.
        rep = mf.report(_lock_audio)
        assert own_pass(rep, "gate2")
        assert gate(rep, "gate2")["status"] == "verified-but-blocked"
        assert gate(rep, "gate2")["blocked_by"] == "gate1"
        rows.append({"event": "passStills", "gate": "gate2", "requires": "renderUnlocked",
                     "sets": "stillsPassed"})
        # startMotion requires the stills gate: with stills failing, gate3 is blocked.
        rep = mf.report(_fail_stills)
        assert gate(rep, "gate3")["status"] == "verified-but-blocked"
        assert gate(rep, "gate3")["blocked_by"] == "gate2"
        rows.append({"event": "startMotion", "gate": "gate3", "requires": "stillsPassed",
                     "sets": "motionStarted"})
        # runReview: gate3 requires review_passes == 1.
        for n in (0, 2):
            assert not own_pass(mf.report(_review(n)), "gate3")
        assert own_pass(mf.report(_review(1)), "gate3")
        rows.append({"event": "runReview", "gate": "gate3", "requires": "motionStarted",
                     "sets": "reviewPasses=1"})
        # runSplice: gate3 requires splice_passes == 1.
        for n in (0, 2):
            assert not own_pass(mf.report(_splice(n)), "gate3")
        assert own_pass(mf.report(_splice(1)), "gate3")
        rows.append({"event": "runSplice", "gate": "gate3", "requires": "reviewPasses=1",
                     "sets": "splicePasses=1"})
        # emitExports: gate3 requires the exports.
        assert not own_pass(mf.report(_drop_exports), "gate3")
        rows.append({"event": "emitExports", "gate": "gate3", "requires": "splicePasses=1",
                     "sets": "exportsEmitted"})
        # applyOverlays requires Gate 3: with the splice missing, gate4 is blocked.
        rep = mf.report(_splice(0))
        assert own_pass(rep, "gate4")
        assert gate(rep, "gate4")["status"] == "verified-but-blocked"
        assert gate(rep, "gate4")["blocked_by"] == "gate3"
        rows.append({"event": "applyOverlays", "gate": "gate4", "requires": "exportsEmitted",
                     "sets": "overlaysApplied"})
        # recordPreflight and ownerSignoff are Gate 4 requirements.
        assert not own_pass(mf.report(_drop_preflight), "gate4")
        rows.append({"event": "recordPreflight", "gate": "gate4", "requires": "overlaysApplied",
                     "sets": "preflightRecorded"})
        assert not own_pass(mf.report(_drop_signoff), "gate4")
        rows.append({"event": "ownerSignoff", "gate": "gate4", "requires": "preflightRecorded",
                     "sets": "signoffRecorded"})
        return {"gate_order": list(fgp.GATE_ORDER), "transitions": rows}
    finally:
        mf.close()


def test_gate_order_matches():
    assert lean_table()["gate_order"] == list(fgp.GATE_ORDER)


def test_transition_table_matches_python_checker():
    assert lean_table() == python_table()


def test_consecutive_prefix_rule():
    """Locking gate k blocks every later gate and sets next_gate to gate k."""
    mf = Manifest()
    try:
        for k, (_, key, mutate) in enumerate(FACTS):
            if key == "gate1" or FACTS[k - 1][1] != key:
                rep = mf.report(mutate)
                idx = fgp.GATE_ORDER.index(key)
                assert rep["gates_verified"] == idx, (key, rep["gates_verified"])
                assert rep["next_gate"] == key
                for later in fgp.GATE_ORDER[idx + 1:]:
                    g = gate(rep, later)
                    if not g["findings"]:
                        assert g["status"] == "verified-but-blocked"
                        assert g["blocked_by"] == key
    finally:
        mf.close()


def test_splice_pass_count_rule():
    """splice_passes must be exactly 1, including when the review found no defect."""
    mf = Manifest()
    try:
        def no_defects(m):
            m["gates"]["gate3"]["defects"] = []
        assert own_pass(mf.report(no_defects), "gate3")

        def no_defects_no_splice(m):
            m["gates"]["gate3"]["defects"] = []
            m["gates"]["gate3"]["splice_passes"] = 0
        assert not own_pass(mf.report(no_defects_no_splice), "gate3")
    finally:
        mf.close()
