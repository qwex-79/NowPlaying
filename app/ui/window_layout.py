"""Compose the main window's widget tree and connect its user-facing controls."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from .theme import CONTROL_RADIUS, GAP, MARGIN, SMALL_GAP, STYLE
from .widgets import (
    AeroBackground, DisclosureRow, GlassPanel, GlassSwitch, LogoMark, StatusBadge, SwitchRow, WindowButton,
)

CONTROL_HEIGHT = 36


def build_main_layout(window) -> None:
    """Build the complete monitoring, settings and Discogs interface."""
    root = AeroBackground()
    root.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    window.setCentralWidget(root)

    outer = QVBoxLayout(root)
    outer.setContentsMargins(MARGIN, GAP, MARGIN, GAP)
    outer.setSpacing(GAP)
    outer.addLayout(_header(window))
    outer.addWidget(_monitoring_card(window))
    outer.addWidget(_settings_card(window))

    # Room for two lines: the reason of a failure rarely fits into one.
    window.footer_status = QLabel("Готово")
    window.footer_status.setObjectName("footer")
    window.footer_status.setWordWrap(True)
    window.footer_status.setMinimumHeight(34)
    window.footer_status.setContentsMargins(MARGIN, 0, MARGIN, 0)
    outer.addWidget(window.footer_status)
    window.setStyleSheet(STYLE)


def _header(window) -> QHBoxLayout:
    """Product identity and window controls."""
    brand = QLabel("NowPlaying")
    brand.setObjectName("brand")
    subtitle = QLabel("Discord Rich Presence")
    subtitle.setObjectName("eyebrow")
    names = QVBoxLayout()
    names.setSpacing(0)
    names.addWidget(brand)
    names.addWidget(subtitle)

    minimize = WindowButton("minimize", "Свернуть")
    minimize.clicked.connect(window.showMinimized)
    close = WindowButton("close", "Скрыть в трей")
    close.clicked.connect(window.close_to_tray)

    header = QHBoxLayout()
    header.setSpacing(SMALL_GAP)
    header.addWidget(LogoMark())
    header.addLayout(names)
    header.addStretch(1)
    header.addWidget(minimize)
    header.addWidget(close)
    return header


def _monitoring_card(window) -> GlassPanel:
    """Monitoring state with its switch, and below it the health of the components.

    Every badge is driven by monitor events, never guessed.
    """
    card = GlassPanel()
    layout = QVBoxLayout(card)
    halo = GlassSwitch.HALO  # the switch itself, not its halo, ends at the margin
    layout.setContentsMargins(MARGIN, GAP, MARGIN - halo, MARGIN)
    layout.setSpacing(SMALL_GAP)

    window.monitor_state = QLabel("Мониторинг остановлен")
    window.monitor_state.setObjectName("heroTitle")
    window.monitor_button = GlassSwitch("Включить мониторинг")
    window.monitor_button.setObjectName("primaryButton")
    window.monitor_button.setProperty("running", False)
    window.monitor_button.clicked.connect(window.toggle_monitoring)
    top = QHBoxLayout()
    top.addWidget(window.monitor_state)
    top.addStretch(1)
    top.addWidget(window.monitor_button)
    layout.addLayout(top)

    window.media_pill = StatusBadge("Media")
    window.connection_pill = StatusBadge("Discord RPC")
    window.cover_pill = StatusBadge("Обложка")
    window.diag_media = window.media_pill.state_label
    window.diag_discord = window.connection_pill.state_label
    window.diag_cover = window.cover_pill.state_label
    badges = QHBoxLayout()
    badges.setContentsMargins(0, 0, halo, 0)
    badges.setSpacing(GAP)
    for badge in (window.media_pill, window.connection_pill, window.cover_pill):
        badges.addWidget(badge, 1)
    layout.addLayout(badges)
    return card


def _settings_card(window) -> GlassPanel:
    """Settings, one per row, and the expandable Discogs section."""
    card = GlassPanel()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(0, 4, 0, 4)
    layout.setSpacing(0)

    window.show_paused = SwitchRow("Активность на паузе")
    window.show_paused.setToolTip("Сохранять Discord Rich Presence, когда воспроизведение приостановлено.")
    window.show_paused.setChecked(window.config_data["show_when_paused"])
    window.autorun = SwitchRow("Автозапуск Windows")
    window.autorun.setChecked(window.config_data["start_with_windows"])
    window.discogs_toggle = DisclosureRow("Discogs API", "Настроить", "Скрыть")
    window.discogs_toggle.setObjectName("secondaryButton")
    window.show_paused.toggled.connect(window._settings_changed)
    window.autorun.toggled.connect(window._autostart_changed)
    window.discogs_toggle.toggled.connect(window._toggle_discogs_panel)

    layout.addWidget(window.show_paused)
    layout.addLayout(_hairline())
    layout.addWidget(window.autorun)
    layout.addLayout(_hairline())
    layout.addWidget(window.discogs_toggle)

    window.discogs_panel = _discogs_panel(window)
    window.discogs_panel.setVisible(False)
    layout.addWidget(window.discogs_panel)
    return card


def _hairline() -> QHBoxLayout:
    line = QFrame()
    line.setObjectName("hairline")
    line.setFixedHeight(1)
    row = QHBoxLayout()
    row.setContentsMargins(MARGIN, 0, MARGIN, 0)
    row.addWidget(line)
    return row


def _discogs_panel(window) -> GlassPanel:
    """Token form. The token is encrypted with Windows DPAPI on save."""
    panel = GlassPanel(CONTROL_RADIUS)
    panel.setContentsMargins(MARGIN, 2, MARGIN, GAP)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(GAP, SMALL_GAP, GAP, GAP)
    layout.setSpacing(SMALL_GAP)
    heading = QLabel("Personal access token")
    heading.setObjectName("eyebrow")
    layout.addWidget(heading)

    window.discogs_token_input = QLineEdit()
    window.discogs_token_input.setObjectName("tokenInput")
    window.discogs_token_input.setPlaceholderText("Вставь токен Discogs")
    window.discogs_token_input.setEchoMode(QLineEdit.EchoMode.Password)
    window.discogs_token_input.setText(str(window.config_data.get("discogs_token", "")))
    window.discogs_token_input.setClearButtonEnabled(True)
    window.discogs_token_input.setFixedHeight(CONTROL_HEIGHT)
    window.discogs_show_button = _button("Показать", window._toggle_discogs_secret_visibility)
    token_row = QHBoxLayout()
    token_row.setSpacing(SMALL_GAP)
    token_row.addWidget(window.discogs_token_input, 1)
    token_row.addWidget(window.discogs_show_button)
    layout.addLayout(token_row)

    window.discogs_save_button = _button("Сохранить", window._save_discogs_token)
    window.discogs_test_button = _button("Проверить подключение", window._test_discogs_token)
    window.discogs_get_token_button = _button(
        "Получить токен ↗",
        lambda: QDesktopServices.openUrl(QUrl("https://www.discogs.com/settings/developers")),
        "linkButton",
    )
    actions_row = QHBoxLayout()
    actions_row.setSpacing(SMALL_GAP)
    actions_row.addWidget(window.discogs_save_button)
    actions_row.addWidget(window.discogs_test_button)
    actions_row.addStretch(1)
    actions_row.addWidget(window.discogs_get_token_button)
    layout.addLayout(actions_row)

    window.discogs_hint = QLabel("Токен хранится локально в зашифрованном виде (Windows DPAPI).")
    window.discogs_hint.setObjectName("mutedHint")
    window.discogs_hint.setWordWrap(True)
    layout.addWidget(window.discogs_hint)
    return panel


def _button(text: str, callback, name: str = "smallButton") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setFixedHeight(CONTROL_HEIGHT)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # no focus outline after a click
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(callback)
    return button
