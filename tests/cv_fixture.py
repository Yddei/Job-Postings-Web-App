"""Create a fictional CV entirely in memory for desktop tests."""
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QPainter, QPdfWriter


def sample_pdf() -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(96)
    painter = QPainter(writer)
    painter.drawText(50, 80, "Software Engineer")
    painter.drawText(50, 110, "Built Python APIs.")
    painter.end()
    return bytes(buffer.data())
