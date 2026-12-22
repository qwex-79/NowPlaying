"""Painted glass widgets and the system-tray icon.

Everything is drawn with vectors in logical pixels, so it stays sharp at any DPI.
"""
from __future__ import annotations

import random

from PIL import Image, ImageDraw
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import (
    QBrush, QColor, QGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QCheckBox, QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .theme import ACCENT, CARD_RADIUS, CONTROL_RADIUS, GAP, MARGIN, STATE_COLORS, WINDOW_RADIUS


def _color(name: str, alpha: float) -> QColor:
    color = QColor(name)
    color.setAlphaF(alpha)
    return color


def _white(alpha: float) -> QColor:
    return _color("#FFFFFF", alpha)


def _diagonal(*stops: tuple[float, QColor]) -> QLinearGradient:
    """A gradient from the top left to the bottom right corner of the shape it paints."""
    gradient = QLinearGradient(0, 0, 1, 1)
    gradient.setCoordinateMode(QGradient.CoordinateMode.ObjectMode)
    for position, color in stops:
        gradient.setColorAt(position, color)
    return gradient


def _glow(center: QPointF, radius: float, name: str, alpha: float) -> QRadialGradient:
    """Light that fades out without a visible edge."""
    gradient = QRadialGradient(center, radius)
    for step in range(9):
        distance = step / 8
        gradient.setColorAt(distance, _color(name, alpha * (1 - distance ** 2) ** 2))
    return gradient


def _grain() -> QBrush:
    """Fine grain of frosted glass; it also hides the steps of the dark gradients."""
    side = 128
    noise = random.Random(1).choices(range(5), k=side * side)
    pixels = bytes(value for value in noise for _channel in range(4))  # white, premultiplied
    image = QImage(pixels, side, side, side * 4, QImage.Format.Format_RGBA8888_Premultiplied)
    return QBrush(QPixmap.fromImage(image))


def _rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _painter(widget: QWidget) -> QPainter:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return painter


def paint_glass(painter: QPainter, rect: QRectF, radius: float, light: float = 1.0) -> QPainterPath:
    """Paint one layer of glass lit from the top left; return its shape."""
    shape = _rounded(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius)  # half a pixel in: a sharp edge
    painter.fillPath(shape, _diagonal((0.0, _white(0.10 * light)), (0.5, _white(0.04 * light)), (1.0, _white(0.055 * light))))

    # Thick glass gathers light along its lit edges.
    painter.save()
    painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    for width, alpha in ((9.0, 0.025), (5.0, 0.04), (3.0, 0.06)):
        rim = _diagonal((0.0, _white(alpha * light)), (0.42, _white(0.0)), (0.8, _white(0.0)), (1.0, _white(alpha * light * 0.6)))
        painter.strokePath(shape, QPen(rim, width))
    painter.restore()

    painter.strokePath(shape, QPen(_diagonal((0.0, _white(0.22)), (0.5, _white(0.14)), (1.0, _white(0.17))), 1.0))
    return shape


def _paint_focus(painter: QPainter, widget: QWidget, shape: QPainterPath) -> None:
    """Outline the focused control once the keyboard has been used to get there."""
    if widget.hasFocus() and widget.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange):
        painter.strokePath(shape, QPen(_color(ACCENT, 0.85), 1.5))


class AeroBackground(QWidget):
    """What the cards lie on.

    Over the Windows 11 Acrylic it is only a thin neutral tint: the blurred desktop
    and the windows below have to show through. Without Acrylic it is a deep gradient
    with soft lights, so that the glass above it has something to show.
    """

    ACRYLIC_TINT = QColor(16, 18, 24, 102)  # 40 %
    BASE = ((0.0, "#12213F"), (0.55, "#0D1B35"), (1.0, "#0A1429"))
    LIGHTS = (  # position and radius as shares of the window, colour, strength
        (0.94, -0.08, 0.80, "#2FA8E8", 0.40),
        (0.02, 1.00, 0.74, "#6A5CF0", 0.36),
        (0.66, 1.12, 0.50, "#22C3B0", 0.24),
    )

    def __init__(self):
        super().__init__()
        self._grain = _grain()

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        if self.window().property("backdrop") == "acrylic":
            # DWM rounds the corners itself (see apply_system_acrylic) and clips the
            # Acrylic with them; the tint still fills the whole window, for the cases
            # where the system leaves the corners square.
            corner = WINDOW_RADIUS
            painter.fillRect(self.rect(), self.ACRYLIC_TINT)
            shade = QColor(0, 0, 0, 4)
        else:
            corner = CARD_RADIUS
            self._paint_gradient(painter, _rounded(QRectF(self.rect()), corner))
            shade = QColor(0, 6, 20, 9)
        edge = _rounded(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner)
        painter.strokePath(edge, QPen(_white(0.15), 1.0))
        self._paint_shadows(painter, shade)

    def _paint_gradient(self, painter: QPainter, shape: QPainterPath) -> None:
        width, height = self.width(), self.height()
        painter.fillPath(shape, _diagonal(*((position, QColor(name)) for position, name in self.BASE)))
        for x, y, radius, name, strength in self.LIGHTS:
            painter.fillPath(shape, _glow(QPointF(width * x, height * y), width * radius, name, strength))
        grain = 1 / self.devicePixelRatioF()  # one physical pixel
        self._grain.setTransform(QTransform.fromScale(grain, grain))
        painter.fillPath(shape, self._grain)

    def _paint_shadows(self, painter: QPainter, shade: QColor) -> None:
        """Shade the background around the cards but not under them: glass would show it."""
        panels = self.findChildren(GlassPanel, options=Qt.FindChildOption.FindDirectChildrenOnly)
        cards = [QRectF(panel.geometry()) for panel in panels if panel.isVisible()]
        around = QPainterPath()
        around.addRect(QRectF(self.rect()))
        for card in cards:
            around.addRoundedRect(card, CARD_RADIUS, CARD_RADIUS)
        painter.setClipPath(around, Qt.ClipOperation.IntersectClip)
        for card in cards:
            for spread in range(0, 16, 2):
                blurred = card.adjusted(-spread, -spread, spread, spread).translated(0, 7)
                painter.fillPath(_rounded(blurred, CARD_RADIUS + spread), shade)


