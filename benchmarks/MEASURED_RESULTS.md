# Measured Results: Video-First Loop vs Audio-First Locked Pipeline

Clean-room before/after benchmark produced by `scripts/benchmark_pipeline.py`. Every number below was measured directly on the machine described under Environment; nothing is estimated or extrapolated.

## Task

- Synthetic 1920x1080 video, 24 fps, 60 s duration, 48000 Hz mono narration track
- 3 script iterations: iteration_1_initial_draft; iteration_2_acronym_pause_fix; iteration_3_word_pronunciation_fix
- Baseline (video-first loop): narration synthesis + 1080p master + 720p preview + QA pass (loudness measurement and full visual decode) on every iteration
- Audio-first locked pipeline: narration synthesis + lint-script + check-audio on every iteration, then verify-render-unlock, then one 1080p master + 720p preview + final QA pass
- Encoder settings: libx264 preset medium, CRF 20 (master) / CRF 23 (preview), AAC audio

## Results

| Metric | Baseline (video-first) | Audio-first locked | Reduction |
| --- | ---: | ---: | ---: |
| Wall-clock time (s) | 88.51 | 46.65 | 47.3% |
| CPU time (s) | 551.93 | 187.37 | 66.1% |
| Encoded video frames | 8640 | 2880 | 66.7% |
| Video output bytes written | 210526119 | 70175480 | 66.7% |
| Full video render + QA passes | 3 | 1 | 66.7% |

Machine-readable copy: [measured_results.json](measured_results.json).

## Audio gate outcomes per iteration (audio-first pipeline)

| Iteration | Script | lint-script exit | check-audio exit | locked |
| --- | --- | ---: | ---: | --- |
| iteration_1_initial_draft | `sample_script_draft_v1.txt` | 0 | 0 | true |
| iteration_2_acronym_pause_fix | `sample_script_draft_v2.txt` | 0 | 0 | true |
| iteration_3_word_pronunciation_fix | `sample_script.txt` | 0 | 0 | true |

Final verify-render-unlock: exit 0, render unlocked.

## Scaling with the number of revisions

With N script or pronunciation revisions there are N + 1 iterations. The video-first loop runs N + 1 full render + QA passes; the audio-first pipeline runs 1. The share of full review passes removed is N / (N + 1): 50% for 1 revision, 66.7% for 2 revisions, 75% for 3 revisions.

## What is and is not measured

- Measured directly: wall-clock seconds, CPU seconds (benchmark process plus child processes), encoded video frames (counted with ffprobe), video output bytes written, and full render + QA pass counts.
- Not measured: cloud spend, model tokens, or human review time. No such figures are estimated here. Wall-clock and CPU numbers depend on the hardware, encoder settings, and duration, so re-run the benchmark on your own machine; frame, byte, and pass counts follow from the workflow structure.
- The narration is a deterministic synthetic signal, and the QA pass is the machine side of review (loudness measurement plus a full decode of every frame).

## Environment

- Timestamp (UTC): 2026-12-28T19:15:00Z
- Python: 3.13.5
- FFmpeg: ffmpeg version 7.1.6-0+deb13u1 Copyright (c) 2000-2026 the FFmpeg developers
- CPU count: 8
- Platform: Linux-6.12.115+-x86_64-with-glibc2.41

## Reproduce

```bash
python3 scripts/benchmark_pipeline.py --duration 60 --output-dir benchmarks
```
