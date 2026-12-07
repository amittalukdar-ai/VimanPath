"""The main window: choose where data comes from, and see the aircraft on a map,
in a list, in the sky above you, as raw messages, and as statistics."""

from __future__ import annotations

import os
import sys
import threading
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
                               QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSpinBox, QSplitter, QSystemTrayIcon, QTableWidget,
                               QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import APP_VERSION
from . import fmt, geo
from . import learn as learn_mod
from . import modes
from .aircraftdb import AircraftDB
from .config import documents_dir
from .details import DetailsCard, look_text, phase_text, title_text
from .i18n import LANGUAGES, T, tr
from .learn import LC, LearnChips, LearnTab, info_icon, label_with_info, open_concept
from .msgview import MessagesTab
from .onboarding import WelcomeDialog
from .places import PRESETS
from .radiotab import PRACTICE, RadioTab
from .safety import SafetyFilter
from .sources import DemoSource, Dump1090Source, InternetSource, TcpSource
from .statstab import StatsTab, save_logbook
from .tracker import Tracker
from .widgets import RadarMap, SkyView

SOURCES = ["demo", "dongle", "network", "adsblol", "opensky"]
# "What it is doing" comes early: it is what a beginner understands first.
LIST_COLS = ["col_callsign", "col_airline", "col_type", "col_doing", "col_alt", "col_speed", "col_vrate",
             "col_dist", "col_dir", "col_elev", "col_squawk", "col_signal", "col_seen"]
LIST_WIDTHS = (90, 150, 140, 180, 90, 84, 92, 82, 84, 80, 76, 104)
LIST_CONCEPTS = {"col_callsign": "callsign", "col_airline": "callsign", "col_type": "aircraft_type",
                 "col_alt": "altitude", "col_speed": "ground_speed", "col_vrate": "vertical_rate",
                 "col_dist": "slant_range", "col_dir": "azimuth", "col_elev": "elevation", "col_squawk": "squawk",
                 "col_signal": "signal_strength", "col_seen": "broadcast_rate", "col_doing": "flight_phases"}
TIP = ("QLabel { background: rgba(240,180,20,0.16); border-left: 4px solid #f0b414; border-radius: 4px;"
       " padding: 6px 8px; }")
SAFE = ("QLabel { background: rgba(46,160,67,0.12); border-left: 4px solid #2EA043; border-radius: 4px;"
        " padding: 5px 8px; }")
WARN = ("QLabel { background: rgba(207,34,46,0.12); border-left: 4px solid #CF222E; border-radius: 4px;"
        " padding: 5px 8px; }")
ALERT_REPEAT_S = 1800


def apply_font(app: QApplication, lang: str) -> None:
    """Nirmala UI (built into Windows 10/11) draws Assamese and Hindi correctly."""
    font = QFont(app.font())
    if sys.platform.startswith("win"):
        font.setFamilies(["Nirmala UI", "Segoe UI"] if lang in ("as", "hi") else ["Segoe UI", "Nirmala UI"])
    font.setPointSizeF(10)
    app.setFont(font)


class NumItem(QTableWidgetItem):
    """A table cell that sorts by number, not by text."""

    def __init__(self, text: str, value) -> None:
        super().__init__(text)
        self.value = value if value is not None else float("-inf")

    def __lt__(self, other) -> bool:
        if isinstance(other, NumItem):
            return self.value < other.value
        return super().__lt__(other)


class Bridge(QObject):
    db_progress = Signal(int, int)
    db_done = Signal(bool, str)


