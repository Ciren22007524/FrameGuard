"""Record the current desktop to an MP4 file."""

import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from queue import Empty
from tkinter import filedialog, messagebox, ttk

from highlights import export_highlights
from windows_hotkey import WindowsHotkey


def capture_input(platform, environment, ffmpeg):
    if platform == "win32":
        return ["-f", "gdigrab", "-framerate", "30", "-i", "desktop"]
    if platform.startswith("linux"):
        display = environment.get("DISPLAY")
        if display and environment.get("XDG_SESSION_TYPE") != "wayland" and not environment.get("WAYLAND_DISPLAY"):
            return ["-f", "x11grab", "-framerate", "30", "-i", display]
        raise ValueError("Linux 版需要 X11 桌面工作階段。")
    if platform == "darwin":
        try:
            result = subprocess.run([
                ffmpeg, "-nostdin", "-hide_banner", "-f", "avfoundation",
                "-list_devices", "true", "-i", "",
            ], capture_output=True, text=True, errors="replace", timeout=10)
        except subprocess.TimeoutExpired as error:
            raise ValueError("macOS 螢幕來源偵測逾時。") from error
        screens = re.findall(r"\[(\d+)\] Capture screen \d+\s*$", result.stderr, re.MULTILINE)
        if screens:
            return ["-f", "avfoundation", "-framerate", "30",
                    "-capture_cursor", "1", "-i", f"{screens[0]}:none"]
        raise ValueError(
            "找不到 macOS 螢幕來源。請確認 FFmpeg 支援 AVFoundation，"
            "並在系統設定允許啟動程式的終端機錄製螢幕。"
        )
    raise ValueError("FrameGuard 支援 Windows、macOS 和 Linux X11。")


