"""Export marked highlights after recording has stopped."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def export_highlights(ffmpeg, source, marks):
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
    except (subprocess.SubprocessError, ValueError) as error:
        raise RuntimeError("無法讀取原始影片長度。") from error

    directory = Path(tempfile.mkdtemp(prefix=f"{source.stem}-highlights-", dir=source.parent))
    clips = []
    try:
        for mark in marks:
            at = min(mark, duration)
            start, end = max(0, at - 20), min(duration, at + 10)
            filename = f"highlight-{len(clips) + 1:03d}.mp4"
            result = subprocess.run([
                ffmpeg, "-nostdin", "-v", "error", "-ss", f"{start:.3f}",
                "-i", str(source), "-t", f"{end - start:.3f}", "-map", "0:v:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-movflags", "+faststart", str(directory / filename),
            ], timeout=120, **options)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace").strip() or "剪輯失敗。")
            clips.append({
                "file": filename, "start_seconds": round(start, 3),
                "end_seconds": round(end, 3), "marker_seconds": round(at, 3),
                "kind": "manual_highlight",
            })
        timeline = {"schema_version": 1, "source_file": source.name,
                    "source_duration_seconds": duration, "clips": clips}
        (directory / "timeline.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(directory)
        raise
    return directory
