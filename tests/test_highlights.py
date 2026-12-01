"""Tests for highlight selection and export."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import highlights

FFMPEG = shutil.which("ffmpeg")
HAS_FFMPEG = FFMPEG is not None and shutil.which("ffprobe") is not None


def scdet_output(samples):
    """Build ffmpeg metadata output with one (seconds, score) entry per frame."""
    lines = []
    for at, score in samples:
        lines.append(f"frame:0 pts:0 pts_time:{at}")
        lines.append(f"lavfi.scd.mafd={score}")
    return ("\n".join(lines) + "\n").encode()


def completed(stdout=b"", returncode=0, stderr=b""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class MotionCandidatesTest(unittest.TestCase):
    def candidates(self, samples, duration=600):
        with mock.patch.object(highlights.subprocess, "run", return_value=completed(scdet_output(samples))):
            return highlights.motion_candidates("ffmpeg", Path("game.mp4"), duration, {})

    def test_picks_busy_windows_and_skips_quiet_ones(self):
        # Two samples per 4-second window; only the window starting at 40 s is busy.
        samples = [(0.0, 0.2), (0.5, 0.3), (40.0, 9.0), (40.5, 7.0), (80.0, 1.0), (80.5, 1.2)]
        self.assertEqual(self.candidates(samples), [(42.0, 8.0)])

    def test_keeps_candidates_at_least_30_seconds_apart(self):
        # Windows at 40 s and 48 s are both busy; the weaker one is too close and is dropped.
        samples = [(40.0, 9.0), (40.5, 9.0), (48.0, 5.0), (48.5, 5.0), (100.0, 4.0), (100.5, 4.0)]
        self.assertEqual([at for at, _ in self.candidates(samples)], [42.0, 102.0])

    def test_returns_at_most_five_in_time_order(self):
        samples = []
        for index in range(8):
            start = index * 40.0
            score = 2.0 + index  # later windows score higher
            samples += [(start, score), (start + 0.5, score)]
        times = [at for at, _ in self.candidates(samples, duration=400)]
        self.assertEqual(times, sorted(times))
        self.assertEqual(times, [122.0, 162.0, 202.0, 242.0, 282.0])

    def test_window_needs_two_samples(self):
        self.assertEqual(self.candidates([(40.0, 9.0), (80.0, 2.0), (80.5, 2.0)]), [(82.0, 2.0)])

    def test_candidate_time_is_clamped_to_duration(self):
        self.assertEqual(self.candidates([(8.0, 5.0), (8.5, 5.0)], duration=9.0), [(9.0, 5.0)])

    def test_ffmpeg_failure_is_reported(self):
        with mock.patch.object(highlights.subprocess, "run", return_value=completed(returncode=1, stderr=b"boom")):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                highlights.motion_candidates("ffmpeg", Path("game.mp4"), 60, {})

    def test_no_metadata_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.candidates([])


@unittest.skipUnless(HAS_FFMPEG, "needs ffmpeg and ffprobe on PATH")
class ExportHighlightsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workdir = Path(tempfile.mkdtemp())
        cls.source = cls.workdir / "match.mp4"
        # 40 s test pattern with a sine tone, small and fast to encode.
        subprocess.run([
            FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=40",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=40", "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-shortest", str(cls.source),
        ], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.workdir)

    def test_manual_marks_export_clips_and_timeline(self):
        directory = highlights.export_highlights(FFMPEG, self.source, marks=[5.0, 25.0, 38.0])
        timeline = json.loads((directory / "timeline.json").read_text(encoding="utf-8"))

        self.assertEqual(timeline["selection"], "manual")
        self.assertEqual(timeline["source_file"], "match.mp4")
        self.assertAlmostEqual(timeline["source_duration_seconds"], 40.0, delta=0.2)
        # 20 s before and 10 s after each mark, clamped to the video.
        ranges = [(clip["start_seconds"], clip["end_seconds"]) for clip in timeline["clips"]]
        self.assertEqual(ranges[0][0], 0)
        self.assertEqual(ranges[1], (5.0, 35.0))
        self.assertEqual(ranges[2][0], 18.0)
        self.assertAlmostEqual(ranges[2][1], 40.0, delta=0.2)
        for clip in timeline["clips"]:
            self.assertEqual(clip["kind"], "manual_highlight")
            self.assertTrue((directory / clip["file"]).stat().st_size > 0, clip["file"])

    def test_failed_clip_leaves_no_folder(self):
        real_run = subprocess.run

        def fail_clips(args, **kwargs):
            if "-crf" in args:
                return completed(returncode=1, stderr=b"encoder exploded")
            return real_run(args, **kwargs)

        with mock.patch.object(highlights.subprocess, "run", side_effect=fail_clips):
            with self.assertRaisesRegex(RuntimeError, "encoder exploded"):
                highlights.export_highlights(FFMPEG, self.source, marks=[10.0])
        self.assertEqual(list(self.workdir.glob("match-highlights-*")), [])


if __name__ == "__main__":
    unittest.main()
