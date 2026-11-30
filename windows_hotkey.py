"""Listen for Ctrl+Alt+F9 through the Windows global hotkey API."""

from queue import SimpleQueue
from threading import Event, Thread
import time


class WindowsHotkey:
    def __init__(self):
        self.events = SimpleQueue()
        self.closed = Event()
        Thread(target=self.listen, daemon=True).start()

    def listen(self):
        from ctypes import byref, windll
        from ctypes.wintypes import MSG

        user32 = windll.user32
        hotkey_id = 1
        modifiers = 0x0001 | 0x0002 | 0x4000  # Alt, Ctrl, no repeat
        if not user32.RegisterHotKey(None, hotkey_id, modifiers, 0x78):
            self.events.put(None)
            return
        message = MSG()
        try:
            while not self.closed.is_set():
                while user32.PeekMessageW(byref(message), None, 0x0312, 0x0312, 1):
                    self.events.put(time.monotonic())
                self.closed.wait(0.02)
        finally:
            user32.UnregisterHotKey(None, hotkey_id)
