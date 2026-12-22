"""Temporary: what does the window of the frozen program look like?"""
import base64, ctypes, os, subprocess, sys, time
from ctypes import wintypes
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageGrab
from report import notice

data = Path(os.environ["RUNNER_TEMP"]) / "shot"; data.mkdir(exist_ok=True)
user32 = ctypes.windll.user32
ctypes.windll.shcore.SetProcessDpiAwareness(2)
p = subprocess.Popen([sys.argv[1]], env={**os.environ, "LOCALAPPDATA": str(data)})
found = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def visit(hwnd, _):
    text = ctypes.create_unicode_buffer(200); user32.GetWindowTextW(hwnd, text, 200)
    if text.value.startswith("NowPlaying 1") and user32.IsWindowVisible(hwnd): found.append((hwnd, text.value))
    return True
for _ in range(120):
    found.clear(); user32.EnumWindows(visit, 0)
    if found: break
    time.sleep(0.5)
time.sleep(6)
try:
    hwnd, title = found[0]
    rect = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(rect))
    icon = user32.SendMessageW(hwnd, 0x7F, 1, 0)
    image = ImageGrab.grab((rect.left, rect.top, rect.right, rect.bottom)).convert("RGB")
    image.thumbnail((640, 640))
    buffer = BytesIO(); image.save(buffer, "WEBP", quality=55, method=6)
    text = base64.b64encode(buffer.getvalue()).decode()
    notice("окно", f"{title!r} {rect.right - rect.left}x{rect.bottom - rect.top} WM_GETICON={icon} webp={len(buffer.getvalue())}", "warning")
    notice("снимок", text)
except Exception as error:
    notice("окно", f"{error!r} найдено: {found}", "warning")
finally:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
