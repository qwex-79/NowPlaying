"""Reusable visual widgets and the system-tray icon."""
from __future__ import annotations

from PIL import Image, ImageDraw
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QRadialGradient
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QSizePolicy, QWidget,
)
from PySide6.QtCore import Qt

class AeroBackground(QWidget):
    """Translucent PS3/XMB-inspired atmosphere over the DWM Acrylic backdrop."""

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()

        # Keep the overlay translucent so Windows 11's actual DWM blur remains
        # visible beneath it. The DWM backdrop is applied to the top-level window.
        gradient = QLinearGradient(0, 0, width, height)
        gradient.setColorAt(0.0, QColor(4, 17, 31, 112))
        gradient.setColorAt(0.52, QColor(7, 31, 48, 92))
        gradient.setColorAt(1.0, QColor(3, 12, 25, 122))
        painter.fillRect(self.rect(), gradient)

        glow = QRadialGradient(width * 0.80, height * 0.12, max(width, height) * 0.72)
        glow.setColorAt(0.0, QColor(54, 183, 220, 30))
        glow.setColorAt(1.0, QColor(54, 183, 220, 0))
        painter.fillRect(self.rect(), glow)

        # Fine flowing XMB ribbons are restrained decorative lighting, not cards.
        for index, (y, amplitude, alpha, color) in enumerate((
            (0.65, 0.08, 25, "#42C9EC"),
            (0.76, 0.07, 17, "#168BB9"),
            (0.88, 0.05, 12, "#9AEFFF"),
        )):
            path = QPainterPath()
            path.moveTo(0, int(height * y))
            path.cubicTo(width * 0.22, height * (y - amplitude),
                         width * 0.48, height * (y + amplitude),
                         width * 0.70, height * (y - 0.02))
            path.cubicTo(width * 0.84, height * (y - 0.04),
                         width * 0.94, height * (y + amplitude * 0.4),
                         width, height * (y - amplitude * 0.1))
            path.lineTo(width, height + 2)
            path.lineTo(0, height + 2)
            path.closeSubpath()
            ribbon = QColor(color)
            ribbon.setAlpha(alpha - index * 2)
            painter.fillPath(path, ribbon)

        painter.end()


class GlassPanel(QFrame):
    """Lightweight translucent surface; DWM supplies the real backdrop blur."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("glassPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(shadow)


def tray_image() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 62, 62), fill="#168DBA")
    draw.polygon([(25, 16), (25, 48), (49, 32)], fill="white")
    return image

