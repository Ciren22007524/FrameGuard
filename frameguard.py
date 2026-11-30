"""Record the current Windows or Linux X11 desktop to an MP4 file."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk


def capture_input(platform, environment):
    if platform == "win32":
        return ["-f", "gdigrab", "-framerate", "30", "-i", "desktop"]
    if platform.startswith("linux"):
        display = environment.get("DISPLAY")
        if display and environment.get("XDG_SESSION_TYPE") != "wayland" and not environment.get("WAYLAND_DISPLAY"):
            return ["-f", "x11grab", "-framerate", "30", "-i", display]
        raise ValueError("Linux 版需要 X11 桌面工作階段。")
    raise ValueError("FrameGuard 目前支援 Windows 和 Linux X11。")


class Recording:
    def __init__(self, ffmpeg, input_args, destination):
        self.destination = destination
        if os.path.lexists(destination):
            raise FileExistsError(f"檔案已存在：{destination}")
        self.directory = tempfile.TemporaryDirectory(
            prefix=".frameguard-", dir=destination.parent
        )
        self.video = Path(self.directory.name) / "recording.mp4"
        self.log = Path(self.directory.name) / "ffmpeg.log"
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            *input_args,
            "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(self.video),
        ]
        try:
            with self.log.open("wb") as errors:
                self.process = subprocess.Popen(
                    command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=errors,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except OSError:
            self.directory.cleanup()
            raise

    def stop(self):
        try:
            self.process.stdin.write(b"q\n")
            self.process.stdin.flush()
        except BrokenPipeError:
            pass

    def finish(self, requested_stop, timed_out):
        try:
            if timed_out:
                raise RuntimeError("錄影程式逾時，無法完成影片。")
            if not requested_stop or self.process.returncode != 0:
                details = self.log.read_text(errors="replace").strip()
                raise RuntimeError(details[-1800:] or "錄影程式意外結束。")
            # Publish only a finalized file, without overwriting an existing path.
            if os.name == "nt":
                os.rename(self.video, self.destination)
            else:
                os.link(self.video, self.destination)
        finally:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            self.directory.cleanup()


class FrameGuard(ttk.Frame):
    def __init__(self, root, ffmpeg, input_args):
        super().__init__(root, padding=24)
        self.root = root
        self.ffmpeg = ffmpeg
        self.input_args = input_args
        self.recording = None
        self.stop_deadline = None
        self.timed_out = False
        self.closing = False
        self.started = 0
        self.status = tk.StringVar(value="準備錄影")
        self.elapsed = tk.StringVar(value="00:00")
        self.pack(fill="both", expand=True)

        ttk.Label(self, text="FrameGuard", font=("TkDefaultFont", 20, "bold")).pack(anchor="w")
        ttk.Label(self, text="全螢幕錄影 · MP4 · 無音訊").pack(anchor="w", pady=(4, 12))
        ttk.Label(self, textvariable=self.elapsed, font=("TkFixedFont", 20)).pack(anchor="w")
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=12)
        self.start_button = ttk.Button(row, text="開始錄影", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(row, text="停止並儲存", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")
        ttk.Label(self, textvariable=self.status, wraplength=385).pack(anchor="w")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def start(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, title="選擇影片儲存位置",
            initialfile=datetime.now().strftime("FrameGuard-%Y%m%d-%H%M%S.mp4"),
            defaultextension=".mp4", filetypes=[("MP4 影片", "*.mp4")],
        )
        if not path:
            return
        try:
            self.recording = Recording(self.ffmpeg, self.input_args, Path(path))
        except OSError as error:
            messagebox.showerror("無法開始錄影", str(error), parent=self.root)
            return
        self.started = time.monotonic()
        self.stop_deadline = None
        self.timed_out = False
        self.elapsed.set("00:00")
        self.status.set("錄影中")
        self.start_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        self.root.after(100, self.poll)

    def stop(self):
        if self.stop_deadline is not None:
            return
        self.stop_deadline = time.monotonic() + 20
        self.stop_button.state(["disabled"])
        self.status.set("正在儲存影片…")
        self.recording.stop()

    def poll(self):
        now = time.monotonic()
        if self.recording.process.poll() is None:
            if self.stop_deadline is None:
                minutes, seconds = divmod(int(now - self.started), 60)
                self.elapsed.set(f"{minutes:02d}:{seconds:02d}")
            elif now >= self.stop_deadline and not self.timed_out:
                self.timed_out = True
                self.recording.process.kill()
            self.root.after(100, self.poll)
            return

        recording, self.recording = self.recording, None
        self.start_button.state(["!disabled"])
        self.stop_button.state(["disabled"])
        try:
            recording.finish(self.stop_deadline is not None, self.timed_out)
        except (OSError, RuntimeError) as error:
            self.status.set("影片儲存失敗")
            messagebox.showerror("錄影失敗", str(error), parent=self.root)
        else:
            self.status.set(f"已儲存：{recording.destination}")
        if self.closing:
            self.root.destroy()

    def close(self):
        if self.recording is None:
            self.root.destroy()
        elif not self.closing:
            self.closing = True
            self.stop()


def main():
    try:
        input_args = capture_input(sys.platform, os.environ)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("請先安裝 FFmpeg。")
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise SystemExit(f"無法開啟 FrameGuard 視窗：{error}") from error
    root.title("FrameGuard")
    root.minsize(440, 245)
    FrameGuard(root, ffmpeg, input_args)
    root.mainloop()


if __name__ == "__main__":
    main()
