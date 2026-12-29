#!/usr/bin/env python3
"""Truth Gate checks for Semantics.lean and truth-gate.lock.json.

Fails on: sorry/admit/native_decide or a custom axiom in any tracked Lean file;
paper_claim referencing or aliasing formal_claim; a correspondence proved by
Iff.rfl or rfl; a missing quote or source sha256; a changed source document;
or a locked statement whose hash differs from truth-gate.lock.json.

Author: Benjamin Stanley Frohman
License: Apache-2.0
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
PUBLIC = [
    "FourGate.no_render_before_audio_lock",
    "FourGate.unlock_refused_without_audio_lock",
    "FourGate.stills_before_motion",
    "FourGate.motion_refused_without_stills",
    "FourGate.at_most_one_splice_pass",
    "FourGate.at_most_one_review_pass",
    "FourGate.second_splice_refused",
    "FourGate.fixes_needed_exactly_one_splice",
    "FourGate.gate3_complete_exactly_one_splice",
    "FourGate.overlays_after_gate3",
    "FourGate.signoff_after_overlays",
    "FourGate.signoff_after_preflight",
    "FourGate.signoff_is_terminal",
    "FourGate.later_gate_needs_earlier",
    "FourGate.happy_path_completes",
    "Semantics.formal_claim_holds",
    "Semantics.intended_correspondence",
    "Semantics.paper_claim_holds",
]


def strip_comments(text: str) -> str:
    # Line comments go first: a quoted playbook line such as "+/- 1.0" contains "-/"
    # and "LUFS +/-" contains "/-", which must not be read as block-comment delimiters.
    text = re.sub(r"--.*", "", text)
    return re.sub(r"/-.*?-/", "", text, flags=re.S)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def def_block(text: str, name: str) -> str:
    m = re.search(rf"^def {name} : Prop :=.*?(?=\n(?:--|/--|theorem |def |end |\Z))", text, flags=re.S | re.M)
    if not m:
        raise SystemExit(f"FAIL: cannot find def {name} in Semantics.lean")
    return m.group(0).strip()


def lean_files() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "*.lean"], cwd=ROOT, capture_output=True, text=True, check=True)
    files = [ROOT / p for p in out.stdout.split()]
    if not files:
        files = [p for p in ROOT.rglob("*.lean") if ".lake" not in p.parts]
    return sorted(files)


def scan_sources() -> list[str]:
    errs = []
    for f in lean_files():
        code = strip_comments(f.read_text(encoding="utf-8"))
        for pat, label in ((r"\bsorry\b", "sorry"), (r"\badmit\b", "admit"),
                           (r"\bnative_decide\b", "native_decide"), (r"\bsorryAx\b", "sorryAx"),
                           (r"^\s*(?:private\s+)?axiom\s+", "axiom declaration"),
                           (r"\bimplemented_by\b", "implemented_by"), (r"\bextern\b", "extern")):
            if re.search(pat, code, flags=re.M):
                errs.append(f"{f.relative_to(ROOT)}: forbidden token {label}")
    return errs


def check_semantics() -> list[str]:
    errs = []
    sem = ROOT / "Semantics.lean"
    if not sem.exists():
        return ["missing Semantics.lean"]
    text = sem.read_text(encoding="utf-8")
    code = strip_comments(text)
    formal = def_block(code, "formal_claim")
    paper = def_block(code, "paper_claim")
    if re.search(r"\bformal_claim\b", paper):
        errs.append("paper_claim references or aliases formal_claim")
    if re.search(r"\bformal_claim_holds\b", paper):
        errs.append("paper_claim references formal_claim_holds")
    m = re.search(r"theorem intended_correspondence\s*:\s*formal_claim\s*↔\s*paper_claim\s*:=(.*?)(?=\n/--|\ntheorem |\nend )",
                  code, flags=re.S)
    if not m:
        errs.append("missing theorem intended_correspondence : formal_claim ↔ paper_claim")
    else:
        body = m.group(1)
        if re.search(r"Iff\.rfl", body) or re.fullmatch(r"\s*(?:by\s+)?rfl\s*", body):
            errs.append("intended_correspondence is proved by Iff.rfl or rfl")
        if "constructor" not in body:
            errs.append("intended_correspondence does not prove both directions explicitly")
    # Quotes and source hashes.
    for src in ("README.md", "skill/SKILL.md"):
        h = sha256_bytes((ROOT / src).read_bytes())
        if f"`{src}`, sha256 `{h}`" not in text:
            errs.append(f"Semantics.lean does not record the current sha256 of {src} ({h})")
    quotes = 0
    lines = text.split("\n")
    cur = None
    for line in lines:
        mm = re.match(r"-- (README\.md|skill/SKILL\.md):(\d+)$", line.strip())
        if mm:
            cur = (mm.group(1), int(mm.group(2)))
            continue
        if cur and line.startswith("-- > "):
            src_lines = (ROOT / cur[0]).read_text(encoding="utf-8").split("\n")
            if line[5:] != src_lines[cur[1] - 1]:
                errs.append(f"quote of {cur[0]}:{cur[1]} is not verbatim")
            quotes += 1
            cur = None
    if quotes < 4:
        errs.append(f"only {quotes} verbatim quotes found in Semantics.lean")
    lock_path = ROOT / "truth-gate.lock.json"
    if not lock_path.exists():
        errs.append("missing truth-gate.lock.json")
        return errs
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if lock.get("formal_claim_sha256") != sha256_bytes(formal.encode()):
        errs.append("formal_claim differs from truth-gate.lock.json")
    if lock.get("paper_claim_sha256") != sha256_bytes(paper.encode()):
        errs.append("paper_claim differs from truth-gate.lock.json")
    for src, key in (("README.md", "readme_sha256"), ("skill/SKILL.md", "skill_sha256")):
        if lock.get(key) != sha256_bytes((ROOT / src).read_bytes()):
            errs.append(f"{src} differs from the sha256 locked in truth-gate.lock.json")
    tc = (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip()
    if lock.get("toolchain") != tc:
        errs.append("lean-toolchain differs from truth-gate.lock.json")
    if sorted(lock.get("public_theorems", [])) != sorted(PUBLIC):
        errs.append("public theorem list differs from truth-gate.lock.json")
    return errs


def check_axioms(log: Path) -> list[str]:
    errs = []
    text = log.read_text(encoding="utf-8")
    seen = set()
    for line in text.splitlines():
        m = re.match(r"'([^']+)' (depends on axioms: \[(.*)\]|does not depend on any axioms)", line.strip())
        if not m:
            if "error" in line.lower():
                errs.append(f"axiom log error: {line}")
            continue
        seen.add(m.group(1))
        axs = [a.strip() for a in (m.group(3) or "").split(",") if a.strip()]
        bad = [a for a in axs if a not in ALLOWED]
        if bad:
            errs.append(f"{m.group(1)} depends on nonstandard axioms {bad}")
    missing = [t for t in PUBLIC if t not in seen]
    if missing:
        errs.append(f"axiom log is missing theorems: {missing}")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--axiom-log")
    ap.add_argument("--print-hashes", action="store_true")
    args = ap.parse_args()
    if args.print_hashes:
        code = strip_comments((ROOT / "Semantics.lean").read_text(encoding="utf-8"))
        print("formal_claim_sha256", sha256_bytes(def_block(code, "formal_claim").encode()))
        print("paper_claim_sha256", sha256_bytes(def_block(code, "paper_claim").encode()))
        return 0
    errs = scan_sources() + check_semantics()
    if args.axiom_log:
        errs += check_axioms(Path(args.axiom_log))
    for e in errs:
        print("FAIL:", e)
    if errs:
        return 1
    print(f"Truth Gate checks passed ({len(lean_files())} Lean files scanned, {len(PUBLIC)} public theorems listed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
