#!/usr/bin/env bash
# Replay every Lean source module, one module at a time, with the stock leanchecker
# shipped with the pinned toolchain, then fail unless every source module was replayed.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
out="${1:-cert-out}"
mkdir -p "$out"
VER="$(sed 's/.*://' lean-toolchain | tr -d '[:space:]')"
LEANBIN="$(dirname "$(elan which lean)")"
if [ ! -x "$LEANBIN/leanchecker" ]; then
  echo "FAIL: the pinned toolchain $VER does not ship leanchecker" | tee "$out/lean4checker-stock.txt"
  exit 1
fi
{
  echo "checker: stock leanchecker shipped with $VER ($("$LEANBIN/leanchecker" --help 2>&1 | head -n 1))"
  echo "lean: $(lean --version)"
} | tee "$out/lean4checker-stock.txt"
python3 - <<'PY' > "$out/source-modules.txt"
import pathlib
mods = []
for p in pathlib.Path(".").rglob("*.lean"):
    if any(part.startswith(".") for part in p.parts) or p.name == "lakefile.lean":
        continue
    if p.name == "AuditAxioms.lean":
        continue
    mods.append(".".join(p.with_suffix("").parts))
print("\n".join(sorted(mods)))
PY
while read -r m; do
  [ -n "$m" ] || continue
  lake build "$m" > /dev/null
  echo "=== stock replay $m ===" | tee -a "$out/lean4checker-stock.txt"
  lake env leanchecker -v "$m" 2>&1 | tee -a "$out/lean4checker-stock.txt"
done < "$out/source-modules.txt"
python3 - "$out" <<'PY' | tee "$out/replay-coverage.txt"
import sys
out = sys.argv[1]
src = [l.strip() for l in open(f"{out}/source-modules.txt") if l.strip()]
log = open(f"{out}/lean4checker-stock.txt").read().splitlines()
replayed = {l.split("=== stock replay ")[1].split(" ===")[0] for l in log if l.startswith("=== stock replay ")}
missing = [m for m in src if m not in replayed]
print(f"source modules: {len(src)}")
print(f"replayed modules: {len(replayed & set(src))}")
for m in src:
    print(("replayed: " if m in replayed else "MISSING: ") + m)
if missing or not src:
    print("FAIL: coverage guard: not every source module was replayed")
    sys.exit(1)
if any("error" in l.lower() for l in log):
    print("FAIL: replay log contains an error")
    sys.exit(1)
print("coverage guard: every source module was replayed")
PY
