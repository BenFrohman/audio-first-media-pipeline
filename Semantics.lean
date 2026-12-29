import FourGate.Invariants

/-
Semantics.lean - Truth Gate semantics lock for the Lean 4 gate proofs of
GBS Playbook 22, version 1.2.0.

`formal_claim` is what the Lean development proves about the state machine.
`paper_claim` is an independent transcription of the playbook's own English rules.
It is written from the quoted text and never refers to `formal_claim`.
`intended_correspondence` proves the two equivalent.
-/

namespace Semantics

open FourGate

/-- What the Lean development proves: the four gate invariants of the state machine,
stated over reachable states. -/
def formal_claim : Prop :=
  (∀ s : State, Reachable s → s.renderUnlocked = true → s.audioLocked = true) ∧
  (∀ s : State, Reachable s → s.motionStarted = true → s.stillsPassed = true) ∧
  (∀ s : State, Reachable s → s.splicePasses ≤ 1) ∧
  (∀ s : State, Reachable s → 0 < s.defectsFound → gate3Done s = true → s.splicePasses = 1) ∧
  (∀ s : State, Reachable s → s.overlaysApplied = true → gate3Done s = true) ∧
  (∀ s : State, Reachable s → s.signoffRecorded = true → s.overlaysApplied = true) ∧
  (∀ s : State, Reachable s → s.signoffRecorded = true → ∀ e : Event, step s e = none)

-- Independent literal Lean transcription of the playbook's gate rules.
--
-- Sources (v1.1.0 text, carried unchanged onto this branch):
-- - `README.md`, sha256 `7f4665e2a09319072e2656d6f6738febf89e5043ab15d9f046581ec5cb4a35d6`,
--   line 9 and lines 23-28.
-- - `skill/SKILL.md`, sha256 `55d3f519d43f503ce7169e4b388cde8b197b29d101b5b40181fee594a3f7d924`,
--   lines 20, 24, 30-31, 44, 50 and 58.
--
-- Verbatim quotes:
--
-- README.md:9
-- > **Lock the narration before you render the picture, lock the stills before you animate, batch every fix into one splice pass, and finish with deterministic overlays and an independent final QA.** A drop-in Grok Bot skill, standard-library Python gates, and a clean-room before/after benchmark that keep full video renders and visual review loops from repeating for problems that a cheaper locked artifact already catches.
--
-- README.md:23
-- > | 1 | Stage 0 Audio-First Gate | Lock the script and the phoneme/acronym pronunciations, run the Whisper transcript check, and lock the mix at -14.0 LUFS +/- 1.0 LU with true peak <= -1.5 dBFS, all before any video render | `audio_lock.json` with SHA-256 hashes of the locked script, audio, and pronunciation map |
--
-- README.md:24
-- > | 2 | Stills-Before-Motion Gate | Audit face, hands, framing, and composition on locked keyframe stills before any clip is animated | Stills manifest with a SHA-256 per still and `stills_manifest_sha256` over the list |
--
-- README.md:25
-- > | 3 | Single Batched Surgical-Splice Fix Pass | Batch all defects from one review pass into a single surgical splice pass, with no full re-render; emit one final 1080p master and one 720p preview export | Defect list with batch and fix status, SHA-256 of both exports |
--
-- README.md:26
-- > | 4 | Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate | Apply text, captions, and branding as deterministic post-production overlays, never baked into generative video retries; run a local clean-room pre-flight on every participating bot; record one independent final owner sign-off | Overlay SHA-256 hashes, per-bot pre-flight results, owner sign-off record |
--
-- README.md:28
-- > Each gate opens only when every earlier gate is verified, and every lock is bound to SHA-256 hashes, so editing a locked artifact re-locks that gate and blocks the gates after it. The deterministic checker is [`scripts/four_gate_preflight.py`](scripts/four_gate_preflight.py); the full design is in [`docs/FOUR_GATE_ARCHITECTURE.md`](docs/FOUR_GATE_ARCHITECTURE.md); the technical paper is [`paper/main.pdf`](paper/main.pdf).
--
-- skill/SKILL.md:20
-- > Do not start a full video render or a visual review loop until `audio_lock.json` records `locked: true` and `verify-render-unlock` exits 0 for the current script and audio.
--
-- skill/SKILL.md:24
-- > Gate 1 is the Audio-First Media Pipeline described in the stages below. Version 1.1.0 adds three downstream gates. Move to a gate only when every earlier gate is verified.
--
-- skill/SKILL.md:30
-- > | Gate 3: Single Batched Surgical-Splice Fix Pass | Batch all defects from one review pass into a single surgical splice pass; emit one final 1080p master and one 720p preview export; no multi-pass full re-renders |
--
-- skill/SKILL.md:31
-- > | Gate 4: Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate | Apply text, captions, and branding as deterministic post-production overlays, never baked into generative video retries; run a local clean-room pre-flight on every bot; record one independent final owner sign-off |
--
-- skill/SKILL.md:44
-- > 1. After Gate 1 is verified, generate keyframe stills for each shot against the locked narration timing. Do not animate yet.
--
-- skill/SKILL.md:50
-- > 1. Animate clips only from Gate 2 locked stills, assemble the timeline, and run exactly one review pass.
--
-- skill/SKILL.md:58
-- > 3. One independent final owner sign-off closes the pipeline. If a fix changes the script or audio, Gate 1 hashes no longer match and the pipeline re-locks from Gate 1.
--
-- Transcription notes:
-- - "batch every fix into one splice pass" and "a single surgical splice pass" are read as:
--   at most one splice pass, and exactly one splice pass once Gate 3 is complete and the
--   review found defects to fix. The checker requires `splice_passes == 1` for Gate 3
--   (scripts/four_gate_preflight.py:323-324), including when the defect list is empty
--   (line 329 allows an empty list).
-- - "finish with deterministic overlays and an independent final QA" and "One independent
--   final owner sign-off closes the pipeline" are read as: overlays come after Gate 3,
--   the sign-off comes after the overlays, and nothing follows the sign-off.
-- - The SHA-256 re-lock rule in README.md:28 is not part of this claim; the model abstracts
--   hash checks to Boolean outcomes.
def paper_claim : Prop :=
  -- "Lock the narration before you render the picture" (README.md:9);
  -- "all before any video render" (README.md:23); skill/SKILL.md:20.
  (∀ s : State, Reachable s → ¬ (s.renderUnlocked = true ∧ s.audioLocked = false)) ∧
  -- "lock the stills before you animate" (README.md:9);
  -- "before any clip is animated" (README.md:24); "Do not animate yet." (skill/SKILL.md:44).
  (∀ s : State, Reachable s → ¬ (s.motionStarted = true ∧ s.stillsPassed = false)) ∧
  -- "batch every fix into one splice pass" (README.md:9);
  -- "a single surgical splice pass" (README.md:25, skill/SKILL.md:30).
  (∀ s : State, Reachable s → ¬ (1 < s.splicePasses)) ∧
  (∀ s : State, Reachable s → 0 < s.defectsFound → gate3Done s = true → s.splicePasses = 1) ∧
  -- "finish with deterministic overlays and an independent final QA" (README.md:9);
  -- overlays are applied to the Gate 3 master (README.md:26).
  (∀ s : State, Reachable s → s.overlaysApplied = true → gate3Done s = true) ∧
  -- "One independent final owner sign-off closes the pipeline." (skill/SKILL.md:58).
  (∀ s : State, Reachable s → s.signoffRecorded = true → s.overlaysApplied = true) ∧
  (∀ s : State, Reachable s → s.signoffRecorded = true → ∀ e : Event, step s e = none)

