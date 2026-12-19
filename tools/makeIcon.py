"""Generate the NetScope application icon.

Draws the artwork with QPainter at each icon size (so small sizes stay
crisp instead of being mushy downscales) and packs the PNGs into a
multi-resolution .ico. Run it after changing the design:

    .venv\\Scripts\\python.exe tools\\makeIcon.py

The design: a rounded-square badge (same shape as the other Charette AI Group
apps) holding a small dark "scope" screen with a bright pulse line - the live
ping chart - ending in an orange dot, the newest measurement.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication

projectRoot = Path(__file__).resolve().parents[1]
outputFile = projectRoot / "src" / "netScope" / "resources" / "netScope.ico"
previewFile = projectRoot / "src" / "netScope" / "resources" / "netScope.png"

iconSizes = (16, 24, 32, 48, 64, 128, 256)

backgroundTop = QColor("#1E3A8A")
backgroundBottom = QColor("#0E7490")
screenColor = QColor("#0B1324")
gridColor = QColor(148, 163, 184, 60)
pulseColor = QColor("#34D399")
dotColor = QColor("#F48120")

# The pulse, as (x, y) fractions of the screen: flat, a dip, a tall spike, back to flat.
pulsePoints = (
    (0.00, 0.60),
    (0.28, 0.60),
    (0.36, 0.44),
    (0.44, 0.80),
    (0.54, 0.16),
    (0.64, 0.70),
    (0.72, 0.56),
    (0.86, 0.56),
)
# At 16-24 px a busy line is a smear; three bold strokes still read as a pulse.
smallPulsePoints = (
    (0.00, 0.62),
    (0.26, 0.62),
    (0.44, 0.14),
    (0.62, 0.86),
    (0.76, 0.56),
)


def drawIcon(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)

    # Small icons need proportionally tighter corners and a roomier screen,
    # or the artwork collapses into an unreadable blob.
    small = size < 32
    cornerRadius = size * (0.18 if small else 0.22)

    # Rounded-square background with the app's navy/teal gradient.
    gradient = QLinearGradient(QPointF(0, 0), QPointF(0, size))
    gradient.setColorAt(0.0, backgroundTop)
    gradient.setColorAt(1.0, backgroundBottom)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(0, 0, size, size), cornerRadius, cornerRadius)

    # The scope screen.
    margin = size * (0.12 if small else 0.15)
    screen = QRectF(margin, size * (0.20 if small else 0.22), size - margin * 2, size * 0.60)
    if small:
        screen = QRectF(margin, size * 0.16, size - margin * 2, size * 0.68)
    painter.setBrush(screenColor)
    painter.drawRoundedRect(screen, size * 0.07, size * 0.07)

    if size >= 48:  # at 32 px the grid is just noise
        drawGrid(painter, size, screen)
    drawPulse(painter, size, screen)

    painter.end()
    return pixmap


def drawGrid(painter: QPainter, size: int, screen: QRectF) -> None:
    """Faint scope grid; only where there are enough pixels for it to stay faint."""
    pen = QPen(gridColor, max(1.0, size * 0.008))
    painter.setPen(pen)
    for fraction in (0.25, 0.5, 0.75):
        x = screen.left() + screen.width() * fraction
        painter.drawLine(
            QPointF(x, screen.top() + size * 0.04), QPointF(x, screen.bottom() - size * 0.04)
        )
    for fraction in (1 / 3, 2 / 3):
        y = screen.top() + screen.height() * fraction
        painter.drawLine(
            QPointF(screen.left() + size * 0.04, y), QPointF(screen.right() - size * 0.04, y)
        )
    painter.setPen(Qt.PenStyle.NoPen)


def drawPulse(painter: QPainter, size: int, screen: QRectF) -> None:
    small = size < 32
    points = smallPulsePoints if small else pulsePoints
    inner = screen.adjusted(
        screen.width() * 0.08,
        screen.height() * 0.10,
        -screen.width() * 0.08,
        -screen.height() * 0.10,
    )

    def toPoint(fraction: tuple[float, float]) -> QPointF:
        return QPointF(
            inner.left() + inner.width() * fraction[0], inner.top() + inner.height() * fraction[1]
        )

    path = QPainterPath(toPoint(points[0]))
    for point in points[1:]:
        path.lineTo(toPoint(point))
    pen = QPen(pulseColor, size * (0.10 if small else 0.06))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    # The newest measurement, like the head of the live chart.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(dotColor)
    radius = size * (0.09 if small else 0.065)
    end = toPoint(points[-1])
    dotCenter = QPointF(min(end.x() + radius * 1.2, inner.right()), end.y())
    painter.drawEllipse(dotCenter, radius, radius)


def pngBytes(pixmap: QPixmap) -> bytes:
    # The QByteArray must outlive the QBuffer that writes into it.
    byteArray = QByteArray()
    buffer = QBuffer(byteArray)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return bytes(byteArray)


def packIco(images: list[tuple[int, bytes]]) -> bytes:
    """Build an .ico holding PNG-compressed images (Windows Vista+)."""
    header = struct.pack("<HHH", 0, 1, len(images))
    entrySize = 16
    offset = len(header) + entrySize * len(images)

    entries, payloads = [], []
    for size, data in images:
        # 0 in the size byte means 256 in the ICO format.
        dimension = 0 if size >= 256 else size
        entries.append(
            struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset)
        )
        payloads.append(data)
        offset += len(data)

    return header + b"".join(entries) + b"".join(payloads)


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841 - QPixmap needs an application

    outputFile.parent.mkdir(parents=True, exist_ok=True)
    images = [(size, pngBytes(drawIcon(size))) for size in iconSizes]
    outputFile.write_bytes(packIco(images))
    drawIcon(256).save(str(previewFile), "PNG")

    sizeList = ", ".join(str(size) for size in iconSizes)
    print(f"Wrote {outputFile.relative_to(projectRoot)} ({sizeList} px)")
    print(f"Wrote {previewFile.relative_to(projectRoot)} (256 px preview)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
