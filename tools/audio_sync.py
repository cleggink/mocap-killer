#!/usr/bin/env python3
"""Sync multi-camera clips on the three claps at the top of the take.

Each camera that recorded room audio has the same three claps at a fixed
delay. This tool finds the clap triple in every track that has one, measures
the delay between tracks by cross-correlating the clap window against the whole
other track, and (optionally) writes copies trimmed so the first clap lands on
frame 0 of each file, i.e. a common timeline.

    python3 tools/audio_sync.py --probe media/Triangle/*.mp4
    python3 tools/audio_sync.py --out out/triangle_sync --write-videos \
        --verify --stack media/Triangle/*.mp4

A clip whose audio track is silent (a muted microphone) has no marker to find;
it is reported as `blocked` with the measured peak level and is not given a
trim. Guessing its offset would be worse than saying so.

Outputs under --out:
    sync.json       per-clip trim, clap times, pairwise lags and residuals
    camN.mp4        audible clips trimmed to the first clap (--write-videos)
    aligned_*.mp4   the trimmed clips side by side (--stack)

Exit status: 0 when every audible clip was aligned and every cross-check
agrees, 1 when the measurements disagree, 2 when no clip has the marker.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

ANALYSIS_SR = 48000
HOP = 96                 # 2 ms onset hop
BAND = (1000.0, 8000.0)  # claps are broadband; speech/rumble are not
CLAP_SEARCH_S = 15.0     # "at the beginning of the shot"
GAP_RANGE = (0.15, 0.65)  # plausible gap between hand claps, seconds
GAP_TOL = 0.15            # the two gaps in a triple may differ by this much
SILENT_DBFS = -60.0      # a track quieter than this has no usable marker
LAG_TOL_S = 0.030        # independent estimates must agree this closely
WINDOW_PAD = 0.30        # seconds of clap window added either side


# --------------------------------------------------------------------------
# media
# --------------------------------------------------------------------------

def probe(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
         "-show_format", path],
        check=True, capture_output=True, text=True).stdout
    info = json.loads(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    num, den = video["r_frame_rate"].split("/")
    return {
        "path": path,
        "name": os.path.basename(path),
        "fps": float(num) / float(den),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "nb_frames": int(video.get("nb_frames") or 0),
        "has_audio": audio is not None,
        "audio_start": float(audio.get("start_time") or 0.0) if audio else None,
        "audio_sr": int(audio["sample_rate"]) if audio else None,
        "duration": float(info["format"]["duration"]),
    }


def extract_audio(path: str, dst: str, sr: int = ANALYSIS_SR) -> None:
    # first_pts=0 pads a leading silent gap: a recorder whose AAC stream starts
    # a few ms after its video would otherwise shift every measured time.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", path, "-map", "0:a:0",
         "-af", "aresample=async=1:first_pts=0",
         "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", dst],
        check=True)


def read_wav(path: str) -> tuple[np.ndarray, int]:
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0, sr


def bandpass(x: np.ndarray, sr: int) -> np.ndarray:
    sos = butter(4, BAND, btype="bandpass", fs=sr, output="sos")
    return sosfiltfilt(sos, x)


# --------------------------------------------------------------------------
# clap marker
# --------------------------------------------------------------------------

def transients(y: np.ndarray, sr: int, hop: int = HOP) -> list[dict]:
    """Broadband transients: 20 ms peak loudness against its local median."""
    n = len(y) // hop
    pk = np.abs(y[: n * hop]).reshape(n, hop).max(axis=1)
    dbfs = 20.0 * np.log10(pk + 1e-9)
    half = int(0.5 * sr / hop)
    local = np.array([np.median(dbfs[max(0, i - half): i + half + 1])
                      for i in range(len(dbfs))])
    prom = dbfs - local
    hs = hop / sr
    found = []
    for i in range(1, len(prom) - 1):
        if prom[i] < 6.0 or prom[i] < prom[i - 1] or prom[i] < prom[i + 1]:
            continue
        found.append({"t": i * hs, "dbfs": float(dbfs[i]),
                      "prom": float(prom[i])})
    # keep the loudest of any cluster inside 60 ms
    found.sort(key=lambda d: -d["prom"])
    kept: list[dict] = []
    for d in found:
        if all(abs(d["t"] - k["t"]) > 0.06 for k in kept):
            kept.append(d)
    return sorted(kept, key=lambda d: d["t"])


def find_triple(cands: list[dict], limit_s: float) -> dict | None:
    """Best three claps: equal-ish gaps, loud, early in the clip.

    The signature of the marker is not one loud event but a run of three, so
    the score rewards loudness of all three and penalises uneven spacing.
    """
    cands = [c for c in cands if c["t"] <= limit_s]
    best, best_score = None, -1e9
    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            g1 = cands[j]["t"] - cands[i]["t"]
            if not (GAP_RANGE[0] <= g1 <= GAP_RANGE[1]):
                continue
            for k in range(j + 1, len(cands)):
                g2 = cands[k]["t"] - cands[j]["t"]
                if not (GAP_RANGE[0] <= g2 <= GAP_RANGE[1]):
                    continue
                if abs(g1 - g2) > GAP_TOL:
                    continue
                trio = (cands[i], cands[j], cands[k])
                score = sum(c["dbfs"] + 0.5 * c["prom"] for c in trio) \
                    - 12.0 * abs(g1 - g2) - 1.0 * trio[0]["t"]
                if score > best_score:
                    best, best_score = trio, score
    if best is None:
        return None
    return {"times": [round(c["t"], 4) for c in best],
            "dbfs": [round(c["dbfs"], 1) for c in best],
            "prom": [round(c["prom"], 1) for c in best],
            "gaps": [round(best[1]["t"] - best[0]["t"], 4),
                     round(best[2]["t"] - best[1]["t"], 4)],
            "score": round(best_score, 1)}


# --------------------------------------------------------------------------
# lag
# --------------------------------------------------------------------------

def _peak_lag(pat: np.ndarray, sig: np.ndarray, step_s: float,
              near_s: float | None = None, near_window: float = 0.30) -> dict:
    """Start of `pat` inside `sig` for the best normalised correlation.

    `near_s` restricts the search to a window around an already measured
    start, which is how the waveform estimate confirms (and refines) the
    envelope one instead of wandering into an unrelated loud passage.
    """
    a = pat - pat.mean()
    b = sig - sig.mean()
    corr = fftconvolve(b, a[::-1], mode="full")
    starts = np.arange(len(corr)) - (len(a) - 1)
    valid = (starts >= 0) & (starts <= len(b) - len(a))
    if near_s is not None:
        valid &= np.abs(starts * step_s - near_s) <= near_window
    if not valid.any():
        return {"start": None}
    scale = np.linalg.norm(a) * np.linalg.norm(b) + 1e-12
    c = corr / scale
    c = np.where(valid, c, -2.0)
    k = int(np.argmax(c))
    frac = 0.0
    if 0 < k < len(c) - 1:
        y0, y1, y2 = c[k - 1], c[k], c[k + 1]
        den = y0 - 2.0 * y1 + y2
        if abs(den) > 1e-12:
            frac = 0.5 * (y0 - y2) / den
    far = np.where(np.abs(starts - starts[k]) > int(0.2 / step_s), c, -2.0)
    return {"start": float((starts[k] + frac) * step_s),
            "score": float(c[k]),
            "runner_up": float(far.max()) if far.size else -2.0}


def envelope(x: np.ndarray, sr: int) -> tuple[np.ndarray, float]:
    y = bandpass(x, sr)
    n = len(y) // HOP
    rms = np.sqrt((np.abs(y[: n * HOP]).reshape(n, HOP) ** 2).mean(axis=1) + 1e-12)
    rise = np.maximum(np.diff(np.log(rms), prepend=np.log(rms[0])), 0.0)
    return rise, HOP / sr


def measure_lag(ref: dict, other: dict) -> dict:
    """Where the reference's clap window sits inside `other`'s timeline.

    The onset envelope is the primary signal: claps are attacks, and two
    different microphones in the same room share attack timing while they do
    not share waveforms (EQ, distance, reverb). The raw band-passed estimate is
    kept as an independent cross-check, and the measurement is repeated with
    the two clips swapped so a one-sided coincidence cannot pass.
    """
    sr = ref["_sr"]
    t0 = ref["claps"]["times"][0] - WINDOW_PAD
    t1 = ref["claps"]["times"][2] + WINDOW_PAD
    o0 = other["claps"]["times"][0] - WINDOW_PAD
    o1 = other["claps"]["times"][2] + WINDOW_PAD
    est = {}

    env_f = _peak_lag(ref["_env"][int(t0 / ref["_hop"]):int(t1 / ref["_hop"])],
                      other["_env"], other["_hop"])
    est["envelope_forward_ms"] = None if env_f["start"] is None else \
        round(1000 * (env_f["start"] - t0), 1)

    env_r = _peak_lag(other["_env"][int(o0 / other["_hop"]):int(o1 / other["_hop"])],
                      ref["_env"], ref["_hop"])
    est["envelope_reverse_ms"] = None if env_r["start"] is None else \
        round(1000 * (env_r["start"] - o0), 1)

    forward = est["envelope_forward_ms"]

    # waveform cross-check, searched only around the envelope answer: a
    # full-length search on two different microphones finds unrelated peaks
    raw_f = _peak_lag(ref["_bp"][int(t0 * sr):int(t1 * sr)], other["_bp"], 1.0 / sr,
                      near_s=None if forward is None else t0 + forward / 1000.0)
    est["raw_forward_ms"] = None if raw_f["start"] is None else \
        round(1000 * (raw_f["start"] - t0), 1)

    reverse_implied = (None if est["envelope_reverse_ms"] is None
                       else -est["envelope_reverse_ms"])
    return {"forward_ms": forward,
            "reverse_implied_ms": reverse_implied,
            "estimates": est,
            "correlation": None if env_f.get("score") is None else round(env_f["score"], 4),
            "envelope_vs_raw_ms": (None if forward is None or est["raw_forward_ms"] is None
                                   else round(forward - est["raw_forward_ms"], 1))}


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--out", default="out/triangle_sync")
    ap.add_argument("--probe", action="store_true", help="measure only, write nothing")
    ap.add_argument("--write-videos", action="store_true",
                    help="write clips trimmed to the first clap")
    ap.add_argument("--verify", action="store_true",
                    help="re-measure the written clips; the claps must land together")
    ap.add_argument("--stack", nargs="?", const="aligned.mp4", default=None,
                    help="also write the trimmed clips side by side")
    ap.add_argument("--preroll", type=float, default=0.25,
                    help="seconds of lead-in kept before the first clap; keeps the "
                         "marker inside the file after frame quantisation (default 0.25)")
    ap.add_argument("--crf", type=int, default=18)
    args = ap.parse_args()

    clips = sorted((probe(p) for p in args.videos), key=lambda c: c["name"])
    for i, c in enumerate(clips, 1):
        c["cam"] = f"cam{i}"

    tmp = tempfile.mkdtemp(prefix="audio_sync_")
    try:
        for c in clips:
            wav = os.path.join(tmp, f"{c['cam']}.wav")
            if not c["has_audio"]:
                c["status"] = "blocked"
                c["reason"] = "no audio stream"
                continue
            extract_audio(c["path"], wav)
            c["_x"], sr = read_wav(wav)
            c["_sr"] = sr
            c["_bp"] = bandpass(c["_x"], sr)
            c["_env"], c["_hop"] = envelope(c["_x"], sr)
            peak = 20.0 * np.log10(np.abs(c["_bp"]).max() + 1e-9)
            c["peak_dbfs"] = round(float(peak), 1)
            if peak <= SILENT_DBFS:
                c["status"] = "blocked"
                c["reason"] = (f"audio track is silent (peak {peak:.1f} dBFS in "
                               f"{BAND[0]/1000:.0f}-{BAND[1]/1000:.0f} kHz); no clap marker to find")
                c["claps"] = None
                continue
            c["claps"] = find_triple(transients(c["_bp"], sr), CLAP_SEARCH_S)
            if c["claps"] is None:
                c["status"] = "blocked"
                c["reason"] = (f"no three-clap pattern in the first "
                               f"{CLAP_SEARCH_S:.0f} s")
            else:
                c["status"] = "measured"

        audible = [c for c in clips if c.get("status") == "measured"]
        if not audible:
            print("FATAL: no clip carries a usable clap marker", file=sys.stderr)
            for c in clips:
                print(f"  {c['cam']} {c['name']}: {c.get('reason')}", file=sys.stderr)
            return 2

        ref = audible[0]
        pairs = []
        for c in audible[1:]:
            m = measure_lag(ref, c)
            gap_agree = (None if c["claps"] is None else
                         round(abs(abs(c["claps"]["gaps"][0] - c["claps"]["gaps"][1])
                                   - abs(ref["claps"]["gaps"][0] - ref["claps"]["gaps"][1])), 4))
            pairs.append({
                "pair": f"{ref['cam']}-{c['cam']}",
                "lag_ms": m["forward_ms"],
                "lag_reverse_implied_ms": m["reverse_implied_ms"],
                "estimates_ms": m["estimates"],
                "forward_minus_reverse_ms": (None if m["forward_ms"] is None
                                            or m["reverse_implied_ms"] is None else
                                            round(m["forward_ms"] - m["reverse_implied_ms"], 1)),
                "correlation": m["correlation"],
                "envelope_vs_raw_ms": m["envelope_vs_raw_ms"],
                "clap_gap_mismatch_s": gap_agree,
                "clap_times_s": [c["claps"]["times"][i] - ref["claps"]["times"][i]
                                 for i in range(3)],
                "_clip": c,
                "_lag_s": (m["forward_ms"] or 0.0) / 1000.0,
            })

        # Common timeline: every clip is cut at the reference's first clap.
        marker = ref["claps"]["times"][0]
        for c in clips:
            if c.get("status") != "measured":
                continue
            lag = 0.0 if c is ref else next(p["_lag_s"] for p in pairs if p["_clip"] is c)
            trim = marker + lag - max(args.preroll, 0.0)
            frames = int(round(trim * c["fps"]))
            c["trim_s"] = round(trim, 5)
            c["trim_frames"] = frames
            c["trim_frame_s"] = round(frames / c["fps"], 5)
            c["trim_residual_ms"] = round(1000 * (frames / c["fps"] - trim), 2)
            c["overlap_after_trim_s"] = round(c["duration"] - trim, 4)

        aligned = [c for c in clips if c.get("status") == "measured"]
        common = min(c["overlap_after_trim_s"] for c in aligned)
        for c in aligned:
            c["common_window_s"] = common

        blocked = [f"{c['cam']}: {c['reason']}" for c in clips
                   if c.get("status") != "measured"]
        problems: list[str] = []
        for p in pairs:
            if p["clap_gap_mismatch_s"] is not None and p["clap_gap_mismatch_s"] > 0.12:
                problems.append(f"{p['pair']}: clap gaps differ by "
                                f"{p['clap_gap_mismatch_s']:.3f} s")
            if p["forward_minus_reverse_ms"] is not None and \
                    abs(p["forward_minus_reverse_ms"]) > 1000 * LAG_TOL_S:
                problems.append(f"{p['pair']}: forward and reverse lag disagree by "
                                f"{p['forward_minus_reverse_ms']:.0f} ms")
            if p["envelope_vs_raw_ms"] is not None and \
                    abs(p["envelope_vs_raw_ms"]) > 1000 * LAG_TOL_S:
                problems.append(f"{p['pair']}: envelope and waveform lag disagree by "
                                f"{p['envelope_vs_raw_ms']:.0f} ms")

        result = {
            "tool": "tools/audio_sync.py",
            "marker": "the first of three claps at the top of the take",
            "reference": ref["cam"],
            "reference_first_clap_s": ref["claps"]["times"][0],
            "preroll_s": args.preroll,
            "common_window_s": round(common, 4),
            "aligned": not problems,
            "blocked": [c["cam"] for c in clips if c.get("status") != "measured"],
            "blocked_reasons": blocked,
            "problems": problems,
            "clips": [{
                "cam": c["cam"], "source": c["path"], "fps": c["fps"],
                "size": [c["width"], c["height"]],
                "duration_s": round(c["duration"], 4),
                "status": c["status"],
                **({"reason": c["reason"]} if c.get("reason") else {}),
                **({"peak_dbfs_1k_8k": c["peak_dbfs"]} if "peak_dbfs" in c else {}),
                **({"clap_times_s": c["claps"]["times"],
                    "clap_dbfs": c["claps"]["dbfs"],
                    "clap_gaps_s": c["claps"]["gaps"]} if c.get("claps") else {}),
                **({"trim_s": c["trim_s"], "trim_frames": c["trim_frames"],
                    "trim_frame_quantised_s": c["trim_frame_s"],
                    "trim_residual_ms": c["trim_residual_ms"],
                    "overlap_after_trim_s": c["overlap_after_trim_s"]} if c["status"] == "measured" else {}),
            } for c in clips],
            "pairs": [{k: v for k, v in p.items() if not k.startswith("_")}
                      for p in pairs],
        }

        print(json.dumps(result, indent=2))
        if args.probe:
            return 0 if result["aligned"] else 1

        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "sync.json"), "w") as fh:
            json.dump(result, fh, indent=2)

        written = []
        if args.write_videos:
            for c in aligned:
                dst = os.path.join(args.out, f"{c['cam']}.mp4")
                subprocess.run(
                    # seek after -i (decode-and-discard): input seeking can land
                    # on a later audio boundary and clip the marker
                    ["ffmpeg", "-v", "error", "-y",
                     "-i", c["path"], "-ss", f"{c['trim_frame_s']:.6f}",
                     "-t", f"{common:.6f}",
                     "-map", "0:v:0", "-map", "0:a:0",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", str(args.crf),
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                     "-movflags", "+faststart", dst],
                    check=True)
                written.append(dst)
                print(f"wrote {dst}", file=sys.stderr)

        if args.stack and len(written) >= 2:
            stack_path = args.stack if os.path.isabs(args.stack) else \
                os.path.join(args.out, args.stack)
            height = 720 if len(written) == 2 else 480
            inputs = []
            for f in written:
                inputs += ["-i", f]
            filt = ";".join(
                f"[{i}]scale=-2:{height},setsar=1[v{i}]" for i in range(len(written)))
            filt += ";" + "".join(f"[v{i}]" for i in range(len(written)))
            filt += f"hstack=inputs={len(written)}"
            subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs,
                            "-filter_complex", filt, "-c:v", "libx264",
                            "-crf", str(args.crf), "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", stack_path], check=True)
            print(f"wrote {stack_path}", file=sys.stderr)

        if args.verify:
            if not written:
                written = [os.path.join(args.out, f"{c['cam']}.mp4") for c in aligned
                           if os.path.exists(os.path.join(args.out, f"{c['cam']}.mp4"))]
            checks = verify_written(written, tmp)
            result["verification"] = checks
            with open(os.path.join(args.out, "sync.json"), "w") as fh:
                json.dump(result, fh, indent=2)
            print(json.dumps({"verification": checks}, indent=2))
            if not checks["pass"]:
                return 1

        return 0 if result["aligned"] else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verify_written(written: list[str], tmp: str) -> dict:
    """Measure the written files: the clap marker must sit at ~0 s in each,
    and the same claps must sit at the same time in both files."""
    rows, envs, durations = [], [], []
    for i, f in enumerate(written):
        wav = os.path.join(tmp, f"verify_{i}.wav")
        extract_audio(f, wav)
        x, sr = read_wav(wav)
        env, hop = envelope(x, sr)
        envs.append((env, hop))
        durations.append(round(len(x) / sr, 3))
        claps = find_triple(transients(bandpass(x, sr), sr), 2.0)
        rows.append({"file": os.path.basename(f),
                     "first_clap_s": None if claps is None else claps["times"][0],
                     "claps_s": None if claps is None else claps["times"]})

    lags = []
    for i in range(len(written) - 1):
        env_a, hop = envs[i]
        # both files now start at the same instant, so look only near zero:
        # a free search would happily line clap 2 up with clap 3
        est = _peak_lag(env_a[: int(2.0 / hop)], envs[i + 1][0], hop,
                        near_s=0.0, near_window=0.15)
        lags.append(None if est["start"] is None else round(1000 * est["start"], 1))

    ok = all(r["first_clap_s"] is not None for r in rows)
    if len(rows) >= 2:
        # every file must put the same clap at the same time
        starts = [r["first_clap_s"] for r in rows if r["first_clap_s"] is not None]
        ok = ok and (max(starts) - min(starts)) <= 0.06
    ok = ok and all(l is not None and abs(l) <= 30.0 for l in lags)
    ok = ok and (max(durations) - min(durations)) <= 0.10
    return {"written": rows, "residual_lag_ms": lags,
            "durations_s": durations, "pass": bool(ok)}


if __name__ == "__main__":
    sys.exit(main())