class GlassPanel(QFrame):
    """Translucent card. Its own contents margins, if it has any, stay clear of the glass."""

    def __init__(self, radius: int = CARD_RADIUS, parent: QWidget | None = None):
        super().__init__(parent)
        self.radius = radius
        self.setObjectName("glassPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        paint_glass(_painter(self), QRectF(self.contentsRect()), self.radius)


class StatusBadge(QFrame):
    """Glass badge of one component: its name, short state and a light in the colour of the state."""

    LIGHT_X = 17

    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("pill")
        self.title = QLabel(title)
        self.title.setObjectName("badgeTitle")
        self.state_label = QLabel()
        self.state_label.setObjectName("serviceState")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 9, GAP, 10)
        layout.setSpacing(1)
        layout.addWidget(self.title)
        layout.addWidget(self.state_label)
        self.set_state("Ожидание", "neutral")

    def set_state(self, text: str, state: str, details: str = "") -> None:
        """Show a short text; the state is a key of STATE_COLORS and the details become the tooltip."""
        self.state_label.setText(text)
        self.setToolTip(details)
        self.setProperty("state", state)
        self.state_label.setProperty("state", state)
        self.state_label.style().unpolish(self.state_label)
        self.state_label.style().polish(self.state_label)
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        state = self.property("state")
        color = STATE_COLORS[state]
        shape = paint_glass(painter, QRectF(self.rect()), CONTROL_RADIUS)
        light = QPointF(self.LIGHT_X, self.title.geometry().center().y() + 0.5)
        if state in ("ok", "error"):
            painter.fillPath(shape, _glow(light, self.width() * 0.75, color, 0.13))
            painter.strokePath(shape, QPen(_diagonal((0.0, _color(color, 0.55)), (0.55, _color(color, 0.0))), 1.0))
            painter.fillPath(shape, _glow(light, 16, color, 0.70))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(light, 3.5, 3.5)
        painter.setBrush(_white(0.65))
        painter.drawEllipse(light - QPointF(0.8, 0.8), 1.4, 1.4)


class _Thumb(QVariantAnimation):
    """Place of a switch's thumb: 0 is off, 1 is on.

    It is asked for while painting, so it follows the real state even if that
    was changed without a signal.
    """

    def __init__(self, switch: QWidget):
        super().__init__(switch)
        self.on: bool | None = None
        self.setDuration(170)
        self.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.valueChanged.connect(lambda _value: switch.update())

    def place(self, on: bool) -> float:
        if self.on is None:
            self.on = on  # painted for the first time: nothing to slide from
        elif self.on != on:
            start = self.currentValue() if self.state() == self.State.Running else float(self.on)
            self.stop()
            self.on = on
            self.setStartValue(start)
            self.setEndValue(float(on))
            self.start()
        return self.currentValue() if self.state() == self.State.Running else float(self.on)


def _paint_switch(painter: QPainter, switch: QWidget, track: QRectF, place: float) -> None:
    painter.save()
    if not switch.isEnabled():
        painter.setOpacity(0.5)
    radius = track.height() / 2
    for spread, alpha in ((4.0, 0.07), (2.6, 0.10), (1.2, 0.14)):
        halo = track.adjusted(-spread, -spread, spread, spread)
        painter.fillPath(_rounded(halo, radius + spread), _color(ACCENT, alpha * place))
    shape = paint_glass(painter, track, radius, 1.5 if switch.underMouse() else 1.0)
    painter.fillPath(shape, _diagonal((0.0, _color("#7BEBF5", 0.92 * place)), (1.0, _color("#2A93E0", 0.92 * place))))
    painter.strokePath(shape, QPen(_diagonal((0.0, _white(0.22 + 0.4 * place)), (1.0, _white(0.14))), 1.0))
    _paint_focus(painter, switch, _rounded(track.adjusted(-2, -2, 2, 2), radius + 2))

    width, height = track.width() * 0.56, track.height() - 6
    thumb = QRectF(track.left() + 3 + place * (track.width() - 6 - width), track.top() + 3, width, height)
    painter.fillPath(_rounded(thumb.translated(0, 1.2), height / 2), QColor(0, 10, 30, 70))
    body = QLinearGradient(thumb.topLeft(), thumb.bottomLeft())
    body.setColorAt(0.0, _white(0.86 + 0.14 * place))
    body.setColorAt(1.0, _white(0.66 + 0.24 * place))
    painter.fillPath(_rounded(thumb, height / 2), body)
    painter.restore()


