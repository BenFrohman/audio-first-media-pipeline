# Four-Gate Anti-Loop Media Pipeline Architecture

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: Apache-2.0
Repository: https://github.com/BenFrohman/audio-first-media-pipeline
Version: 1.1.0 (unifies GBS Playbook 22, the Audio-First Media Pipeline, with three downstream gates)

## Why four gates

The Audio-First Media Pipeline (GBS Playbook 22) removes repeated full video renders caused by narration defects. Narrated generative-media projects have three more places where the same kind of loop appears: animating shots whose keyframe stills were never checked, re-rendering the whole timeline once per defect found in review, and regenerating clips because text, captions, or branding came out wrong inside the generated picture.

The 4-Gate Anti-Loop Media Pipeline extends the audio-first rule to the whole production: **every expensive step starts only after the cheaper artifact it depends on is locked and verified, and every lock is tied to SHA-256 hashes so a later edit re-locks the downstream steps.**

## The four interlocking gates

| Gate | Name | Locks or checks | Artifact recorded |
| --- | --- | --- | --- |
| 1 | Stage 0 Audio-First Gate | Script lock, phoneme/acronym pronunciation lock, Whisper transcript check, mix at -14.0 LUFS +/- 1.0 LU with true peak <= -1.5 dBFS and zero clipped samples, before any video render | `audio_lock.json` with SHA-256 of script, audio (or recorded metrics), and pronunciation map, plus an integrity digest |
| 2 | Stills-Before-Motion Gate | Face, hands, framing, and composition verified on every locked keyframe still before any clip is animated | Stills manifest: each still's SHA-256 and four check results, plus `stills_manifest_sha256` over the list |
| 3 | Single Batched Surgical-Splice Fix Pass | All defects from one review pass are batched into exactly one surgical splice pass; zero full re-renders; exactly one final 1080p master and one 720p preview export | Defect list with batch and fix status, export SHA-256 values |
| 4 | Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate | Text, captions, and branding applied as deterministic post-production overlays, never baked into generative video retries; local clean-room pre-flight recorded for every participating bot; one independent final owner sign-off | Overlay SHA-256 values, per-bot pre-flight results, owner sign-off record |

## Gate ordering

```text
script + pronunciation map
        |
        v
[Gate 1] Stage 0 Audio-First Gate -------- audio_lock.json (SHA-256)
        |  narration locked
        v
[Gate 2] Stills-Before-Motion Gate ------- stills manifest (SHA-256 per still)
        |  keyframes locked, then animate clips
        v
[Gate 3] Single Batched Surgical-Splice -- one review, one splice pass,
        |  Fix Pass                        one 1080p master + one 720p preview
        v
[Gate 4] Deterministic Overlays + -------- overlays, per-bot clean-room
           Clean-Room Pre-Flight /         pre-flight, independent owner sign-off
           Independent Final QA
```

A gate opens only when every earlier gate is verified. `scripts/four_gate_preflight.py` reports a later gate whose own checks pass but whose predecessor is locked as `verified-but-blocked`, and it reports `gates_verified` (the number of gates verified consecutively from Gate 1) and `next_gate`.

## How the gates interlock

- **Gate 1 feeds Gate 2.** Keyframe stills are planned against the locked narration timing, so a still is never animated to narration that may still change.
- **Gate 2 feeds Gate 3.** Animating only from verified stills removes the most common picture defects (faces, hands, framing, composition) before motion exists, so the single review in Gate 3 sees fewer defects.
- **Gate 3 feeds Gate 4.** The splice pass produces exactly one 1080p master and one 720p preview; overlays are applied to that master deterministically.
- **Gate 4 closes the loop without reopening it.** Because text, captions, and branding live in overlays, a caption or branding fix is an overlay change, not a generative retry. If a fix changes the script or audio, the Gate 1 hashes no longer match and the pipeline re-locks from Gate 1.

## Manifest and checker

`examples/four_gate/four_gate_manifest.json` is a sealed example manifest (`four-gate-manifest/1.0`). Artifact paths are relative to the manifest directory. The checker verifies:

1. the manifest schema and `manifest_sha256` integrity digest over the canonical manifest body;
2. Gate 1 through the existing `verify-render-unlock` logic of `scripts/audio_first_gate.py`, plus the recorded pronunciation map hash, the recorded transcript diff, the transcript hash, loudness, true peak, and clipping;
3. Gate 2 still hashes, the four check results per still, and the stills-manifest digest;
4. Gate 3 review, splice, and full re-render counts, defect batching and fix status, and exactly one `master_1080p` and one `preview_720p` export with matching hashes;
5. Gate 4 overlay kinds, deterministic application, no baked-in overlays, overlay hashes, clean-room pre-flight per bot, and the independent owner sign-off.

```bash
python3 scripts/four_gate_preflight.py seal  --manifest examples/four_gate/four_gate_manifest.json
python3 scripts/four_gate_preflight.py check --manifest examples/four_gate/four_gate_manifest.json
```

Exit codes: 0 = all four gates verified, 1 = at least one gate locked, 2 = usage or input error.

The example stills, exports, and overlays are small text fixtures that stand in for image and video bytes; the checker hashes file bytes, so the same checks apply to real PNG, MP4, and subtitle files.

## Measured scope

The only measured performance numbers in this repository are the 60-second 1080p24 benchmark in [`benchmarks/measured_results.json`](../benchmarks/measured_results.json), which compares the video-first loop with the audio-first locked pipeline (Gate 1):

| Metric | Video-first | Audio-first locked | Reduction |
| --- | ---: | ---: | ---: |
| Wall-clock time (s) | 88.51 | 46.65 | 47.3% |
| CPU time (s) | 551.93 | 187.37 | 66.1% |
| Encoded video frames | 8,640 | 2,880 | 66.7% |
| Video output bytes | 210,526,119 | 70,175,480 | 66.7% |
| Full render + QA passes | 3 | 1 | 66.7% |

Gates 2-4 are specified and checked structurally by the pre-flight checker. No separate timing, cloud usage, token, or dollar measurement for Gates 2-4 is claimed, and no cloud token or dollar delta is fabricated or extrapolated.

## Multi-agent lane separation

Each participating bot stays in its strongest lane: narration and audio locking, still and motion generation, splice and export, overlay and packaging, and independent verification. Gate 4 records a local clean-room pre-flight for every lane, and the final owner sign-off is independent of the lanes that produced the media.

30-second showcase clip: cross-link reserved for the companion showcase clip.

## Technical paper

The technical paper describing the pipeline is in [`paper/main.pdf`](../paper/main.pdf) (source [`paper/main.tex`](../paper/main.tex), bibliography [`paper/references.bib`](../paper/references.bib)).
