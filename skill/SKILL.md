---
name: audio-first-media-pipeline
description: Enforce a three-stage Audio-First Media Pipeline for narrated video, film, commercial, podcast, and creative work. Lock the script and pronunciations, pass a fast audio-only gate, and only then unlock one full video render plus a single final visual QA pass.
---

# Audio-First Media Pipeline

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: Apache-2.0
Source: https://github.com/BenFrohman/audio-first-media-pipeline

## When to use

Use this skill whenever a narrated media project (video, film, commercial, explainer, podcast with video, social clip) would otherwise go through repeated full video renders and visual review passes just to fix narration problems: mispronounced acronyms, awkward pauses, loudness, clipping, or pacing.

Most narration defects can be heard and measured in the audio alone. Rendering and visually reviewing full video before the narration is locked repeats expensive work for problems that an audio-only pass already catches.

## The rule

Do not start a full video render or a visual review loop until `audio_lock.json` records `locked: true` and `verify-render-unlock` exits 0 for the current script and audio.

## Stage 1: Script and pronunciation lock

1. Collect the narration script and a pronunciation map (term to spoken form), for example `examples/pronunciation_map.json`.
2. Run:

   ```bash
   python3 scripts/audio_first_gate.py lint-script script.txt --pronunciation-map pronunciation_map.json --target-seconds 60
   ```

3. Resolve every finding before moving on:
   - unmapped ALL-CAPS or mixed-case acronyms (USB-C, UCIe, LAN, API): add the spoken form to the pronunciation map;
   - risky punctuation pauses such as `USB-C, UCIe`: rephrase so a comma does not sit right after a hyphenated term;
   - spoken-duration budget: adjust word count or pacing so the estimated duration fits the target window.
4. Record the locked script (its SHA-256 is stored later in `audio_lock.json`).

## Stage 2: Fast audio-only gate

1. Generate the narration audio only (text-to-speech or recorded voice). Do not render video.
2. Run the gate on the real audio file:

   ```bash
   python3 scripts/audio_first_gate.py check-audio --script script.txt --audio narration.wav \
     --pronunciation-map pronunciation_map.json --target-seconds 60 --transcript whisper_transcript.txt \
     --out audio_lock.json
   ```

3. The gate checks:
   - integrated loudness -14.0 LUFS +/- 1.0 LU (ITU-R BS.1770 / EBU R128 measurement via FFmpeg `ebur128`);
   - true peak <= -1.5 dBFS;
   - clipped samples = 0;
   - duration inside the target window;
   - silence gaps around acronyms neither too long nor too short;
   - optional transcript diff (for example a Whisper transcript) against the locked script.
4. If any check fails, fix the script, pronunciation map, voice settings, or loudness, regenerate audio only, and re-run Stage 2. Repeat as many times as needed; each retry is audio-only.
5. For offline checks without audio, pass `--metrics-json` with recorded measurements.

## Stage 3: Unlock one full video render and a single final visual QA pass

1. Verify the lock against the current files:

   ```bash
   python3 scripts/audio_first_gate.py verify-render-unlock --lock audio_lock.json --script script.txt --audio narration.wav
   ```

2. Exit 0 means the render is unlocked: `audio_lock.json` exists, records `locked: true`, its integrity digest matches, and the SHA-256 hashes of the current script and audio equal the locked hashes.
3. Any non-zero exit means the render stays locked. Go back to Stage 1 or Stage 2. Never bypass this check.
4. When unlocked, run exactly one full video render (master plus preview if needed) and one final visual QA pass.
5. If the final visual QA finds a picture-only issue, fix the picture. If it finds a narration issue, the script or audio changed, so the lock no longer matches: return to Stage 2 and re-lock before rendering again.

## Reporting

Report the stage reached, each gate result, the `audio_lock.json` SHA-256 values, and the `verify-render-unlock` exit code. Use the words locked, recorded, and verified for gate states.

## Safety

- The gate reads local files and runs local FFmpeg only. It needs no tokens or network access.
- Never publish, upload, or post rendered media without the owner's explicit request.
