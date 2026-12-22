"""One running copy per Windows session; a second launch shows the first one's window."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

EVENT_NAME = "Local\\NowPlaying.ShowWindow"
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0
ASFW_ANY = 0xFFFFFFFF


class SingleInstance:
    """A named Windows event shared by all copies of the application.

    The event existing means that a copy is running; signalling it asks that copy
    to show its window. Windows removes the event together with the process, so a
    crash cannot leave a stale lock behind.
    """

    def __init__(self, name: str = EVENT_NAME) -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateEventW.argtypes = [
            wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR,
        ]
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32 = kernel32
        ctypes.set_last_error(0)
        self._event = kernel32.CreateEventW(None, False, False, name)
        self.is_first = ctypes.get_last_error() != ERROR_ALREADY_EXISTS

    def request_show(self) -> None:
        """Ask the running copy to show its window and let it come to the front."""
        user32 = ctypes.WinDLL("user32")
        user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        user32.AllowSetForegroundWindow(ASFW_ANY)
        self._kernel32.SetEvent(self._event)

    def show_requested(self) -> bool:
        """Report a request from another copy once."""
        return bool(self._event) and (
            self._kernel32.WaitForSingleObject(self._event, 0) == WAIT_OBJECT_0
        )

    def release(self) -> None:
        """Let a new copy start while this one is still closing."""
        if self._event:
            self._kernel32.CloseHandle(self._event)
            self._event = None
