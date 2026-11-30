# FrameGuard

Windows 與 Linux X11 桌面錄影小工具。以每秒 30 幀錄製桌面畫面，輸出 H.264 MP4。第一版只錄製畫面。

## Windows

安裝 [Python 3](https://www.python.org/downloads/windows/)（保留 Tcl/Tk），以及支援 `gdigrab` 與 `libx264` 的 [FFmpeg](https://ffmpeg.org/download.html#build-windows)。把 FFmpeg 的 `bin` 目錄加到 PATH，重新開啟 PowerShell 後在專案目錄執行：

```powershell
ffmpeg -version
py -3 frameguard.py
```

## Linux X11

需要 Python 3、Tkinter 和包含 `x11grab` 與 `libx264` 的 FFmpeg。在 Debian 或 Ubuntu 上可安裝：

```sh
sudo apt install python3-tk ffmpeg
```

在 X11 桌面工作階段開啟終端機，進入專案目錄並執行：

```sh
python3 frameguard.py
```

## 錄影

1. 點選「開始錄影」，選擇新的 MP4 檔名與儲存位置。
2. 點選「停止並儲存」，等待視窗顯示儲存完成。錄影期間關閉視窗也會先儲存影片。

錄影來源是程式執行所在的桌面。在自己的電腦啟動 FrameGuard，即可錄製自己的桌面。
