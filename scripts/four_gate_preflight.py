#!/usr/bin/env python3
"""four_gate_preflight.py - deterministic pre-flight checker for the 4-Gate Anti-Loop Media Pipeline.

Gates (each gate opens only when every earlier gate is verified):
  Gate 1  Stage 0 Audio-First Gate: locked script, pronunciation map, Whisper transcript
          check, -14.0 LUFS +/- 1.0 LU and true peak <= -1.5 dBFS mix, SHA-256 audio lock.
  Gate 2  Stills-Before-Motion Gate: face, hands, framing, and composition verified on
          locked keyframe stills recorded in a SHA-256 stills manifest.
  Gate 3  Single Batched Surgical-Splice Fix Pass: all defects from one review pass are
          batched into one surgical splice pass; exactly one 1080p master and one 720p
          preview export; zero full re-renders.
  Gate 4  Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate:
          text, captions, and branding applied as deterministic post-production overlays
          (never baked into generative video), local clean-room pre-flight recorded for
          every participating bot, and one independent final owner sign-off.

Subcommands:
  check   verify a four-gate manifest and every artifact it references (exit 0 = all gates
          verified, 1 = at least one gate locked, 2 = usage or input error)
  seal    fill artifact SHA-256 values, the stills-manifest digest, and the manifest digest

Standard library only. Reads local files; no network, no tokens.

Author: Benjamin Stanley Frohman
License: Apache-2.0
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_first_gate as afg  # noqa: E402  (reuse the verified Stage 0 lock verifier)

MANIFEST_SCHEMA = "four-gate-manifest/1.0"
TOOL_VERSION = "1.1.0"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

GATE_NAMES = {
    "gate1": "Gate 1 - Stage 0 Audio-First Gate",
    "gate2": "Gate 2 - Stills-Before-Motion Gate",
    "gate3": "Gate 3 - Single Batched Surgical-Splice Fix Pass",
    "gate4": "Gate 4 - Deterministic Overlays + Clean-Room Pre-Flight / Independent Final QA Gate",
}
GATE_ORDER = ["gate1", "gate2", "gate3", "gate4"]

STILL_CHECKS = ("face", "hands", "framing", "composition")
REQUIRED_EXPORTS = ("master_1080p", "preview_720p")
OVERLAY_KINDS = ("text", "caption", "branding")
OVERLAY_METHOD = "deterministic-post-production"
SIGNOFF_RESULT = "signed-off"


class PreflightError(Exception):
    """Input or usage error (exit code 2)."""


# --------------------------------------------------------------------------- helpers

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(data) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def digest_of(data) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def load_json(path: str):
    if not os.path.isfile(path):
        raise PreflightError("file not found: %s" % path)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise PreflightError("cannot read JSON %s: %s" % (path, exc))


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(canonical_json(data))


def is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def stills_manifest_digest(stills) -> str:
    """Digest over the ordered stills list (ids, files, hashes, and check results)."""
    return digest_of(stills)


def manifest_digest(manifest: dict) -> str:
    body = copy.deepcopy(manifest)
    body.pop("manifest_sha256", None)
    return digest_of(body)


class GateReport:
    def __init__(self, key: str):
        self.key = key
        self.name = GATE_NAMES[key]
        self.findings: list[str] = []
        self.details: dict = {}

    def fail(self, msg: str) -> None:
        self.findings.append(msg)

    @property
    def passed(self) -> bool:
        return not self.findings

    def as_dict(self, blocked_by: str | None) -> dict:
        status = "verified" if self.passed else "locked"
        if blocked_by and self.passed:
            status = "verified-but-blocked"
        return {
            "gate": self.key,
            "name": self.name,
            "status": status,
            "blocked_by": blocked_by,
            "findings": list(self.findings),
            "details": self.details,
        }


def check_artifact(rep: GateReport, base: str, entry, label: str):
    """Verify that an artifact entry {file, sha256} exists and matches its recorded hash."""
    if not isinstance(entry, dict):
        rep.fail("%s: artifact entry must be an object with file and sha256" % label)
        return None
    rel = entry.get("file")
    if not isinstance(rel, str) or not rel:
        rep.fail("%s: missing file path" % label)
        return None
    if os.path.isabs(rel):
        rep.fail("%s: file path must be relative to the manifest directory" % label)
        return None
    path = os.path.normpath(os.path.join(base, rel))
    if not os.path.isfile(path):
        rep.fail("%s: file not found: %s" % (label, rel))
        return None
    recorded = entry.get("sha256")
    if not is_sha256(recorded):
        rep.fail("%s: missing or malformed SHA-256 for %s" % (label, rel))
        return path
    actual = sha256_file(path)
    if actual != recorded:
        rep.fail("%s: SHA-256 mismatch for %s (recorded %s, current %s)" % (label, rel, recorded[:12], actual[:12]))
    return path


# --------------------------------------------------------------------------- gates

def check_gate1(g, base: str) -> GateReport:
    rep = GateReport("gate1")
    if not isinstance(g, dict):
        rep.fail("gate1 section missing")
        return rep
    for flag, label in (("script_locked", "script lock"),
                        ("pronunciation_locked", "phoneme/acronym pronunciation lock"),
                        ("transcript_checked", "Whisper transcript check")):
        if g.get(flag) is not True:
            rep.fail("%s not recorded (gate1.%s must be true)" % (label, flag))

    lock_rel = g.get("audio_lock")
    if not isinstance(lock_rel, str) or not lock_rel:
        rep.fail("gate1.audio_lock path missing")
        return rep
    lock_path = os.path.normpath(os.path.join(base, lock_rel))
    if not os.path.isfile(lock_path):
        rep.fail("audio lock not found: %s" % lock_rel)
        return rep
    try:
        lock = load_json(lock_path)
    except PreflightError as exc:
        rep.fail(str(exc))
        return rep
    if not isinstance(lock, dict):
        rep.fail("audio lock is not a JSON object")
        return rep

    script_rel = g.get("script")
    if not isinstance(script_rel, str) or not script_rel:
        rep.fail("gate1.script path missing")
        return rep
    script_path = os.path.normpath(os.path.join(base, script_rel))
    audio_rel = g.get("audio")
    metrics_rel = g.get("metrics_json")
    audio_path = os.path.normpath(os.path.join(base, audio_rel)) if isinstance(audio_rel, str) and audio_rel else None
    metrics_path = os.path.normpath(os.path.join(base, metrics_rel)) if isinstance(metrics_rel, str) and metrics_rel else None
    verdict = afg.verify_render_unlock(lock_path, script_path, audio_path, metrics_path)
    for reason in verdict.get("reasons", []):
        rep.fail("audio lock: %s" % reason)

    # Pronunciation map must be part of the lock and unchanged.
    pm = lock.get("pronunciation_map")
    if not isinstance(pm, dict) or not is_sha256(pm.get("sha256")):
        rep.fail("audio lock records no pronunciation map hash; lock the pronunciation map with check-audio --pronunciation-map")
    else:
        pm_rel = g.get("pronunciation_map")
        if isinstance(pm_rel, str) and pm_rel:
            pm_path = os.path.normpath(os.path.join(base, pm_rel))
            if not os.path.isfile(pm_path):
                rep.fail("pronunciation map not found: %s" % pm_rel)
            elif sha256_file(pm_path) != pm["sha256"]:
                rep.fail("pronunciation map SHA-256 mismatch: the pronunciation map changed after the audio lock")
        lint = lock.get("script_lint") or {}
        if lint.get("acronyms_unmapped"):
            rep.fail("unmapped acronyms in locked script: %s" % ", ".join(lint["acronyms_unmapped"]))

    # Whisper transcript check must be recorded inside the lock and must have passed.
    td = lock.get("transcript_diff")
    if not isinstance(td, dict):
        rep.fail("audio lock records no transcript diff; re-run check-audio with --transcript")
    else:
        wer = td.get("word_error_rate")
        max_wer = (lock.get("thresholds") or {}).get("max_word_error_rate", afg.DEFAULTS["max_word_error_rate"])
        if not isinstance(wer, (int, float)) or wer > max_wer + 1e-9:
            rep.fail("transcript word error rate %r exceeds %.2f" % (wer, max_wer))
        rep.details["transcript_word_error_rate"] = wer
    tr_rel = g.get("transcript")
    if isinstance(tr_rel, str) and tr_rel:
        tr_path = os.path.normpath(os.path.join(base, tr_rel))
        if not os.path.isfile(tr_path):
            rep.fail("transcript not found: %s" % tr_rel)
        else:
            recorded = g.get("transcript_sha256")
            if not is_sha256(recorded):
                rep.fail("gate1.transcript_sha256 missing or malformed")
            elif sha256_file(tr_path) != recorded:
                rep.fail("transcript SHA-256 mismatch: the transcript changed after the audio lock")

    # Loudness and true peak of the locked mix.
    metrics = lock.get("metrics") or {}
    th = lock.get("thresholds") or {}
    target = th.get("target_lufs", afg.DEFAULTS["target_lufs"])
    tol = th.get("lufs_tolerance", afg.DEFAULTS["lufs_tolerance"])
    max_tp = th.get("max_true_peak_dbfs", afg.DEFAULTS["max_true_peak_dbfs"])
    lufs = metrics.get("integrated_lufs")
    tp = metrics.get("true_peak_dbfs")
    if not isinstance(lufs, (int, float)) or not (target - tol - 1e-9 <= lufs <= target + tol + 1e-9):
        rep.fail("integrated loudness %r LUFS outside %.1f +/- %.1f LU" % (lufs, target, tol))
    if not isinstance(tp, (int, float)) or tp > max_tp + 1e-9:
        rep.fail("true peak %r dBFS above %.1f dBFS" % (tp, max_tp))
    if metrics.get("clipped_samples", 0) not in (0,):
        rep.fail("clipped samples recorded: %r" % metrics.get("clipped_samples"))
    for chk in lock.get("audio_checks") or []:
        if isinstance(chk, dict) and chk.get("passed") is not True:
            rep.fail("audio lock check failed: %s" % chk.get("check"))
    rep.details.update({
        "integrated_lufs": lufs,
        "true_peak_dbfs": tp,
        "audio_lock_sha256": lock.get("lock_sha256"),
        "locked_script_sha256": (lock.get("script") or {}).get("sha256"),
        "locked_audio_sha256": (lock.get("audio") or {}).get("sha256"),
    })
    return rep


def check_gate2(g, base: str) -> GateReport:
    rep = GateReport("gate2")
    if not isinstance(g, dict):
        rep.fail("gate2 section missing")
        return rep
    stills = g.get("stills")
    if not isinstance(stills, list) or not stills:
        rep.fail("gate2.stills must list at least one locked keyframe still")
        return rep
    ids = set()
    for i, s in enumerate(stills):
        label = "still %d" % (i + 1)
        if not isinstance(s, dict):
            rep.fail("%s: entry must be an object" % label)
            continue
        sid = s.get("id")
        if not isinstance(sid, str) or not sid:
            rep.fail("%s: missing id" % label)
        elif sid in ids:
            rep.fail("%s: duplicate id %s" % (label, sid))
        else:
            ids.add(sid)
            label = "still %s" % sid
        check_artifact(rep, base, s, label)
        checks = s.get("checks")
        if not isinstance(checks, dict):
            rep.fail("%s: missing checks (face, hands, framing, composition)" % label)
            continue
        for c in STILL_CHECKS:
            if checks.get(c) != "verified":
                rep.fail("%s: %s not verified (recorded %r)" % (label, c, checks.get(c)))
    recorded = g.get("stills_manifest_sha256")
    computed = stills_manifest_digest(stills)
    if not is_sha256(recorded):
        rep.fail("gate2.stills_manifest_sha256 missing or malformed")
    elif recorded != computed:
        rep.fail("stills manifest digest mismatch: the stills list changed after it was locked")
    rep.details.update({"still_count": len(stills), "stills_manifest_sha256": computed})
    return rep


def check_gate3(g, base: str) -> GateReport:
    rep = GateReport("gate3")
    if not isinstance(g, dict):
        rep.fail("gate3 section missing")
        return rep
    if g.get("review_passes") != 1:
        rep.fail("review_passes must be exactly 1 (recorded %r); collect every defect in one review pass" % g.get("review_passes"))
    if g.get("splice_passes") != 1:
        rep.fail("splice_passes must be exactly 1 (recorded %r); batch all defects into one surgical splice pass" % g.get("splice_passes"))
    if g.get("full_rerender_passes") != 0:
        rep.fail("full_rerender_passes must be 0 (recorded %r); surgical splices replace full re-renders" % g.get("full_rerender_passes"))
    defects = g.get("defects")
    if not isinstance(defects, list):
        rep.fail("gate3.defects must be a list (empty when the review found no defect)")
    else:
        for i, d in enumerate(defects):
            if not isinstance(d, dict) or not d.get("id"):
                rep.fail("defect %d: missing id" % (i + 1))
                continue
            if d.get("batched_into_splice_pass") != 1:
                rep.fail("defect %s: not batched into the single splice pass" % d.get("id"))
            if d.get("status") != "fixed":
                rep.fail("defect %s: status %r is not fixed" % (d.get("id"), d.get("status")))
    exports = g.get("exports")
    if not isinstance(exports, list):
        rep.fail("gate3.exports must list exactly one master_1080p and one preview_720p")
    else:
        kinds = [e.get("kind") if isinstance(e, dict) else None for e in exports]
        for k in REQUIRED_EXPORTS:
            n = kinds.count(k)
            if n != 1:
                rep.fail("exports must contain exactly one %s (found %d)" % (k, n))
        for k in kinds:
            if k not in REQUIRED_EXPORTS:
                rep.fail("unexpected export kind %r; only master_1080p and preview_720p are emitted" % k)
        for e in exports:
            kind = e.get("kind") if isinstance(e, dict) else "?"
            check_artifact(rep, base, e, "export %s" % kind)
    rep.details.update({
        "defect_count": len(defects) if isinstance(defects, list) else None,
        "review_passes": g.get("review_passes"),
        "splice_passes": g.get("splice_passes"),
        "full_rerender_passes": g.get("full_rerender_passes"),
    })
    return rep


def check_gate4(g, base: str) -> GateReport:
    rep = GateReport("gate4")
    if not isinstance(g, dict):
        rep.fail("gate4 section missing")
        return rep
    overlays = g.get("overlays")
    if not isinstance(overlays, list):
        rep.fail("gate4.overlays must be a list (empty when the project has no overlays)")
    else:
        for i, o in enumerate(overlays):
            label = "overlay %d" % (i + 1)
            if not isinstance(o, dict):
                rep.fail("%s: entry must be an object" % label)
                continue
            if o.get("id"):
                label = "overlay %s" % o["id"]
            if o.get("kind") not in OVERLAY_KINDS:
                rep.fail("%s: kind %r must be one of %s" % (label, o.get("kind"), ", ".join(OVERLAY_KINDS)))
            if o.get("applied_as") != OVERLAY_METHOD:
                rep.fail("%s: applied_as %r; overlays must be applied as %s" % (label, o.get("applied_as"), OVERLAY_METHOD))
            if o.get("baked_into_generative_video") is not False:
                rep.fail("%s: baked_into_generative_video must be false; never bake text into generative retries" % label)
            check_artifact(rep, base, o, label)
    bots = g.get("bot_preflight")
    if not isinstance(bots, list) or not bots:
        rep.fail("gate4.bot_preflight must record a local clean-room pre-flight for every participating bot")
    else:
        seen = set()
        for i, b in enumerate(bots):
            if not isinstance(b, dict) or not isinstance(b.get("bot"), str) or not b.get("bot"):
                rep.fail("bot_preflight %d: missing bot lane name" % (i + 1))
                continue
            if b["bot"] in seen:
                rep.fail("bot_preflight: duplicate lane %s" % b["bot"])
            seen.add(b["bot"])
            if b.get("clean_room") is not True:
                rep.fail("bot_preflight %s: clean_room must be true" % b["bot"])
            if b.get("result") != "verified":
                rep.fail("bot_preflight %s: result %r is not verified" % (b["bot"], b.get("result")))
    signoff = g.get("owner_signoff")
    if not isinstance(signoff, dict):
        rep.fail("gate4.owner_signoff missing: one independent final owner sign-off is required")
    else:
        if signoff.get("independent") is not True:
            rep.fail("owner_signoff.independent must be true")
        if signoff.get("recorded") is not True:
            rep.fail("owner_signoff.recorded must be true")
        if signoff.get("result") != SIGNOFF_RESULT:
            rep.fail("owner_signoff.result must be %r (recorded %r)" % (SIGNOFF_RESULT, signoff.get("result")))
    rep.details.update({
        "overlay_count": len(overlays) if isinstance(overlays, list) else None,
        "bot_preflight_count": len(bots) if isinstance(bots, list) else None,
    })
    return rep


GATE_FUNCS = {"gate1": check_gate1, "gate2": check_gate2, "gate3": check_gate3, "gate4": check_gate4}


# --------------------------------------------------------------------------- driver

def run_preflight(manifest_path: str, root: str | None = None) -> dict:
    manifest = load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise PreflightError("manifest is not a JSON object")
    base = os.path.abspath(root) if root else os.path.dirname(os.path.abspath(manifest_path))
    top: list[str] = []
    if manifest.get("schema") != MANIFEST_SCHEMA:
        top.append("manifest schema is %r, expected %s" % (manifest.get("schema"), MANIFEST_SCHEMA))
    recorded = manifest.get("manifest_sha256")
    computed = manifest_digest(manifest)
    if not is_sha256(recorded):
        top.append("manifest_sha256 missing or malformed; run the seal subcommand")
    elif recorded != computed:
        top.append("manifest integrity digest mismatch: the manifest was edited after it was sealed")
    gates = manifest.get("gates")
    if not isinstance(gates, dict):
        top.append("manifest.gates missing")
        gates = {}

    reports = []
    blocked_by = None
    first_locked = None
    for key in GATE_ORDER:
        rep = GATE_FUNCS[key](gates.get(key), base)
        reports.append(rep.as_dict(blocked_by))
        if blocked_by is None and not rep.passed:
            blocked_by = key
            first_locked = key
    all_verified = not top and all(r["status"] == "verified" for r in reports)
    # The furthest gate that may proceed: the gate after the last consecutively verified gate.
    open_through = 0
    for r in reports:
        if r["status"] == "verified":
            open_through += 1
        else:
            break
    return {
        "schema": "four-gate-preflight-report/1.0",
        "tool_version": TOOL_VERSION,
        "manifest": os.path.basename(manifest_path),
        "manifest_sha256": computed,
        "manifest_findings": top,
        "gates": reports,
        "gates_verified": open_through,
        "next_gate": GATE_ORDER[open_through] if open_through < 4 else None,
        "first_locked_gate": first_locked,
        "all_gates_verified": all_verified,
    }


def seal_manifest(manifest_path: str, root: str | None, out_path: str | None) -> dict:
    manifest = load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise PreflightError("manifest is not a JSON object")
    base = os.path.abspath(root) if root else os.path.dirname(os.path.abspath(manifest_path))

    def fill(entry):
        if isinstance(entry, dict) and isinstance(entry.get("file"), str) and not os.path.isabs(entry["file"]):
            p = os.path.normpath(os.path.join(base, entry["file"]))
            if os.path.isfile(p):
                entry["sha256"] = sha256_file(p)

    manifest["schema"] = MANIFEST_SCHEMA
    gates = manifest.setdefault("gates", {})
    g1 = gates.get("gate1")
    if isinstance(g1, dict) and isinstance(g1.get("transcript"), str):
        p = os.path.normpath(os.path.join(base, g1["transcript"]))
        if os.path.isfile(p):
            g1["transcript_sha256"] = sha256_file(p)
    g2 = gates.get("gate2")
    if isinstance(g2, dict) and isinstance(g2.get("stills"), list):
        for s in g2["stills"]:
            fill(s)
        g2["stills_manifest_sha256"] = stills_manifest_digest(g2["stills"])
    g3 = gates.get("gate3")
    if isinstance(g3, dict) and isinstance(g3.get("exports"), list):
        for e in g3["exports"]:
            fill(e)
    g4 = gates.get("gate4")
    if isinstance(g4, dict) and isinstance(g4.get("overlays"), list):
        for o in g4["overlays"]:
            fill(o)
    manifest.pop("manifest_sha256", None)
    manifest["manifest_sha256"] = manifest_digest(manifest)
    write_json(out_path or manifest_path, manifest)
    return manifest


def print_report(report: dict) -> None:
    print("4-Gate Anti-Loop Media Pipeline pre-flight: %s" % report["manifest"])
    for f in report["manifest_findings"]:
        print("  [LOCKED] manifest: %s" % f)
    for r in report["gates"]:
        tag = {"verified": "PASS", "verified-but-blocked": "BLOCKED"}.get(r["status"], "LOCKED")
        extra = ""
        if r["status"] == "verified-but-blocked":
            extra = " (checks pass, but %s is locked)" % r["blocked_by"]
        print("  [%s] %s%s" % (tag, r["name"], extra))
        for f in r["findings"]:
            print("      - %s" % f)
    print("  gates verified in order: %d/4" % report["gates_verified"])
    print("FOUR-GATE PREFLIGHT: %s" % ("PASS" if report["all_gates_verified"] else "LOCKED"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="verify a four-gate manifest")
    c.add_argument("--manifest", required=True)
    c.add_argument("--root", help="base directory for artifact paths (default: manifest directory)")
    c.add_argument("--json", action="store_true", help="print the machine-readable report")
    c.add_argument("--report-out", help="write the machine-readable report to this path")
    s = sub.add_parser("seal", help="fill SHA-256 values and seal the manifest digest")
    s.add_argument("--manifest", required=True)
    s.add_argument("--root", help="base directory for artifact paths (default: manifest directory)")
    s.add_argument("--out", help="output path (default: overwrite the manifest)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "seal":
            m = seal_manifest(args.manifest, args.root, args.out)
            print("sealed %s manifest_sha256=%s" % (args.out or args.manifest, m["manifest_sha256"]))
            return EXIT_OK
        report = run_preflight(args.manifest, args.root)
        if args.report_out:
            write_json(args.report_out, report)
        if args.json:
            sys.stdout.write(canonical_json(report))
        else:
            print_report(report)
        return EXIT_OK if report["all_gates_verified"] else EXIT_FAIL
    except PreflightError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
