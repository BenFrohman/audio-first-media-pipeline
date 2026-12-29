import FourGate.Table

/-
FourGate.Invariants - the pipeline invariants of GBS Playbook 22, proved for every
reachable state of the state machine in FourGate/Model.lean.
-/

namespace FourGate

/-! ### Boolean helpers -/

theorem and_eq_true {a b : Bool} (h : (a && b) = true) : a = true ∧ b = true := by
  cases a <;> cases b <;> simp_all

theorem and_true {a b : Bool} (ha : a = true) (hb : b = true) : (a && b) = true := by
  simp [ha, hb]

theorem not_eq_true {a : Bool} (h : (!a) = true) : a = false := by
  cases a <;> simp_all

/-! ### The invariant preserved by every step -/

/-- Structural invariant of every reachable state. -/
def Inv (s : State) : Prop :=
  -- (a) the render is unlocked only after the audio lock
  (s.renderUnlocked = true → s.audioLocked = true) ∧
  -- (b) motion starts only after the stills gate
  (s.motionStarted = true → s.stillsPassed = true) ∧
  -- stills pass only after Gate 1 is complete
  (s.stillsPassed = true → gate1Done s = true) ∧
  -- review only after motion
  (s.reviewPasses ≠ 0 → s.motionStarted = true) ∧
  -- splice only after the review
  (s.splicePasses ≠ 0 → s.reviewPasses = 1) ∧
  -- exports only after the splice pass
  (s.exportsEmitted = true → s.splicePasses = 1) ∧
  -- overlays only after Gate 3 is complete
  (s.overlaysApplied = true → gate3Done s = true) ∧
  -- pre-flight only after overlays
  (s.preflightRecorded = true → s.overlaysApplied = true) ∧
  -- owner sign-off only after pre-flight
  (s.signoffRecorded = true → s.preflightRecorded = true) ∧
  -- (c) at most one review pass and at most one splice pass
  s.reviewPasses ≤ 1 ∧ s.splicePasses ≤ 1

theorem inv_initial : Inv initial := by
  unfold Inv initial
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩ <;> simp

/-- Every accepted step preserves `Inv`. -/
theorem inv_step {s s' : State} (e : Event) (h : step s e = some s') (hi : Inv s) : Inv s' := by
  obtain ⟨a, b, c, d, f, g, o, p, q, r1, r2⟩ := hi
  cases e <;> simp only [step] at h <;> split at h
  all_goals (try cases h)
  all_goals simp_all [Inv, gate1Done, gate3Done]
  all_goals (try omega)
  all_goals (intro hx; simp_all)

