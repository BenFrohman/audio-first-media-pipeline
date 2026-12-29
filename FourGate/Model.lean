/-
FourGate.Model - the gate logic of the 4-Gate Anti-Loop Media Pipeline (GBS Playbook 22)
as a state machine, written in core Lean 4 (no Mathlib).

Correspondence with the Python checker `scripts/four_gate_preflight.py` (v1.1.0):

* Gate keys and order. `GATE_ORDER = ["gate1", "gate2", "gate3", "gate4"]`
  (scripts/four_gate_preflight.py:52) and `GATE_NAMES` (lines 46-51) correspond to the
  constructors of `Gate` and to `gateOrder` in FourGate/Table.lean.
* Gate 1, Stage 0 Audio-First Gate. `check_gate1` (lines 169-272) calls
  `afg.verify_render_unlock` (line 206), which unlocks the render only when
  `audio_lock.json` exists, records `locked: true` (scripts/audio_first_gate.py:542),
  passes its integrity digest (line 540) and matches the current script and audio
  hashes (lines 545-561). In this model the event `unlockRender` is enabled only when
  `audioLocked = true`.
* Gate 2, Stills-Before-Motion Gate. `check_gate2` (lines 275-313) requires at least one
  locked still (lines 280-283) whose face, hands, framing and composition checks are all
  `verified` (lines 303-305, `STILL_CHECKS` line 54). The event `passStills` records that
  result and is enabled only after Gate 1.
* Motion. The checker has no motion field; motion is the production step between Gate 2
  and Gate 3 (skill/SKILL.md:44 "Do not animate yet", skill/SKILL.md:50 "Animate clips
  only from Gate 2 locked stills"). The event `startMotion` is enabled only when
  `stillsPassed = true`.
* Gate 3, Single Batched Surgical-Splice Fix Pass. `check_gate3` (lines 316-360) requires
  `review_passes == 1` (lines 321-322), `splice_passes == 1` (lines 323-324),
  `full_rerender_passes == 0` (lines 325-326), every defect batched into splice pass 1
  and fixed (lines 335-338), and exactly one `master_1080p` and one `preview_720p`
  export (lines 343-350, `REQUIRED_EXPORTS` line 55). The events `runReview`,
  `runSplice` and `emitExports` record these counts.
* Gate 4. `check_gate4` (lines 363-416) checks deterministic overlays (lines 379-384),
  a clean-room pre-flight per bot (lines 386-401) and one independent owner sign-off
  (lines 402-411). The events `applyOverlays`, `recordPreflight` and `ownerSignoff`
  record these.
* Ordering. `run_preflight` (lines 443-459) walks `GATE_ORDER`, remembers the first
  gate whose own checks fail as `blocked_by` (lines 449-451), reports a later gate whose
  own checks pass as `verified-but-blocked` (lines 127-130), and counts
  `gates_verified` as the consecutive verified prefix (lines 454-459). In this model
  every event of a gate is enabled only when the previous gate is complete, and
  `consecutiveOpen` computes the same prefix.

The model is a manifest model plus the production steps the manifest records. A
manifest is abstracted to the gate facts the checker reads; hash and file checks are
abstracted to Boolean outcomes, so the theorems are about gate order and counts, not
about SHA-256.
-/

namespace FourGate

/-- The four gates, in the order of `GATE_ORDER` (scripts/four_gate_preflight.py:52). -/
inductive Gate where
  | gate1
  | gate2
  | gate3
  | gate4
  deriving DecidableEq, Repr

/-- Production events. Each event belongs to one gate, except `startMotion`, which is
the production step between Gate 2 and Gate 3. -/
inductive Event where
  | lockAudio
  | unlockRender
  | passStills
  | startMotion
  | runReview (defects : Nat)
  | runSplice
  | emitExports
  | applyOverlays
  | recordPreflight
  | ownerSignoff
  deriving DecidableEq, Repr

/-- Abstract pipeline state: the gate facts recorded in a four-gate manifest, plus
whether motion has started. -/
structure State where
  audioLocked : Bool
  renderUnlocked : Bool
  stillsPassed : Bool
  motionStarted : Bool
  reviewPasses : Nat
  defectsFound : Nat
  splicePasses : Nat
  exportsEmitted : Bool
  overlaysApplied : Bool
  preflightRecorded : Bool
  signoffRecorded : Bool
  deriving DecidableEq, Repr

/-- The empty pipeline: nothing locked, nothing rendered. -/
def initial : State :=
  { audioLocked := false, renderUnlocked := false, stillsPassed := false,
    motionStarted := false, reviewPasses := 0, defectsFound := 0, splicePasses := 0,
    exportsEmitted := false, overlaysApplied := false, preflightRecorded := false,
    signoffRecorded := false }

/-- Gate 1 is complete when the audio is locked and the render is unlocked. -/
def gate1Done (s : State) : Bool := s.audioLocked && s.renderUnlocked

/-- Gate 2 is complete when the stills gate has passed. -/
def gate2Done (s : State) : Bool := s.stillsPassed

/-- Gate 3 is complete when the review, the splice pass and the exports are recorded. -/
def gate3Done (s : State) : Bool :=
  decide (s.reviewPasses = 1) && decide (s.splicePasses = 1) && s.exportsEmitted

/-- Gate 4 is complete when overlays, per-bot pre-flight and the owner sign-off are recorded. -/
def gate4Done (s : State) : Bool := s.overlaysApplied && s.preflightRecorded && s.signoffRecorded

/-- One step of the pipeline. `none` means the event is refused in this state. -/
def step (s : State) : Event → Option State
  | .lockAudio =>
      if s.audioLocked then none else some { s with audioLocked := true }
  | .unlockRender =>
      if s.audioLocked && !s.renderUnlocked then some { s with renderUnlocked := true } else none
  | .passStills =>
      if gate1Done s && !s.stillsPassed then some { s with stillsPassed := true } else none
  | .startMotion =>
      if s.stillsPassed && !s.motionStarted then some { s with motionStarted := true } else none
  | .runReview d =>
      if s.motionStarted && s.reviewPasses = 0 then
        some { s with reviewPasses := 1, defectsFound := d }
      else none
  | .runSplice =>
      if s.reviewPasses = 1 && s.splicePasses = 0 then some { s with splicePasses := 1 } else none
  | .emitExports =>
      if s.splicePasses = 1 && !s.exportsEmitted then some { s with exportsEmitted := true } else none
  | .applyOverlays =>
      if gate3Done s && !s.overlaysApplied then some { s with overlaysApplied := true } else none
  | .recordPreflight =>
      if s.overlaysApplied && !s.preflightRecorded then some { s with preflightRecorded := true } else none
  | .ownerSignoff =>
      if s.preflightRecorded && !s.signoffRecorded then some { s with signoffRecorded := true } else none

/-- Run a sequence of events. `none` if any event is refused. -/
def run (s : State) : List Event → Option State
  | [] => some s
  | e :: es =>
      match step s e with
      | none => none
      | some s' => run s' es

/-- A state is reachable when some accepted sequence of events leads to it from `initial`. -/
def Reachable (s : State) : Prop := ∃ es, run initial es = some s

/-- Number of gates verified consecutively from Gate 1, the model's `gates_verified`
(scripts/four_gate_preflight.py:454-459). -/
def consecutiveOpen (s : State) : Nat :=
  if gate1Done s then
    if gate2Done s then
      if gate3Done s then
        if gate4Done s then 4 else 3
      else 2
    else 1
  else 0

end FourGate
