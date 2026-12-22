"""Compose the main window's widget tree and connect its user-facing controls."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout,
)

from .theme import STYLE
from .widgets import AeroBackground, GlassPanel


def build_main_layout(window) -> None:
    """Build the complete monitoring, settings and Discogs interface."""
    root = AeroBackground()
    root.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    window.setCentralWidget(root)

    outer = QVBoxLayout(root)
    outer.setContentsMargins(20, 14, 20, 14)
    outer.setSpacing(9)

    # Header: product identity, independent RPC connection state, window controls.
    header = QHBoxLayout()
    header.setSpacing(9)
    brand_box = QVBoxLayout()
    brand_box.setContentsMargins(0, 0, 0, 0)
    brand_box.setSpacing(0)
    brand = QLabel("◉  NOWPLAYING")
    brand.setObjectName("brand")
    subtitle = QLabel("DISCORD RICH PRESENCE")
    subtitle.setObjectName("eyebrow")
    brand_box.addWidget(brand)
    brand_box.addWidget(subtitle)
    header.addLayout(brand_box)
    header.addStretch(1)

    window.connection_pill = QLabel("●  RPC ОЖИДАЕТ")
    window.connection_pill.setObjectName("pill")
    window.connection_pill.setProperty("state", "pending")
    header.addWidget(window.connection_pill)

    for symbol, callback in (("—", window.showMinimized), ("×", window.close_to_tray)):
        button = QPushButton(symbol)
        button.setObjectName("windowButton")
        button.setFixedSize(34, 32)
        button.clicked.connect(callback)
        header.addWidget(button)
    outer.addLayout(header)

    # Main action. Fixed card height and a fixed button height prevent the
    # layout from squeezing the lower half of the button on short displays.
    hero = GlassPanel()
    hero.setMinimumHeight(126)
    hero_layout = QVBoxLayout(hero)
    hero_layout.setContentsMargins(18, 11, 18, 13)
    hero_layout.setSpacing(6)
    eyebrow = QLabel("МОНИТОРИНГ МЕДИАСЕССИЙ")
    eyebrow.setObjectName("eyebrow")
    hero_layout.addWidget(eyebrow)

    window.monitor_state = QLabel("Мониторинг остановлен")
    window.monitor_state.setObjectName("heroTitle")
    hero_layout.addWidget(window.monitor_state)

    window.monitor_button = QPushButton("ВКЛЮЧИТЬ МОНИТОРИНГ")
    window.monitor_button.setObjectName("primaryButton")
    window.monitor_button.setProperty("running", False)
    window.monitor_button.setMinimumHeight(48)
    window.monitor_button.setMaximumHeight(48)
    window.monitor_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    window.monitor_button.clicked.connect(window.toggle_monitoring)
    hero_layout.addWidget(window.monitor_button)
    outer.addWidget(hero)

    # Component health: each state is driven by monitor events, never guessed.
    services = GlassPanel()
    services.setMinimumHeight(113)
    service_layout = QVBoxLayout(services)
    service_layout.setContentsMargins(16, 10, 16, 11)
    service_layout.setSpacing(6)
    service_heading = QLabel("СОСТОЯНИЕ КОМПОНЕНТОВ")
    service_heading.setObjectName("eyebrow")
    service_layout.addWidget(service_heading)

    window.diag_media = QLabel("●  Windows Media Session     Ожидание")
    window.diag_discord = QLabel("●  Discord RPC     Ожидание")
    window.diag_cover = QLabel("●  Получение обложек     Ожидание")
    for label in (window.diag_media, window.diag_discord, window.diag_cover):
        label.setObjectName("serviceState")
        label.setProperty("state", "pending")
        service_layout.addWidget(label)
    outer.addWidget(services)

    # Keep only controls with a real, understandable effect.
    settings = GlassPanel()
    settings.setMinimumHeight(62)
    settings_layout = QVBoxLayout(settings)
    settings_layout.setContentsMargins(16, 9, 16, 10)
    settings_layout.setSpacing(5)
    settings_heading = QLabel("НАСТРОЙКИ")
    settings_heading.setObjectName("eyebrow")
    settings_layout.addWidget(settings_heading)

    options = QHBoxLayout()
    options.setSpacing(22)
    window.show_paused = QCheckBox("Активность на паузе")
    window.show_paused.setToolTip("Сохранять Discord Rich Presence, когда воспроизведение приостановлено.")
    window.show_paused.setChecked(window.config_data["show_when_paused"])
    window.autorun = QCheckBox("Автозапуск Windows")
    window.autorun.setChecked(window.config_data["start_with_windows"])
    options.addWidget(window.show_paused)
    options.addWidget(window.autorun)
    options.addStretch(1)
    settings_layout.addLayout(options)
    outer.addWidget(settings)

    window.show_paused.toggled.connect(window._settings_changed)
    window.autorun.toggled.connect(window._autostart_changed)

    # Discogs credentials live in an expandable section so the main screen
    # remains compact. The token is encrypted with Windows DPAPI on save.
    window.discogs_toggle = QPushButton("DISCOGS API  ·  НАСТРОИТЬ  ▾")
    window.discogs_toggle.setObjectName("secondaryButton")
    window.discogs_toggle.setCheckable(True)
    window.discogs_toggle.toggled.connect(window._toggle_discogs_panel)
    outer.addWidget(window.discogs_toggle)

    window.discogs_panel = GlassPanel()
    window.discogs_panel.setVisible(False)
    discogs_layout = QVBoxLayout(window.discogs_panel)
    discogs_layout.setContentsMargins(14, 11, 14, 12)
    discogs_layout.setSpacing(7)
    discogs_heading = QLabel("PERSONAL ACCESS TOKEN")
    discogs_heading.setObjectName("eyebrow")
    discogs_layout.addWidget(discogs_heading)

    token_row = QHBoxLayout()
    token_row.setSpacing(7)
    window.discogs_token_input = QLineEdit()
    window.discogs_token_input.setObjectName("tokenInput")
    window.discogs_token_input.setPlaceholderText("Вставь personal access token Discogs")
    window.discogs_token_input.setEchoMode(QLineEdit.EchoMode.Password)
    window.discogs_token_input.setText(str(window.config_data.get("discogs_token", "")))
    window.discogs_token_input.setClearButtonEnabled(True)
    window.discogs_token_input.setFixedHeight(42)
    token_row.addWidget(window.discogs_token_input, 1)

    window.discogs_show_button = QPushButton("ПОКАЗАТЬ")
    window.discogs_show_button.setObjectName("smallButton")
    window.discogs_show_button.clicked.connect(window._toggle_discogs_secret_visibility)
    token_row.addWidget(window.discogs_show_button)
    discogs_layout.addLayout(token_row)

    actions_row = QHBoxLayout()
    actions_row.setSpacing(8)
    window.discogs_save_button = QPushButton("СОХРАНИТЬ")
    window.discogs_save_button.setObjectName("smallButton")
    window.discogs_save_button.clicked.connect(window._save_discogs_token)
    window.discogs_test_button = QPushButton("ПРОВЕРИТЬ ПОДКЛЮЧЕНИЕ")
    window.discogs_test_button.setObjectName("smallButton")
    window.discogs_test_button.clicked.connect(window._test_discogs_token)
    window.discogs_get_token_button = QPushButton("ПОЛУЧИТЬ ТОКЕН ↗")
    window.discogs_get_token_button.setObjectName("linkButton")
    window.discogs_get_token_button.clicked.connect(
        lambda: QDesktopServices.openUrl(QUrl("https://www.discogs.com/settings/developers"))
    )
    actions_row.addWidget(window.discogs_save_button)
    actions_row.addWidget(window.discogs_test_button)
    actions_row.addStretch(1)
    actions_row.addWidget(window.discogs_get_token_button)
    discogs_layout.addLayout(actions_row)

    window.discogs_hint = QLabel("Токен хранится локально в зашифрованном виде (Windows DPAPI).")
    window.discogs_hint.setObjectName("mutedHint")
    window.discogs_hint.setWordWrap(True)
    discogs_layout.addWidget(window.discogs_hint)
    outer.addWidget(window.discogs_panel)

    window.footer_status = QLabel("Готово")
    window.footer_status.setObjectName("footer")
    outer.addWidget(window.footer_status)
    window.setStyleSheet(STYLE)

