#!/usr/bin/env bash
# 30-second offline dry run of the Audio-First Media Pipeline and the 4-Gate Anti-Loop Media Pipeline (no FFmpeg needed).
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "== Stage 1: script and pronunciation lint"
python3 scripts/audio_first_gate.py lint-script examples/sample_script.txt \
  --pronunciation-map examples/pronunciation_map.json --target-seconds 60

echo "== Stage 2: audio-only gate on recorded sample metrics (dry run)"
python3 scripts/audio_first_gate.py check-audio --script examples/sample_script.txt \
  --metrics-json examples/sample_audio_metrics.json --pronunciation-map examples/pronunciation_map.json \
  --target-seconds 60 --dry-run --out "$tmp/audio_lock.json"

echo "== Stage 3: verify render unlock"
python3 scripts/audio_first_gate.py verify-render-unlock --lock "$tmp/audio_lock.json" \
  --script examples/sample_script.txt --metrics-json examples/sample_audio_metrics.json

echo "== Tamper check: an edited script must keep the render locked"
sed 's/this spring/this summer/' examples/sample_script.txt > "$tmp/edited_script.txt"
if python3 scripts/audio_first_gate.py verify-render-unlock --lock "$tmp/audio_lock.json" \
  --script "$tmp/edited_script.txt" --metrics-json examples/sample_audio_metrics.json; then
  echo "tamper check failed: edited script unlocked the render"; exit 1
else
  echo "tamper check OK: edited script keeps the render locked"
fi
echo "== Four-gate pre-flight: all four gates verified on the sealed example manifest"
python3 scripts/four_gate_preflight.py check --manifest examples/four_gate/four_gate_manifest.json

echo "== Four-gate tamper check: a still edited after locking must lock Gate 2"
mkdir -p "$tmp/four_gate"
cp -r examples/four_gate/. "$tmp/four_gate/"
cp examples/sample_script.txt examples/sample_audio_metrics.json examples/pronunciation_map.json "$tmp/"
printf 'edit after locking\n' >> "$tmp/four_gate/stills/kf_02_ports.fixture"
if python3 scripts/four_gate_preflight.py check --manifest "$tmp/four_gate/four_gate_manifest.json"; then
  echo "four-gate tamper check failed: edited still passed the pre-flight"; exit 1
else
  echo "four-gate tamper check OK: edited still locks Gate 2"
fi
echo "DRY RUN COMPLETE"
