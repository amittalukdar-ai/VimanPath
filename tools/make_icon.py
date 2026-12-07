"""Draw the VimanPath icon: a radar screen with an aircraft and its trail."""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QRadialGradient, QBrush
from app.widgets import aircraft_icon
app = QGuiApplication([])
S = 512
img = QImage(S, S, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
c = QPointF(S / 2, S / 2)
g = QRadialGradient(c, S * 0.48)
g.setColorAt(0.0, QColor(18, 74, 92))
g.setColorAt(1.0, QColor(8, 34, 52))
p.setBrush(QBrush(g))
p.setPen(QPen(QColor(240, 180, 20), S * 0.03))
p.drawEllipse(c, S * 0.46, S * 0.46)
p.setBrush(Qt.BrushStyle.NoBrush)
p.setPen(QPen(QColor(90, 200, 160, 150), S * 0.008))
for r in (0.14, 0.27, 0.40):
    p.drawEllipse(c, S * r, S * r)
p.drawLine(QPointF(S * 0.08, S / 2), QPointF(S * 0.92, S / 2))
p.drawLine(QPointF(S / 2, S * 0.08), QPointF(S / 2, S * 0.92))
# trail, low (orange) to high (blue)
pts = [(0.20, 0.80), (0.30, 0.68), (0.40, 0.57), (0.50, 0.47), (0.60, 0.38)]
cols = [QColor(235, 120, 40), QColor(230, 200, 40), QColor(90, 200, 90), QColor(60, 170, 220)]
for (a, b), col in zip(zip(pts, pts[1:]), cols):
    p.setPen(QPen(col, S * 0.035, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(S * a[0], S * a[1]), QPointF(S * b[0], S * b[1]))
p.save()
p.translate(QPointF(S * 0.66, S * 0.32))
p.rotate(42)
p.setPen(QPen(QColor(20, 20, 20), S * 0.01))
p.setBrush(QColor(255, 255, 255))
p.drawPath(aircraft_icon("jet", S * 0.36))
p.restore()
p.end()
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
img.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(f"{out}/vimanpath.png")
from PIL import Image  # pip install pillow (only needed to make the .ico)
im = Image.open(f"{out}/vimanpath.png")
im.save(f"{out}/vimanpath.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon done")
