"""Tests for choosing the desktop capture input per platform."""

import importlib.util
import subprocess
import unittest
from unittest import mock

HAS_TKINTER = importlib.util.find_spec("tkinter") is not None


@unittest.skipUnless(HAS_TKINTER, "frameguard imports tkinter")
class CaptureInputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import frameguard

        cls.frameguard = frameguard

    def capture(self, platform, environment=None):
        return self.frameguard.capture_input(platform, environment or {}, "ffmpeg")

    def test_windows_uses_gdigrab(self):
        self.assertEqual(self.capture("win32"), ["-f", "gdigrab", "-framerate", "30", "-i", "desktop"])

    def test_linux_x11_uses_display(self):
        self.assertEqual(
            self.capture("linux", {"DISPLAY": ":1", "XDG_SESSION_TYPE": "x11"}),
            ["-f", "x11grab", "-framerate", "30", "-i", ":1"],
        )

    def test_linux_wayland_is_rejected(self):
        for environment in ({"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"},
                            {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}, {}):
            with self.subTest(environment=environment), self.assertRaises(ValueError):
                self.capture("linux", environment)

    def test_macos_uses_first_listed_screen(self):
        listing = ("[AVFoundation indev @ 0x1] AVFoundation video devices:\n"
                   "[AVFoundation indev @ 0x1] [0] FaceTime HD Camera\n"
                   "[AVFoundation indev @ 0x1] [2] Capture screen 0\n"
                   "[AVFoundation indev @ 0x1] [3] Capture screen 1\n")
        result = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr=listing)
        with mock.patch.object(self.frameguard.subprocess, "run", return_value=result):
            self.assertEqual(self.capture("darwin"),
                             ["-f", "avfoundation", "-framerate", "30", "-capture_cursor", "1", "-i", "2:none"])

    def test_macos_without_screen_is_rejected(self):
        result = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="no devices\n")
        with mock.patch.object(self.frameguard.subprocess, "run", return_value=result):
            with self.assertRaises(ValueError):
                self.capture("darwin")

    def test_other_platforms_are_rejected(self):
        with self.assertRaises(ValueError):
            self.capture("freebsd13")

    def test_non_windows_encoder_is_libx264(self):
        self.assertEqual(self.frameguard.choose_encoder("ffmpeg", "linux"), "libx264")


if __name__ == "__main__":
    unittest.main()
