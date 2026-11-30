"""Find and export highlights from a finished recording."""

import json
import math
import re
from pathlib import Path
import shutil
import subprocess
import tempfile


def motion_candidates(ffmpeg, source, duration, options):
    analysis = subprocess.run([
        ffmpeg, "-nostdin", "-v", "error", "-i", str(source), "-map", "0:V:0",
        "-an", "-vf",
        "fps=2,scale=160:90,format=yuv420p,scdet,metadata=mode=print:key=lavfi.scd.mafd:file=-",
        "-f", "null", "-",
    ], timeout=max(120, duration * 2), **options)
    if analysis.returncode:
        raise RuntimeError(analysis.stderr.decode(errors="replace").strip() or "畫面分析失敗。")

    windows = {}
    for time_value, score in re.findall(
        rb"pts_time:([\d.]+)[^\n]*\r?\nlavfi\.scd\.mafd=([\d.]+)", analysis.stdout
    ):
        at = float(time_value)
        windows.setdefault(int(at // 4), []).append(float(score))
    if not windows:
        raise RuntimeError("無法取得影片的畫面變化資料。")
    ranked = sorted(
        ((sum(samples) / len(samples), min(duration, window * 4 + 2))
         for window, samples in windows.items() if len(samples) >= 2),
        reverse=True,
    )
    chosen = []
    for score, at in ranked:
        if score < 1.5:
            break
        if all(abs(at - time) >= 30 for _, time in chosen):
            chosen.append((score, at))
            if len(chosen) == 5:
                break
    return sorted((at, round(score, 3)) for score, at in chosen)


def export_highlights(ffmpeg, source, marks=None):
    ffprobe = shutil.which("ffprobe", path=str(Path(ffmpeg).parent)) or shutil.which("ffprobe")
    if ffprobe is None:
        raise RuntimeError("自動剪輯需要 FFprobe。")
    options = {"capture_output": True, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    try:
        probe = subprocess.run([
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(source),
        ], check=True, timeout=15, **options)
        duration = float(probe.stdout)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid video duration")
    except (subprocess.SubprocessError, ValueError) as error:
        raise RuntimeError("無法讀取原始影片長度。") from error

    automatic = marks is None
    candidates = motion_candidates(ffmpeg, source, duration, options) if automatic else [
        (mark, None) for mark in marks
    ]
    directory = Path(tempfile.mkdtemp(prefix=f"{source.stem}-highlights-", dir=source.parent))
    clips = []
    try:
        for mark, score in candidates:
            at = min(mark, duration)
            start, end = max(0, at - 20), min(duration, at + 10)
            filename = f"highlight-{len(clips) + 1:03d}.mp4"
            result = subprocess.run([
                ffmpeg, "-nostdin", "-v", "error", "-ss", f"{start:.3f}",
                "-i", str(source), "-t", f"{end - start:.3f}", "-map", "0:V:0", "-map", "0:a:0?",
                "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:a", "aac", "-pix_fmt", "yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-movflags", "+faststart", str(directory / filename),
            ], timeout=120, **options)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace").strip() or "剪輯失敗。")
            clips.append({
                "file": filename, "start_seconds": round(start, 3),
                "end_seconds": round(end, 3), "marker_seconds": round(at, 3),
                "kind": "motion_candidate" if automatic else "manual_highlight",
            })
            if automatic:
                clips[-1]["motion_score"] = score
        timeline = {"schema_version": 1, "source_file": source.name,
                    "selection": "motion" if automatic else "manual",
                    "source_duration_seconds": duration, "clips": clips}
        (directory / "timeline.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(directory)
        raise
    return directory