class MainWindow(QMainWindow):
    def __init__(self, app, settings, icon) -> None:
        super().__init__()
        self.app = app
        self.settings = settings
        self.icon = icon
        self.setWindowIcon(icon)
        learn_mod.MAIN = self
        self._binds = []
        self._tips = []
        self.source = None
        self._kind = None
        self.selected_icao = None
        self._status = ("st_idle", {})
        self._db_busy = False
        self._last_log_save = time.time()
        self._src_started = time.time()
        self._inet_got = False
        self._really_quit = False
        fmt.set_units(settings.get("units", "metric"))

        self.db = AircraftDB()
        self.db.load()
        self.safety = SafetyFilter(self.db)
        self.tracker = Tracker(self.safety, self.home())
        self.bridge = Bridge()
        self.bridge.db_progress.connect(self._db_progress)
        self.bridge.db_done.connect(self._db_done)

        self._build_ui()
        self._build_tray()
        self.tracker.message_sink = self.messages_tab.add
        self.retranslate()
        self.resize(1360, 860)

        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(1000)
        QTimer.singleShot(400, self.start_source)
        QTimer.singleShot(1500, self.radio_tab.start_probe)
        if not self.settings.get("first_run_done"):
            QTimer.singleShot(600, self.open_welcome)

    # ------------------------------------------------------------ helpers
    def bind(self, setter, key: str, **kw) -> None:
        self._binds.append((setter, key, kw))

    def _label(self, key: str, wrap: bool = False) -> QLabel:
        lbl = QLabel()
        lbl.setWordWrap(wrap)
        self.bind(lbl.setText, key)
        return lbl

    def _button(self, key: str, slot) -> QPushButton:
        b = QPushButton()
        self.bind(b.setText, key)
        b.clicked.connect(slot)
        return b

    def home(self) -> tuple[float, float, float]:
        s = self.settings
        return float(s["lat"]), float(s["lon"]), float(s["alt_m"]) + float(s.get("antenna_m", 6))

    def view_home(self) -> tuple[float, float, float]:
        """Where the map is centred: your station, or a far-away place watched over the internet."""
        if self.source_kind() in ("adsblol", "opensky"):
            place = self.settings.get("internet_place", "home")
            for code, lat, lon in PRACTICE:
                if code == place and lat is not None:
                    return lat, lon, 10.0
        return self.home()

    def source_kind(self) -> str:
        return self._kind or self.settings.get("source", "demo")

    def source_running(self) -> bool:
        return self.source is not None and self.source.running

    # ----------------------------------------------------------- building
    def _build_ui(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setSpacing(6)

        top = QHBoxLayout()
        self.title_lbl = self._label("hdr_brand")
        top.addWidget(self.title_lbl)
        top.addSpacing(14)
        top.addWidget(self._label("hdr_source"))
        self.source_combo = QComboBox()
        self.source_combo.currentIndexChanged.connect(self._on_source_combo)
        top.addWidget(self.source_combo)
        # For internet data: which sky to watch, right next to the source.
        self.watch_lbl = self._label("hdr_watch")
        top.addWidget(self.watch_lbl)
        self.watch_combo = QComboBox()
        self.watch_combo.currentIndexChanged.connect(self._on_watch_combo)
        top.addWidget(self.watch_combo)
        self.start_btn = QPushButton()
        self.start_btn.clicked.connect(self._toggle_source)
        top.addWidget(self.start_btn)
        top.addStretch(1)
        top.addWidget(self._label("language"))
        self.lang_combo = QComboBox()
        for code, name in LANGUAGES:
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.settings["language"])))
        self.lang_combo.currentIndexChanged.connect(self._on_language)
        top.addWidget(self.lang_combo)
        self.help_btn = QToolButton()
        self.help_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.help_btn)
        for key, slot in (("help_welcome", self.open_welcome), ("help_learn", lambda: self.go_tab("learn")),
                          ("help_safety", lambda: open_concept("safety_filter", self))):
            act = QAction(menu)
            self.bind(act.setText, key)
            act.triggered.connect(slot)
            menu.addAction(act)
        self.help_btn.setMenu(menu)
        self.bind(lambda s: self.help_btn.setText(f"?  {s}"), "help")
        top.addWidget(self.help_btn)
        outer.addLayout(top)

        # Are these aircraft real or pretend? Always answered here, in colour.
        srow = QHBoxLayout()
        self.badge = QLabel()
        self.badge.setTextFormat(Qt.TextFormat.PlainText)
        srow.addWidget(self.badge)
        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        srow.addWidget(self.status_lbl, 1)
        outer.addLayout(srow)

        banners = QHBoxLayout()
        self.safety_lbl = QLabel()
        self.safety_lbl.setWordWrap(True)
        self.safety_lbl.setStyleSheet(SAFE)
        self.safety_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.safety_lbl.linkActivated.connect(lambda _l: open_concept("safety_filter", self))
        banners.addWidget(self.safety_lbl, 3)
        self.db_lbl = QLabel()
        self.db_lbl.setWordWrap(True)
        self.db_lbl.setStyleSheet(TIP)
        banners.addWidget(self.db_lbl, 2)
        self.db_btn = QPushButton()
        self.db_btn.clicked.connect(self.download_db)
        banners.addWidget(self.db_btn)
        outer.addLayout(banners)

        self.tabs = QTabWidget()
        self.tab_index = {}
        for i, (name, key, builder) in enumerate([
            ("map", "tab_map", self._build_map_tab),
            ("list", "tab_list", self._build_list_tab),
            ("sky", "tab_sky", self._build_sky_tab),
            ("messages", "tab_messages", self._build_messages_tab),
            ("radio", "tab_radio", self._build_radio_tab),
            ("stats", "tab_stats", self._build_stats_tab),
            ("learn", "tab_learn", self._build_learn_tab),
            ("settings", "tab_settings", self._build_settings_tab),
        ]):
            self.tabs.addTab(builder(), "")
            self.tab_index[name] = i
            self.bind(lambda s, i=i: self.tabs.setTabText(i, s), key)
        self.tabs.currentChanged.connect(lambda _i: self.refresh_views())
        outer.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self.count_lbl = QLabel()
        self.statusBar().addPermanentWidget(self.count_lbl)

    def _build_map_tab(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        for text, slot in (("+", lambda: self.radar.zoom(0.75)), ("−", lambda: self.radar.zoom(1 / 0.75))):
            b = QPushButton(text)
            b.setFixedWidth(34)
            b.clicked.connect(slot)
            tools.addWidget(b)
        tools.addWidget(self._button("map_center", lambda: self.radar.center()))
        self.chk_labels = QCheckBox()
        self.bind(self.chk_labels.setText, "map_labels")
        self.chk_trails = QCheckBox()
        self.bind(self.chk_trails.setText, "map_trails")
        self.chk_cov = QCheckBox()
        self.bind(self.chk_cov.setText, "map_coverage")
        self.chk_labels.setChecked(bool(self.settings.get("map_labels", True)))
        self.chk_trails.setChecked(bool(self.settings.get("map_trails", True)))
        self.chk_cov.setChecked(bool(self.settings.get("map_coverage", False)))
        for cb in (self.chk_labels, self.chk_trails, self.chk_cov):
            cb.toggled.connect(self._map_options)
            tools.addWidget(cb)
        tools.addStretch(1)
        lv.addLayout(tools)
        self.radar = RadarMap()
        self.radar.range_km = float(self.settings.get("map_range_km", 250))
        self.radar.selected.connect(self.select)
        lv.addWidget(self.radar, 1)
        self._build_map_hint()
        lv.addWidget(LearnChips(["adsb", "altitude", "line_of_sight", "flight_phases"]))
        split.addWidget(left)
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFrameShape(QFrame.Shape.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sw = QWidget()
        sv = QVBoxLayout(sw)
        self.details = DetailsCard(self)
        sv.addWidget(self.details)
        self.look_lbl = QLabel()
        self.look_lbl.setWordWrap(True)
        self.look_lbl.setStyleSheet(SAFE)
        sv.addWidget(self.look_lbl)
        sv.addStretch(1)
        side.setWidget(sw)
        side.setMinimumWidth(360)
        split.addWidget(side)
        split.setSizes([900, 420])
        h.addWidget(split)
        self._map_options()
        return w

    def _build_map_hint(self) -> None:
        """A friendly box on an empty map: what is happening, and what to try."""
        hint = QFrame(self.radar)
        hint.setObjectName("maphint")
        hint.setStyleSheet("QFrame#maphint { background: rgba(255,255,255,235); border: 1px solid #d0d7de;"
                           " border-radius: 8px; } QFrame#maphint QLabel { background: transparent; }")
        hv = QVBoxLayout(hint)
        hv.setContentsMargins(14, 10, 14, 12)
        self.hint_lbl = QLabel()
        self.hint_lbl.setWordWrap(True)
        self.hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hv.addWidget(self.hint_lbl)
        brow = QHBoxLayout()
        brow.addStretch(1)
        self.hint_btns = {}
        for key, slot in (("start", self.start_source), ("delhi", self.watch_delhi),
                          ("demo", lambda: self.choose_source("demo"))):
            b = QPushButton()
            b.clicked.connect(slot)
            brow.addWidget(b)
            self.hint_btns[key] = b
        brow.addStretch(1)
        hv.addLayout(brow)
        hint.hide()
        self.map_hint = hint
        self._hint_state = None

    def _hint_for(self, vis):
        """(text, buttons) for the empty-map box, or None when the map has aircraft."""
        kind = self.source_kind()
        running = self.source_running()
        n_pos = sum(1 for a in vis if a.has_position)
        if running and n_pos:
            return None
        if not running:
            key, values = self._status
            if key.startswith("d1_err") or key == "st_need_d1":
                return tr(key, **values), ("delhi", "demo")
            return tr("hint_stopped"), ("start",)
        age = time.time() - self._src_started
        if kind == "demo":
            return None
        if kind in ("dongle", "network"):
            key, values = self._status
            if key in ("st_net_wait", "st_net_lost") or key.startswith("d1_err"):
                return tr(key, **values), ("delhi", "demo")
            if vis:
                return tr("hint_nopos", n=len(vis)), ()
            if age < 25:
                return tr("hint_listen"), ()
            return tr("hint_listen_long"), ("delhi", "demo")
        place = self._remote_place() or ""
        if not self._inet_got:
            key, values = self._status
            if key in ("st_net_error", "st_net_auth", "st_quota_day", "st_quota_wait"):
                return tr(key, **values), ("demo",)
            return tr("hint_inet_wait"), ()
        where = self.settings.get("internet_place", "home")
        if where == "home":
            return tr("hint_inet_empty_home"), ("delhi", "demo")
        if where == "delhi":
            return tr("hint_inet_empty", place=place), ("demo",)
        return tr("hint_inet_empty", place=place), ("delhi", "demo")

    def _update_map_hint(self, vis) -> None:
        hint = self._hint_for(vis)
        if hint is None:
            self.map_hint.hide()
            return
        text, buttons = hint
        self.hint_lbl.setText(text)
        for key, b in self.hint_btns.items():
            b.setText(tr("hint_btn_" + key))
            b.setVisible(key in buttons)
        width = min(560, max(280, self.radar.width() - 60))
        self.map_hint.setFixedWidth(width)
        self.map_hint.adjustSize()
        self.map_hint.move(int((self.radar.width() - width) / 2), 70)
        self.map_hint.show()
        self.map_hint.raise_()

    def _remote_place(self):
        """The name of the far-away place being watched over the internet, or None at home."""
        if self.source_kind() in ("adsblol", "opensky"):
            place = self.settings.get("internet_place", "home")
            if place != "home":
                return tr("place_" + place)
        return None

    def _build_list_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.list_tip = self._label("list_tip", wrap=True)
        self.list_tip.setStyleSheet(TIP)
        self._tips.append(self.list_tip)
        v.addWidget(self.list_tip)
        self.table = QTableWidget(0, len(LIST_COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().sectionDoubleClicked.connect(self._list_header_concept)
        self.table.itemSelectionChanged.connect(self._list_selected)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.go_tab("map"))
        for i, width in enumerate(LIST_WIDTHS):
            self.table.setColumnWidth(i, width)
        v.addWidget(self.table, 1)
        v.addWidget(LearnChips(["callsign", "squawk", "altitude", "vertical_rate", "signal_strength"]))
        return w

    def _build_sky_tab(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        self.sky = SkyView()
        self.sky.selected.connect(self.select)
        h.addWidget(self.sky, 3)
        side = QVBoxLayout()
        self.sky_title = self._label("sky_title")
        f = QFont(self.font())
        f.setBold(True)
        self.sky_title.setFont(f)
        side.addWidget(self.sky_title)
        self.sky_help = self._label("sky_help", wrap=True)
        self.sky_help.setStyleSheet(TIP)
        side.addWidget(self.sky_help)
        self.sky_look = QLabel()
        self.sky_look.setWordWrap(True)
        self.sky_look.setStyleSheet(SAFE)
        side.addWidget(self.sky_look)
        side.addWidget(LearnChips(["elevation", "azimuth", "slant_range", "sound_delay"], vertical=True))
        side.addStretch(1)
        sw = QWidget()
        sw.setLayout(side)
        sw.setMaximumWidth(420)
        h.addWidget(sw, 2)
        return w

    def _build_messages_tab(self) -> QWidget:
        self.messages_tab = MessagesTab(self)
        return self.messages_tab

    def _build_radio_tab(self) -> QWidget:
        self.radio_tab = RadioTab(self)
        # Keep its Save button in view below the long page, like in Settings.
        page = QWidget()
        pv = QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        pv.addWidget(self.radio_tab, 1)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #d0d7de;")
        pv.addWidget(line)
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 6, 10, 6)
        self.radio_tab.save_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 4px 16px; }")
        row.addWidget(self.radio_tab.save_btn)
        row.addWidget(self.radio_tab.saved_lbl, 1)
        pv.addWidget(bar)
        return page

    def _build_stats_tab(self) -> QWidget:
        self.stats_tab = StatsTab(self)
        return self.stats_tab

    def _build_learn_tab(self) -> QWidget:
        self.learn_tab = LearnTab(self)
        return self.learn_tab

    def _build_settings_tab(self) -> QWidget:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        st_box = QGroupBox()
        self.bind(st_box.setTitle, "set_station")
        form = QFormLayout(st_box)
        self.st_preset = QComboBox()
        self.st_preset.currentIndexChanged.connect(self._on_preset)
        self.st_lat = QDoubleSpinBox()
        self.st_lat.setRange(-90, 90)
        self.st_lat.setDecimals(4)
        self.st_lon = QDoubleSpinBox()
        self.st_lon.setRange(-180, 180)
        self.st_lon.setDecimals(4)
        self.st_alt = QSpinBox()
        self.st_alt.setRange(-100, 6000)
        self.st_ant = QSpinBox()
        self.st_ant.setRange(0, 300)
        form.addRow(self._label("set_place"), self.st_preset)
        form.addRow(self._label("set_lat"), self.st_lat)
        form.addRow(self._label("set_lon"), self.st_lon)
        form.addRow(self._label("set_ground"), self.st_alt)
        ant_lbl = self._label("set_antenna")
        form.addRow(label_with_info(ant_lbl, "line_of_sight"), self.st_ant)
        v.addWidget(st_box)

        view_box = QGroupBox()
        self.bind(view_box.setTitle, "set_view")
        vf = QFormLayout(view_box)
        self.units = QComboBox()
        vf.addRow(self._label("set_units"), self.units)
        self.trail_min = QSpinBox()
        self.trail_min.setRange(1, 60)
        vf.addRow(self._label("set_trail"), self.trail_min)
        self.tips_chk = QCheckBox()
        self.bind(self.tips_chk.setText, "set_tips")
        vf.addRow(self.tips_chk)
        v.addWidget(view_box)

        al_box = QGroupBox()
        self.bind(al_box.setTitle, "set_alerts")
        af = QFormLayout(al_box)
        self.alert_chk = QCheckBox()
        self.bind(self.alert_chk.setText, "set_alert_on")
        self.alert_km = QSpinBox()
        self.alert_km.setRange(1, 50)
        self.alert_km.setSuffix(" km")
        self.sound_chk = QCheckBox()
        self.bind(self.sound_chk.setText, "set_sound")
        self.logbook_chk = QCheckBox()
        self.bind(self.logbook_chk.setText, "set_logbook")
        af.addRow(self.alert_chk)
        af.addRow(self._label("set_alert_km"), self.alert_km)
        af.addRow(self.sound_chk)
        af.addRow(self.logbook_chk)
        v.addWidget(al_box)

        db_box = QGroupBox()
        self.bind(db_box.setTitle, "set_db")
        dv = QVBoxLayout(db_box)
        self.db_info = QLabel()
        self.db_info.setWordWrap(True)
        dv.addWidget(self.db_info)
        row = QHBoxLayout()
        self.db_btn2 = self._button("db_update", self.download_db)
        row.addWidget(self.db_btn2)
        row.addWidget(learn_mod.InfoButton("safety_filter"))
        row.addStretch(1)
        dv.addLayout(row)
        v.addWidget(db_box)

        # The Save button stays in view below the page, however far it is scrolled.
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 6, 10, 6)
        save_btn = self._button("set_save", self._save_settings)
        save_btn.setMinimumWidth(140)
        save_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 4px 16px; }")
        row.addWidget(save_btn)
        self.set_saved = QLabel()
        row.addWidget(self.set_saved, 1)

        about = QGroupBox()
        self.bind(about.setTitle, "set_about")
        av = QVBoxLayout(about)
        self.about_lbl = QLabel()
        self.about_lbl.setWordWrap(True)
        self.about_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.about_lbl.setOpenExternalLinks(True)
        av.addWidget(self.about_lbl)
        self.data_lbl = QLabel()
        self.data_lbl.setWordWrap(True)
        av.addWidget(self.data_lbl)
        av.addWidget(self._button("set_open_folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(documents_dir()))), 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(about)
        v.addStretch(1)
        # Keep the form a comfortable width on wide screens instead of stretching every box.
        inner.setMaximumWidth(860)
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(inner, 1)
        hl.addStretch(0)
        area.setWidget(holder)
        page = QWidget()
        pv = QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        pv.addWidget(area, 1)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #d0d7de;")
        pv.addWidget(line)
        pv.addWidget(bar)
        self._load_settings_form()
        return page

    def _build_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.icon, self)
        menu = QMenu(self)
        act_show = QAction(menu)
        self.bind(act_show.setText, "tray_show")
        act_show.triggered.connect(self._show_window)
        act_quit = QAction(menu)
        self.bind(act_quit.setText, "tray_quit")
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_show)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda _r: self._show_window())
        self.tray.messageClicked.connect(self._show_window)
        self.tray.show()

    # ------------------------------------------------------ translation
    def retranslate(self) -> None:
        for setter, key, kw in self._binds:
            setter(tr(key, **kw))
        self.setWindowTitle(tr("app_title"))
        base = QFont(self.app.font())
        tf = QFont(base)
        tf.setPointSizeF(base.pointSizeF() + 5)
        tf.setBold(True)
        self.title_lbl.setFont(tf)
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        for kind in SOURCES:
            self.source_combo.addItem(tr("src_" + kind), kind)
        self.source_combo.setCurrentIndex(max(0, self.source_combo.findData(self.source_kind())))
        self.source_combo.blockSignals(False)
        self._fill_watch_combo()
        self.safety_lbl.setText(tr("safety_banner"))
        self.table.setHorizontalHeaderLabels([tr(k) for k in LIST_COLS])
        for i, key in enumerate(LIST_COLS):
            item = self.table.horizontalHeaderItem(i)
            cid = LIST_CONCEPTS.get(key)
            if item is not None and cid:
                item.setIcon(info_icon(14))
                item.setToolTip(f"{LC.concept(cid)['s']}\n{tr('list_header_tip')}")
        self._fill_settings_combos()
        self.sky.placeholder = tr("sky_empty")
        self._set_map_note()
        self.about_lbl.setText(tr("about_text", version=APP_VERSION))
        self.data_lbl.setText(tr("data_folder", path=documents_dir()))
        learn_mod.retranslate_all()
        self.learn_tab.retranslate()
        self._update_db_labels()
        self._update_start_button()
        self._show_status()
        self._apply_tips()
        self.refresh_views(force=True)

    def _on_language(self, index: int) -> None:
        code = self.lang_combo.itemData(index)
        self.settings["language"] = code
        self.settings.save()
        T.set_language(code)
        apply_font(self.app, code)
        self.retranslate()

    def set_language(self, code: str) -> None:
        idx = self.lang_combo.findData(code)
        if idx >= 0 and idx != self.lang_combo.currentIndex():
            self.lang_combo.setCurrentIndex(idx)

    def _apply_tips(self) -> None:
        show = bool(self.settings.get("show_tips", True))
        for lbl in self._tips:
            lbl.setVisible(show)

    # ---------------------------------------------------------- sources
    def _on_source_combo(self, _index: int) -> None:
        kind = self.source_combo.currentData()
        if not kind or kind == self._kind and self.source_running():
            return
        self.settings["source"] = kind
        self.settings.save()
        self.start_source()

    def _toggle_source(self) -> None:
        if self.source_running():
            self.stop_source()
            self._set_status("st_stopped", {})
        else:
            self.start_source()

    def _update_start_button(self) -> None:
        self.start_btn.setText(tr("btn_stop") if self.source_running() else tr("btn_start"))
        self._update_badge()

    def stop_source(self) -> None:
        src, self.source = self.source, None
        if src is not None:
            try:
                src.stop()
            except RuntimeError:
                pass
            src.deleteLater()
        self._update_start_button()

    def start_source(self) -> None:
        self.stop_source()
        kind = self.settings.get("source", "demo")
        self._kind = kind
        self._src_started = time.time()
        self._inet_got = False
        self.source_combo.blockSignals(True)
        self.source_combo.setCurrentIndex(max(0, self.source_combo.findData(kind)))
        self.source_combo.blockSignals(False)
        self._fill_watch_combo()
        self.radio_tab.arrange(kind)
        self._set_map_note()
        self.tracker.clear()
        self.messages_tab.buffer.clear()
        s = self.settings
        lat, lon, h = self.view_home()
        self.tracker.set_home(lat, lon, h)
        self.radar.set_home(lat, lon)
        self.tracker.stale_s = 60
        if kind == "demo":
            src = DemoSource(lat, lon, float(s["alt_m"]), float(s.get("antenna_m", 6)))
        elif kind == "dongle":
            exe = self.radio_tab.exe or str(s.get("dump1090_path", ""))
            if not exe or not os.path.isfile(exe):
                self._set_status("st_need_d1", {})
                self.go_tab("radio")
                self._update_start_button()
                return
            src = Dump1090Source(exe, lat, lon, s.get("gain", "auto"), bool(s.get("bias_tee")))
        elif kind == "network":
            src = TcpSource(str(s.get("net_host", "127.0.0.1")), int(s.get("net_port", 30005)),
                            str(s.get("net_format", "beast")))
        else:
            src = InternetSource(kind, s, lat, lon, float(s.get("net_radius_km", 250)), int(s.get("poll_s", 30)))
            self.tracker.stale_s = max(90, int(s.get("poll_s", 30)) * 2 + 30)
        src.raw.connect(self._on_raw)
        src.states.connect(self._on_states)
        src.status.connect(self._set_status)
        src.log.connect(self.radio_tab.add_log)
        src.rssi.connect(self._on_rssi)
        src.finished.connect(self._on_finished)
        self.source = src
        src.start()
        mode = kind
        if kind == "network" and s.get("net_format") == "sbs":
            mode = "network_sbs"
        self.messages_tab.set_mode(mode)
        self._set_map_note()
        self._update_start_button()
        self.refresh_views(force=True)

    def _practice_note(self) -> str:
        place = self._remote_place()
        return tr("map_practice_note", place=place) if place else ""

    def _set_map_note(self) -> None:
        kind = self.source_kind()
        self.radar.attribution = tr("attr_" + kind) if kind in ("adsblol", "opensky") else tr("attr_map")
        self.radar.note = tr("map_demo_note") if kind == "demo" else self._practice_note()
        self.radar.note_live = kind != "demo"
        self.radar.update()

    def _fill_watch_combo(self) -> None:
        cur = self.settings.get("internet_place", "home")
        for combo in (self.watch_combo, self.radio_tab.place):
            combo.blockSignals(True)
            combo.clear()
            for code, _lat, _lon in PRACTICE:
                combo.addItem(tr("place_" + code), code)
            combo.setCurrentIndex(max(0, combo.findData(cur)))
            combo.setToolTip(tr("rx_place_tip"))
            combo.blockSignals(False)
        internet = self.source_kind() in ("adsblol", "opensky")
        self.watch_lbl.setVisible(internet)
        self.watch_combo.setVisible(internet)

    def _on_watch_combo(self, _index: int) -> None:
        self.set_internet_place(self.watch_combo.currentData() or "home")

    def set_internet_place(self, code: str) -> None:
        """Watch another sky over the internet: the map moves there at once."""
        changed = self.settings.get("internet_place", "home") != code
        self.settings["internet_place"] = code
        self.settings.save()
        self._fill_watch_combo()
        if changed and self.source_kind() in ("adsblol", "opensky"):
            self.start_source()

    def choose_source(self, kind: str) -> None:
        """Switch where the aircraft come from, as if chosen at the top."""
        self.settings["source"] = kind
        self.settings.save()
        self.start_source()

    def watch_delhi(self) -> None:
        self.settings["internet_place"] = "delhi"
        kind = self.source_kind()
        self.choose_source(kind if kind in ("adsblol", "opensky") else "adsblol")
        self.go_tab("map")

    def _update_badge(self) -> None:
        kind = self.source_kind()
        running = self.source_running()
        poll = int(self.settings.get("poll_s", 30))
        if not running:
            text, tip, colour = tr("badge_stopped"), tr("badge_tip_stopped"), "#6E7781"
        elif kind == "demo":
            text, tip, colour = tr("badge_demo"), tr("badge_tip_demo"), "#BF8700"
        elif kind in ("adsblol", "opensky"):
            text, tip, colour = tr("badge_inet", s=poll), tr("badge_tip_inet", s=poll), "#1A7F37"
        else:
            text = tr("badge_dongle") if kind == "dongle" else tr("badge_network")
            tip, colour = tr("badge_tip_radio"), "#1A7F37"
        self.badge.setText(text)
        self.badge.setToolTip(tip)
        self.badge.setStyleSheet(f"QLabel {{ background: {colour}; color: white; font-weight: bold;"
                                 " border-radius: 9px; padding: 2px 10px; }")

    def _on_raw(self, batch) -> None:
        demo = self._kind == "demo"
        known = self.tracker.known
        for text, rssi, t in batch:
            m = modes.decode(text, known)
            if m is not None:
                m.rssi = rssi
                m.time = t
            self.tracker.handle_message(m, t, demo=demo, source=self._kind or "radio")
            if demo and m is not None and m.icao is not None:
                ac = self.tracker.aircraft.get(m.icao)
                if ac is not None and ac.reg is None and isinstance(self.source, DemoSource):
                    info = self.source.sky.info(m.icao)
                    if info:
                        ac.reg, ac.type = info

    def _on_states(self, states, name: str) -> None:
        self._inet_got = True
        now = time.time()
        for d in states:
            self.tracker.handle_state(d, now, name)
        self.radio_tab.update_usage()

    def _on_rssi(self, values) -> None:
        for icao, r in values.items():
            ac = self.tracker.aircraft.get(icao)
            if ac is not None:
                ac.rssi = r

    def _on_finished(self, key: str, values) -> None:
        self._set_status(key, values or {})
        self._update_start_button()
        if key.startswith("d1_err"):
            self.go_tab("radio")

    def _set_status(self, key: str, values) -> None:
        self._status = (key, values or {})
        self._show_status()

    def _show_status(self) -> None:
        key, values = self._status
        text = tr(key, **values)
        bad = key.startswith("d1_err") or key in ("st_net_error", "st_net_auth", "st_quota_day", "st_need_d1",
                                                   "st_net_wait", "st_net_lost")
        self.status_lbl.setText(("⚠ " if bad else "") + text)
        self.status_lbl.setStyleSheet("QLabel { color: #CF222E; }" if bad else "")

    # ------------------------------------------------------------- views
    def tick(self) -> None:
        now = time.time()
        self.tracker.tick(now)
        self.refresh_views()
        self._check_alerts(now)
        if self.settings.get("logbook", True) and now - self._last_log_save > 300:
            self._last_log_save = now
            save_logbook(self.tracker.stats.seen)
            self.settings.save()

    def refresh_views(self, force: bool = False) -> None:
        vis = self.tracker.visible()
        n_pos = sum(1 for a in vis if a.has_position)
        self.count_lbl.setText(tr("count_line", n=len(vis), p=n_pos, rate=f"{self.tracker.stats.rate(time.time()):.0f}"))
        current = self.tabs.currentIndex()
        sel = self.tracker.aircraft.get(self.selected_icao) if self.selected_icao is not None else None
        if sel is not None and sel.verdict != "show":
            sel = None
        if current == self.tab_index["map"] or force:
            self.radar.trail_s = int(self.settings.get("trail_minutes", 10)) * 60
            self.radar.sel_icao = self.selected_icao
            self.radar.set_aircraft(vis, self.tracker.stats.range_by_bearing)
            self.details.show_aircraft(sel)
            best = sel or self._best_to_look(vis)
            self.look_lbl.setText(self._look_title(best) + "\n" + look_text(best)
                                  if best is not None else self._look_none())
            self._update_map_hint(vis)
        if current == self.tab_index["list"] or force:
            self._fill_list(vis)
        if current == self.tab_index["sky"] or force:
            self.sky.sel_icao = self.selected_icao
            self.sky.set_aircraft(vis)
            best = sel or self._best_to_look(vis)
            self.sky_look.setText(self._look_title(best) + "\n" + look_text(best) + "\n"
                                  + phase_text(best) if best is not None else self._look_none())
            remote = self._remote_place()
            self.sky_title.setText(tr("sky_title_remote", place=remote) if remote else tr("sky_title"))
        if current == self.tab_index["messages"]:
            self.messages_tab.refresh()
        if current == self.tab_index["stats"] or force:
            self.stats_tab.refresh(force)

    def _look_title(self, ac) -> str:
        remote = self._remote_place()
        if remote:
            return tr("look_title_remote", place=remote, who=title_text(ac))
        return tr("look_title", who=title_text(ac))

    def _look_none(self) -> str:
        remote = self._remote_place()
        return tr("look_none_remote", place=remote) if remote else tr("look_none")

    @staticmethod
    def _best_to_look(vis):
        up = [a for a in vis if a.elev is not None and a.elev > 3]
        return max(up, key=lambda a: a.elev) if up else None

    def _fill_list(self, vis) -> None:
        t = self.table
        t.setSortingEnabled(False)
        t.blockSignals(True)
        t.setRowCount(len(vis))
        now = time.time()
        sel_row = -1
        for r, ac in enumerate(vis):
            airline, flight = ac.airline()
            aname = ({"en": airline[0], "as": airline[1], "hi": airline[2]}.get(T.lang, airline[0]) + f" {flight}"
                     if airline else (ac.reg or ""))
            alt = ac.best_alt_ft()
            info = ac.type_info()
            cells = [
                NumItem(ac.label(), ac.label()),
                NumItem(aname, aname),
                NumItem(info[0] if info else (ac.type or "–"), ac.type or ""),
                NumItem(phase_text(ac), ""),
                NumItem(tr("map_ground") if ac.on_ground else fmt.alt(alt), -1 if ac.on_ground else alt),
                NumItem(fmt.speed(ac.gs), ac.gs),
                NumItem(self._updown(ac.vrate), ac.vrate),
                NumItem(fmt.dist(ac.dist_km), ac.dist_km),
                NumItem(tr(geo.compass_key(ac.bearing)) if ac.bearing is not None else "–", ac.bearing),
                NumItem(fmt.degrees(ac.elev), ac.elev),
                NumItem(ac.squawk or "–", ac.squawk or ""),
                NumItem(self._signal(ac.rssi), ac.rssi),
                NumItem(fmt.seconds_ago(max(0.0, now - ac.last_seen)), -(now - ac.last_seen)),
            ]
            for c, item in enumerate(cells):
                item.setData(Qt.ItemDataRole.UserRole, ac.icao)
                t.setItem(r, c, item)
            if ac.icao == self.selected_icao:
                sel_row = r
        t.setSortingEnabled(True)
        if sel_row >= 0:
            for r in range(t.rowCount()):
                item = t.item(r, 0)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) == self.selected_icao:
                    t.selectRow(r)
                    break
        t.blockSignals(False)

    @staticmethod
    def _updown(vrate) -> str:
        """↑ climbing, ↓ descending, or 'level' (vrate in ft/min)."""
        if vrate is None:
            return "–"
        if abs(vrate) < 64:
            return tr("list_level")
        return ("↑ " if vrate > 0 else "↓ ") + fmt.vrate(abs(vrate)).replace("+", "", 1)

    @staticmethod
    def _signal(rssi) -> str:
        """Signal bars a beginner can read at a glance, then the number."""
        if rssi is None:
            return "–"
        bars = 4 if rssi > -10 else 3 if rssi > -20 else 2 if rssi > -30 else 1
        return "●" * bars + "○" * (4 - bars) + "  " + fmt.rssi(rssi)

    def _list_selected(self) -> None:
        r = self.table.currentRow()
        item = self.table.item(r, 0) if r >= 0 else None
        if item is not None:
            self.select(item.data(Qt.ItemDataRole.UserRole))

    def _list_header_concept(self, index: int) -> None:
        if 0 <= index < len(LIST_COLS) and LIST_COLS[index] in LIST_CONCEPTS:
            open_concept(LIST_CONCEPTS[LIST_COLS[index]], self)

    def select(self, icao) -> None:
        self.selected_icao = icao
        self.radar.sel_icao = icao
        self.sky.sel_icao = icao
        if icao is None:
            self.details.follow_btn.setChecked(False)
        self.refresh_views(force=True)

    def _map_options(self, *_a) -> None:
        self.radar.show_labels = self.chk_labels.isChecked()
        self.radar.show_trails = self.chk_trails.isChecked()
        self.radar.show_coverage = self.chk_cov.isChecked()
        self.settings["map_labels"] = self.radar.show_labels
        self.settings["map_trails"] = self.radar.show_trails
        self.settings["map_coverage"] = self.radar.show_coverage
        self.radar.update()

    def go_tab(self, name: str) -> None:
        self._show_window()
        if name in self.tab_index:
            self.tabs.setCurrentIndex(self.tab_index[name])

    def open_lesson_for(self, cid: str) -> None:
        self.go_tab("learn")
        self.learn_tab.open_concept(cid)

    def open_welcome(self) -> None:
        WelcomeDialog(self).exec()

    # ----------------------------------------------------------- alerts
    def _check_alerts(self, now: float) -> None:
        if not self.settings.get("alert_overhead", True) or self._kind in ("adsblol", "opensky"):
            return
        km = float(self.settings.get("alert_km", 8))
        for ac in self.tracker.visible():
            if ac.dist_km is None or ac.elev is None or ac.on_ground:
                continue
            if ac.dist_km <= km and ac.elev >= 20 and now - (ac.alerted or 0) > ALERT_REPEAT_S:
                ac.alerted = now
                self.notify(tr("alert_title"), f"{title_text(ac)}\n{look_text(ac)}")
                break

    def notify(self, title: str, body: str) -> None:
        if self.settings.get("alert_sound", True):
            QApplication.beep()
        if self.tray is not None:
            self.tray.showMessage(title, body, self.icon, 15000)
        else:
            self.statusBar().showMessage(f"{title} — {body}", 15000)

    # ---------------------------------------------------------- database
    def _update_db_labels(self) -> None:
        if self.db.ready:
            age = self.db.age_days() or 0
            self.db_lbl.setVisible(age > 45)
            self.db_btn.setVisible(age > 45)
            self.db_lbl.setText(tr("db_old", days=int(age)))
            self.db_info.setText(tr("db_info", n=fmt.num(self.db.count), days=int(age),
                                    hidden=fmt.num(len(self.db.flagged))))
        else:
            self.db_lbl.setVisible(True)
            self.db_btn.setVisible(True)
            self.db_lbl.setText(tr("db_missing"))
            self.db_info.setText(tr("db_none"))
        self.db_btn.setText(tr("db_download"))
        self.db_btn.setEnabled(not self._db_busy)
        self.db_btn2.setEnabled(not self._db_busy)

    def download_db(self) -> None:
        if self._db_busy:
            return
        ans = QMessageBox.question(self, tr("app_title"), tr("db_ask"))
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._db_busy = True
        self._update_db_labels()
        self.db_lbl.setText(tr("db_downloading", got=0))

        def work():
            try:
                data = AircraftDB.download(lambda got, total: self.bridge.db_progress.emit(got, total))
                tmp = AircraftDB(self.db.path)
                n = tmp.import_csv_gz(data)
                self.bridge.db_done.emit(True, str(n))
            except Exception as e:  # network, disk or format problems all end the same way
                self.bridge.db_done.emit(False, str(e)[:120])

        threading.Thread(target=work, daemon=True).start()

    def _db_progress(self, got: int, total: int) -> None:
        self.db_lbl.setText(tr("db_downloading", got=f"{got / 1e6:.1f}"))

    def _db_done(self, ok: bool, info: str) -> None:
        self._db_busy = False
        if ok:
            self.db.load()
            self.settings["db_last_update"] = time.time()
            self.settings.save()
            self.tracker.forget_hidden()
            self._update_db_labels()
            self.statusBar().showMessage(tr("db_ok", n=fmt.num(int(info))), 10000)
        else:
            self._update_db_labels()
            self.db_lbl.setText(tr("db_failed", err=info))

    # ---------------------------------------------------------- settings
    def _fill_settings_combos(self) -> None:
        cur = self.settings.get("preset", "custom")
        self.st_preset.blockSignals(True)
        self.st_preset.clear()
        for key in PRESETS:
            self.st_preset.addItem(tr("city_" + key), key)
        self.st_preset.addItem(tr("city_custom"), "custom")
        self.st_preset.setCurrentIndex(max(0, self.st_preset.findData(cur)))
        self.st_preset.blockSignals(False)
        cur = self.settings.get("units", "metric")
        self.units.clear()
        self.units.addItem(tr("units_metric"), "metric")
        self.units.addItem(tr("units_aviation"), "aviation")
        self.units.setCurrentIndex(max(0, self.units.findData(cur)))

    def _load_settings_form(self) -> None:
        s = self.settings
        self.st_lat.setValue(float(s["lat"]))
        self.st_lon.setValue(float(s["lon"]))
        self.st_alt.setValue(int(s["alt_m"]))
        self.st_ant.setValue(int(s.get("antenna_m", 6)))
        self.trail_min.setValue(int(s.get("trail_minutes", 10)))
        self.tips_chk.setChecked(bool(s.get("show_tips", True)))
        self.alert_chk.setChecked(bool(s.get("alert_overhead", True)))
        self.alert_km.setValue(int(s.get("alert_km", 8)))
        self.sound_chk.setChecked(bool(s.get("alert_sound", True)))
        self.logbook_chk.setChecked(bool(s.get("logbook", True)))

    def _on_preset(self, _i: int) -> None:
        key = self.st_preset.currentData()
        if key in PRESETS:
            lat, lon, h = PRESETS[key]
            self.st_lat.setValue(lat)
            self.st_lon.setValue(lon)
            self.st_alt.setValue(h)

    def _save_settings(self) -> None:
        s = self.settings
        s["preset"] = self.st_preset.currentData() or "custom"
        s["lat"], s["lon"], s["alt_m"] = self.st_lat.value(), self.st_lon.value(), self.st_alt.value()
        s["antenna_m"] = self.st_ant.value()
        s["units"] = self.units.currentData() or "metric"
        s["trail_minutes"] = self.trail_min.value()
        s["show_tips"] = self.tips_chk.isChecked()
        s["alert_overhead"] = self.alert_chk.isChecked()
        s["alert_km"] = self.alert_km.value()
        s["alert_sound"] = self.sound_chk.isChecked()
        s["logbook"] = self.logbook_chk.isChecked()
        s.save()
        fmt.set_units(s["units"])
        self.set_saved.setText(tr("set_saved"))
        self.on_settings_changed(restart=True)

    def on_settings_changed(self, restart: bool = False) -> None:
        self._load_settings_form()
        self._fill_settings_combos()
        self._apply_tips()
        if restart:
            self.start_source()
        else:
            self.refresh_views(force=True)

    # ----------------------------------------------------- window/tray
    def changeEvent(self, e) -> None:
        if e.type() == QEvent.Type.WindowStateChange and isinstance(self.source, InternetSource):
            hidden = bool(self.windowState() & Qt.WindowState.WindowMinimized)
            if self.settings.get("pause_hidden", True):
                self.source.set_paused(hidden)
        super().changeEvent(e)

    def _show_window(self) -> None:
        if self.isMinimized() or not self.isVisible():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self) -> None:
        self._really_quit = True
        self.close()

    def closeEvent(self, event) -> None:
        self.stop_source()
        if self.radio_tab.test_src is not None:
            self.radio_tab.test_src.stop()
        if self.settings.get("logbook", True):
            save_logbook(self.tracker.stats.seen)
        self.settings["map_range_km"] = int(self.radar.range_km)
        self.settings.save()
        if self.tray is not None:
            self.tray.hide()
        event.accept()
        self.app.quit()


__all__ = ["MainWindow", "apply_font"]
