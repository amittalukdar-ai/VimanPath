"""Hands-on experiments for the Learn tab: move a slider, see what changes."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from . import fmt, geo, modes
from .i18n import tr
from .places import AIRPORTS, TOWNS
from .widgets import ACCENT, altitude_color, aircraft_icon

EXAMPLES = [
    ("ex_ident", "8D4840D6202CC371C32CE0576098"),
    ("ex_pos_even", "8D40621D58C382D690C8AC2863A7"),
    ("ex_pos_odd", "8D40621D58C386435CC412692AD6"),
    ("ex_velocity", "8D485020994409940838175B284F"),
    ("ex_airspeed", "8DA05F219B06B6AF189400CBC33F"),
    ("ex_target", "8DA05629EA21485CBF3F8CADAEEB"),
]


def _value_label() -> QLabel:
    lbl = QLabel()
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    return lbl


def isa(alt_ft: float) -> tuple[float, float]:
    """Standard atmosphere: (temperature °C, pressure hPa) at a height."""
    if alt_ft <= 36089:
        t = 15.0 - 0.0019812 * alt_ft
        pr = 1013.25 * (1 - 6.8756e-6 * alt_ft) ** 5.2559
    else:
        t = -56.5
        pr = 226.32 * math.exp(-4.806e-5 * (alt_ft - 36089))
    return t, pr


class _Base(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def home(self):
        s = getattr(self.main, "settings", None) or {}
        return float(s.get("lat", 27.4728)), float(s.get("lon", 94.912)), float(s.get("alt_m", 108))

    def retranslate(self) -> None:
        self.update_view()

    def update_view(self) -> None:
        pass


# ---------------------------------------------------------------- decoder
class DecoderExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        from .msgview import BitExplorer
        v = QVBoxLayout(self)
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        v.addWidget(self.intro)
        grid = QGridLayout()
        self.ex_btns = []
        for i, (key, text) in enumerate(EXAMPLES):
            b = QPushButton()
            b.clicked.connect(lambda _c=False, t=text: self.show_hex(t))
            grid.addWidget(b, i // 3, i % 3)
            self.ex_btns.append((b, key))
        v.addLayout(grid)
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setMaxLength(40)
        self.edit.returnPressed.connect(lambda: self.show_hex(self.edit.text()))
        self.go = QPushButton()
        self.go.clicked.connect(lambda: self.show_hex(self.edit.text()))
        self.live = QPushButton()
        self.live.clicked.connect(self._from_live)
        row.addWidget(self.edit, 1)
        row.addWidget(self.go)
        row.addWidget(self.live)
        v.addLayout(row)
        self.err = QLabel()
        self.err.setStyleSheet("QLabel { color: #CF222E; }")
        v.addWidget(self.err)
        self.bx = BitExplorer()
        v.addWidget(self.bx)
        self.last_pos = {}
        self.show_hex(EXAMPLES[0][1])

    def show_hex(self, text: str) -> None:
        text = "".join(ch for ch in text if ch in "0123456789abcdefABCDEF")
        m = modes.decode(text)
        if m is None:
            self.err.setText(tr("ex_bad_hex"))
            return
        self.err.setText("")
        self.edit.setText(m.raw)
        pair = ""
        if m.kind == "airpos":
            self.last_pos[(m.icao, m.cpr_odd)] = m
            other = self.last_pos.get((m.icao, not m.cpr_odd))
            if other is not None:
                even, odd = (other, m) if m.cpr_odd else (m, other)
                got = modes.cpr_global((even.cpr_lat, even.cpr_lon), (odd.cpr_lat, odd.cpr_lon), m.cpr_odd)
                if got:
                    pair = tr("ex_pair", lat=f"{got[0]:.4f}", lon=f"{got[1]:.4f}")
            else:
                pair = tr("ex_need_pair")
        self.bx.show_message(m, pair)

    def _from_live(self) -> None:
        buf = getattr(getattr(self.main, "messages_tab", None), "buffer", None)
        if buf:
            for _t, m, _label in reversed(buf):
                if m.df == 17:
                    self.show_hex(m.raw)
                    return
        self.err.setText(tr("ex_no_live"))

    def update_view(self) -> None:
        self.intro.setText(tr("ex_decoder_intro"))
        for b, key in self.ex_btns:
            b.setText(tr(key))
        self.edit.setPlaceholderText(tr("ex_paste"))
        self.go.setText(tr("ex_decode"))
        self.live.setText(tr("ex_live"))
        self.bx.retranslate()


# --------------------------------------------------------------- altitude
class AltitudeCanvas(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(220, 260)
        self.alt_ft = 35000.0

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        top_ft = 45000.0
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        sky = QColor(70, 130, 200, 60)
        p.fillRect(QRectF(0, 0, w, h), sky)

        def Y(ft):
            return h - 20 - (h - 40) * ft / top_ft

        # mountains (heights in feet)
        for x, ft, name in ((0.18, 6447, "Shillong Peak"), (0.42, 28169, "Kangchenjunga"), (0.66, 29032, "Everest")):
            path = QPainterPath()
            path.moveTo(w * (x - 0.16), Y(0))
            path.lineTo(w * x, Y(ft))
            path.lineTo(w * (x + 0.16), Y(0))
            path.closeSubpath()
            p.setPen(QPen(QColor(90, 90, 90), 1))
            p.setBrush(QColor(150, 140, 120, 160))
            p.drawPath(path)
        p.setBrush(QColor(80, 150, 80))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(0, Y(0), w, 20))
        p.setPen(QPen(text, 1, Qt.PenStyle.DashLine))
        for ft in (10000, 20000, 30000, 40000):
            p.drawLine(QPointF(0, Y(ft)), QPointF(w, Y(ft)))
            p.drawText(QPointF(4, Y(ft) - 3), fmt.alt(ft))
        y = Y(min(self.alt_ft, top_ft))
        p.save()
        p.translate(w * 0.86, y)
        p.rotate(90)
        p.setPen(QPen(text, 1))
        p.setBrush(altitude_color(self.alt_ft))
        p.drawPath(aircraft_icon("jet", 30))
        p.restore()
        p.end()


class AltitudeExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        h = QHBoxLayout(self)
        left = QVBoxLayout()
        self.lbl = QLabel()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 450)
        self.slider.setValue(350)
        self.slider.valueChanged.connect(self.update_view)
        self.out = _value_label()
        left.addWidget(self.lbl)
        left.addWidget(self.slider)
        left.addWidget(self.out)
        left.addStretch(1)
        h.addLayout(left, 3)
        self.canvas = AltitudeCanvas()
        h.addWidget(self.canvas, 2)

    def update_view(self) -> None:
        ft = self.slider.value() * 100.0
        self.canvas.alt_ft = ft
        self.canvas.update()
        t, pr = isa(ft)
        self.lbl.setText(tr("ex_alt_slider"))
        everest = ft / 29032.0
        self.out.setText(tr("ex_alt_out", ft=fmt.num(ft), m=fmt.num(ft * geo.FT), fl=fmt.flight_level(ft) or "–",
                            t=f"{t:.0f}", p=f"{pr:.0f}", pct=f"{pr / 1013.25 * 100:.0f}", ev=f"{everest:.1f}"))


# ------------------------------------------------------------------ speed
class SpeedExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        v = QVBoxLayout(self)
        self.lbl = QLabel()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 600)
        self.slider.setValue(450)
        self.slider.valueChanged.connect(self.update_view)
        self.out = _value_label()
        v.addWidget(self.lbl)
        v.addWidget(self.slider)
        v.addWidget(self.out)

    def update_view(self) -> None:
        kt = float(self.slider.value())
        kmh = kt * geo.KT_KMH
        self.lbl.setText(tr("ex_speed_slider"))
        lat, lon, _h = self.home()
        near = min(AIRPORTS, key=lambda a: geo.distance_km(lat, lon, a.lat, a.lon))
        trips = []
        for code in ("VIDP", "VECC", "VEGT"):
            ap = next((a for a in AIRPORTS if a.code == code), None)
            if ap is None or ap is near:
                continue
            d = geo.distance_km(near.lat, near.lon, ap.lat, ap.lon)
            hours = d / kmh if kmh > 0 else 0
            trips.append(tr("ex_trip", a=near.name(), b=ap.name(), km=fmt.num(d), h=int(hours),
                            m=int(round((hours - int(hours)) * 60))))
        mach_high = kt / 573.0
        mach_low = kt / 661.5
        self.out.setText(tr("ex_speed_out", kt=fmt.num(kt), kmh=fmt.num(kmh), ms=fmt.num(kmh / 3.6),
                            mh=f"{mach_high:.2f}", ml=f"{mach_low:.2f}", car=f"{kmh / 60:.0f}")
                         + "<br>" + "<br>".join(trips))


# ------------------------------------------------------------------ range
class RangeCanvas(QWidget):
    """The curved Earth (much more curved than real, so you can see it), your
    antenna on the left, and the farthest point where an aircraft is still in
    a straight line from the antenna."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(200)
        self.h1 = 6.0
        self.h2_ft = 35000.0
        self.dist = 300.0

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        chord, sag = w * 0.96, h * 0.30
        R = (chord * chord / 4.0 + sag * sag) / (2.0 * sag)
        top_y = h * 0.62
        cx, cy = w / 2.0, top_y + R

        def at(theta, r):
            return QPointF(cx + r * math.sin(theta), cy - r * math.cos(theta))

        # the ground
        p.setPen(QPen(QColor(60, 140, 70), 3))
        p.setBrush(QColor(80, 150, 80, 70))
        p.drawEllipse(QPointF(cx, cy), R, R)
        theta_a = -math.asin(min(1.0, (chord * 0.40) / R))
        ant_px = 6.0 + self.h1 * 1.6
        alt_px = 8.0 + self.h2_ft / 45000.0 * h * 0.42
        base = at(theta_a, R)
        tip = at(theta_a, R + ant_px)
        p.setPen(QPen(text, 3))
        p.drawLine(base, tip)
        p.setBrush(text)
        p.drawEllipse(tip, 3, 3)
        # tangent from the antenna tip, then on to the aircraft's height
        ra = R + ant_px
        phi = math.acos(R / ra)
        theta_t = theta_a + phi
        t_pt = at(theta_t, R)
        ux, uy = t_pt.x() - tip.x(), t_pt.y() - tip.y()
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        rp = R + alt_px
        k = math.sqrt(max(0.0, rp * rp - R * R))
        plane = QPointF(t_pt.x() + ux * k, t_pt.y() + uy * k)
        p.setPen(QPen(ACCENT, 2, Qt.PenStyle.DashLine))
        p.drawLine(tip, plane)
        p.setPen(QPen(text, 1, Qt.PenStyle.DotLine))
        p.drawLine(at(math.atan2(plane.x() - cx, cy - plane.y()), R), plane)
        p.save()
        p.translate(plane)
        p.rotate(90)
        p.setPen(QPen(text, 1))
        p.setBrush(altitude_color(self.h2_ft))
        p.drawPath(aircraft_icon("jet", 24))
        p.restore()
        p.setPen(QPen(QColor(207, 34, 46), 2))
        p.drawEllipse(t_pt, 4, 4)
        p.end()


class RangeExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        v = QVBoxLayout(self)
        grid = QGridLayout()
        self.l1, self.l2 = QLabel(), QLabel()
        self.s1 = QSlider(Qt.Orientation.Horizontal)
        self.s1.setRange(1, 60)
        s = getattr(main, "settings", None) or {}
        self.s1.setValue(int(s.get("antenna_m", 6)))
        self.s2 = QSlider(Qt.Orientation.Horizontal)
        self.s2.setRange(1, 450)
        self.s2.setValue(350)
        for sl in (self.s1, self.s2):
            sl.valueChanged.connect(self.update_view)
        grid.addWidget(self.l1, 0, 0)
        grid.addWidget(self.s1, 0, 1)
        grid.addWidget(self.l2, 1, 0)
        grid.addWidget(self.s2, 1, 1)
        v.addLayout(grid)
        row = QHBoxLayout()
        self.presets = []
        for key, ft in (("ex_pre_heli", 1500), ("ex_pre_atr", 17000), ("ex_pre_jet", 37000)):
            b = QPushButton()
            b.clicked.connect(lambda _c=False, ft=ft: self.s2.setValue(ft // 100))
            row.addWidget(b)
            self.presets.append((b, key))
        row.addStretch(1)
        v.addLayout(row)
        self.canvas = RangeCanvas()
        v.addWidget(self.canvas)
        self.out = _value_label()
        v.addWidget(self.out)

    def update_view(self) -> None:
        h1 = float(self.s1.value())
        ft = self.s2.value() * 100.0
        d = geo.radio_horizon_km(h1, ft * geo.FT)
        self.l1.setText(tr("ex_range_ant", m=int(h1)))
        self.l2.setText(tr("ex_range_alt", alt=fmt.alt(ft, both=True)))
        for b, key in self.presets:
            b.setText(tr(key))
        self.canvas.h1, self.canvas.h2_ft, self.canvas.dist = h1, ft, d
        self.canvas.update()
        loss = geo.free_space_loss_db(d)
        lat, lon, _h = self.home()
        towns = sorted(((geo.distance_km(lat, lon, t.lat, t.lon), t) for t in TOWNS), key=lambda x: x[0])
        inside = [t for k, t in towns if 15 < k <= d]
        far = inside[-1] if inside else None
        comp = tr("ex_range_town", town=far.name(), km=fmt.num(geo.distance_km(lat, lon, far.lat, far.lon))) if far \
            else ""
        power = int(round(loss / 10.0))
        self.out.setText(tr("ex_range_out", km=fmt.num(d), loss=f"{loss:.0f}", power=power) + " " + comp)


# -------------------------------------------------------------- sky angle
class SkyAngleExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        v = QVBoxLayout(self)
        grid = QGridLayout()
        self.l1, self.l2 = QLabel(), QLabel()
        self.s1 = QSlider(Qt.Orientation.Horizontal)
        self.s1.setRange(1, 300)
        self.s1.setValue(20)
        self.s2 = QSlider(Qt.Orientation.Horizontal)
        self.s2.setRange(5, 400)
        self.s2.setValue(60)
        for sl in (self.s1, self.s2):
            sl.valueChanged.connect(self.update_view)
        grid.addWidget(self.l1, 0, 0)
        grid.addWidget(self.s1, 0, 1)
        grid.addWidget(self.l2, 1, 0)
        grid.addWidget(self.s2, 1, 1)
        v.addLayout(grid)
        self.out = _value_label()
        v.addWidget(self.out)

    def update_view(self) -> None:
        km = float(self.s1.value())
        ft = self.s2.value() * 100.0
        lat, lon, h = self.home()
        tlat, tlon = geo.destination(lat, lon, 45.0, km)
        el, _az, slant = geo.look_angles(lat, lon, h, tlat, tlon, ft * geo.FT)
        self.l1.setText(tr("ex_sky_dist", km=fmt.num(km)))
        self.l2.setText(tr("ex_sky_alt", alt=fmt.alt(ft, both=True)))
        delay = slant * 1000.0 / geo.SOUND_M_S
        self.out.setText(tr("ex_sky_out", el=f"{el:.1f}", fists=f"{geo.fists(el):.1f}", slant=fmt.num(slant, 1),
                            delay=f"{delay:.0f}"))


# ----------------------------------------------------------------- squawk
SQUAWK_KEYS = {"7500": "sq_7500", "7600": "sq_7600", "7700": "sq_7700", "2000": "sq_2000", "7000": "sq_7000",
               "1200": "sq_1200", "1000": "sq_1000"}


class SquawkExplorer(_Base):
    def __init__(self, main) -> None:
        super().__init__(main)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.boxes = []
        big = QFont(self.font())
        big.setPointSizeF(big.pointSizeF() + 8)
        big.setBold(True)
        for digit in (7, 7, 0, 0):
            sb = QSpinBox()
            sb.setRange(0, 7)
            sb.setValue(digit)
            sb.setFont(big)
            sb.valueChanged.connect(self.update_view)
            row.addWidget(sb)
            self.boxes.append(sb)
        row.addStretch(1)
        v.addLayout(row)
        self.out = _value_label()
        v.addWidget(self.out)

    def update_view(self) -> None:
        code = "".join(str(b.value()) for b in self.boxes)
        meaning = tr(SQUAWK_KEYS.get(code, "sq_other"))
        pulses = []
        for letter, digit in zip("ABCD", code):
            d = int(digit)
            pulses.append(f"{letter}4={d >> 2 & 1} {letter}2={d >> 1 & 1} {letter}1={d & 1}")
        self.out.setText(tr("ex_squawk_out", code=code, meaning=meaning, pulses=" · ".join(pulses)))


def make_explorer(kind: str, main):
    return {"decoder": DecoderExplorer, "altitude": AltitudeExplorer, "speed": SpeedExplorer,
            "range": RangeExplorer, "skyangle": SkyAngleExplorer, "squawk": SquawkExplorer}[kind](main)
