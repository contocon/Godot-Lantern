"""Rasterize our SVG for the Windows executable."""

from PIL import Image
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

svg = QSvgRenderer("assets/lantern.svg")
assert svg.isValid()
canvas = QImage(256, 256, QImage.Format_RGBA8888)
canvas.fill(0)
p = QPainter(canvas)
svg.render(p)
p.end()
Image.frombytes("RGBA", (256, 256), bytes(canvas.bits())).save("build/lantern.ico")
