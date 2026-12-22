"""Temporary: run the real exe against a real Windows media session and a fake Discord."""
import ctypes, json, os, queue, subprocess, sys, threading, time, traceback
from datetime import timedelta
from pathlib import Path
from uuid import UUID
from report import notice

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
EXE = str(Path(sys.argv[1]).resolve())
DATA = Path(os.environ["RUNNER_TEMP"]) / "e2e"
CAPSULE = b"winrt.interface"

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
from winrt.runtime.interop import get_activation_factory, interface_pointer, wrap_interface
from winrt.windows.media import (
    MediaPlaybackStatus, MediaPlaybackType, SystemMediaTransportControls,
    SystemMediaTransportControlsTimelineProperties,
)


def controls_for(hwnd: int) -> SystemMediaTransportControls:
    factory = get_activation_factory(SystemMediaTransportControls, UUID("ddb0472d-c911-4a1f-86d9-dc3d71a95f5a"))
    this = interface_pointer(factory)
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    get_for_window = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)
    )(table[6])
    result = ctypes.c_void_p()
    status = get_for_window(this, hwnd, UUID("99fa3ff4-1742-42a6-902e-087d41f965ec").bytes_le, ctypes.byref(result))
    if status < 0:
        raise OSError(f"GetForWindow {status & 0xffffffff:#x}")
    new = ctypes.pythonapi.PyCapsule_New
    new.restype, new.argtypes = ctypes.py_object, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    return wrap_interface(new(result, CAPSULE, None), SystemMediaTransportControls)


qt = QApplication([])
window = QWidget(); window.setWindowTitle("Fake player"); window.show()
calls: queue.Queue = queue.Queue()
out: list[str] = []
start = time.monotonic()


def say(text: str) -> None:
    out.append(f"{time.monotonic() - start:6.1f}  {text}")


def on_main(function) -> None:
    done, box = threading.Event(), []
    def call():
        try: function()
        except Exception as error: box.append(error)
        done.set()
    calls.put(call)
    assert done.wait(20), "main thread is busy"
    if box: raise box[0]


def pump() -> None:
    while not calls.empty(): calls.get()()


timer = QTimer(); timer.timeout.connect(pump); timer.start(20)


def scenario() -> None:
    from test_discord_presence import FakeDiscord, _Connection

    class SeveralInstances(FakeDiscord):
        """Like Node.js in Discord, keep four pipe instances waiting: pypresence opens the pipe three times in a row."""
        async def _listen(self):
            from asyncio.windows_events import PipeServer
            server = self.server = PipeServer(self.path)
            def accept(done=None):
                if done is not None and not done.cancelled() and done.exception() is None:
                    pipe = done.result(); server._free_instances.discard(pipe)
                    if server.closed(): pipe.close(); return
                    self.loop._make_duplex_pipe_transport(pipe, _Connection(self), extra={"addr": self.path})
                pipe = server._get_unconnected_pipe()
                if pipe is None: return
                try: self.loop._proactor.accept_pipe(pipe).add_done_callback(accept)
                except OSError: pipe.close(); self.loop.call_soon(accept)
            for _ in range(4): accept()

    controls = []
    def create():
        c = controls_for(int(window.winId()))
        c.is_enabled = c.is_play_enabled = c.is_pause_enabled = True
        controls.append(c)
    on_main(create); player = controls[0]
    say("медиасессия создана")

    def track(title, artist, album=""):
        u = player.display_updater
        u.type = MediaPlaybackType.MUSIC
        u.music_properties.title, u.music_properties.artist, u.music_properties.album_title = title, artist, album
        u.update()

    def timeline(position, duration):
        t = SystemMediaTransportControlsTimelineProperties()
        t.start_time = t.min_seek_time = timedelta(0)
        t.position = timedelta(seconds=position)
        t.end_time = t.max_seek_time = timedelta(seconds=duration)
        player.update_timeline_properties(t)

    def status(value): player.playback_status = value

    def begin():
        track("Congratulations, I Hate You", "Alesana - Topic"); timeline(60, 236); status(MediaPlaybackStatus.PLAYING)
    on_main(begin)
    began = time.monotonic()

    discord = SeveralInstances(); discord.path = r"\\.\pipe\discord-ipc-0"

    def collect(seconds, until=None):
        got, deadline = [], time.monotonic() + seconds
        while time.monotonic() < deadline:
            try: a = discord.activities.get(timeout=0.2)
            except queue.Empty: continue
            stamps = (a or {}).get("timestamps") or {}
            text = json.dumps(a, ensure_ascii=False)
            if stamps:
                text += f"   >> позиция {time.time() - stamps['start'] / 1000:.0f} с, длина {(stamps['end'] - stamps['start']) / 1000:.0f} с"
            say("Discord получил: " + text); got.append(a)
            if until and until(a): break
        return got

    DATA.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "LOCALAPPDATA": str(DATA)}
    (DATA / "NowPlaying").mkdir(exist_ok=True)
    (DATA / "NowPlaying" / "settings.json").write_text('{"show_when_paused": true}', encoding="utf-8")
    with discord:
        import pypresence.utils
        say(f"pypresence из обычного Python находит канал: {pypresence.utils.get_ipc_path()}")
        first = subprocess.Popen([EXE, "--minimized"], env=env)
        say("exe запущен")
        try:
            if not collect(90, lambda a: True): say("!!! активность не пришла")
            say("жду обложку"); collect(25, lambda a: "assets" in (a or {}))
            say("--- пауза")
            on_main(lambda: (timeline(60 + time.monotonic() - began, 236), status(MediaPlaybackStatus.PAUSED)))
            held = 60 + time.monotonic() - began
            collect(12)
            say(f"--- продолжение без обновления позиции (на самом деле {held:.0f} с)")
            on_main(lambda: status(MediaPlaybackStatus.PLAYING)); collect(6)
            say("--- перезапуск Discord"); discord.restart(); collect(14)
            say("--- название из одного символа")
            on_main(lambda: (track("7", "Prince"), timeline(0, 305))); collect(8)
            say("--- второй запуск")
            t = time.monotonic()
            second = subprocess.run([EXE], env=env, timeout=60)
            say(f"второй exe завершился за {time.monotonic() - t:.1f} с, код {second.returncode}; первый работает: {first.poll() is None}")
            names = subprocess.run(["tasklist", "/FI", "IMAGENAME eq NowPlaying.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
            say("процессы: " + " | ".join(names.split("\n")).strip())
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(first.pid)], capture_output=True)


def run() -> None:
    try: scenario()
    except BaseException: say("!!! " + traceback.format_exc())
    notice("E2E", "\n".join(out))
    log = DATA / "NowPlaying" / "now_playing.log"
    notice("журнал exe", log.read_text(encoding="utf-8")[-6000:] if log.exists() else "нет файла")
    calls.put(lambda: qt.exit(0))


threading.Thread(target=run, daemon=True).start()
qt.exec()
os._exit(0)
