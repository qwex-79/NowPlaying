from __future__ import annotations

import queue
import threading
import time
from typing import Any

import pystray
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QMainWindow, QWidget

from app.core.monitor import monitor_worker
from app.infrastructure.single_instance import SingleInstance
from app.services.settings import load_config, save_config, set_autostart
from app.services.discogs_service import validate_discogs_token
from app.version import __version__
from app.ui.windows_backdrop import apply_system_acrylic
from app.ui.window_layout import build_main_layout
from app.ui.widgets import tray_image

EXIT_TIMEOUT_SECONDS = 5.0


class App(QMainWindow):

    def __init__(self, start_minimized: bool = False, instance: SingleInstance | None = None):
        super().__init__()
        self.setWindowTitle(f"NowPlaying {__version__}")
        self.setMinimumSize(590, 450)
        self.resize(660, 480)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        # Qt requires this attribute before the native window is shown. Combined
        # with DWM_SYSTEMBACKDROP_TYPE this exposes genuine system Acrylic on Win11.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.config_data = load_config()
        self.events: queue.Queue = queue.Queue()
        self.actions: queue.Queue = queue.Queue()
        self.stop_event: threading.Event | None = None
        self.worker_thread: threading.Thread | None = None
        self.runtime_config: dict[str, Any] | None = None
        self.tray: pystray.Icon | None = None
        self.instance = instance
        self.closing = False
        self.close_deadline = 0.0
        self._drag_pos = None
        self.backdrop_enabled = False
        self.discogs_test_running = False

        self._build_ui()
        try:
            save_config(self.config_data)
        except OSError as error:
            self.set_status(f"Не удалось сохранить настройки: {error}")
        self._start_tray()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_queues)
        self.timer.start(150)

        if self.config_data["start_with_windows"]:
            try:
                set_autostart(True)
            except OSError as error:
                self.set_status(f"Автозапуск: {error}")

        QTimer.singleShot(250, self.start_monitoring)
        if start_minimized:
            QTimer.singleShot(100, self.hide)

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        if not self.backdrop_enabled:
            self.backdrop_enabled = apply_system_acrylic(int(self.winId()))
            if self.backdrop_enabled:
                self.setProperty("backdrop", "acrylic")
            else:
                self.setProperty("backdrop", "fallback")
            self.style().unpolish(self)
            self.style().polish(self)

    def _build_ui(self) -> None:
        build_main_layout(self)

    @staticmethod
    def _refresh_style(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    @classmethod
    def _set_service_state(cls, label: QLabel, text: str, state: str) -> None:
        label.setText(f"●  {text}")
        label.setProperty("state", state)
        cls._refresh_style(label)

    def _set_monitor_visual_state(self, state: str) -> None:
        if state == "running":
            self.monitor_button.setText("ОСТАНОВИТЬ МОНИТОРИНГ")
            self.monitor_button.setEnabled(True)
            self.monitor_button.setProperty("running", True)
            self.monitor_state.setText("Мониторинг включён")
        elif state == "stopping":
            self.monitor_button.setText("ОСТАНАВЛИВАЕМ…")
            self.monitor_button.setEnabled(False)
            self.monitor_button.setProperty("running", True)
            self.monitor_state.setText("Останавливаю мониторинг…")
        else:
            self.monitor_button.setText("ВКЛЮЧИТЬ МОНИТОРИНГ")
            self.monitor_button.setEnabled(True)
            self.monitor_button.setProperty("running", False)
            self.monitor_state.setText("Мониторинг остановлен")
        self._refresh_style(self.monitor_button)

    def set_status(self, message: str) -> None:
        # The footer is operational status only. RPC has its own independent pill.
        self.footer_status.setText(message)

    def _collect_config(self) -> dict[str, Any]:
        config = {
            "show_when_paused": self.show_paused.isChecked(),
            "start_with_windows": self.autorun.isChecked(),
            "discogs_token": self.discogs_token_input.text().strip(),
        }
        preserved = self.config_data.get("_discogs_token_dpapi_preserve")
        if preserved:
            config["_discogs_token_dpapi_preserve"] = preserved
        return config

    def _toggle_discogs_panel(self, expanded: bool) -> None:
        self.discogs_panel.setVisible(expanded)
        self.discogs_toggle.setText(
            "DISCOGS API  ·  СКРЫТЬ  ▴" if expanded else "DISCOGS API  ·  НАСТРОИТЬ  ▾"
        )

        # The expanded panel contains a token row, a separate action row and
        # a hint. A fixed 585px window was shorter than the real layout on
        # common DPI/font settings, so Qt compressed the panel and controls
        # visually collided. Size from the live layout instead of guessing.
        central = self.centralWidget()
        layout = central.layout() if central is not None else None
        if layout is not None:
            layout.invalidate()
            layout.activate()
            required_height = layout.sizeHint().height() + 4
        else:
            required_height = 585

        if expanded:
            required_height = max(585, required_height)
            self.setMinimumHeight(required_height)
            if self.height() < required_height:
                self.resize(self.width(), required_height)
        else:
            self.setMinimumHeight(450)
            self.resize(self.width(), 480)

    def _toggle_discogs_secret_visibility(self) -> None:
        visible = self.discogs_token_input.echoMode() == QLineEdit.EchoMode.Password
        self.discogs_token_input.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self.discogs_show_button.setText("СКРЫТЬ" if visible else "ПОКАЗАТЬ")

    def _save_discogs_token(self) -> bool:
        self.config_data = self._collect_config()
        # Saving an empty field removes the token, even one that could not be decrypted.
        self.config_data.pop("_discogs_token_dpapi_preserve", None)
        try:
            save_config(self.config_data)
        except (OSError, ValueError) as error:
            self.set_status(f"Не удалось сохранить Discogs token: {error}")
            return False
        if self.runtime_config is not None:
            self.runtime_config["discogs_token"] = self.config_data["discogs_token"]
        self.set_status(
            "Discogs token сохранён в зашифрованном виде"
            if self.config_data["discogs_token"] else "Discogs token удалён"
        )
        return True

    def _test_discogs_token(self) -> None:
        token = self.discogs_token_input.text().strip()
        if not token:
            self.set_status("Сначала вставь Discogs personal access token")
            return
        if self.discogs_test_running:
            return
        if not self._save_discogs_token():
            return
        self.discogs_test_running = True
        self.discogs_test_button.setEnabled(False)
        self.discogs_test_button.setText("ПРОВЕРКА…")
        self.set_status("Проверяю авторизацию Discogs…")
        threading.Thread(
            target=self._discogs_test_worker,
            args=(token,),
            name="DiscogsTokenCheck",
            daemon=True,
        ).start()

    def _discogs_test_worker(self, token: str) -> None:
        try:
            username = validate_discogs_token(token)
            self.events.put(("discogs_test", True, username))
        except Exception as error:
            detail = " ".join(str(error).split())[:160]
            self.events.put(("discogs_test", False, detail or type(error).__name__))

    def _settings_changed(self) -> None:
        self.config_data = self._collect_config()
        if self.runtime_config is not None:
            self.runtime_config.update(self.config_data)
        try:
            save_config(self.config_data)
            self.set_status("Настройки сохранены")
        except OSError as error:
            self.set_status(f"Не удалось сохранить настройки: {error}")

    def _autostart_changed(self, enabled: bool) -> None:
        try:
            set_autostart(enabled)
            self._settings_changed()
        except (OSError, ImportError) as error:
            self.autorun.blockSignals(True)
            self.autorun.setChecked(not enabled)
            self.autorun.blockSignals(False)
            self.set_status(f"Не удалось изменить автозапуск: {error}")

    def toggle_monitoring(self) -> None:
        if self.worker_thread is not None and self.worker_thread.is_alive():
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def start_monitoring(self) -> None:
        if self.worker_thread is not None and self.worker_thread.is_alive():
            return
        self.config_data = self._collect_config()
        try:
            save_config(self.config_data)
        except OSError as error:
            self.set_status(f"Не удалось сохранить настройки: {error}")

        self.stop_event = threading.Event()
        self.runtime_config = self.config_data.copy()
        self.worker_thread = threading.Thread(
            target=monitor_worker,
            args=(self.runtime_config, self.stop_event, self.events),
            name="MediaMonitor",
            daemon=True,
        )
        self.worker_thread.start()
        self._set_monitor_visual_state("running")
        self.set_status("Запуск служб…")

    def stop_monitoring(self) -> None:
        if self.stop_event is None:
            self._set_monitor_visual_state("stopped")
            return
        self.stop_event.set()
        self._set_monitor_visual_state("stopping")
        self.set_status("Останавливаю мониторинг…")

    def _poll_queues(self) -> None:
        if self.closing:
            self._finish_close_when_ready()
            return

        if self.instance is not None and self.instance.show_requested():
            self.actions.put("show")

        while True:
            try:
                action = self.actions.get_nowait()
            except queue.Empty:
                break
            if action == "show":
                self.showNormal()
                self.raise_()
                self.activateWindow()
            elif action == "exit":
                self._begin_close()
                return

        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind, *values = event

            if kind == "discogs_test":
                success, detail = values
                self.discogs_test_running = False
                self.discogs_test_button.setEnabled(True)
                self.discogs_test_button.setText("ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ")
                if success:
                    self.discogs_hint.setText(f"Авторизация успешна. Аккаунт: {detail}")
                    self.set_status(f"Discogs API подключён: {detail}")
                else:
                    self.discogs_hint.setText(f"Ошибка проверки: {detail}")
                    self.set_status(f"Discogs API: {detail}")
                continue

            if kind == "track":
                # Track details are deliberately not shown in this control utility.
                continue
            if kind == "source":
                active = values[0] != "Источник: —"
                self._set_service_state(
                    self.diag_media,
                    f"Windows Media Session     {'Сессия активна' if active else 'Нет активной сессии'}",
                    "ok" if active else "neutral",
                )
            elif kind == "media_state":
                self._set_service_state(
                    self.diag_media,
                    f"Windows Media Session     {values[1]}",
                    values[0],
                )
            elif kind == "cover_state":
                self._set_service_state(
                    self.diag_cover,
                    f"Получение обложек     {values[1]}",
                    values[0],
                )
            elif kind == "cover":
                self._set_service_state(self.diag_cover, "Получение обложек     Отправлена в Discord", "ok")
            elif kind == "rpc":
                state, message = values
                service_state = "ok" if state == "connected" else ("neutral" if state == "stopped" else "error")
                self._set_service_state(self.diag_discord, f"Discord RPC     {message}", service_state)
                pill_state = "ok" if state == "connected" else ("pending" if state == "stopped" else "error")
                pill_text = "RPC ПОДКЛЮЧЁН" if state == "connected" else ("RPC ОСТАНОВЛЕН" if state == "stopped" else "RPC НЕДОСТУПЕН")
                self.connection_pill.setText(f"●  {pill_text}")
                self.connection_pill.setProperty("state", pill_state)
                self._refresh_style(self.connection_pill)
            elif kind == "status":
                self.set_status(values[0])
            elif kind == "fatal":
                self.stop_monitoring()
                self._set_service_state(self.diag_media, "Windows Media Session     Ошибка запуска", "error")
                self.set_status(values[0])  # last, so that nothing replaces the reason

        if self.worker_thread is not None and not self.worker_thread.is_alive():
            self._set_monitor_visual_state("stopped")
            self.worker_thread = None
            self.stop_event = None
            self.runtime_config = None

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem("Открыть", self._tray_show, default=True),
            pystray.MenuItem("Выход", self._tray_exit),
        )
        self.tray = pystray.Icon("NowPlaying", tray_image(), "NowPlaying", menu)
        self.tray.run_detached()

    def _tray_show(self, _icon, _item) -> None:
        self.actions.put("show")

    def _tray_exit(self, _icon, _item) -> None:
        self.actions.put("exit")

    def close_to_tray(self) -> None:
        self.hide()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        event.ignore()
        self.hide()

    def _begin_close(self) -> None:
        if self.closing:
            return
        self.closing = True
        self.close_deadline = time.monotonic() + EXIT_TIMEOUT_SECONDS
        self.hide()
        if self.instance is not None:
            self.instance.release()
        if self.stop_event is not None:
            self.stop_event.set()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        self._finish_close_when_ready()

    def _finish_close_when_ready(self) -> None:
        # The worker is a daemon thread: one that is stuck does not keep the application running.
        still_working = self.worker_thread is not None and self.worker_thread.is_alive()
        if still_working and time.monotonic() < self.close_deadline:
            QTimer.singleShot(100, self._finish_close_when_ready)
            return
        QApplication.quit()

    def mousePressEvent(self, event):  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802 - Qt override
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt override
        self._drag_pos = None
