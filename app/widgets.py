"""Drawings: the radar map, the sky view, line charts and the coverage chart."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QTransform)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from . import fmt, geo, places
from .i18n import T, tr

GREEN = QColor(46, 160, 67)
RED = QColor(207, 34, 46)
ACCENT = QColor(240, 180, 20)
RANGE_STEPS = [10, 25, 50, 100, 150, 200, 300, 400, 600, 800, 1200, 2000, 3000]


def altitude_color(alt_ft, on_ground: bool = False, alpha: int = 255) -> QColor:
    """Low = orange, middle = green, high = blue, very high = purple (like most trackers)."""
    if on_ground:
        c = QColor(140, 140, 140)
    elif alt_ft is None:
        c = QColor(160, 160, 160)
    else:
        a = max(0.0, min(42000.0, float(alt_ft)))
        if a < 2000:
            hue = 20 + a / 2000 * 25
        elif a < 10000:
            hue = 45 + (a - 2000) / 8000 * 75
        elif a < 30000:
            hue = 120 + (a - 10000) / 20000 * 100
        else:
            hue = 220 + (a - 30000) / 12000 * 70
        c = QColor.fromHsl(int(hue) % 360, 200, 120)
    c.setAlpha(alpha)
    return c


# ------------------------------------------------------------ icons
def _airliner(size: float) -> QPainterPath:
    s = size / 2.0
    p = QPainterPath()
    p.moveTo(0, -s)
    p.cubicTo(0.12 * s, -0.9 * s, 0.12 * s, -0.4 * s, 0.12 * s, -0.25 * s)
    p.lineTo(0.95 * s, 0.15 * s)
    p.lineTo(0.95 * s, 0.28 * s)
    p.lineTo(0.12 * s, 0.1 * s)
    p.lineTo(0.1 * s, 0.62 * s)
    p.lineTo(0.38 * s, 0.82 * s)
    p.lineTo(0.38 * s, 0.93 * s)
    p.lineTo(0, 0.84 * s)
    p.lineTo(-0.38 * s, 0.93 * s)
    p.lineTo(-0.38 * s, 0.82 * s)
    p.lineTo(-0.1 * s, 0.62 * s)
    p.lineTo(-0.12 * s, 0.1 * s)
    p.lineTo(-0.95 * s, 0.28 * s)
    p.lineTo(-0.95 * s, 0.15 * s)
    p.lineTo(-0.12 * s, -0.25 * s)
    p.cubicTo(-0.12 * s, -0.4 * s, -0.12 * s, -0.9 * s, 0, -s)
    p.closeSubpath()
    return p


def _propliner(size: float) -> QPainterPath:
    s = size / 2.0
    p = QPainterPath()
    p.moveTo(0, -s)
    p.lineTo(0.1 * s, -0.8 * s)
    p.lineTo(0.1 * s, -0.25 * s)
    p.lineTo(s, -0.2 * s)
    p.lineTo(s, -0.02 * s)
    p.lineTo(0.1 * s, 0.0)
    p.lineTo(0.08 * s, 0.65 * s)
    p.lineTo(0.35 * s, 0.75 * s)
    p.lineTo(0.35 * s, 0.88 * s)
    p.lineTo(-0.35 * s, 0.88 * s)
    p.lineTo(-0.35 * s, 0.75 * s)
    p.lineTo(-0.08 * s, 0.65 * s)
    p.lineTo(-0.1 * s, 0.0)
    p.lineTo(-s, -0.02 * s)
    p.lineTo(-s, -0.2 * s)
    p.lineTo(-0.1 * s, -0.25 * s)
    p.lineTo(-0.1 * s, -0.8 * s)
    p.closeSubpath()
    return p


def _helicopter(size: float) -> QPainterPath:
    s = size / 2.0
    p = QPainterPath()
    p.addEllipse(QPointF(0, -0.1 * s), 0.28 * s, 0.42 * s)
    p.addRect(QRectF(-0.06 * s, 0.25 * s, 0.12 * s, 0.7 * s))
    p.addRect(QRectF(-0.25 * s, 0.85 * s, 0.5 * s, 0.1 * s))
    return p


_ICONS: dict = {}


def aircraft_icon(kind: str, size: float) -> QPainterPath:
    key = (kind, round(size))
    if key not in _ICONS:
        _ICONS[key] = {"heli": _helicopter, "prop": _propliner}.get(kind, _airliner)(size)
    return _ICONS[key]


def icon_kind(ac) -> tuple[str, float]:
    """(shape, size) for an aircraft."""
    if ac.is_heli():
        return "heli", 20
    info = ac.type_info()
    cat = ac.category or ""
    if info and info[1] in ("turboprop", "piston") or cat in ("A1", "A2"):
        return "prop", 18 if cat == "A1" or (info and info[1] == "piston") else 21
    if cat in ("A5",) or (info and info[3] >= 280):
        return "jet", 29
    return "jet", 24


def draw_rotor(p: QPainter, size: float) -> None:
    s = size / 2.0
    p.drawLine(QPointF(-s, -0.1 * s), QPointF(s, -0.1 * s))
    p.drawLine(QPointF(0, -1.1 * s), QPointF(0, 0.9 * s))


# ---------------------------------------------------------------- radar
class RadarMap(QWidget):
    """A map centred on your station, like an air traffic control radar screen.

    Distances from the centre are true (azimuthal equidistant projection),
    so the range rings are perfect circles."""

    selected = Signal(object)  # icao or None

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.home = (27.4728, 94.912)
        self.range_km = 250.0
        self.pan = (0.0, 0.0)  # km east, km north of the home point at the centre
        self.aircraft = []
        self.sel_icao = None
        self.show_labels = True
        self.show_trails = True
        self.show_coverage = False
        self.coverage = [0.0] * 36
        self.trail_s = 600
        self.attribution = ""
        self.note = ""
        self.note_live = False     # True: the note says the data is real (green), else pretend (orange)
        self.follow = False
        self._drag = None
        self._land = None
        self._world = None
        self._rivers = None
        self._box = None

    # ------------------------------------------------------ projection
    def set_home(self, lat: float, lon: float) -> None:
        if (lat, lon) != self.home:
            self.home = (lat, lon)
            self._land = self._world = self._rivers = None
            self.pan = (0.0, 0.0)
            self.update()

    def km_xy(self, lat: float, lon: float) -> tuple[float, float]:
        d = geo.distance_km(self.home[0], self.home[1], lat, lon)
        b = math.radians(geo.bearing_deg(self.home[0], self.home[1], lat, lon))
        return d * math.sin(b), d * math.cos(b)

    def scale(self) -> float:
        return min(self.width(), self.height()) / 2.0 / max(1.0, self.range_km)

    def to_screen(self, x_km: float, y_km: float) -> QPointF:
        s = self.scale()
        return QPointF(self.width() / 2.0 + (x_km - self.pan[0]) * s, self.height() / 2.0 - (y_km - self.pan[1]) * s)

    def from_screen(self, pt: QPointF) -> tuple[float, float]:
        s = self.scale()
        return (pt.x() - self.width() / 2.0) / s + self.pan[0], -(pt.y() - self.height() / 2.0) / s + self.pan[1]

    def _path(self, rings, closed: bool, max_km: float = 3500.0) -> QPainterPath:
        path = QPainterPath()
        for ring in rings:
            pts = ring.get("pts") if isinstance(ring, dict) else ring
            first = True
            for lon, lat in pts:
                x, y = self.km_xy(lat, lon)
                if math.hypot(x, y) > max_km:
                    first = True
                    continue
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
            if closed and not first:
                path.closeSubpath()
        return path

    def _layers(self) -> None:
        if self._land is None:
            self._land = self._path(places.land_region(), True)
            self._world = self._path(places.land_world(), True, 9000.0)
            # The detailed land covers only this box; outside it the world map is used.
            lo0, la0, lo1, la1 = places.REGION_BOX
            edge = [(lo0 + (lo1 - lo0) * i / 40.0, la0) for i in range(41)]
            edge += [(lo1, la0 + (la1 - la0) * i / 40.0) for i in range(41)]
            edge += [(lo1 - (lo1 - lo0) * i / 40.0, la1) for i in range(41)]
            edge += [(lo0, la1 - (la1 - la0) * i / 40.0) for i in range(41)]
            self._box = self._path([edge], True, 9000.0)
            self._rivers = []
            for line in places.rivers():
                self._rivers.append((self._path([line], False), line.get("rank", 9), line.get("name", ""), line))

    # ------------------------------------------------------------ data
    def set_aircraft(self, aircraft, coverage=None) -> None:
        self.aircraft = aircraft
        if coverage is not None:
            self.coverage = coverage
        if self.follow and self.sel_icao is not None:
            for ac in aircraft:
                if ac.icao == self.sel_icao and ac.has_position:
                    self.pan = self.km_xy(ac.lat, ac.lon)
                    break
        self.update()

    def zoom(self, factor: float) -> None:
        self.range_km = max(5.0, min(3500.0, self.range_km * factor))
        self.update()

    def center(self) -> None:
        self.pan = (0.0, 0.0)
        self.follow = False
        self.update()

    # --------------------------------------------------------- drawing
    def paintEvent(self, _event) -> None:
        self._layers()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        dark = self.palette().color(self.palette().ColorRole.Window).lightness() < 128
        sea = QColor(24, 44, 70) if dark else QColor(196, 222, 240)
        land = QColor(38, 52, 40) if dark else QColor(236, 238, 226)
        river = QColor(70, 130, 200) if dark else QColor(90, 150, 220)
        text = QColor(230, 230, 230) if dark else QColor(40, 40, 40)
        grid = QColor(text)
        grid.setAlpha(70)
        p.fillRect(self.rect(), sea)

        s = self.scale()
        tf = QTransform()
        tf.translate(w / 2.0 - self.pan[0] * s, h / 2.0 + self.pan[1] * s)
        tf.scale(s, -s)
        p.save()
        p.setTransform(tf)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(land)
        p.drawPath(self._world)
        p.setBrush(sea)
        p.drawPath(self._box)
        p.setBrush(land)
        p.drawPath(self._land)
        for path, rank, _name, _line in self._rivers:
            pen = QPen(river, 2.2 if rank <= 2 else 1.3)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.restore()

        self._draw_rings(p, text, grid)
        if self.show_coverage and any(self.coverage):
            poly = QPolygonF()
            for i, km in enumerate(self.coverage):
                b = math.radians(i * 10 + 5)
                poly.append(self.to_screen(km * math.sin(b), km * math.cos(b)))
            c = QColor(ACCENT)
            c.setAlpha(45)
            p.setBrush(c)
            p.setPen(QPen(ACCENT, 1.2, Qt.PenStyle.DashLine))
            p.drawPolygon(poly)
        self._draw_places(p, text, river)
        self._draw_home(p, text)
        self._draw_aircraft(p, text, dark)
        self._draw_legend(p, text)
        p.end()

    def _draw_rings(self, p: QPainter, text: QColor, grid: QColor) -> None:
        step = 50
        for r in (10, 25, 50, 100, 200, 500, 1000):
            if self.range_km / r <= 5:
                step = r
                break
        c = self.to_screen(0, 0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        p.setFont(small)
        r = step
        far = self.range_km * 1.5 + math.hypot(*self.pan)
        while r <= far:
            rr = r * self.scale()
            p.setPen(QPen(grid, 1, Qt.PenStyle.DashLine))
            p.drawEllipse(c, rr, rr)
            p.setPen(text)
            lab = fmt.dist(r).replace(".0", "")
            p.drawText(QPointF(c.x() + rr * 0.707 + 3, c.y() - rr * 0.707 - 3), lab)
            r += step
        p.setPen(QPen(grid, 1))
        for deg in range(0, 360, 30):
            a = math.radians(deg)
            p.drawLine(QPointF(c.x() + 8 * math.sin(a), c.y() - 8 * math.cos(a)),
                       QPointF(c.x() + 2000 * math.sin(a), c.y() - 2000 * math.cos(a)))
        p.setFont(self.font())
        p.setPen(text)
        fm = p.fontMetrics()
        for key, x, y in (("dir_N", self.width() / 2, 16), ("dir_S", self.width() / 2, self.height() - 26),
                          ("dir_E", self.width() - 14, self.height() / 2), ("dir_W", 14, self.height() / 2)):
            s = tr(key)
            p.drawText(QPointF(x - fm.horizontalAdvance(s) / 2, y + fm.ascent() / 2), s)

    def _visible_pt(self, pt: QPointF, margin: int = 20) -> bool:
        return -margin <= pt.x() <= self.width() + margin and -margin <= pt.y() <= self.height() + margin

    def _draw_places(self, p: QPainter, text: QColor, river: QColor) -> None:
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1))
        p.setFont(small)
        max_rank = 1 if self.range_km > 700 else (2 if self.range_km > 260 else 3)
        dim = QColor(text)
        dim.setAlpha(170)
        for town in places.TOWNS:
            if town.rank > max_rank:
                continue
            pt = self.to_screen(*self.km_xy(town.lat, town.lon))
            if not self._visible_pt(pt):
                continue
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dim)
            p.drawEllipse(pt, 2.5, 2.5)
            p.setPen(dim)
            p.drawText(QPointF(pt.x() + 5, pt.y() + 4), town.name())
        # river names on the biggest rivers
        if self.range_km <= 600:
            rc = QColor(river)
            rc.setAlpha(220)
            p.setPen(rc)
            shown = set()
            for _path, rank, name, line in self._rivers:
                label = places.river_label(name)
                if not label or label in shown:
                    continue
                pts = line["pts"]
                mid = pts[len(pts) // 2]
                pt = self.to_screen(*self.km_xy(mid[1], mid[0]))
                if self._visible_pt(pt, -30):
                    p.drawText(QPointF(pt.x() + 4, pt.y() - 4), label)
                    shown.add(label)
        # airports
        bold = QFont(small)
        bold.setBold(True)
        p.setFont(bold)
        for ap in places.AIRPORTS:
            pt = self.to_screen(*self.km_xy(ap.lat, ap.lon))
            if not self._visible_pt(pt):
                continue
            if ap.size == "small" and self.range_km > 400:
                continue
            p.setPen(QPen(text, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(pt, 5, 5)
            p.drawLine(QPointF(pt.x() - 3.5, pt.y() + 3.5), QPointF(pt.x() + 3.5, pt.y() - 3.5))
            p.drawText(QPointF(pt.x() + 7, pt.y() - 5), ap.iata)
        p.setFont(self.font())

    def _draw_home(self, p: QPainter, text: QColor) -> None:
        pt = self.to_screen(0, 0)
        p.setPen(QPen(text, 1.5))
        p.setBrush(ACCENT)
        house = QPolygonF([QPointF(pt.x(), pt.y() - 9), QPointF(pt.x() + 8, pt.y() - 2), QPointF(pt.x() + 6, pt.y() - 2),
                           QPointF(pt.x() + 6, pt.y() + 7), QPointF(pt.x() - 6, pt.y() + 7), QPointF(pt.x() - 6, pt.y() - 2),
                           QPointF(pt.x() - 8, pt.y() - 2)])
        p.drawPolygon(house)

    def _draw_aircraft(self, p: QPainter, text: QColor, dark: bool) -> None:
        now = max((ac.last_seen for ac in self.aircraft), default=0)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1))
        outline = QColor(20, 20, 20) if not dark else QColor(235, 235, 235)
        for ac in self.aircraft:
            if not ac.has_position:
                continue
            if self.show_trails and len(ac.trail) >= 2:
                prev = None
                for t, lat, lon, alt in ac.trail:
                    if now - t > self.trail_s:
                        prev = None
                        continue
                    pt = self.to_screen(*self.km_xy(lat, lon))
                    if prev is not None:
                        p.setPen(QPen(altitude_color(alt if alt >= 0 else None, ac.on_ground, 200), 2))
                        p.drawLine(prev, pt)
                    prev = pt
        p.setFont(small)
        fm = p.fontMetrics()
        for ac in self.aircraft:
            if not ac.has_position:
                continue
            pt = self.to_screen(*self.km_xy(ac.lat, ac.lon))
            if not self._visible_pt(pt, 40):
                continue
            kind, size = icon_kind(ac)
            alt = ac.best_alt_ft()
            stale = now - (ac.pos_time or 0) > 20
            col = altitude_color(alt, ac.on_ground, 110 if stale else 255)
            sel = ac.icao == self.sel_icao
            p.save()
            p.translate(pt)
            p.rotate(ac.track or 0.0)
            if sel:
                p.setPen(QPen(ACCENT, 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(0, 0), size * 0.75, size * 0.75)
            p.setPen(QPen(outline, 1))
            p.setBrush(col)
            p.drawPath(aircraft_icon(kind, size))
            if kind == "heli":
                p.setPen(QPen(outline, 1.2))
                draw_rotor(p, size)
            p.restore()
            if self.show_labels or sel:
                line1 = ac.label()
                line2 = "" if ac.on_ground else (fmt.flight_level(alt) if fmt.aviation() else fmt.alt(alt))
                if ac.on_ground:
                    line2 = tr("map_ground")
                bw = max(fm.horizontalAdvance(line1), fm.horizontalAdvance(line2)) + 8
                bh = fm.height() * (2 if line2 else 1) + 4
                box = QRectF(pt.x() + size * 0.55, pt.y() - bh / 2, bw, bh)
                bg = QColor(0, 0, 0, 120) if dark else QColor(255, 255, 255, 170)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(box, 3, 3)
                p.setPen(text)
                p.drawText(QPointF(box.x() + 4, box.y() + fm.ascent() + 2), line1)
                if line2:
                    p.drawText(QPointF(box.x() + 4, box.y() + fm.ascent() + fm.height() + 2), line2)
        p.setFont(self.font())

    def _draw_legend(self, p: QPainter, text: QColor) -> None:
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        p.setFont(small)
        fm = p.fontMetrics()
        x0, y0, wbar = 12, self.height() - 34, 150
        g = QLinearGradient(x0, 0, x0 + wbar, 0)
        for i in range(11):
            g.setColorAt(i / 10.0, altitude_color(i * 4000))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRect(QRectF(x0, y0, wbar, 8))
        p.setPen(text)
        p.drawText(QPointF(x0, y0 - 3), tr("map_legend_alt"))
        lo, hi = fmt.alt(0), fmt.alt(40000)
        p.drawText(QPointF(x0, y0 + 8 + fm.ascent()), lo)
        p.drawText(QPointF(x0 + wbar - fm.horizontalAdvance(hi), y0 + 8 + fm.ascent()), hi)
        if self.attribution:
            tw = fm.horizontalAdvance(self.attribution)
            p.drawText(QPointF(self.width() - tw - 8, self.height() - 6), self.attribution)
        if self.note:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            fm2 = p.fontMetrics()
            colour = QColor("#1A7F37") if self.note_live else QColor("#9A6700")
            tw = fm2.horizontalAdvance(self.note) + 20
            box = QRectF((self.width() - tw) / 2, 28, tw, fm2.height() + 8)
            fill = QColor(colour)
            fill.setAlpha(34)
            p.setBrush(QColor(255, 255, 255, 215))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(box, 6, 6)
            p.setBrush(fill)
            p.setPen(colour)
            p.drawRoundedRect(box, 6, 6)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.note)
        p.setFont(self.font())

    # ------------------------------------------------------- mouse
    def _hit(self, pos) -> object:
        best, best_d = None, 18.0
        for ac in self.aircraft:
            if not ac.has_position:
                continue
            pt = self.to_screen(*self.km_xy(ac.lat, ac.lon))
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d < best_d:
                best, best_d = ac, d
        return best

    def wheelEvent(self, e) -> None:
        before = self.from_screen(e.position())
        self.zoom(0.85 if e.angleDelta().y() > 0 else 1 / 0.85)
        after = self.from_screen(e.position())
        self.pan = (self.pan[0] + before[0] - after[0], self.pan[1] + before[1] - after[1])
        self.follow = False
        self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = (e.position(), self.pan, False)

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            start, pan0, _moved = self._drag
            dx, dy = e.position().x() - start.x(), e.position().y() - start.y()
            if abs(dx) + abs(dy) > 4:
                s = self.scale()
                self.pan = (pan0[0] - dx / s, pan0[1] + dy / s)
                self._drag = (start, pan0, True)
                self.follow = False
                self.update()
            return
        ac = self._hit(e.position())
        if ac is not None:
            alt = ac.best_alt_ft()
            QToolTip.showText(e.globalPosition().toPoint(),
                              f"{ac.label()}\n{fmt.alt(alt, both=True)}\n{fmt.speed(ac.gs, both=True)}", self)

    def mouseReleaseEvent(self, e) -> None:
        if self._drag is not None:
            _start, _pan0, moved = self._drag
            self._drag = None
            if not moved:
                ac = self._hit(e.position())
                self.sel_icao = ac.icao if ac is not None else None
                self.selected.emit(self.sel_icao)
                self.update()

    def mouseDoubleClickEvent(self, e) -> None:
        self.pan = self.from_screen(e.position())
        self.update()


# ------------------------------------------------------------- sky view
class SkyView(QWidget):
    """Looking up from your station: centre = straight overhead, edge = horizon."""

    selected = Signal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(340, 340)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.aircraft = []
        self.sel_icao = None
        self.placeholder = ""

    def set_aircraft(self, aircraft) -> None:
        self.aircraft = [ac for ac in aircraft if ac.elev is not None and ac.elev >= 0]
        self.update()

    def _geom(self):
        w, h = self.width(), self.height()
        r = max(40.0, min(w, h) / 2.0 - 40)
        return w / 2.0, h / 2.0, r

    def _pt(self, el: float, az: float) -> QPointF:
        cx, cy, r = self._geom()
        rr = r * (90.0 - max(0.0, min(90.0, el))) / 90.0
        a = math.radians(az)
        return QPointF(cx + rr * math.sin(a), cy - rr * math.cos(a))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        grid = QColor(text)
        grid.setAlpha(70)
        cx, cy, r = self._geom()
        sky = QColor(40, 90, 160, 40)
        p.setBrush(sky)
        p.setPen(QPen(grid, 1))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1))
        p.setFont(small)
        for el in (10, 30, 60):
            rr = r * (90 - el) / 90
            p.setPen(QPen(grid, 1, Qt.PenStyle.DashLine))
            p.drawEllipse(QPointF(cx, cy), rr, rr)
            p.setPen(text)
            p.drawText(QPointF(cx + 4, cy - rr + 13), f"{el}°")
        p.setPen(QPen(grid, 1))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        p.setFont(self.font())
        p.setPen(text)
        fm = p.fontMetrics()
        for key, x, y in (("dir_N", cx, cy - r - 14), ("dir_S", cx, cy + r + 18), ("dir_E", cx + r + 16, cy + 4),
                          ("dir_W", cx - r - 16, cy + 4)):
            s = tr(key)
            p.drawText(QPointF(x - fm.horizontalAdvance(s) / 2, y), s)
        if not self.aircraft and self.placeholder:
            p.drawText(QRectF(cx - r * 0.8, cy - 40, r * 1.6, 80),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.placeholder)
        p.setFont(small)
        for ac in sorted(self.aircraft, key=lambda a: a.icao == self.sel_icao):
            pt = self._pt(ac.elev, ac.bearing)
            kind, size = icon_kind(ac)
            sel = ac.icao == self.sel_icao
            p.save()
            p.translate(pt)
            p.rotate((ac.track or 0.0) - 0.0)
            if sel:
                p.setPen(QPen(ACCENT, 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(0, 0), size * 0.7, size * 0.7)
            p.setPen(QPen(text, 0.8))
            p.setBrush(altitude_color(ac.best_alt_ft(), ac.on_ground))
            p.drawPath(aircraft_icon(kind, size * 0.8))
            p.restore()
            p.setPen(text)
            p.drawText(QPointF(pt.x() + size * 0.5, pt.y() + 4), f"{ac.label()}  {ac.elev:.0f}°")
        p.end()

    def mouseReleaseEvent(self, e) -> None:
        best, best_d = None, 18.0
        for ac in self.aircraft:
            pt = self._pt(ac.elev, ac.bearing)
            d = math.hypot(pt.x() - e.position().x(), pt.y() - e.position().y())
            if d < best_d:
                best, best_d = ac, d
        self.sel_icao = best.icao if best else None
        self.selected.emit(self.sel_icao)
        self.update()


# ------------------------------------------------------------ line chart
class LineChart(QWidget):
    """Minimal line chart with axes."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.x_label = ""
        self.y_label = ""
        self.title = ""
        self.marker: float | None = None
        self.zero_line = True

    def set_data(self, xs, ys, x_label: str, y_label: str, title: str = "") -> None:
        self.xs, self.ys = list(xs), list(ys)
        self.x_label, self.y_label, self.title = x_label, y_label, title
        self.update()

    def set_marker(self, x: float | None) -> None:
        self.marker = x
        self.update()

    @staticmethod
    def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
        if hi <= lo:
            return [lo]
        raw = (hi - lo) / n
        mag = 10 ** math.floor(math.log10(raw))
        step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
        start = math.ceil(lo / step) * step
        ticks, v = [], start
        while v <= hi + 1e-9:
            ticks.append(round(v, 10))
            v += step
        return ticks

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        grid = QColor(text)
        grid.setAlpha(50)
        line = pal.color(pal.ColorRole.Highlight)
        fm = p.fontMetrics()
        top = 12 + (fm.height() + 2 if self.title else 0)
        left, right, bottom = 60, 14, 40
        w, h = self.width() - left - right, self.height() - top - bottom
        if self.title:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(text)
            p.drawText(QRectF(0, 2, self.width(), fm.height() + 4), Qt.AlignmentFlag.AlignHCenter, self.title)
            p.setFont(self.font())
        if w < 50 or h < 40:
            p.end()
            return
        if not self.xs:
            p.setPen(grid)
            p.drawRect(left, top, w, h)
            p.end()
            return
        x0, x1 = min(self.xs), max(self.xs)
        y0, y1 = min(self.ys + ([0.0] if self.zero_line else [])), max(self.ys + [0.0])
        pad = (y1 - y0) * 0.08 or 1.0
        y0, y1 = y0 - (pad if y0 < 0 else 0), y1 + pad
        if x1 == x0:
            x1 = x0 + 1

        def X(v):
            return left + (v - x0) / (x1 - x0) * w

        def Y(v):
            return top + (y1 - v) / (y1 - y0) * h

        p.setPen(QPen(grid, 1))
        for ty in self._ticks(y0, y1, 4):
            p.drawLine(QPointF(left, Y(ty)), QPointF(left + w, Y(ty)))
        p.setPen(text)
        for ty in self._ticks(y0, y1, 4):
            s = f"{ty:g}"
            p.drawText(QPointF(left - 6 - fm.horizontalAdvance(s), Y(ty) + fm.ascent() / 2.5), s)
        for tx in self._ticks(x0, x1, 6):
            s = f"{tx:g}"
            p.drawText(QPointF(X(tx) - fm.horizontalAdvance(s) / 2, top + h + fm.height()), s)
        p.drawText(QRectF(left, top + h + fm.height() + 2, w, fm.height() + 4), Qt.AlignmentFlag.AlignHCenter,
                   self.x_label)
        p.save()
        p.translate(12, top + h / 2)
        p.rotate(-90)
        p.drawText(QRectF(-h / 2, -fm.height() / 2 - 2, h, fm.height() + 4), Qt.AlignmentFlag.AlignHCenter,
                   self.y_label)
        p.restore()
        path = QPainterPath()
        path.moveTo(X(self.xs[0]), Y(self.ys[0]))
        for x, y in zip(self.xs[1:], self.ys[1:]):
            path.lineTo(X(x), Y(y))
        p.setPen(QPen(line, 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.marker is not None and x0 <= self.marker <= x1:
            p.setPen(QPen(ACCENT, 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(X(self.marker), top), QPointF(X(self.marker), top + h))
        p.end()


class CoveragePlot(QWidget):
    """How far your antenna has heard aircraft in each direction."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(260, 260)
        self.values = [0.0] * 36
        self.title = ""

    def set_values(self, values, title: str = "") -> None:
        self.values = list(values)
        self.title = title
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        grid = QColor(text)
        grid.setAlpha(60)
        fm = p.fontMetrics()
        top = fm.height() + 6
        w, h = self.width(), self.height() - top
        r = max(30.0, min(w, h) / 2.0 - 24)
        cx, cy = w / 2.0, top + h / 2.0
        if self.title:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(text)
            p.drawText(QRectF(0, 2, w, fm.height() + 4), Qt.AlignmentFlag.AlignHCenter, self.title)
            p.setFont(self.font())
        top_km = max(50.0, max(self.values) * 1.1)
        step = next((s for s in (25, 50, 100, 150, 200) if top_km / s <= 4), 250)
        p.setBrush(Qt.BrushStyle.NoBrush)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        p.setFont(small)
        k = step
        while k <= top_km:
            rr = r * k / top_km
            p.setPen(QPen(grid, 1, Qt.PenStyle.DashLine))
            p.drawEllipse(QPointF(cx, cy), rr, rr)
            p.setPen(text)
            p.drawText(QPointF(cx + 3, cy - rr + 11), fmt.dist(k).replace(".0", ""))
            k += step
        p.setFont(self.font())
        for key, x, y in (("dir_N", cx, cy - r - 6), ("dir_S", cx, cy + r + 16), ("dir_E", cx + r + 12, cy + 4),
                          ("dir_W", cx - r - 12, cy + 4)):
            s = tr(key)
            p.setPen(text)
            p.drawText(QPointF(x - p.fontMetrics().horizontalAdvance(s) / 2, y), s)
        if any(self.values):
            poly = QPolygonF()
            for i, km in enumerate(self.values):
                a = math.radians(i * 10 + 5)
                rr = r * km / top_km
                poly.append(QPointF(cx + rr * math.sin(a), cy - rr * math.cos(a)))
            c = QColor(ACCENT)
            c.setAlpha(90)
            p.setBrush(c)
            p.setPen(QPen(ACCENT.darker(130), 1.5))
            p.drawPolygon(poly)
        p.end()


def lang_font_hint() -> str:
    return T.lang