class GlassSwitch(QPushButton):
    """The monitoring button as a switch: its property "running" is the position.

    The text is not painted; it is the tooltip and what a screen reader says.
    """

    TRACK = QSize(58, 30)
    HALO = 5

    def __init__(self, text: str):
        super().__init__(text)
        self._thumb = _Thumb(self)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.TRACK.width() + 2 * self.HALO, self.TRACK.height() + 2 * self.HALO)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt method
        super().setText(text)
        self.setToolTip(text)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        track = QRectF(self.rect()).adjusted(self.HALO, self.HALO, -self.HALO, -self.HALO)
        _paint_switch(_painter(self), self, track, self._thumb.place(bool(self.property("running"))))


class SwitchRow(QCheckBox):
    """A check box that looks like a settings row: text on the left, switch on the right."""

    TRACK = QSize(44, 24)
    HEIGHT = 42

    def __init__(self, text: str):
        super().__init__(text)
        self._thumb = _Thumb(self)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        text = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(MARGIN + text + GAP + self.TRACK.width() + MARGIN, self.HEIGHT)

    def hitButton(self, position) -> bool:  # noqa: N802 - Qt override
        return self.rect().contains(position)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        painter.drawText(self.rect().adjusted(MARGIN, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        size = self.TRACK
        track = QRectF(self.width() - MARGIN - size.width(), (self.height() - size.height()) / 2, size.width(), size.height())
        _paint_switch(painter, self, track, self._thumb.place(self.isChecked()))


class DisclosureRow(QPushButton):
    """Settings row that opens a section below it."""

    HEIGHT = 42

    def __init__(self, text: str, closed_hint: str, open_hint: str):
        super().__init__(text)
        self.hints = (closed_hint, open_hint)
        self.setCheckable(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        inside = self.rect().adjusted(MARGIN, 0, -MARGIN, 0)
        painter.drawText(inside, Qt.AlignmentFlag.AlignVCenter, self.text())
        painter.setPen(_white(0.95 if self.underMouse() else 0.75))
        hint = self.hints[self.isChecked()]
        painter.drawText(inside.adjusted(0, 0, -18, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, hint)

        x, y = inside.right() - 5.0, self.height() / 2 + 0.5
        tip = -2.2 if self.isChecked() else 2.2
        chevron = QPainterPath(QPointF(x - 4.4, y - tip))
        chevron.lineTo(x, y + tip)
        chevron.lineTo(x + 4.4, y - tip)
        painter.strokePath(chevron, _line(painter.pen().color(), 1.6))
        _paint_focus(painter, self, _rounded(QRectF(self.rect()).adjusted(4, 4, -4, -4), CONTROL_RADIUS))


def _line(color: QColor, width: float) -> QPen:
    return QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


class WindowButton(QPushButton):
    """Minimise and close buttons; the signs are drawn, not taken from a font."""

    def __init__(self, sign: str, hint: str):
        super().__init__()
        self.sign = sign
        self.setObjectName("windowButton")
        self.setAccessibleName(hint)
        self.setToolTip(hint)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedSize(32, 32)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        hovered = self.underMouse()
        shape = paint_glass(painter, QRectF(self.rect()), CONTROL_RADIUS, 2.4 if hovered else 0.8)
        pen = _line(_white(1.0 if hovered else 0.78), 1.5)
        x, y = self.width() / 2, self.height() / 2
        cross = QPainterPath(QPointF(x - 4.2, y - 4.2 if self.sign == "close" else y))
        cross.lineTo(x + 4.2, y + 4.2 if self.sign == "close" else y)
        if self.sign == "close":
            cross.moveTo(x + 4.2, y - 4.2)
            cross.lineTo(x - 4.2, y + 4.2)
        painter.strokePath(cross, pen)
        _paint_focus(painter, self, shape)


class LogoMark(QWidget):
    """The tray icon's sign as a drop of coloured glass."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(32, 32)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = _painter(self)
        circle = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.fillPath(_rounded(circle, 15), _diagonal((0.0, QColor("#7FE9F7")), (0.5, QColor("#2FA9DD")), (1.0, QColor("#2A6FD6"))))
        paint_glass(painter, circle, 15, 2.0)
        play = QPainterPath(QPointF(12.8, 10.2))
        play.lineTo(12.8, 21.8)
        play.lineTo(22.2, 16.0)
        play.closeSubpath()
        painter.fillPath(play, _white(0.97))
        painter.strokePath(play, _line(_white(0.97), 1.6))


def tray_image() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 62, 62), fill="#168DBA")
    draw.polygon([(25, 16), (25, 48), (49, 32)], fill="white")
    return image
