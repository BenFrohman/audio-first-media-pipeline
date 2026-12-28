# Audio-First Media Pipeline: Grok Bot User Playbook

This guide shows how to add the Audio-First Media Pipeline to any narrated media workflow: product commercials, launch films, explainers, documentaries, short films, podcasts with video, and social clips.

## 1. Install

```bash
git clone https://github.com/BenFrohman/audio-first-media-pipeline.git
cd audio-first-media-pipeline
python3 -m unittest discover -s tests -v
```

Requirements: Python 3.10+ (standard library only) and, for real audio files, FFmpeg (`ffmpeg` and `ffprobe`) on PATH. Offline dry runs with `--metrics-json` do not need FFmpeg.

## 2. Give your Grok Bot the skill

Copy `skill/SKILL.md` into your bot's skills (or paste its contents into the bot's instructions). The skill tells the bot to hold every full video render until the audio lock is verified.

A short instruction you can paste:

> Use the Audio-First Media Pipeline. Lock the script and pronunciation map first. Generate narration audio only and run the audio gate until audio_lock.json records locked: true. Run verify-render-unlock, and start one full video render plus one final visual QA pass only when it exits 0.

## 3. Prepare your project files

| File | What it holds |
| --- | --- |
| `script.txt` | The narration script |
| `pronunciation_map.json` | Term to spoken form, for acronyms, product names, and technical words |
| `narration.wav` | The generated or recorded narration audio |
| `transcript.txt` | Optional transcript of the narration (for example from Whisper) |

Start from the examples: `examples/sample_script.txt` is a generic 60-second product launch commercial, and `examples/pronunciation_map.json` maps USB-C, UCIe, LAN, and API.

## 4. Run the three stages

```bash
# Stage 1: script and pronunciation lock
python3 scripts/audio_first_gate.py lint-script script.txt --pronunciation-map pronunciation_map.json --target-seconds 60

# Stage 2: fast audio-only gate (repeat with audio-only fixes until it passes)
python3 scripts/audio_first_gate.py check-audio --script script.txt --audio narration.wav \
  --pronunciation-map pronunciation_map.json --target-seconds 60 --out audio_lock.json

# Stage 3: verify the lock before the single full render and final visual QA
python3 scripts/audio_first_gate.py verify-render-unlock --lock audio_lock.json --script script.txt --audio narration.wav
```

## 5. Adapt it to your project

- **Target length:** set `--target-seconds` to your spot length (6, 15, 30, 60, or longer).
- **Pacing:** set `--wpm` to your narrator's pace (default 150 words per minute).
- **Loudness target:** streaming defaults are -14.0 LUFS +/- 1.0 LU and true peak <= -1.5 dBFS. For broadcast delivery, set `--target-lufs -23` with `--lufs-tolerance 0.5` to follow EBU R128, or your platform's published target.
- **Pronunciation:** extend the pronunciation map with brand names, names of people and places, and domain acronyms.
- **Transcript check:** add `--transcript` with a speech-recognition transcript to catch dropped or changed words; `--max-wer` sets the allowed word error rate (default 0.05).
- **Podcasts:** use Stages 1 and 2 alone to lock each episode's narration before mixing and mastering.
- **Films and multi-scene work:** lock each scene's dialogue or narration separately, then render the cut once.

## 6. Measure your own before/after

```bash
python3 scripts/benchmark_pipeline.py --duration 60 --output-dir benchmarks
```

The benchmark runs a video-first loop and the audio-first pipeline on the same synthetic 1080p24 task with two revisions and records wall-clock time, CPU time, encoded frames, output bytes, and full render plus QA passes. See `benchmarks/MEASURED_RESULTS.md`.

## 7. Why audio-first

Narration defects (pronunciation, acronym pauses, loudness, clipping, pacing) are audible and measurable before any picture is rendered. Locking them in audio-only passes means the full video render and visual QA happen once, on narration that already passed its checks, instead of once per revision.
