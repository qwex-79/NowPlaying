"""Windows 11 system Acrylic backdrop integration.

Qt supplies the translucent surface; DWM supplies the actual desktop backdrop
blur on supported Windows 11 builds. Where there is no blur, the window paints a
background of its own: see AeroBackground.
"""
from __future__ import annotations

import ctypes
import sys


def _transparency_effects_enabled() -> bool:
    """Read the switch from Windows settings: without it DWM paints plain grey instead of the blur."""
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:  # never changed, so still on
        return True


def apply_system_acrylic(hwnd: int) -> bool:
    """Enable DWM Desktop Acrylic for a native window; return whether it worked."""
    if sys.platform != "win32" or not hwnd or not _transparency_effects_enabled():
        return False
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        set_attribute = dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        set_attribute.restype = ctypes.c_long

        # DWMWA_SYSTEMBACKDROP_TYPE=38, DWMSBT_TRANSIENTWINDOW=3 (Desktop Acrylic).
        backdrop_type = ctypes.c_int(3)
        result = set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(38),
            ctypes.byref(backdrop_type),
            ctypes.sizeof(backdrop_type),
        )
        if result != 0:
            return False

        # DWMWA_USE_IMMERSIVE_DARK_MODE=20.
        dark_mode = ctypes.c_int(1)
        set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(20),
            ctypes.byref(dark_mode),
            ctypes.sizeof(dark_mode),
        )
        return True
    except (AttributeError, OSError, TypeError, ValueError):
        return False
