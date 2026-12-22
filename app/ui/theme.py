"""Centralized Qt stylesheet for the desktop interface."""

STYLE = """
QWidget { color: #E3F4FA; font-family: "Segoe UI"; font-size: 12px; background: transparent; }
QLabel#brand { font-size: 19px; font-weight: 750; letter-spacing: 2px; color: #F2FCFF; background: transparent; }
QLabel#eyebrow { color: rgba(145, 221, 240, 220); font-size: 9px; font-weight: 750; letter-spacing: 2px; background: transparent; }
QLabel#pill {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(56,151,169,125), stop:1 rgba(18,75,101,150));
    border: 1px solid rgba(180,242,250,130); border-top-color: rgba(235,255,255,190);
    border-radius: 14px; padding: 7px 13px; color: #C7FFF4; font-size: 10px; font-weight: 750;
}
QLabel#pill[state="error"] { color: #FFD2D8; background: rgba(124,42,60,145); border-color: rgba(255,160,176,150); }
QLabel#pill[state="pending"] { color: #C5DCE5; background: rgba(42,77,96,135); border-color: rgba(174,213,228,90); }
QPushButton#windowButton {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(180,226,241,48), stop:1 rgba(35,83,108,75));
    border: 1px solid rgba(180,228,244,76); border-top-color: rgba(230,251,255,120);
    border-radius: 10px; color: #E7F9FF; font-size: 16px;
}
QPushButton#windowButton:hover { background: rgba(114,207,234,100); border-color: rgba(210,249,255,190); }
QFrame#glassPanel {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 rgba(42,83,108,132), stop:0.28 rgba(12,42,63,148), stop:1 rgba(7,25,43,164));
    border: 1px solid rgba(167,222,240,92);
    border-top-color: rgba(221,247,255,145);
    border-left-color: rgba(196,235,248,112);
    border-radius: 17px;
}
QLabel#heroTitle { font-size: 20px; font-weight: 700; color: #F1FAFF; padding: 0; background: transparent; }
QLabel#serviceState { color: #C8E1EA; font-size: 11px; padding: 0; background: transparent; }
QLabel#serviceState[state="ok"] { color: #9BF0D2; }
QLabel#serviceState[state="error"] { color: #FF9DA9; }
QLabel#serviceState[state="pending"] { color: #C3D8E1; }
QLabel#serviceState[state="neutral"] { color: #9DB4C0; }
QLabel#footer { color: rgba(174,213,228,210); font-size: 11px; background: transparent; padding-left: 1px; }
QCheckBox { color: #D9EDF5; spacing: 8px; font-size: 11px; padding: 1px; background: transparent; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 6px; background: rgba(180,220,238,30); border: 1px solid rgba(170,224,243,145); }
QCheckBox::indicator:hover { border-color: rgba(205,246,255,230); background: rgba(112,197,223,55); }
QCheckBox::indicator:checked { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #91F0EF, stop:1 #39A9CB); border: 1px solid #C4FFFF; }
QPushButton#primaryButton {
    color: #082431;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 rgba(206,250,255,238), stop:0.12 rgba(148,231,245,232),
        stop:0.52 rgba(91,194,218,218), stop:1 rgba(41,133,171,222));
    border: 1px solid rgba(225,255,255,238);
    border-top-color: rgba(255,255,255,255);
    border-radius: 13px;
    padding: 0 16px;
    font-size: 10px; font-weight: 800; letter-spacing: 1.2px;
}
QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 rgba(232,255,255,252), stop:0.35 rgba(160,241,250,246), stop:1 rgba(72,178,207,238));
    border-color: #FFFFFF;
}
QPushButton#primaryButton:pressed { background: rgba(45,132,167,242); color: #F2FDFF; padding-top: 2px; }
QPushButton#primaryButton[running="true"] {
    color: #E7FAFF;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 rgba(43,112,142,215), stop:0.45 rgba(18,70,99,230), stop:1 rgba(10,43,70,238));
    border-color: rgba(157,222,244,175); border-top-color: rgba(222,250,255,205);
}
QPushButton#primaryButton[running="true"]:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(63,148,178,230), stop:1 rgba(18,75,103,245));
}
QPushButton#primaryButton:disabled { color: rgba(225,245,250,145); background: rgba(44,82,102,155); border-color: rgba(157,205,220,70); }
QPushButton#secondaryButton {
    color: #BDEAF5; background: rgba(35,91,116,78); border: 1px solid rgba(156,218,237,82);
    border-radius: 10px; padding: 7px 12px; font-size: 9px; font-weight: 750; letter-spacing: 1px;
}
QPushButton#secondaryButton:hover, QPushButton#secondaryButton:checked { background: rgba(65,142,169,110); border-color: rgba(207,247,255,155); }
QLineEdit#tokenInput {
    color: #ECFAFF; background: rgba(3,18,31,145); border: 1px solid rgba(155,213,233,105);
    border-top-color: rgba(220,246,255,145); border-radius: 9px;
    min-height: 36px; padding: 4px 10px; font-size: 12px;
    selection-background-color: #287F9D;
}
QLineEdit#tokenInput:focus { border-color: rgba(164,238,255,220); }
QPushButton#smallButton {
    color: #DFF8FF; background: rgba(59,129,154,105); border: 1px solid rgba(176,226,243,110);
    border-radius: 8px; padding: 7px 10px; font-size: 9px; font-weight: 750;
}
QPushButton#smallButton:hover { background: rgba(84,169,195,145); }
QPushButton#smallButton:disabled { color: rgba(220,242,248,125); background: rgba(37,67,82,100); }
QPushButton#linkButton { color: #9EDDF0; background: transparent; border: none; padding: 6px; font-size: 9px; font-weight: 700; }
QPushButton#linkButton:hover { color: #E5FAFF; }
QLabel#mutedHint { color: rgba(183,216,228,190); font-size: 10px; background: transparent; }
"""