def choose_encoder(ffmpeg, platform):
    if platform == "win32":
        for encoder in ("h264_nvenc", "h264_qsv", "h264_amf"):
            try:
                result = subprocess.run([
                    ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi",
                    "-i", "color=size=1280x720:rate=30,format=nv12",
                    "-frames:v", "1", "-c:v", encoder, "-f", "null", "-",
                ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired:
                continue
            if result.returncode == 0:
                return encoder
    return "libx264"


class Recording:
    def __init__(self, ffmpeg, input_args, destination, encoder):
        self.destination = destination
        if os.path.lexists(destination):
            raise FileExistsError(f"檔案已存在：{destination}")
        self.directory = tempfile.TemporaryDirectory(
            prefix=".frameguard-", dir=destination.parent
        )
        self.video = Path(self.directory.name) / "recording.mp4"
        self.log = Path(self.directory.name) / "ffmpeg.log"
        encoding = ["-c:v", encoder]
        if encoder == "libx264":
            encoding += ["-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]
        else:
            encoding += ["-b:v", "4M", "-pix_fmt", "nv12"]
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            *input_args,
            "-an", "-vf", "scale=w=-2:h=trunc(min(ih\\,720)/2)*2",
            *encoding, "-maxrate", "5M", "-bufsize", "10M",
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
    def __init__(self, root, ffmpeg, input_args, encoder, capture_error=None):
        super().__init__(root, padding=24)
        self.root = root
        self.ffmpeg = ffmpeg
        self.encoder = encoder
        self.input_args = input_args
        self.recording = None
        self.stop_deadline = None
        self.timed_out = False
        self.closing = False
        self.started = 0
        self.marks = []
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.export = None
        self.hotkey = WindowsHotkey() if sys.platform == "win32" else None
        if self.hotkey is not None:
            root.after(50, self.poll_hotkey)
        self.status = tk.StringVar(value=capture_error or "準備錄影或匯入影片")
        self.elapsed = tk.StringVar(value="00:00")
        self.pack(fill="both", expand=True)

        ttk.Label(self, text="FrameGuard", font=("TkDefaultFont", 20, "bold")).pack(anchor="w")
        ttk.Label(self, text=f"最高 720p · 30 FPS · {encoder} · 無音訊").pack(anchor="w", pady=(4, 12))
        ttk.Label(self, textvariable=self.elapsed, font=("TkFixedFont", 20)).pack(anchor="w")
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=12)
        self.start_button = ttk.Button(row, text="開始錄影", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        if input_args is None:
            self.start_button.state(["disabled"])
        self.import_button = ttk.Button(self, text="匯入影片並自動找精華", command=self.import_video)
        self.import_button.pack(anchor="w", pady=(0, 8))
        self.stop_button = ttk.Button(row, text="停止並儲存", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 8))
        self.mark_button = ttk.Button(row, text="標記精華", command=self.mark, state="disabled")
        self.mark_button.pack(side="left")
        if self.hotkey is not None:
            self.hotkey_label = ttk.Label(self, text="全域標記快捷鍵 Ctrl+Alt+F9")
            self.hotkey_label.pack(anchor="w")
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
            self.recording = Recording(self.ffmpeg, self.input_args, Path(path), self.encoder)
        except OSError as error:
            messagebox.showerror("無法開始錄影", str(error), parent=self.root)
            return
        self.started = time.monotonic()
        self.stop_deadline = None
        self.timed_out = False
        self.elapsed.set("00:00")
        self.marks = []
        self.status.set("錄影中")
        self.start_button.state(["disabled"])
        self.import_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        self.mark_button.state(["!disabled"])
        self.root.after(100, self.poll)

    def poll_hotkey(self):
        try:
            while True:
                at = self.hotkey.events.get_nowait()
                if at is None:
                    self.hotkey_label.configure(text="快捷鍵已被占用，請使用標記按鈕")
                else:
                    self.mark(at)
        except Empty:
            pass
        self.root.after(50, self.poll_hotkey)

    def mark(self, at=None):
        if self.recording is None or self.stop_deadline is not None:
            return
        offset = (time.monotonic() if at is None else at) - self.started
        if offset >= 0:
            self.marks.append(offset)
            self.status.set(f"已標記 {len(self.marks)} 個精彩時刻")

    def stop(self):
        if self.stop_deadline is not None:
            return
        self.stop_deadline = time.monotonic() + 20
        self.stop_button.state(["disabled"])
        self.mark_button.state(["disabled"])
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
        self.stop_button.state(["disabled"])
        self.mark_button.state(["disabled"])
        try:
            recording.finish(self.stop_deadline is not None, self.timed_out)
        except (OSError, RuntimeError) as error:
            self.status.set("影片儲存失敗")
            messagebox.showerror("錄影失敗", str(error), parent=self.root)
        else:
            self.begin_export(recording.destination, sorted(self.marks) or None)
            return
        self.ready()

    def import_video(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="選擇已錄好的遊戲影片",
            filetypes=[("影片", "*.mp4 *.mkv *.mov *.webm *.avi"), ("所有檔案", "*")],
        )
        if path:
            self.begin_export(Path(path))

    def begin_export(self, source, marks=None):
        self.start_button.state(["disabled"])
        self.import_button.state(["disabled"])
        self.status.set("正在分析影片並匯出候選精華…" if marks is None else "正在剪輯標記的精華…")
        self.export = self.executor.submit(export_highlights, self.ffmpeg, source, marks)
        self.root.after(100, self.poll_export)

    def poll_export(self):
        if not self.export.done():
            self.root.after(100, self.poll_export)
            return
        try:
            directory = self.export.result()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            self.status.set("精華處理失敗，原始影片仍保留")
            messagebox.showerror("精華剪輯失敗", str(error), parent=self.root)
        else:
            if next(directory.glob("highlight-*.mp4"), None) is None:
                self.status.set(f"沒有明顯的動態片段，已儲存分析時間軸：{directory}")
            else:
                self.status.set(f"精華與時間軸已儲存：{directory}")
        self.export = None
        self.ready()

    def ready(self):
        if self.input_args is not None:
            self.start_button.state(["!disabled"])
        self.import_button.state(["!disabled"])
        if self.closing:
            self.close()

    def close(self):
        if self.export is not None:
            self.closing = True
        elif self.recording is None:
            if self.hotkey is not None:
                self.hotkey.closed.set()
            self.executor.shutdown(wait=False)
            self.root.destroy()
        elif not self.closing:
            self.closing = True
            self.stop()


def main():
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("請先安裝 FFmpeg。")
    capture_error = None
    try:
        input_args = capture_input(sys.platform, os.environ, ffmpeg)
    except (OSError, ValueError) as error:
        input_args = None
        capture_error = str(error)
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise SystemExit(f"無法開啟 FrameGuard 視窗：{error}") from error
    root.title("FrameGuard")
    root.minsize(440, 245)
    encoder = choose_encoder(ffmpeg, sys.platform) if input_args is not None else "libx264"
    FrameGuard(root, ffmpeg, input_args, encoder, capture_error)
    root.mainloop()


if __name__ == "__main__":
    main()