/-- Every accepted run preserves `Inv`. -/
theorem inv_run : ∀ (es : List Event) (s s' : State), Inv s → run s es = some s' → Inv s'
  | [], s, s', hi, h => by
      simp only [run] at h
      cases h
      exact hi
  | e :: es, s, s', hi, h => by
      simp only [run] at h
      cases hs : step s e with
      | none => rw [hs] at h; cases h
      | some t =>
          rw [hs] at h
          exact inv_run es t s' (inv_step e hs hi) h

/-- Every reachable state satisfies `Inv`. -/
theorem inv_reachable {s : State} (h : Reachable s) : Inv s := by
  obtain ⟨es, hrun⟩ := h
  exact inv_run es initial s inv_initial hrun

/-! ### Public invariants -/

/-- (a) No video render unlocks before the audio lock. -/
theorem no_render_before_audio_lock {s : State} (h : Reachable s)
    (hr : s.renderUnlocked = true) : s.audioLocked = true :=
  (inv_reachable h).1 hr

/-- (a), as a refused transition: `unlockRender` is refused whenever the audio is not locked. -/
theorem unlock_refused_without_audio_lock (s : State) (h : s.audioLocked = false) :
    step s .unlockRender = none := by
  simp [step, h]

/-- (b) The stills gate passes before motion starts. -/
theorem stills_before_motion {s : State} (h : Reachable s)
    (hm : s.motionStarted = true) : s.stillsPassed = true :=
  (inv_reachable h).2.1 hm

/-- (b), as a refused transition: `startMotion` is refused whenever the stills gate has not passed. -/
theorem motion_refused_without_stills (s : State) (h : s.stillsPassed = false) :
    step s .startMotion = none := by
  simp [step, h]

/-- (c) At most one batched fix pass. -/
theorem at_most_one_splice_pass {s : State} (h : Reachable s) : s.splicePasses ≤ 1 :=
  (inv_reachable h).2.2.2.2.2.2.2.2.2.2

/-- (c) At most one review pass. -/
theorem at_most_one_review_pass {s : State} (h : Reachable s) : s.reviewPasses ≤ 1 :=
  (inv_reachable h).2.2.2.2.2.2.2.2.2.1

/-- (c) A second splice pass is refused. -/
theorem second_splice_refused (s : State) (h : s.splicePasses ≠ 0) : step s .runSplice = none := by
  simp [step, h]

/-- (c) If fixes are needed (the review found at least one defect) and Gate 3 is complete,
exactly one splice pass ran. -/
theorem fixes_needed_exactly_one_splice {s : State} (_h : Reachable s)
    (hd : 0 < s.defectsFound) (hg : gate3Done s = true) : s.splicePasses = 1 := by
  have _ := hd
  exact of_decide_eq_true (and_eq_true (and_eq_true hg).1).2

/-- (c) Gate 3 is complete only with exactly one splice pass, whether or not defects were found. -/
theorem gate3_complete_exactly_one_splice (s : State) (hg : gate3Done s = true) :
    s.splicePasses = 1 :=
  of_decide_eq_true (and_eq_true (and_eq_true hg).1).2

/-- (d) Overlays run only after Gate 3 is complete. -/
theorem overlays_after_gate3 {s : State} (h : Reachable s)
    (ho : s.overlaysApplied = true) : gate3Done s = true :=
  (inv_reachable h).2.2.2.2.2.2.1 ho

/-- (d) The independent final owner sign-off runs only after the overlays. -/
theorem signoff_after_overlays {s : State} (h : Reachable s)
    (hq : s.signoffRecorded = true) : s.overlaysApplied = true := by
  have hi := inv_reachable h
  exact hi.2.2.2.2.2.2.2.1 (hi.2.2.2.2.2.2.2.2.1 hq)

/-- (d) Once the final sign-off is recorded, no event is accepted: overlays and then the
independent final QA are last. -/
theorem signoff_is_terminal {s : State} (h : Reachable s)
    (hq : s.signoffRecorded = true) (e : Event) : step s e = none := by
  have hi := inv_reachable h
  have hp : s.preflightRecorded = true := hi.2.2.2.2.2.2.2.2.1 hq
  have ho : s.overlaysApplied = true := hi.2.2.2.2.2.2.2.1 hp
  have h3 : gate3Done s = true := hi.2.2.2.2.2.2.1 ho
  have hs : s.splicePasses = 1 := gate3_complete_exactly_one_splice s h3
  have hr : s.reviewPasses = 1 := of_decide_eq_true (and_eq_true (and_eq_true h3).1).1
  have hm : s.motionStarted = true := hi.2.2.2.1 (by omega)
  have hst : s.stillsPassed = true := hi.2.1 hm
  have hx : s.exportsEmitted = true := (and_eq_true h3).2
  have h1 : gate1Done s = true := hi.2.2.1 hst
  have ha : s.audioLocked = true := (and_eq_true h1).1
  have hu : s.renderUnlocked = true := (and_eq_true h1).2
  cases e <;> simp_all [step]

/-- (d) The final sign-off also requires the per-bot clean-room pre-flight. -/
theorem signoff_after_preflight {s : State} (h : Reachable s)
    (hq : s.signoffRecorded = true) : s.preflightRecorded = true :=
  (inv_reachable h).2.2.2.2.2.2.2.2.1 hq

/-! ### Gate order, as the checker reports it -/

/-- A later gate is complete only when every earlier gate is complete. -/
theorem later_gate_needs_earlier {s : State} (h : Reachable s) :
    (gate2Done s = true → gate1Done s = true) ∧
    (gate3Done s = true → gate2Done s = true) ∧
    (gate4Done s = true → gate3Done s = true) := by
  have hi := inv_reachable h
  refine ⟨fun h2 => hi.2.2.1 h2, fun h3 => ?_, fun h4 => ?_⟩
  · have hs : s.splicePasses = 1 := gate3_complete_exactly_one_splice s h3
    have hr : s.reviewPasses = 1 := hi.2.2.2.2.1 (by omega)
    have hm : s.motionStarted = true := hi.2.2.2.1 (by omega)
    exact hi.2.1 hm
  · exact hi.2.2.2.2.2.2.1 (and_eq_true (and_eq_true h4).1).1

/-- The happy path is accepted and ends with all four gates complete. -/
theorem happy_path_completes :
    ∃ s, run initial happyPath = some s ∧ consecutiveOpen s = 4 := by
  refine ⟨_, rfl, rfl⟩

end FourGate
