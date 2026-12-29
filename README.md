# 4-Gate Anti-Loop Media Pipeline: Audio-First Media Pipeline (GBS Playbook 22) // Sven

[![CI](https://github.com/BenFrohman/audio-first-media-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/BenFrohman/audio-first-media-pipeline/actions/workflows/ci.yml)
[![Citation Check](https://github.com/BenFrohman/audio-first-media-pipeline/actions/workflows/citation-check.yml/badge.svg)](https://github.com/BenFrohman/audio-first-media-pipeline/actions/workflows/citation-check.yml)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.12-3776AB.svg)](https://www.python.org/)
[![DOI](https://img.shields.io/badge/Zenodo%20DOI-10.5281%2Fzenodo.25743791-blue.svg)](https://doi.org/10.5281/zenodo.25743791)

**Lock the narration before you render the picture, lock the stills before you animate, batch every fix into one splice pass, and finish with deterministic overlays and an independent final QA.** A drop-in Grok Bot skill, standard-library Python gates, and a clean-room before/after benchmark that keep full video renders and visual review loops from repeating for problems that a cheaper locked artifact already catches.

Version 1.1.0 unifies four interlocking gates into one **4-Gate Anti-Loop Media Pipeline**. Gate 1 is the original Audio-First Media Pipeline (GBS Playbook 22); Gates 2-4 extend the same lock-before-you-spend rule to keyframe stills, review fixes, overlays, and final QA.

## Purpose

Narrated media projects (videos, films, commercials, explainers, podcasts with video) often repeat a costly loop: render the full video, review it, find a mispronounced acronym, an awkward pause, or a loudness problem, fix the narration, and render again.

Those narration defects are audible and measurable before any picture exists. The Audio-First Media Pipeline moves them into a fast audio-only gate and unlocks **one** full video render plus **one** final visual QA pass only after the audio is locked.

## The four interlocking gates (version 1.1.0)

| Gate | Name | What it locks or checks | Recorded artifact |
| --- | --- | --- | --- |
| 1 | Stage 0 Audio-First Gate | Lock the script and the phoneme/acronym pronunciations, run the Whisper transcript check, and lock the mix at -14.0 LUFS +/- 1.0 LU with true peak <= -1.5 dBFS, all before any video render | `audio_lock.json` with SHA-256 hashes of the locked script, audio, and pronunciation map |
| 2 | Stills-Before-Motion Gate | Audit face, hands, framing, and composition on locked keyframe stills before any clip is animated | Stills manifest with a SHA-256 per still and `stills_manifest_sha256` over the list |
| 3 | Single Batched Surgical-Splice Fix Pass | Batch all defects from one review pass into a single surgical splice pass, with no full re-render; emit one final 1080p master and one 720p preview export | Defect list with batch and fix status, SHA-256 of both exports |
| 4 | Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate | Apply text, captions, and branding as deterministic post-production overlays, never baked into generative video retries; run a local clean-room pre-flight on every participating bot; record one independent final owner sign-off | Overlay SHA-256 hashes, per-bot pre-flight results, owner sign-off record |

Each gate opens only when every earlier gate is verified, and every lock is bound to SHA-256 hashes, so editing a locked artifact re-locks that gate and blocks the gates after it. The deterministic checker is [`scripts/four_gate_preflight.py`](scripts/four_gate_preflight.py); the full design is in [`docs/FOUR_GATE_ARCHITECTURE.md`](docs/FOUR_GATE_ARCHITECTURE.md); the technical paper is [`paper/main.pdf`](paper/main.pdf).

```bash
python3 scripts/four_gate_preflight.py check --manifest examples/four_gate/four_gate_manifest.json
```

## Gate 1 in detail: the three audio-first stages

| Stage | Command | What it locks or checks |
| --- | --- | --- |
| 1. Script and pronunciation lock | `lint-script` | Word count and spoken-duration budget, unmapped ALL-CAPS or mixed-case acronyms (USB-C, UCIe, LAN, API), risky punctuation pauses such as `USB-C, UCIe`, and the spoken form from the pronunciation map |
| 2. Fast audio-only gate | `check-audio` | Integrated loudness -14.0 LUFS +/- 1.0 LU, true peak <= -1.5 dBFS, zero clipped samples, duration window, silence gaps around acronyms, optional transcript diff (for example Whisper) against the locked script; writes `audio_lock.json` with SHA-256 hashes of the locked script and audio |
| 3. Render unlock and single final visual QA | `verify-render-unlock` | Allows the full video render only when `audio_lock.json` exists, records `locked: true`, passes its integrity digest, and matches the current script and audio hashes; exit 0 = unlocked, non-zero = still locked |

## What's inside

| Path | Purpose |
| --- | --- |
| [`skill/SKILL.md`](skill/SKILL.md) | Drop-in Grok Bot skill that enforces the four gates (Gate 1 keeps the three audio-first stages) |
| [`docs/FOUR_GATE_ARCHITECTURE.md`](docs/FOUR_GATE_ARCHITECTURE.md) | Architecture of the four interlocking gates, ordering, SHA-256 locking, and measured scope |
| [`scripts/four_gate_preflight.py`](scripts/four_gate_preflight.py) | Deterministic standard-library pre-flight checker for a sealed four-gate manifest (`check`, `seal`) |
| [`examples/four_gate/`](examples/four_gate/) | Sealed example four-gate manifest, audio lock with transcript check, transcript, and still, export, and overlay fixtures |
| [`tests/test_four_gate_preflight.py`](tests/test_four_gate_preflight.py) | `unittest` suite for the four-gate pre-flight checker |
| [`FourGate/`](FourGate/), [`Semantics.lean`](Semantics.lean), [`TRUTH_GATE.md`](TRUTH_GATE.md) | Lean 4 model of the gate order, proofs of the gate invariants, and the semantics lock (version 1.2.0) |
| [`paper/main.pdf`](paper/main.pdf), [`paper/main.tex`](paper/main.tex), [`paper/references.bib`](paper/references.bib) | Technical paper on the 4-Gate Anti-Loop Media Pipeline |
| [`scripts/audio_first_gate.py`](scripts/audio_first_gate.py) | Python 3 standard-library CLI: `lint-script`, `check-audio`, `verify-render-unlock` |
| [`scripts/benchmark_pipeline.py`](scripts/benchmark_pipeline.py) | Clean-room before/after benchmark: video-first loop vs audio-first locked pipeline |
| [`benchmarks/MEASURED_RESULTS.md`](benchmarks/MEASURED_RESULTS.md) | Measured 60-second 1080p24 results |
| [`benchmarks/measured_results.json`](benchmarks/measured_results.json) | Same results, machine-readable |
| [`examples/sample_script.txt`](examples/sample_script.txt) | Generic 60-second product launch commercial narration |
| [`examples/sample_script_draft_v1.txt`](examples/sample_script_draft_v1.txt), [`examples/sample_script_draft_v2.txt`](examples/sample_script_draft_v2.txt) | Initial draft and acronym-pause fix used by the benchmark |
| [`examples/pronunciation_map.json`](examples/pronunciation_map.json) | Pronunciation map for acronyms and technical terms |
| [`examples/sample_audio_metrics.json`](examples/sample_audio_metrics.json) | Passing recorded metrics for the offline dry run |
| [`examples/dry_run.sh`](examples/dry_run.sh) | 30-second offline dry run |
| [`examples/playbook_guide.md`](examples/playbook_guide.md) | Step-by-step guide for integrating the pipeline into any media workflow |
| [`cards/`](cards/) | Five 1600x1050 GBS Playbook 22 cards: cover, stages, measured results, why audio-first, and quickstart |
| [`scripts/make_cards.py`](scripts/make_cards.py) | Regenerates the cards from `benchmarks/measured_results.json` (requires Pillow) |
| [`tests/test_audio_first_gate.py`](tests/test_audio_first_gate.py) | `unittest` suite, 32 tests |
| [`references.bib`](references.bib) | References on loudness standards, FFmpeg filters, speech recognition, and pronunciation |

## 30-second dry run

Requirements: Python 3.10+ and bash. No packages, no network, no tokens. FFmpeg is only needed for real audio files and the benchmark.

```bash
git clone https://github.com/BenFrohman/audio-first-media-pipeline.git
cd audio-first-media-pipeline
bash examples/dry_run.sh
```

The dry run lints the sample script, runs the audio gate on recorded sample metrics, verifies the render unlock, confirms that an edited script keeps the render locked, verifies all four gates on the sealed example manifest, and confirms that a still edited after locking locks Gate 2 and blocks Gates 3 and 4.

Run the gate on a real narration file:

```bash
python3 scripts/audio_first_gate.py lint-script script.txt --pronunciation-map pronunciation_map.json --target-seconds 60
python3 scripts/audio_first_gate.py check-audio --script script.txt --audio narration.wav \
  --pronunciation-map pronunciation_map.json --target-seconds 60 --out audio_lock.json
python3 scripts/audio_first_gate.py verify-render-unlock --lock audio_lock.json --script script.txt --audio narration.wav
```

## Lean 4 gate proofs (version 1.2.0)

Version 1.2.0 adds a Lean 4 model of the four-gate order and machine-checked proofs of the gate invariants. The model is in [`FourGate/`](FourGate/), the semantics lock is [`Semantics.lean`](Semantics.lean), and the rules are in [`TRUTH_GATE.md`](TRUTH_GATE.md). It uses core Lean 4 only, with no Mathlib, pinned by [`lean-toolchain`](lean-toolchain) to `leanprover/lean4:v4.30.0`.

The model follows the gate keys and order of `GATE_ORDER` in [`scripts/four_gate_preflight.py`](scripts/four_gate_preflight.py) (line 52) and the consecutive-prefix rule that reports `gates_verified`, `next_gate`, and `verified-but-blocked` (lines 443-459). [`tests/test_lean_conformance.py`](tests/test_lean_conformance.py) exports the Lean transition table with `lake exe ExportTable` and fails if it differs from the table derived from the Python checker's behavior on the sealed example manifest.

Proved theorems, for every reachable state of the model:

| Invariant | Theorem |
| --- | --- |
| (a) No video render unlocks before the audio lock | `FourGate.no_render_before_audio_lock`, `FourGate.unlock_refused_without_audio_lock` |
| (b) The stills gate passes before motion | `FourGate.stills_before_motion`, `FourGate.motion_refused_without_stills` |
| (c) At most one batched fix pass | `FourGate.at_most_one_splice_pass`, `FourGate.second_splice_refused`, `FourGate.at_most_one_review_pass` |
| (c) If the review found defects and Gate 3 is complete, exactly one splice pass | `FourGate.fixes_needed_exactly_one_splice`, `FourGate.gate3_complete_exactly_one_splice` |
| (d) Overlays run after Gate 3, the independent final owner sign-off runs after the overlays, and no event is accepted after the sign-off | `FourGate.overlays_after_gate3`, `FourGate.signoff_after_overlays`, `FourGate.signoff_after_preflight`, `FourGate.signoff_is_terminal` |
| A later gate is complete only when every earlier gate is complete | `FourGate.later_gate_needs_earlier` |
| The playbook rules follow from the Lean statement | `Semantics.intended_correspondence`, `Semantics.paper_claim_holds` |

`#print axioms` output for the public theorems:

```text
'FourGate.no_render_before_audio_lock' depends on axioms: [propext, Quot.sound]
'FourGate.unlock_refused_without_audio_lock' depends on axioms: [propext]
'FourGate.stills_before_motion' depends on axioms: [propext, Quot.sound]
'FourGate.motion_refused_without_stills' depends on axioms: [propext]
'FourGate.at_most_one_splice_pass' depends on axioms: [propext, Quot.sound]
'FourGate.at_most_one_review_pass' depends on axioms: [propext, Quot.sound]
'FourGate.second_splice_refused' depends on axioms: [propext]
'FourGate.fixes_needed_exactly_one_splice' depends on axioms: [propext]
'FourGate.gate3_complete_exactly_one_splice' depends on axioms: [propext]
'FourGate.overlays_after_gate3' depends on axioms: [propext, Quot.sound]
'FourGate.signoff_after_overlays' depends on axioms: [propext, Quot.sound]
'FourGate.signoff_after_preflight' depends on axioms: [propext, Quot.sound]
'FourGate.signoff_is_terminal' depends on axioms: [propext, Quot.sound]
'FourGate.later_gate_needs_earlier' depends on axioms: [propext, Quot.sound]
'FourGate.happy_path_completes' does not depend on any axioms
'Semantics.formal_claim_holds' depends on axioms: [propext, Quot.sound]
'Semantics.intended_correspondence' depends on axioms: [propext, Quot.sound]
'Semantics.paper_claim_holds' depends on axioms: [propext, Quot.sound]
```

Scope: the proofs are about the gate order and pass counts of the model. Hash and file checks are abstracted to Boolean outcomes, so the proofs do not say anything about SHA-256. The SHA-256 re-lock rule (editing a locked artifact re-locks its gate) is checked by the Python checker and is not part of the Lean claim.

Rebuild and check:

```bash
lake build && bash scripts/verify-lock.sh && lake exe ExportTable && python3 -m pytest -v tests/test_lean_conformance.py && bash scripts/kernel_replay.sh cert-out
```

## Measured before/after results (60-second 1080p24 task, 2 revisions)

Measured by `python3 scripts/benchmark_pipeline.py --duration 60 --output-dir benchmarks` on one identical synthetic task: 1920x1080, 24 fps, 60 s, 48 kHz narration, 3 script iterations (initial draft, acronym-pause fix, word-pronunciation fix).

| Metric | Baseline (video-first) | Audio-first locked | Reduction |
| --- | ---: | ---: | ---: |
| Wall-clock time (s) | 88.51 | 46.65 | 47.3% |
| CPU time (s) | 551.93 | 187.37 | 66.1% |
| Encoded video frames | 8640 | 2880 | 66.7% |
| Video output bytes written | 210526119 | 70175480 | 66.7% |
| Full video render + QA passes | 3 | 1 | 66.7% |

Environment: 2026-12-28T19:15:00Z, Python 3.13.5, ffmpeg version 7.1.6-0+deb13u1, 8 CPUs, Linux x86_64.

- **Baseline (video-first loop):** every iteration renders a 1080p master and a 720p preview and runs a QA pass (loudness measurement plus a full visual decode), so 3 full render + QA passes.
- **Audio-first locked pipeline:** every iteration runs `lint-script` and `check-audio` on audio only; after `verify-render-unlock` exits 0, it renders one 1080p master, one 720p preview, and one final QA pass.
- **Directly measured:** wall-clock time, CPU time, encoded frames, output bytes, and pass counts. Cloud spend, model tokens, and human review time were not measured, and no such figures are estimated.
- **Scaling:** with N revisions there are N + 1 iterations; the video-first loop runs N + 1 full passes and the audio-first pipeline runs 1, removing N / (N + 1) of the full passes (66.7% for 2 revisions).
- Wall-clock and CPU results depend on hardware and encoder settings; re-run the benchmark on your own machine to reproduce them.

Full report: [`benchmarks/MEASURED_RESULTS.md`](benchmarks/MEASURED_RESULTS.md).

## Why audio-first cuts render and review loops without losing output quality

- Pronunciation, acronym pauses, loudness, true peak, clipping, pacing, and dropped words are all properties of the script and the audio. They can be checked before rendering.
- Each failed audio check costs one audio-only regeneration instead of a full 1080p render, a preview encode, and a visual review.
- The final render uses the same encoder settings and the same locked narration, so the delivered picture and sound are not traded away; only repeated renders of unlocked narration are removed.
- The SHA-256 lock ties the render to the exact script and audio that passed, so a later edit to either one locks the render again.

## Adapt it to any media project

- Set `--target-seconds` to your spot length and `--wpm` to your narrator's pace.
- Change loudness targets per delivery spec, for example `--target-lufs -23 --lufs-tolerance 0.5` for EBU R128 broadcast delivery.
- Extend `pronunciation_map.json` with brand names, people, places, and domain acronyms.
- Add `--transcript` for a speech-recognition transcript diff.
- Lock each scene or episode separately for films and podcasts.

See [`examples/playbook_guide.md`](examples/playbook_guide.md) and [`skill/SKILL.md`](skill/SKILL.md).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite runs 63 tests: the original 32 tests covering script linting, acronym and pause warnings, audio thresholds (LUFS, true peak, clipping, duration, acronym silence gaps, transcript diff), lock-file generation and determinism, tamper detection, real FFmpeg audio measurement, CLI exit codes, and a 3-second benchmark smoke test, plus 31 tests for the four-gate pre-flight checker covering the passing sealed manifest, deterministic sealing and reports, manifest integrity, Gate 1 script, pronunciation, transcript, and lock tampering, Gate 2 still checks and hashes, Gate 3 splice, re-render, batching, and export rules, Gate 4 overlay, clean-room, and owner sign-off rules, gate blocking order, and CLI exit codes. CI runs the suite on ubuntu-24.04 with Python 3.10 and 3.12, plus the citation check.

## References

Loudness measurement and targets follow ITU-R BS.1770 and EBU R128, measured with the FFmpeg `ebur128` filter; transcript checks follow the use of speech recognition such as Whisper. Full entries are in [`references.bib`](references.bib).

## Citation

If you use this playbook, gate, or benchmark, please cite [`CITATION.cff`](CITATION.cff) (GitHub shows a **Cite this repository** button generated from that file) or use:

```bibtex
@software{frohman2026audiofirst,
  author  = {Frohman, Benjamin Stanley},
  title   = {{4-Gate Anti-Loop Media Pipeline: Audio-First Locking, Stills Before Motion, Batched Surgical Splices, and Deterministic Overlays with Clean-Room Final QA (GBS Playbook 22)}},
  year    = {2026},
  version = {1.2.0},
  license = {Apache-2.0},
  url     = {https://github.com/BenFrohman/audio-first-media-pipeline},
  note    = {ORCID: 0009-0006-7068-3718}
}
```

Zenodo DOI: [10.5281/zenodo.25743791](https://doi.org/10.5281/zenodo.25743791)

## Author

Benjamin Stanley Frohman, sole author. ORCID: [0009-0006-7068-3718](https://orcid.org/0009-0006-7068-3718). See [AUTHORS.md](AUTHORS.md).

## License

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE).
