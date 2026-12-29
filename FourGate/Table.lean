import FourGate.Model

/-
FourGate.Table - the transition table of the gate state machine, exported as JSON by
`lake exe ExportTable` and compared with the Python checker by
`tests/test_lean_conformance.py`.
-/

namespace FourGate

/-- Gate order, matching `GATE_ORDER` (scripts/four_gate_preflight.py:52). -/
def gateOrder : List Gate := [.gate1, .gate2, .gate3, .gate4]

/-- The key string the Python checker uses for a gate. -/
def gateKey : Gate → String
  | .gate1 => "gate1"
  | .gate2 => "gate2"
  | .gate3 => "gate3"
  | .gate4 => "gate4"

/-- The event name used in the exported table. -/
def eventName : Event → String
  | .lockAudio => "lockAudio"
  | .unlockRender => "unlockRender"
  | .passStills => "passStills"
  | .startMotion => "startMotion"
  | .runReview _ => "runReview"
  | .runSplice => "runSplice"
  | .emitExports => "emitExports"
  | .applyOverlays => "applyOverlays"
  | .recordPreflight => "recordPreflight"
  | .ownerSignoff => "ownerSignoff"

/-- All event kinds, in pipeline order. -/
def eventKinds : List Event :=
  [.lockAudio, .unlockRender, .passStills, .startMotion, .runReview 0, .runSplice,
   .emitExports, .applyOverlays, .recordPreflight, .ownerSignoff]

/-- The gate an event belongs to. `startMotion` belongs to Gate 3, the gate that
animates clips from locked stills (skill/SKILL.md:50). -/
def eventGate : Event → Gate
  | .lockAudio => .gate1
  | .unlockRender => .gate1
  | .passStills => .gate2
  | .startMotion => .gate3
  | .runReview _ => .gate3
  | .runSplice => .gate3
  | .emitExports => .gate3
  | .applyOverlays => .gate4
  | .recordPreflight => .gate4
  | .ownerSignoff => .gate4

/-- The milestone an event sets, as a label. -/
def milestone : Event → String
  | .lockAudio => "audioLocked"
  | .unlockRender => "renderUnlocked"
  | .passStills => "stillsPassed"
  | .startMotion => "motionStarted"
  | .runReview _ => "reviewPasses=1"
  | .runSplice => "splicePasses=1"
  | .emitExports => "exportsEmitted"
  | .applyOverlays => "overlaysApplied"
  | .recordPreflight => "preflightRecorded"
  | .ownerSignoff => "signoffRecorded"

/-- The milestone an event requires before it is enabled, as a label.
`start` means no milestone is required. -/
def requires : Event → String
  | .lockAudio => "start"
  | .unlockRender => "audioLocked"
  | .passStills => "renderUnlocked"
  | .startMotion => "stillsPassed"
  | .runReview _ => "motionStarted"
  | .runSplice => "reviewPasses=1"
  | .emitExports => "splicePasses=1"
  | .applyOverlays => "exportsEmitted"
  | .recordPreflight => "overlaysApplied"
  | .ownerSignoff => "preflightRecorded"

/-- One row of the transition table: event, gate, required milestone, milestone set. -/
def transitionTable : List (String × String × String × String) :=
  eventKinds.map fun e => (eventName e, gateKey (eventGate e), requires e, milestone e)

/-- The happy-path sequence, with two defects found in the single review. -/
def happyPath : List Event :=
  [.lockAudio, .unlockRender, .passStills, .startMotion, .runReview 2, .runSplice,
   .emitExports, .applyOverlays, .recordPreflight, .ownerSignoff]

end FourGate