theorem formal_claim_holds : formal_claim :=
  ⟨fun _ h hr => no_render_before_audio_lock h hr,
   fun _ h hm => stills_before_motion h hm,
   fun _ h => at_most_one_splice_pass h,
   fun _ h hd hg => fixes_needed_exactly_one_splice h hd hg,
   fun _ h ho => overlays_after_gate3 h ho,
   fun _ h hq => signoff_after_overlays h hq,
   fun _ h hq e => signoff_is_terminal h hq e⟩

/-- The locked correspondence between the Lean statement and the playbook rules. -/
theorem intended_correspondence : formal_claim ↔ paper_claim := by
  constructor
  · rintro ⟨a, b, c, d, o, q, t⟩
    refine ⟨?_, ?_, ?_, d, o, q, t⟩
    · intro s hs hr
      have hu := hr.1
      have hl := hr.2
      have := a s hs hu
      rw [hl] at this
      cases this
    · intro s hs hm
      have hmo := hm.1
      have hst := hm.2
      have := b s hs hmo
      rw [hst] at this
      cases this
    · intro s hs hlt
      have := c s hs
      omega
  · rintro ⟨a, b, c, d, o, q, t⟩
    refine ⟨?_, ?_, ?_, d, o, q, t⟩
    · intro s hs hu
      cases hl : s.audioLocked with
      | true => rfl
      | false => exact absurd ⟨hu, hl⟩ (a s hs)
    · intro s hs hm
      cases hst : s.stillsPassed with
      | true => rfl
      | false => exact absurd ⟨hm, hst⟩ (b s hs)
    · intro s hs
      exact Nat.not_lt.mp (c s hs)

/-- The playbook rules, obtained from the Lean proof through the correspondence. -/
theorem paper_claim_holds : paper_claim := intended_correspondence.mp formal_claim_holds

end Semantics
