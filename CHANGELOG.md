# Changelog

## 1.2.0 - Lean 4 gate proofs

- Added a core Lean 4 model of the four-gate order (`FourGate/Model.lean`, `FourGate/Table.lean`), matching `GATE_ORDER` and the consecutive-prefix rule of `scripts/four_gate_preflight.py`. Toolchain: `leanprover/lean4:v4.30.0`. No Mathlib.
- Proved the gate invariants:
  - (a) `FourGate.no_render_before_audio_lock`, `FourGate.unlock_refused_without_audio_lock`
  - (b) `FourGate.stills_before_motion`, `FourGate.motion_refused_without_stills`
  - (c) `FourGate.at_most_one_splice_pass`, `FourGate.second_splice_refused`, `FourGate.at_most_one_review_pass`, `FourGate.fixes_needed_exactly_one_splice`, `FourGate.gate3_complete_exactly_one_splice`
  - (d) `FourGate.overlays_after_gate3`, `FourGate.signoff_after_overlays`, `FourGate.signoff_after_preflight`, `FourGate.signoff_is_terminal`
  - gate order: `FourGate.later_gate_needs_earlier`, `FourGate.happy_path_completes`
- Added the semantics lock: `Semantics.lean` (`formal_claim`, `paper_claim`, `Semantics.intended_correspondence`, `Semantics.paper_claim_holds`), `truth-gate.lock.json`, `scripts/verify-lock.sh`, `scripts/verify_truth_gate.py`, and `TRUTH_GATE.md`.
- Added `tests/test_lean_conformance.py`, which compares the Lean transition table exported by `lake exe ExportTable` with the table derived from the Python checker.
- Added GitHub Actions workflows `Lean kernel certificate` and `Truth Gate`: lake build, sorry/axiom scan, lock check, conformance, stock leanchecker replay one module at a time, coverage guard, and a `kernel-certificate` artifact. The existing Python CI and citation check are unchanged.
- `#print axioms`: every public theorem depends only on `propext` and `Quot.sound`, on `propext` alone, or on no axioms. See the README section "Lean 4 gate proofs (version 1.2.0)".

## 1.1.0

- Unified the Stage 0 Audio-First Gate with Gates 2-4 (stills before motion, one batched surgical-splice fix pass, deterministic overlays with clean-room pre-flight and independent final QA) and added `scripts/four_gate_preflight.py`.

## 1.0.0

- GBS Playbook 22: Audio-First Media Pipeline with the gate CLI, skill, measured before/after benchmark, and cards.
