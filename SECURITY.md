# Security Policy

## Scope

This repository provides a standard-library Python command-line gate (`scripts/audio_first_gate.py`), a clean-room benchmark harness (`scripts/benchmark_pipeline.py`), and a drop-in Grok Bot skill for the Audio-First Media Pipeline. The tools read local files and run local FFmpeg processes. They make no network requests and need no tokens, API keys, or credentials.

## Reporting a Vulnerability

If you find a security issue, such as a way to unlock a render with a mismatched or edited `audio_lock.json`, unsafe handling of file paths, or command injection through media file names:

1. Open a private security advisory on GitHub at [BenFrohman/audio-first-media-pipeline/security/advisories](https://github.com/BenFrohman/audio-first-media-pipeline/security/advisories).
2. Include the affected script, the commit SHA, reproduction steps, and the observed versus expected output.

## Security Notes

- FFmpeg is invoked with argument lists, never through a shell.
- `audio_lock.json` stores SHA-256 hashes of the locked script and audio plus an integrity digest over the lock body, so edits to the script, the audio, or the lock file are detected by `verify-render-unlock`.
- No secrets are stored in this repository.
- All commits on `main` are signed by Benjamin Stanley Frohman.
