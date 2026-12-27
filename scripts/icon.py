"""Render a multi-resolution Windows icon with Qt's SVG and PNG codecs."""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def icon(source):
    svg = QSvgRenderer(str(source))
    if not svg.isValid():
        raise ValueError("Invalid icon SVG")
    sizes = (16, 24, 32, 48, 64, 128, 256)
    header = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    pixels = bytearray()
    offset = len(header) + 16 * len(sizes)
    for size in sizes:
        canvas = QImage(size, size, QImage.Format_RGBA8888)
        canvas.fill(0)
        with QPainter(canvas) as painter:
            svg.render(painter)
        stream = QBuffer()
        if not stream.open(QIODevice.WriteOnly) or not canvas.save(stream, "PNG"):
            raise OSError("Could not encode the application icon")
        data = bytes(stream.data())
        # ICO uses a zero dimension to represent 256 pixels.
        dim = size % 256
        header.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        pixels.extend(data)
        offset += len(data)
    return header + pixels


if __name__ == "__main__":
    Path("build/lantern.ico").write_bytes(icon("assets/lantern.svg"))
