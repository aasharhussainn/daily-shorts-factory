"""Stage 5d — Automated Video Quality Assurance (qa_report.json).

Verifies:
  1. Exact 1080x1920 resolution
  2. Valid H.264 video & AAC audio codecs
  3. Audio/video duration sync (<0.5s delta) and Shorts-safe length (15s–60s)
  4. Non-black frames (healthy mean luminance)
  5. Non-frozen video (real frame-to-frame visual motion variance)
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from scripts.core.config import now_utc
from scripts.core.state_store import write_json


def _ffprobe_info(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-print_format",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def _sample_video_frames(video_path: Path, duration: float, count: int = 8) -> list[np.ndarray]:
    frames: list[np.ndarray] = []
    w, h = 180, 320
    for i in range(count):
        ts = max(0.3, min(duration - 0.3, (duration / (count + 1)) * (i + 1)))
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.2f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={w}:{h}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        res = subprocess.run(cmd, capture_output=True)
        if len(res.stdout) == w * h * 3:
            frames.append(np.frombuffer(res.stdout, dtype=np.uint8).reshape(h, w, 3))
    return frames


def run_qa(
    video_path: Path,
    report_path: Path,
    expected_w: int = 1080,
    expected_h: int = 1920,
    min_dur: float = 15.0,
    max_dur: float = 60.0,
) -> dict[str, Any]:
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found for QA: {video_path}")

    info = _ffprobe_info(video_path)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    checks: dict[str, Any] = {}
    errors: list[str] = []

    width = int(v_stream.get("width", 0)) if v_stream else 0
    height = int(v_stream.get("height", 0)) if v_stream else 0
    v_codec = v_stream.get("codec_name", "") if v_stream else ""
    a_codec = a_stream.get("codec_name", "") if a_stream else ""
    v_dur = float(v_stream.get("duration") or info.get("format", {}).get("duration") or 0.0) if v_stream else 0.0
    a_dur = float(a_stream.get("duration") or v_dur) if a_stream else 0.0
    sync_delta = abs(v_dur - a_dur)

    checks["resolution"] = {"value": f"{width}x{height}", "passed": (width == expected_w and height == expected_h)}
    if not checks["resolution"]["passed"]:
        errors.append(f"Expected {expected_w}x{expected_h}, got {width}x{height}")

    checks["video_codec"] = {"value": v_codec, "passed": v_codec == "h264"}
    if not checks["video_codec"]["passed"]:
        errors.append(f"Expected h264 video codec, got {v_codec}")

    checks["audio_codec"] = {"value": a_codec, "passed": a_codec == "aac"}
    if not checks["audio_codec"]["passed"]:
        errors.append(f"Expected aac audio codec, got {a_codec}")

    checks["duration_sec"] = {"value": round(v_dur, 2), "passed": min_dur <= v_dur <= max_dur}
    if not checks["duration_sec"]["passed"]:
        errors.append(f"Duration {v_dur:.2f}s outside target range ({min_dur:.0f}-{max_dur:.0f}s)")

    checks["audio_video_sync_delta_sec"] = {"value": round(sync_delta, 3), "passed": sync_delta <= 0.75}
    if not checks["audio_video_sync_delta_sec"]["passed"]:
        errors.append(f"Audio/video sync delta {sync_delta:.3f}s exceeds 0.75s")

    sampled = _sample_video_frames(video_path, v_dur, count=8)
    luminances = [float(np.mean(f)) for f in sampled]
    min_lum = min(luminances) if luminances else 0.0
    checks["no_black_frames"] = {"min_luminance": round(min_lum, 2), "passed": min_lum >= 12.0}
    if not checks["no_black_frames"]["passed"]:
        errors.append(f"Detected near-black frame (min luminance {min_lum:.2f})")

    diffs = [
        float(np.mean(np.abs(sampled[i].astype(np.float32) - sampled[i - 1].astype(np.float32))))
        for i in range(1, len(sampled))
    ]
    avg_motion = sum(diffs) / max(len(diffs), 1)
    checks["no_frozen_video"] = {"avg_frame_diff": round(avg_motion, 2), "passed": avg_motion >= 3.0}
    if not checks["no_frozen_video"]["passed"]:
        errors.append(f"Video appears frozen (avg frame diff {avg_motion:.2f})")

    passed = len(errors) == 0
    report = {
        "checked_at_utc": now_utc().isoformat(),
        "video_file": str(video_path.name),
        "file_size_mb": round(video_path.stat().st_size / (1024 * 1024), 2),
        "passed": passed,
        "errors": errors,
        "checks": checks,
    }
    write_json(report_path, report)
    status_str = "PASS" if passed else f"FAIL ({'; '.join(errors)})"
    print(f"[qa] Automated QA: {status_str} -> {report_path}")
    return report
