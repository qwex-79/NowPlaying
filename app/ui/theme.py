"""Measures, colours and the Qt stylesheet of the desktop interface."""

# One grid for the whole window.
MARGIN = 16  # around the content and inside the cards
GAP = 12  # between cards and between badges
SMALL_GAP = 8  # between the controls of one card
CARD_RADIUS = 16
CONTROL_RADIUS = 12
WINDOW_RADIUS = 8  # the window's own corners, as native Windows 11 windows

ACCENT = "#59DDF2"
STATE_COLORS = {"ok": "#6CF0C2", "pending": "#8CC8FF", "neutral": "#A6B6CA", "error": "#FF8A9A"}

STYLE = """
QWidget { color: rgba(255,255,255,0.92); font-family: "Segoe UI"; font-size: 13px; background: transparent; }
QToolTip, QMenu { color: #E9F1FA; background: #17243B; border: 1px solid #3C4C66; }
QMenu { padding: 4px; }
QMenu::item { padding: 6px 20px 6px 12px; border-radius: 6px; }
QMenu::item:selected { background: #2B3C59; }
QMenu::item:disabled { color: #7F8DA3; }
QMenu::separator { height: 1px; background: #3C4C66; margin: 4px 8px; }

QLabel#brand, QLabel#heroTitle { font-size: 17px; font-weight: 600; }
QLabel#badgeTitle { font-weight: 600; }
QLabel#eyebrow, QLabel#serviceState, QLabel#footer, QLabel#mutedHint { color: rgba(255,255,255,0.75); font-size: 12px; }
QLabel#serviceState { color: rgba(255,255,255,0.80); }
QLabel#serviceState[state="error"] { color: #FFBAC4; }
QFrame#hairline { background: rgba(255,255,255,0.09); }

QLineEdit#tokenInput {
    background: rgba(3,10,24,0.38); border: 1px solid rgba(255,255,255,0.14);
    border-radius: 12px; padding: 0 10px; selection-background-color: #2C7FA8;
}
QLineEdit#tokenInput:focus { border-color: rgba(89,221,242,0.75); }

QPushButton#smallButton {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(255,255,255,0.17), stop:1 rgba(255,255,255,0.08));
    border: 1px solid rgba(255,255,255,0.14);
    border-top-color: rgba(255,255,255,0.22); border-left-color: rgba(255,255,255,0.22);
    border-radius: 12px; padding: 0 14px; font-weight: 600;
}
QPushButton#smallButton:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(255,255,255,0.25), stop:1 rgba(255,255,255,0.13));
}
QPushButton#smallButton:pressed { background: rgba(255,255,255,0.09); }
QPushButton#smallButton:focus { border-color: rgba(89,221,242,0.75); }
QPushButton#smallButton:disabled { color: rgba(255,255,255,0.45); background: rgba(255,255,255,0.06); }
QPushButton#linkButton { color: #9FE6F5; border: none; font-weight: 600; }
QPushButton#linkButton:hover, QPushButton#linkButton:focus { color: #FFFFFF; }
"""
