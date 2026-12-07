"""The card that explains one aircraft, and the 'look up now' panel."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import fmt, geo
from .aviation import CATEGORY_KEYS, SPECIAL_SQUAWKS
from .i18n import T, tr
from .learn import InfoButton, register, wrap_label
from .tracker import Tracker

CARD = ("#detailsCard { border: 1px solid rgba(127,127,127,0.35); border-radius: 8px; }")
TIP = ("QLabel { background: rgba(240,180,20,0.16); border-left: 4px solid #f0b414; border-radius: 4px;"
       " padding: 6px 8px; }")

# (row key, concept id)
ROWS = [
    ("d_what", "aircraft_type"),
    ("d_reg", "registration"),
    ("d_icao", "icao_address"),
    ("d_cat", "category"),
    ("d_alt", "altitude"),
    ("d_speed", "ground_speed"),
    ("d_track", "track_heading"),
    ("d_vrate", "vertical_rate"),
    ("d_dist", "slant_range"),
    ("d_elev", "elevation"),
    ("d_squawk", "squawk"),
    ("d_signal", "signal_strength"),
    ("d_msgs", "message_bits"),
    ("d_seen", "broadcast_rate"),
    ("d_selalt", "selected_altitude"),
    ("d_version", "adsb"),
]


def type_text(ac) -> str:
    info = ac.type_info()
    if info:
        name, kind, engines, seats, cruise = info
        return tr("d_type_info", name=name, kind=tr("kind_" + kind), engines=engines, seats=seats, cruise=cruise)
    if ac.desc:
        return ac.desc.title() if ac.desc.isupper() else ac.desc
    return ac.type or "–"


def title_text(ac) -> str:
    airline, flight = ac.airline()
    if airline:
        name = {"en": airline[0], "as": airline[1], "hi": airline[2]}.get(T.lang, airline[0])
        return f"{ac.callsign} — {name} {flight}"
    return ac.label()


def phase_text(ac) -> str:
    key, ap = Tracker.phase(ac)
    if ap is not None:
        return tr(key + "_at", ap=f"{ap.name()} ({ap.iata})")
    return tr(key)


def look_text(ac) -> str:
    """'Look north-east, 25° above the horizon...'"""
    if ac.elev is None or ac.bearing is None:
        return tr("look_nopos")
    if ac.elev < 0:
        return tr("look_below", dir=tr(geo.compass_key(ac.bearing)))
    delay = (ac.slant_km or 0) * 1000.0 / geo.SOUND_M_S
    return tr("look_at", dir=tr(geo.compass_key(ac.bearing)), el=f"{ac.elev:.0f}", fists=f"{geo.fists(ac.elev):.1f}",
              km=fmt.num(ac.slant_km or 0, 1), delay=f"{delay:.0f}")


class DetailsCard(QFrame):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.setObjectName("detailsCard")
        self.setStyleSheet(CARD)
        v = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.sub = QLabel()
        self.sub.setWordWrap(True)
        self.phase = QLabel()
        self.phase.setWordWrap(True)
        self.phase.setStyleSheet(TIP)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        v.addWidget(self.phase)
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        self.cells = {}
        self.infos = {}
        for r, (key, cid) in enumerate(ROWS):
            name = QLabel()
            name.setStyleSheet("QLabel { color: gray; }")
            val = QLabel()
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            info = InfoButton(cid)
            grid.addWidget(name, r, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(info, r, 1, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(val, r, 2)
            self.cells[key] = (name, val)
            self.infos[key] = info
        grid.setColumnStretch(2, 1)
        v.addLayout(grid)
        self.special = wrap_label()
        self.special.setStyleSheet("QLabel { background: rgba(207,34,46,0.14); border-left: 4px solid #CF222E;"
                                   " border-radius: 4px; padding: 6px 8px; }")
        v.addWidget(self.special)
        row = QHBoxLayout()
        self.follow_btn = QPushButton()
        self.follow_btn.setCheckable(True)
        self.follow_btn.toggled.connect(self._follow)
        self.sky_btn = QPushButton()
        self.sky_btn.clicked.connect(lambda: self.main.go_tab("sky"))
        self.msg_btn = QPushButton()
        self.msg_btn.clicked.connect(self._messages)
        for b in (self.follow_btn, self.sky_btn, self.msg_btn):
            row.addWidget(b)
        v.addLayout(row)
        v.addStretch(1)
        self.ac = None
        register(self)
        self.retranslate()

    def _follow(self, on: bool) -> None:
        self.main.radar.follow = on
        if on and self.ac is not None and self.ac.has_position:
            self.main.radar.pan = self.main.radar.km_xy(self.ac.lat, self.ac.lon)
        self.main.radar.update()

    def _messages(self) -> None:
        self.main.messages_tab.only_sel.setChecked(True)
        self.main.go_tab("messages")

    def retranslate(self) -> None:
        base = QFont(self.font())
        tf = QFont(base)
        tf.setBold(True)
        tf.setPointSizeF(base.pointSizeF() + 4)
        self.title.setFont(tf)
        for key, (name, _val) in self.cells.items():
            name.setText(tr(key))
        self.follow_btn.setText(tr("d_follow"))
        self.sky_btn.setText(tr("d_in_sky"))
        self.msg_btn.setText(tr("d_messages"))
        self.show_aircraft(self.ac)

    def show_aircraft(self, ac) -> None:
        self.ac = ac
        has = ac is not None
        for w in (self.sub, self.phase, self.follow_btn, self.sky_btn, self.msg_btn):
            w.setVisible(has)
        for key, (name, val) in self.cells.items():
            name.setVisible(has)
            val.setVisible(has)
            self.infos[key].setVisible(has)
        if not has:
            self.title.setText(tr("d_none"))
            self.special.setText(tr("d_none_hint"))
            self.special.setStyleSheet(TIP)
            self.special.show()
            return
        self.title.setText(title_text(ac))
        self.sub.setText(tr("d_demo") if ac.demo else (tr("d_source_" + ac.source) if ac.source else ""))
        self.phase.setText(phase_text(ac))
        alt = ac.best_alt_ft()
        vals = {
            "d_what": type_text(ac),
            "d_reg": ac.reg or "–",
            "d_icao": ac.hex + ("  " + tr("d_india_block") if 0x800000 <= ac.icao <= 0x83FFFF else ""),
            "d_cat": (f"{ac.category} — {tr(CATEGORY_KEYS[ac.category])}" if ac.category in CATEGORY_KEYS
                      else (ac.category or "–")),
            "d_alt": tr("map_ground") if ac.on_ground else
            (fmt.alt(alt, both=True) + (f"  ·  {fmt.flight_level(alt)}" if fmt.flight_level(alt) else "")),
            "d_speed": fmt.speed(ac.gs, both=True),
            "d_track": fmt.direction(ac.track),
            "d_vrate": fmt.vrate(ac.vrate, both=True),
            "d_dist": (tr("d_dist_val", ground=fmt.dist(ac.dist_km), slant=fmt.dist(ac.slant_km),
                          dir=tr(geo.compass_key(ac.bearing))) if ac.dist_km is not None else tr("look_nopos")),
            "d_elev": look_text(ac),
            "d_squawk": ac.squawk or "–",
            "d_signal": fmt.rssi(ac.rssi),
            "d_msgs": fmt.num(ac.messages),
            "d_seen": fmt.seconds_ago(max(0.0, time.time() - ac.last_seen)),
            "d_selalt": fmt.alt(ac.sel_alt) if ac.sel_alt else "–",
            "d_version": str(ac.version) if ac.version is not None else "–",
        }
        for key, (name, val) in self.cells.items():
            val.setText(vals.get(key, "–"))
            hide = key in ("d_selalt", "d_version", "d_signal") and vals.get(key) == "–"
            name.setVisible(not hide)
            val.setVisible(not hide)
            self.infos[key].setVisible(not hide)
        sq = SPECIAL_SQUAWKS.get(ac.squawk or "")
        emerg = ac.emergency and ac.emergency != "none"
        if sq or emerg:
            self.special.setStyleSheet("QLabel { background: rgba(207,34,46,0.14); border-left: 4px solid #CF222E;"
                                       " border-radius: 4px; padding: 6px 8px; }")
            self.special.setText(tr(sq) if sq else tr("d_emergency", what=ac.emergency))
            self.special.show()
        else:
            self.special.hide()
