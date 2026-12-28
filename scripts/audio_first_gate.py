#!/usr/bin/env python3
"""audio_first_gate.py - Audio-First Media Pipeline gate (Python 3 standard library only).

Three-stage pipeline for narrated video, film, commercial, and podcast work:

  Stage 1  lint-script            script and pronunciation lock: pacing / spoken-duration
                                  budget, unmapped ALL-CAPS or mixed-case acronyms, and
                                  risky punctuation pauses such as "A-B, C".
  Stage 2  check-audio            fast audio-only gate: integrated loudness -14.0 LUFS
                                  +/- 1.0 LU, true peak <= -1.5 dBFS, zero clipped samples,
                                  duration window, silence gaps around acronyms, and an
                                  optional transcript diff against the locked script.
                                  Writes a deterministic audio_lock.json with SHA-256
                                  checksums of the locked script and the audio track.
  Stage 3  verify-render-unlock   allows a full video render only when audio_lock.json
                                  exists, records locked = true, and still matches the
                                  current script and audio SHA-256 hashes.

Real audio files are measured with ffmpeg / ffprobe (ebur128 with true peak, astats,
silencedetect). For deterministic offline and CI runs, pass --metrics-json with
pre-recorded measurements instead of an audio file.

Exit codes: 0 = pass / render unlocked, 1 = gate failed / render locked, 2 = usage or input error.

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: Apache-2.0
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

TOOL_VERSION = "1.0.0"
LOCK_SCHEMA = "audio-first-lock/1.0"
SCRIPT_LOCK_SCHEMA = "audio-first-script-lock/1.0"

DEFAULTS = {
    "target_lufs": -14.0,
    "lufs_tolerance": 1.0,
    "max_true_peak_dbfs": -1.5,
    "max_clipped_samples": 0,
    "words_per_minute": 150.0,
    "duration_tolerance_ratio": 0.15,
    "min_acronym_gap_seconds": 0.04,
    "max_acronym_gap_seconds": 0.60,
    "max_word_error_rate": 0.05,
    "silence_noise_db": -40.0,
    "silence_min_seconds": 0.03,
}

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2


class GateError(Exception):
    """Input or tooling error (exit code 2)."""


# --------------------------------------------------------------------------- helpers

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise GateError("cannot read %s: %s" % (path, exc.strerror))


def load_json(path: str):
    try:
        return json.loads(read_text(path))
    except ValueError as exc:
        raise GateError("invalid JSON in %s: %s" % (path, exc))


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(canonical_json(data))


def canonical_json(data) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def load_pronunciation_map(path):
    if not path:
        return {}
    data = load_json(path)
    if isinstance(data, dict) and isinstance(data.get("pronunciations"), dict):
        data = data["pronunciations"]
    if not isinstance(data, dict):
        raise GateError("pronunciation map must be a JSON object of term -> spoken form")
    out = {}
    for k, v in data.items():
        if not isinstance(v, str):
            raise GateError("pronunciation for %r must be a string" % k)
        out[str(k)] = v
    return out


def which(name: str):
    return shutil.which(name)


def run(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return proc.returncode, proc.stdout, proc.stderr


# --------------------------------------------------------------------------- Stage 1

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-'][A-Za-z0-9]+)*")
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")
# "A-B, C" style: a hyphenated term directly followed by a comma and the next item.
RISKY_PAUSE_RE = re.compile(r"\b([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\s*,\s*([A-Za-z0-9][A-Za-z0-9-]*)")


def is_acronym_like(token: str) -> bool:
    letters = [c for c in token if c.isalpha()]
    if len(letters) < 2:
        return False
    upper = sum(1 for c in letters if c.isupper())
    if upper == len(letters):
        return True  # ALL-CAPS, e.g. LAN, API, USB-C
    # Mixed case with several capitals, e.g. UCIe, PCIe, NVMe is not flagged (only 2? NVMe has NV)
    return upper >= 2 and upper < len(letters) and not token.istitle()


def script_words(text: str):
    return WORD_RE.findall(text)


def lint_script(text: str, pron_map: dict, target_seconds=None, wpm=None, tolerance_ratio=None):
    wpm = DEFAULTS["words_per_minute"] if wpm is None else float(wpm)
    tolerance_ratio = DEFAULTS["duration_tolerance_ratio"] if tolerance_ratio is None else float(tolerance_ratio)
    words = script_words(text)
    word_count = len(words)
    est_seconds = round(word_count / wpm * 60.0, 2) if wpm > 0 else None

    errors = []
    warnings = []

    mapped_terms = sorted(pron_map.keys(), key=len, reverse=True)
    acronyms = {}
    for m in TOKEN_RE.finditer(text):
        tok = m.group(0)
        if is_acronym_like(tok):
            acronyms[tok] = acronyms.get(tok, 0) + 1

    unmapped = []
    mapped = []
    lower_map = {k.lower(): k for k in pron_map}
    for tok in sorted(acronyms):
        if tok in pron_map:
            mapped.append(tok)
        elif tok.lower() in lower_map:
            warnings.append({
                "code": "acronym_case_mismatch",
                "term": tok,
                "message": "acronym %s matches pronunciation entry %s only by case; align the spelling"
                           % (tok, lower_map[tok.lower()]),
            })
            mapped.append(tok)
        else:
            unmapped.append(tok)
            errors.append({
                "code": "unmapped_acronym",
                "term": tok,
                "count": acronyms[tok],
                "message": "acronym %s has no pronunciation map entry; add its spoken form before locking" % tok,
            })

    risky = []
    for m in RISKY_PAUSE_RE.finditer(text):
        snippet = m.group(0)
        risky.append(snippet)
        warnings.append({
            "code": "risky_punctuation_pause",
            "term": m.group(1),
            "message": "risky punctuation pause %r: a comma right after a hyphenated term can make "
                       "text-to-speech insert an uneven pause; rephrase or add a pronunciation hint" % snippet,
        })

    budget = None
    if target_seconds is not None:
        target_seconds = float(target_seconds)
        low = target_seconds * (1.0 - tolerance_ratio)
        high = target_seconds * (1.0 + tolerance_ratio)
        within = est_seconds is not None and low - 1e-9 <= est_seconds <= high + 1e-9
        budget = {
            "target_seconds": target_seconds,
            "tolerance_ratio": tolerance_ratio,
            "window_seconds": [round(low, 2), round(high, 2)],
            "estimated_spoken_seconds": est_seconds,
            "within_budget": within,
        }
        if not within:
            errors.append({
                "code": "duration_budget",
                "message": "estimated spoken duration %.2fs is outside the budget window %.2f-%.2fs"
                           % (est_seconds, low, high),
            })

    spoken = text
    for term in mapped_terms:
        spoken = re.sub(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", pron_map[term], spoken)

    return {
        "schema": SCRIPT_LOCK_SCHEMA,
        "tool_version": TOOL_VERSION,
        "word_count": word_count,
        "words_per_minute": wpm,
        "estimated_spoken_seconds": est_seconds,
        "duration_budget": budget,
        "acronyms_found": sorted(acronyms),
        "acronyms_mapped": mapped,
        "acronyms_unmapped": unmapped,
        "risky_punctuation_pauses": risky,
        "spoken_form": spoken,
        "errors": errors,
        "warnings": warnings,
        "passed": not errors,
    }


# --------------------------------------------------------------------------- Stage 2

def probe_duration(path: str) -> float:
    if not which("ffprobe"):
        raise GateError("ffprobe not found; install FFmpeg or pass --metrics-json")
    rc, out, err = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", path])
    try:
        return float(out.strip())
    except ValueError:
        raise GateError("ffprobe could not read duration of %s: %s" % (path, err.strip()[-300:]))


def measure_audio_ffmpeg(path: str, noise_db: float, min_silence: float) -> dict:
    if not which("ffmpeg"):
        raise GateError("ffmpeg not found; install FFmpeg or pass --metrics-json")
    if not os.path.isfile(path):
        raise GateError("audio file not found: %s" % path)
    rc, _, err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                      "-af", "ebur128=peak=true", "-f", "null", "-"])
    if rc != 0:
        raise GateError("ffmpeg ebur128 failed on %s: %s" % (path, err.strip()[-300:]))
    summary = err[err.rfind("Summary:"):] if "Summary:" in err else err
    m_i = re.search(r"Integrated loudness:\s*I:\s*(-?inf|-?[\d.]+)\s*LUFS", summary)
    m_p = re.search(r"True peak:\s*Peak:\s*(-?inf|\+?-?[\d.]+)\s*dBFS", summary)
    if not m_i or not m_p:
        raise GateError("could not parse ebur128 summary for %s" % path)
    integrated = float(m_i.group(1))
    true_peak = float(m_p.group(1))

    rc, _, err2 = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                       "-af", "astats=metadata=0", "-f", "null", "-"])
    if rc != 0:
        raise GateError("ffmpeg astats failed on %s: %s" % (path, err2.strip()[-300:]))
    overall = err2[err2.rfind("Overall"):] if "Overall" in err2 else err2
    m_peak = re.search(r"Peak level dB:\s*(-?inf|-?[\d.]+)", overall)
    m_cnt = re.search(r"Peak count:\s*([\d.]+)", overall)
    clipped = 0
    sample_peak = None
    if m_peak:
        sample_peak = float(m_peak.group(1))
        if sample_peak >= -0.01 and m_cnt:
            clipped = int(round(float(m_cnt.group(1))))

    rc, _, err3 = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
                       "silencedetect=noise=%sdB:d=%s" % (noise_db, min_silence), "-f", "null", "-"])
    silences = []
    start = None
    for line in err3.splitlines():
        ms = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        me = re.search(r"silence_end:\s*(-?[\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
        if ms:
            start = float(ms.group(1))
        if me:
            end = float(me.group(1))
            dur = float(me.group(2))
            silences.append({"start": round(end - dur, 3), "end": round(end, 3), "duration": round(dur, 3)})
            start = None
    duration = probe_duration(path)
    if start is not None:  # silence running to end of file
        silences.append({"start": round(start, 3), "end": round(duration, 3),
                         "duration": round(duration - start, 3)})
    return {
        "source": "ffmpeg",
        "integrated_lufs": integrated,
        "true_peak_dbfs": true_peak,
        "sample_peak_dbfs": sample_peak,
        "clipped_samples": clipped,
        "duration_seconds": round(duration, 3),
        "silences": silences,
    }


def load_metrics_json(path: str) -> dict:
    data = load_json(path)
    if not isinstance(data, dict):
        raise GateError("metrics JSON must be an object")
    for key in ("integrated_lufs", "true_peak_dbfs", "clipped_samples", "duration_seconds"):
        if key not in data:
            raise GateError("metrics JSON missing required key %r" % key)
    silences = data.get("silences", [])
    if not isinstance(silences, list):
        raise GateError("metrics JSON 'silences' must be a list")
    norm = []
    for s in silences:
        st = float(s["start"])
        en = float(s["end"])
        norm.append({"start": st, "end": en, "duration": round(float(s.get("duration", en - st)), 3)})
    return {
        "source": "metrics-json",
        "integrated_lufs": float(data["integrated_lufs"]),
        "true_peak_dbfs": float(data["true_peak_dbfs"]),
        "sample_peak_dbfs": data.get("sample_peak_dbfs"),
        "clipped_samples": int(data["clipped_samples"]),
        "duration_seconds": float(data["duration_seconds"]),
        "silences": norm,
        "acronym_positions": data.get("acronym_positions"),
        "transcript": data.get("transcript"),
    }


def acronym_occurrences(text: str, pron_map: dict):
    """Return list of (char_index, term) for acronym-like tokens and mapped terms."""
    occ = []
    terms = set(t for t in pron_map)
    for m in TOKEN_RE.finditer(text):
        tok = m.group(0)
        if is_acronym_like(tok) or tok in terms:
            occ.append((m.start(), tok))
    return occ


def estimate_acronym_positions(text: str, pron_map: dict, duration: float):
    """Estimate each acronym occurrence time by its character offset within the script."""
    n = max(len(text), 1)
    return [{"term": tok, "time": round(duration * idx / n, 3), "method": "character-offset estimate"}
            for idx, tok in acronym_occurrences(text, pron_map)]


def normalize_words(text: str):
    text = text.lower().replace("\u2019", "'")
    text = re.sub(r"[^a-z0-9'\s-]", " ", text)
    text = text.replace("-", " ")
    return [w.strip("'") for w in text.split() if w.strip("'")]


def word_error_rate(reference: str, hypothesis: str):
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    # Levenshtein distance on word lists.
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    dist = prev[-1] if ref or hyp else 0
    wer = dist / len(ref) if ref else (0.0 if not hyp else 1.0)
    ratio = difflib.SequenceMatcher(a=ref, b=hyp, autojunk=False).ratio()
    return {"reference_words": len(ref), "hypothesis_words": len(hyp), "edit_distance": dist,
            "word_error_rate": round(wer, 4), "similarity_ratio": round(ratio, 4)}


def check_audio(script_text: str, metrics: dict, pron_map: dict, transcript=None,
                target_seconds=None, thresholds=None, acronym_positions=None):
    th = dict(DEFAULTS)
    if thresholds:
        th.update({k: v for k, v in thresholds.items() if v is not None})
    checks = []

    def add(name, value, expected, ok, detail=""):
        checks.append({"check": name, "value": value, "expected": expected, "passed": bool(ok), "detail": detail})

    lufs = metrics["integrated_lufs"]
    lo = th["target_lufs"] - th["lufs_tolerance"]
    hi = th["target_lufs"] + th["lufs_tolerance"]
    add("integrated_loudness_lufs", lufs, "%.1f +/- %.1f LUFS" % (th["target_lufs"], th["lufs_tolerance"]),
        lo - 1e-9 <= lufs <= hi + 1e-9)

    tp = metrics["true_peak_dbfs"]
    add("true_peak_dbfs", tp, "<= %.1f dBFS" % th["max_true_peak_dbfs"], tp <= th["max_true_peak_dbfs"] + 1e-9)

    clip = metrics["clipped_samples"]
    add("clipped_samples", clip, "<= %d" % th["max_clipped_samples"], clip <= th["max_clipped_samples"])

    dur = metrics["duration_seconds"]
    if target_seconds is None:
        est = len(script_words(script_text)) / th["words_per_minute"] * 60.0
        target_seconds = est
        basis = "script estimate at %.0f wpm" % th["words_per_minute"]
    else:
        basis = "explicit target"
    low = target_seconds * (1.0 - th["duration_tolerance_ratio"])
    high = target_seconds * (1.0 + th["duration_tolerance_ratio"])
    add("duration_seconds", round(dur, 3), "%.2f-%.2f s (%s, target %.2f s)" % (low, high, basis, target_seconds),
        low - 1e-9 <= dur <= high + 1e-9)

    # Silence gaps around acronyms.
    positions = acronym_positions if acronym_positions is not None else metrics.get("acronym_positions")
    if positions is None:
        positions = estimate_acronym_positions(script_text, pron_map, dur)
        pos_method = "character-offset estimate"
    else:
        positions = [{"term": p["term"], "time": float(p["time"]), "method": p.get("method", "provided")}
                     for p in positions]
        pos_method = "provided positions"
    silences = metrics.get("silences", [])
    internal = [s for s in silences if s["start"] > 0.05 and s["end"] < dur - 0.05]
    gap_findings = []
    gap_ok = True
    for p in positions:
        t = p["time"]
        # nearest internal silence whose boundary is within 1.0 s of the estimated acronym time
        near = None
        for s in internal:
            d = min(abs(s["start"] - t), abs(s["end"] - t))
            if s["start"] - 1.0 <= t <= s["end"] + 1.0:
                if near is None or d < near[0]:
                    near = (d, s)
        if near is None:
            gap_findings.append({"term": p["term"], "time": t, "gap_seconds": 0.0, "status": "no adjacent silence"})
            continue
        g = near[1]["duration"]
        if g > th["max_acronym_gap_seconds"] + 1e-9:
            status = "gap too long"
            gap_ok = False
        elif g < th["min_acronym_gap_seconds"] - 1e-9:
            status = "gap too short (letters may run together)"
            gap_ok = False
        else:
            status = "ok"
        gap_findings.append({"term": p["term"], "time": t, "gap_seconds": g,
                             "silence": [near[1]["start"], near[1]["end"]], "status": status})
    add("silence_gaps_around_acronyms", len([g for g in gap_findings if g["status"] != "ok"
                                             and g["status"] != "no adjacent silence"]),
        "each adjacent gap %.2f-%.2f s" % (th["min_acronym_gap_seconds"], th["max_acronym_gap_seconds"]),
        gap_ok, pos_method)

    transcript_result = None
    if transcript is not None:
        transcript_result = word_error_rate(script_text, transcript)
        add("transcript_word_error_rate", transcript_result["word_error_rate"],
            "<= %.2f" % th["max_word_error_rate"],
            transcript_result["word_error_rate"] <= th["max_word_error_rate"] + 1e-9,
            "normalized word-level diff of transcript against locked script")

    return {
        "checks": checks,
        "acronym_gap_findings": gap_findings,
        "transcript_diff": transcript_result,
        "thresholds": {k: th[k] for k in sorted(DEFAULTS)},
        "passed": all(c["passed"] for c in checks),
    }


def build_lock(script_path, audio_path, metrics_path, script_lint, audio_result, metrics, pron_map_path):
    locked = bool(audio_result["passed"]) and bool(script_lint["passed"])
    lock = {
        "schema": LOCK_SCHEMA,
        "tool_version": TOOL_VERSION,
        "locked": locked,
        "script": {"file": os.path.basename(script_path), "sha256": sha256_file(script_path)},
        "audio": None,
        "metrics_source": metrics["source"],
        "metrics": {
            "integrated_lufs": metrics["integrated_lufs"],
            "true_peak_dbfs": metrics["true_peak_dbfs"],
            "clipped_samples": metrics["clipped_samples"],
            "duration_seconds": metrics["duration_seconds"],
            "silences": metrics.get("silences", []),
        },
        "script_lint": {
            "passed": script_lint["passed"],
            "word_count": script_lint["word_count"],
            "estimated_spoken_seconds": script_lint["estimated_spoken_seconds"],
            "acronyms_unmapped": script_lint["acronyms_unmapped"],
            "warnings": len(script_lint["warnings"]),
        },
        "audio_checks": audio_result["checks"],
        "acronym_gap_findings": audio_result["acronym_gap_findings"],
        "transcript_diff": audio_result["transcript_diff"],
        "thresholds": audio_result["thresholds"],
        "pronunciation_map": None,
    }
    if audio_path:
        lock["audio"] = {"file": os.path.basename(audio_path), "sha256": sha256_file(audio_path), "kind": "audio-file"}
    elif metrics_path:
        lock["audio"] = {"file": os.path.basename(metrics_path), "sha256": sha256_file(metrics_path),
                         "kind": "metrics-json"}
    if pron_map_path:
        lock["pronunciation_map"] = {"file": os.path.basename(pron_map_path), "sha256": sha256_file(pron_map_path)}
    # Integrity digest over the canonical lock body (detects edits to the lock file itself).
    body = canonical_json(lock)
    lock["lock_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return lock


def verify_lock_integrity(lock: dict) -> bool:
    if "lock_sha256" not in lock:
        return False
    body = dict(lock)
    digest = body.pop("lock_sha256")
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest() == digest


# --------------------------------------------------------------------------- Stage 3

def verify_render_unlock(lock_path, script_path, audio_path=None, metrics_path=None):
    reasons = []
    if not os.path.isfile(lock_path):
        return {"unlocked": False, "reasons": ["audio_lock file not found: %s" % lock_path]}
    try:
        lock = load_json(lock_path)
    except GateError as exc:
        return {"unlocked": False, "reasons": [str(exc)]}
    if not isinstance(lock, dict) or lock.get("schema") != LOCK_SCHEMA:
        reasons.append("lock file schema is not %s" % LOCK_SCHEMA)
        return {"unlocked": False, "reasons": reasons}
    if not verify_lock_integrity(lock):
        reasons.append("lock file integrity digest mismatch: audio_lock.json was edited after it was written")
    if lock.get("locked") is not True:
        reasons.append("audio lock is not locked (locked = %r); fix the audio gate failures and re-run check-audio"
                       % lock.get("locked"))
    if not os.path.isfile(script_path):
        reasons.append("script file not found: %s" % script_path)
    else:
        cur = sha256_file(script_path)
        if cur != (lock.get("script") or {}).get("sha256"):
            reasons.append("script SHA-256 mismatch: the script changed after the audio lock")
    audio_entry = lock.get("audio") or {}
    if audio_path:
        if not os.path.isfile(audio_path):
            reasons.append("audio file not found: %s" % audio_path)
        elif sha256_file(audio_path) != audio_entry.get("sha256"):
            reasons.append("audio SHA-256 mismatch: the audio track changed after the audio lock")
    elif metrics_path:
        if not os.path.isfile(metrics_path):
            reasons.append("metrics JSON not found: %s" % metrics_path)
        elif sha256_file(metrics_path) != audio_entry.get("sha256"):
            reasons.append("metrics JSON SHA-256 mismatch: the audio measurements changed after the audio lock")
    else:
        reasons.append("provide --audio (or --metrics-json) so the locked audio hash can be verified")
    return {"unlocked": not reasons, "reasons": reasons,
            "locked_script_sha256": (lock.get("script") or {}).get("sha256"),
            "locked_audio_sha256": audio_entry.get("sha256")}


# --------------------------------------------------------------------------- CLI

def print_lint(result, as_json):
    if as_json:
        sys.stdout.write(canonical_json(result))
        return
    print("Stage 1: script and pronunciation lint")
    print("  words: %d, estimated spoken duration: %.2fs at %.0f wpm"
          % (result["word_count"], result["estimated_spoken_seconds"], result["words_per_minute"]))
    if result["duration_budget"]:
        b = result["duration_budget"]
        print("  budget: target %.1fs, window %.2f-%.2fs -> %s"
              % (b["target_seconds"], b["window_seconds"][0], b["window_seconds"][1],
                 "within budget" if b["within_budget"] else "OUTSIDE BUDGET"))
    print("  acronyms found: %s" % (", ".join(result["acronyms_found"]) or "(none)"))
    print("  acronyms mapped: %s" % (", ".join(result["acronyms_mapped"]) or "(none)"))
    for e in result["errors"]:
        print("  [ERROR] %s" % e["message"])
    for w in result["warnings"]:
        print("  [WARN]  %s" % w["message"])
    print("  spoken form: %s" % result["spoken_form"].strip())
    print("STAGE 1 %s" % ("PASS" if result["passed"] else "FAIL"))


def cmd_lint(args) -> int:
    text = read_text(args.script)
    pron = load_pronunciation_map(args.pronunciation_map)
    result = lint_script(text, pron, args.target_seconds, args.wpm, args.tolerance_ratio)
    result["script"] = {"file": os.path.basename(args.script), "sha256": sha256_file(args.script)}
    if args.fail_on_warnings and result["warnings"]:
        result["passed"] = False
    if args.out:
        write_json(args.out, result)
    print_lint(result, args.json)
    return EXIT_OK if result["passed"] else EXIT_FAIL


def cmd_check_audio(args) -> int:
    if not args.audio and not args.metrics_json:
        raise GateError("check-audio needs --audio <file> or --metrics-json <file>")
    script_text = read_text(args.script)
    pron = load_pronunciation_map(args.pronunciation_map)
    # Stage 1 pacing budget is enforced by lint-script; here the target applies to the audio duration.
    lint = lint_script(script_text, pron, None, args.wpm, None)
    if args.metrics_json:
        metrics = load_metrics_json(args.metrics_json)
        if args.audio:
            metrics["audio_file_measured_separately"] = False
    else:
        metrics = measure_audio_ffmpeg(args.audio, args.silence_noise_db, DEFAULTS["silence_min_seconds"])
    transcript = None
    if args.transcript:
        transcript = read_text(args.transcript)
    elif metrics.get("transcript") is not None:
        transcript = metrics["transcript"]
    positions = None
    if args.acronym_positions:
        positions = load_json(args.acronym_positions)
        if isinstance(positions, dict):
            positions = positions.get("acronym_positions", [])
    thresholds = {
        "target_lufs": args.target_lufs,
        "lufs_tolerance": args.lufs_tolerance,
        "max_true_peak_dbfs": args.max_true_peak,
        "words_per_minute": args.wpm,
        "duration_tolerance_ratio": args.duration_tolerance_ratio,
        "max_acronym_gap_seconds": args.max_acronym_gap,
        "max_word_error_rate": args.max_wer,
    }
    audio_result = check_audio(script_text, metrics, pron, transcript, args.target_seconds, thresholds, positions)
    lock = build_lock(args.script, args.audio, args.metrics_json, lint, audio_result, metrics, args.pronunciation_map)
    if args.dry_run and not args.out:
        pass  # dry run: evaluate only, write nothing unless --out is given
    elif args.out:
        write_json(args.out, lock)
    if args.json:
        sys.stdout.write(canonical_json(lock))
    else:
        print("Stage 2: audio-only gate (%s)" % metrics["source"])
        print("  Stage 1 script lint: %s" % ("PASS" if lint["passed"] else "FAIL"))
        for e in lint["errors"]:
            print("    [ERROR] %s" % e["message"])
        for c in audio_result["checks"]:
            print("  [%s] %s: %s (expected %s)%s" % ("PASS" if c["passed"] else "FAIL", c["check"], c["value"],
                                                  c["expected"], (" - " + c["detail"]) if c["detail"] else ""))
        for g in audio_result["acronym_gap_findings"]:
            print("    acronym %-8s at ~%.2fs: %s (gap %.3fs)" % (g["term"], g["time"], g["status"], g["gap_seconds"]))
        if args.out and not (args.dry_run and not args.out):
            print("  wrote %s" % args.out)
        elif args.dry_run:
            print("  dry run: no lock file written")
        print("  locked: %s" % ("true" if lock["locked"] else "false"))
        print("STAGE 2 %s" % ("PASS (audio locked)" if lock["locked"] else "FAIL (audio not locked)"))
    return EXIT_OK if lock["locked"] else EXIT_FAIL


def cmd_verify(args) -> int:
    result = verify_render_unlock(args.lock, args.script, args.audio, args.metrics_json)
    if args.json:
        sys.stdout.write(canonical_json(result))
    else:
        print("Stage 3: render unlock verification")
        for r in result["reasons"]:
            print("  [BLOCKED] %s" % r)
        if result["unlocked"]:
            print("RENDER UNLOCKED: audio_lock.json is locked and matches the current script and audio hashes")
        else:
            print("RENDER LOCKED: full video render must not start yet")
    return EXIT_OK if result["unlocked"] else EXIT_FAIL


def build_parser():
    p = argparse.ArgumentParser(prog="audio_first_gate.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version="audio_first_gate.py " + TOOL_VERSION)
    sub = p.add_subparsers(dest="command")

    a = sub.add_parser("lint-script", help="Stage 1: script and pronunciation lock")
    a.add_argument("script")
    a.add_argument("--pronunciation-map", help="JSON object mapping term -> spoken form")
    a.add_argument("--target-seconds", type=float, help="spoken duration budget in seconds")
    a.add_argument("--wpm", type=float, default=DEFAULTS["words_per_minute"], help="narration pace (default 150)")
    a.add_argument("--tolerance-ratio", type=float, default=DEFAULTS["duration_tolerance_ratio"],
                   help="fractional budget tolerance (default 0.15)")
    a.add_argument("--fail-on-warnings", action="store_true", help="treat warnings as failures")
    a.add_argument("--out", help="write the lint result JSON to this path")
    a.add_argument("--json", action="store_true", help="print JSON instead of text")
    a.set_defaults(func=cmd_lint)

    b = sub.add_parser("check-audio", help="Stage 2: fast audio-only gate; writes audio_lock.json")
    b.add_argument("--script", required=True)
    b.add_argument("--audio", help="narration audio file (measured with ffmpeg/ffprobe)")
    b.add_argument("--metrics-json", help="pre-recorded measurements for offline / CI runs")
    b.add_argument("--pronunciation-map")
    b.add_argument("--transcript", help="transcript text (for example from Whisper) to diff against the script")
    b.add_argument("--acronym-positions", help="JSON list of {term, time} acronym timestamps")
    b.add_argument("--target-seconds", type=float, help="target narration duration (default: script estimate)")
    b.add_argument("--wpm", type=float, default=DEFAULTS["words_per_minute"])
    b.add_argument("--duration-tolerance-ratio", type=float, default=DEFAULTS["duration_tolerance_ratio"])
    b.add_argument("--target-lufs", type=float, default=DEFAULTS["target_lufs"])
    b.add_argument("--lufs-tolerance", type=float, default=DEFAULTS["lufs_tolerance"])
    b.add_argument("--max-true-peak", type=float, default=DEFAULTS["max_true_peak_dbfs"])
    b.add_argument("--max-acronym-gap", type=float, default=DEFAULTS["max_acronym_gap_seconds"])
    b.add_argument("--max-wer", type=float, default=DEFAULTS["max_word_error_rate"])
    b.add_argument("--silence-noise-db", type=float, default=DEFAULTS["silence_noise_db"])
    b.add_argument("--out", help="write audio_lock.json here")
    b.add_argument("--dry-run", action="store_true", help="evaluate without writing a lock file unless --out is set")
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_check_audio)

    c = sub.add_parser("verify-render-unlock", help="Stage 3: allow full video render only if audio is locked")
    c.add_argument("--lock", required=True, help="audio_lock.json written by check-audio")
    c.add_argument("--script", required=True)
    c.add_argument("--audio", help="current narration audio file")
    c.add_argument("--metrics-json", help="current metrics JSON when the lock was made from metrics")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_verify)
    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return args.func(args)
    except GateError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
