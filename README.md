# FrameGuard

[![CI](https://github.com/Ciren22007524/FrameGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/Ciren22007524/FrameGuard/actions/workflows/ci.yml)

Windows、macOS 與 Linux X11 桌面錄影小工具。以每秒 30 幀錄製桌面畫面，輸出 H.264 MP4。第一版只錄製畫面。

## Windows

安裝 [Python 3](https://www.python.org/downloads/windows/)（保留 Tcl/Tk），以及支援 `gdigrab` 與 `libx264` 的 [FFmpeg](https://ffmpeg.org/download.html#build-windows)。把 FFmpeg 的 `bin` 目錄加到 PATH，重新開啟 PowerShell 後在專案目錄執行：

```powershell
ffmpeg -version
py -3 frameguard.py
```

## macOS

需要含 Tkinter 的 Python 3，以及支援 AVFoundation 和 `libx264` 的 FFmpeg。可使用 Python.org 的 Python 3 安裝程式，並以 Homebrew 安裝 FFmpeg：

```sh
brew install ffmpeg
python3 frameguard.py
```

在「系統設定 → 隱私權與安全性」的螢幕錄製設定中，允許啟動 FrameGuard 的終端機錄製畫面。授權後重新開啟終端機再試。程式會使用偵測到的第一個螢幕。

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

## 自動找遊戲精華

遊戲結束後，點選「匯入影片並自動找精華」，選擇 Xbox Game Bar 或其他錄影工具儲存的影片。FrameGuard 在本機分析已錄好的影片，依畫面變化挑選最多五段候選精華，並保留來源影片的第一條音軌。使用內建錄影且沒有手動標記時，停止錄影後也會自動分析。處理結果存放在來源影片旁的 `*-highlights-*` 資料夾。

候選片段依畫面變化選出，快速轉動鏡頭也可能被選到。這一版使用畫面變化分數，尚未辨識擊殺、救援等遊戲事件。分析和剪輯需要 FFmpeg 與 FFprobe。

## 錄影設定與手動標記

- 錄影上限為 720p、30 FPS，視訊峰值碼率設定為 5 Mbps。Windows 啟動時會試跑 NVIDIA NVENC、Intel Quick Sync、AMD AMF，選用第一個可用的編碼器，或回退到 CPU 編碼。
- 錄影時按「標記精華」。Windows 可在遊戲中按 **Ctrl+Alt+F9**。若快捷鍵已被登記，視窗會顯示提示。
- 停止錄影後，每個標記會匯出前 20 秒、後 10 秒的短片，並依實際片長裁切。需有隨 FFmpeg 提供的 `ffprobe`。若剪輯失敗，原始 MP4 仍會保留。
- 輸出資料夾內的 `timeline.json` 使用秒為單位，包含原始影片名稱、長度、標記時間、剪輯起訖和對應短片檔名，可交給其他剪輯或 AI 工具使用。
- Windows 使用桌面擷取。遊戲可先使用無邊框視窗模式。實際錄影負擔依遊戲與硬體而異。

## 測試

```sh
python3 -m unittest discover -s tests -t . -v
```

只用 Python 標準函式庫。測試涵蓋精華挑選規則（門檻、相隔 30 秒、最多五段、依時間排序）、手動標記的剪輯範圍與 `timeline.json`、剪輯失敗時不留下半成品資料夾，以及各平台的錄影來源設定。匯出測試需要 PATH 上有 FFmpeg 與 FFprobe，沒有時會略過；平台設定測試需要 Tkinter。GitHub Actions 在 Windows、macOS 與 Linux 上執行。
