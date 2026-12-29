#!/usr/bin/env bash
# Truth Gate: build, scan, lock check, and #print axioms on every public theorem.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
lake build
python3 scripts/verify_truth_gate.py
log="$(mktemp)"
trap 'rm -f "$log" AuditAxioms.lean' EXIT
{
  echo "import Semantics"
  python3 - <<'PY'
import json
for t in json.load(open("truth-gate.lock.json"))["public_theorems"]:
    print(f"#print axioms {t}")
PY
} > AuditAxioms.lean
lake env lean AuditAxioms.lean > "$log" 2>&1 || { cat "$log"; exit 1; }
cat "$log"
python3 scripts/verify_truth_gate.py --axiom-log "$log"
