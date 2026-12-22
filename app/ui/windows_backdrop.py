"""Windows 11 system Acrylic backdrop integration.

Qt supplies the translucent surface; DWM blurs the desktop and the windows below
it on supported Windows 11 builds. Where there is no Acrylic, the window paints a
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


def _keep_frame_active(hwnd: int) -> None:
    """Make DWM blur what is below the window, whether or not the window has the focus.

    DWM blurs only below a window whose frame is active and paints plain grey below any
    other one. It learns the state from DefWindowProc, but Qt 6.10 and later keep
    WM_NCACTIVATE of a frameless window to themselves (QTBUG-127116), so DWM would take
    this window for inactive even while it is in use. The real focus does not change.
    """
    def_window_proc = ctypes.WinDLL("user32").DefWindowProcW
    def_window_proc.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    def_window_proc.restype = ctypes.c_ssize_t
    # WM_NCACTIVATE=0x0086, 1: active, -1: without painting a frame.
    def_window_proc(hwnd, 0x0086, 1, -1)


def apply_system_acrylic(hwnd: int) -> bool:
    """Put DWM Desktop Acrylic behind a native window and round its corners; return whether the Acrylic is there.

    To be repeated when the window is shown or its focus changes: DWM may have lost the
    active frame, and the user may have turned the transparency effects on or off.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    enabled = _transparency_effects_enabled()
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        set_attribute = dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        set_attribute.restype = ctypes.c_long

        # DWMWA_WINDOW_CORNER_PREFERENCE=33: DWMWCP_ROUND=2 rounds the corners like a
        # native Windows 11 window (8 DIP) and clips the Acrylic with them. The
        # attribute exists only from build 22000; older Windows leaves the corners
        # square (or, over the fallback gradient, painted round by the window itself).
        corners = ctypes.c_int(2)
        set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(33),
            ctypes.byref(corners),
            ctypes.sizeof(corners),
        )
        # DWMWA_BORDER_COLOR=34: COLOR_NONE keeps DWM from drawing its own border line
        # over the edge the window paints itself.
        border_color = ctypes.c_uint(0xFFFFFFFE)
        set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(34),
            ctypes.byref(border_color),
            ctypes.sizeof(border_color),
        )

        # DWMWA_SYSTEMBACKDROP_TYPE=38: DWMSBT_TRANSIENTWINDOW=3 (Desktop Acrylic), DWMSBT_NONE=1.
        backdrop_type = ctypes.c_int(3 if enabled else 1)
        result = set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(38),
            ctypes.byref(backdrop_type),
            ctypes.sizeof(backdrop_type),
        )
        if result != 0 or not enabled:
            return False

        # DWMWA_USE_IMMERSIVE_DARK_MODE=20.
        dark_mode = ctypes.c_int(1)
        set_attribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(20),
            ctypes.byref(dark_mode),
            ctypes.sizeof(dark_mode),
        )
        _keep_frame_active(hwnd)
        return True
    except (AttributeError, OSError, TypeError, ValueError):
        return False
