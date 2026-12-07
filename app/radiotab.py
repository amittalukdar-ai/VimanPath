"""The Radio tab: set up the dongle (dump1090), a network receiver, or the internet."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from . import dump1090 as d1
from .i18n import tr
from .learn import InfoButton, LearnChips, label_with_info, register, wrap_label
from .sources import ADSBLOL_DAILY, ADSBLOL_DAILY_KEY, OPENSKY_DAILY, OPENSKY_DAILY_ACCOUNT, Dump1090Source, Quota

CHECKS = ["chk_plugged", "chk_zadig", "chk_antenna", "chk_alone", "chk_window"]
TIP = ("QLabel { background: rgba(240,180,20,0.16); border-left: 4px solid #f0b414; border-radius: 4px;"
       " padding: 6px 8px; }")
WARN = ("QLabel { background: rgba(207,34,46,0.12); border-left: 4px solid #CF222E; border-radius: 4px;"
        " padding: 6px 8px; }")
OK = ("QLabel { background: rgba(46,160,67,0.12); border-left: 4px solid #2EA043; border-radius: 4px;"
      " padding: 6px 8px; }")

# Busy-sky places to practise with internet data when the sky over you is empty.
PRACTICE = [
    ("home", None, None),
    ("delhi", 28.5562, 77.1000),
    ("kolkata", 22.6547, 88.4467),
    ("mumbai", 19.0896, 72.8656),
    ("dubai", 25.2532, 55.3657),
    ("singapore", 1.3644, 103.9915),
    ("london", 51.4700, -0.4543),
]


class _Bridge(QObject):
    probed = Signal(str, bool, str)


class RadioTab(QScrollArea):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.settings = main.settings
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.exe = ""
        self.version = ""
        self.test_src = None
        self.bridge = _Bridge()
        self.bridge.probed.connect(self._on_probed)
        inner = QWidget()
        v = QVBoxLayout(inner)
        self._labels = []

        # ------------------------------------------------ dongle
        self.dongle_box = QGroupBox()
        dv = QVBoxLayout(self.dongle_box)
        self.d1_intro = wrap_label()
        dv.addWidget(self.d1_intro)
        self.d1_status = wrap_label()
        dv.addWidget(self.d1_status)
        row = QHBoxLayout()
        self.find_btn = QPushButton()
        self.find_btn.clicked.connect(self.start_probe)
        self.choose_btn = QPushButton()
        self.choose_btn.clicked.connect(self._choose)
        self.dl_btn = QPushButton()
        self.dl_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d1.DOWNLOAD_URL)))
        for b in (self.find_btn, self.choose_btn, self.dl_btn):
            row.addWidget(b)
        row.addWidget(InfoButton("dump1090"))
        row.addStretch(1)
        dv.addLayout(row)

        self.chk_title = QLabel()
        dv.addWidget(self.chk_title)
        self.checks = {}
        done = set(self.settings.get("rx_checks", []))
        for key in CHECKS:
            line = QHBoxLayout()
            cb = QCheckBox()
            cb.setChecked(key in done)
            cb.toggled.connect(self._save_checks)
            line.addWidget(cb, 1)
            if key == "chk_zadig":
                b = QPushButton()
                b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d1.ZADIG_URL)))
                line.addWidget(b)
                self.zadig_btn = b
                line.addWidget(InfoButton("zadig"))
            elif key == "chk_antenna":
                line.addWidget(InfoButton("antenna_1090"))
            dv.addLayout(line)
            self.checks[key] = cb

        grow = QHBoxLayout()
        self.gain_lbl = QLabel()
        grow.addWidget(label_with_info(self.gain_lbl, "gain"))
        self.gain_auto = QCheckBox()
        self.gain_slider = QSlider(Qt.Orientation.Horizontal)
        self.gain_slider.setRange(0, 496)
        gain = str(self.settings.get("gain", "auto"))
        self.gain_auto.setChecked(gain == "auto")
        try:
            self.gain_slider.setValue(int(float(gain) * 10))
        except ValueError:
            self.gain_slider.setValue(400)
        self.gain_val = QLabel()
        self.gain_auto.toggled.connect(self._gain_changed)
        self.gain_slider.valueChanged.connect(self._gain_changed)
        grow.addWidget(self.gain_auto)
        grow.addWidget(self.gain_slider, 1)
        grow.addWidget(self.gain_val)
        dv.addLayout(grow)
        brow = QHBoxLayout()
        self.bias = QCheckBox()
        self.bias.setChecked(bool(self.settings.get("bias_tee")))
        self.bias.toggled.connect(self._bias_changed)
        brow.addWidget(self.bias)
        brow.addWidget(InfoButton("bias_tee"))
        brow.addStretch(1)
        dv.addLayout(brow)
        self.bias_warn = wrap_label()
        self.bias_warn.setStyleSheet(WARN)
        dv.addWidget(self.bias_warn)
        trow = QHBoxLayout()
        self.test_btn = QPushButton()
        self.test_btn.clicked.connect(self.run_test)
        trow.addWidget(self.test_btn)
        trow.addStretch(1)
        dv.addLayout(trow)
        self.test_result = wrap_label()
        dv.addWidget(self.test_result)
        self.log_btn = QPushButton()
        self.log_btn.setCheckable(True)
        self.log_btn.toggled.connect(lambda on: self.log.setVisible(on))
        dv.addWidget(self.log_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        self.log.setMinimumHeight(160)
        self.log.hide()
        dv.addWidget(self.log)
        v.addWidget(self.dongle_box)

        # ------------------------------------------- network receiver
        self.net_box = QGroupBox()
        nf = QFormLayout(self.net_box)
        self.net_intro = wrap_label()
        nf.addRow(self.net_intro)
        self.host = QLineEdit(str(self.settings.get("net_host", "")))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self.settings.get("net_port", 30005)))
        self.fmt_combo = QComboBox()
        self.l_host, self.l_port, self.l_fmt = QLabel(), QLabel(), QLabel()
        nf.addRow(self.l_host, self.host)
        nf.addRow(self.l_port, self.port)
        nf.addRow(self.l_fmt, self.fmt_combo)
        self.fmt_combo.currentIndexChanged.connect(self._fmt_changed)
        v.addWidget(self.net_box)

        # --------------------------------------------------- internet
        self.inet_box = QGroupBox()
        iv = QVBoxLayout(self.inet_box)
        self.inet_intro = wrap_label()
        iv.addWidget(self.inet_intro)
        self.usage = wrap_label()
        self.usage.setStyleSheet(TIP)
        iv.addWidget(self.usage)
        form = QFormLayout()
        self.poll = QSpinBox()
        self.poll.setRange(15, 300)
        self.poll.setValue(int(self.settings.get("poll_s", 30)))
        self.radius = QSpinBox()
        self.radius.setRange(25, 460)
        self.radius.setValue(int(self.settings.get("net_radius_km", 250)))
        self.place = QComboBox()
        # Changing the place to watch works at once, without the Save button.
        self.place.currentIndexChanged.connect(
            lambda _i: self.main.set_internet_place(self.place.currentData() or "home"))
        self.pause = QCheckBox()
        self.pause.setChecked(bool(self.settings.get("pause_hidden", True)))
        self.key = QLineEdit(str(self.settings.get("adsblol_key", "")))
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.os_id = QLineEdit(str(self.settings.get("opensky_id", "")))
        self.os_secret = QLineEdit(str(self.settings.get("opensky_secret", "")))
        self.os_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.l_poll, self.l_radius, self.l_place, self.l_key, self.l_osid, self.l_ossec = (QLabel() for _ in range(6))
        form.addRow(label_with_info(self.l_poll, "rate_limit"), self.poll)
        form.addRow(self.l_radius, self.radius)
        form.addRow(self.l_place, self.place)
        form.addRow(self.pause)
        form.addRow(self.l_key, self.key)
        form.addRow(self.l_osid, self.os_id)
        form.addRow(self.l_ossec, self.os_secret)
        iv.addLayout(form)
        for w in (self.poll, self.radius, self.place, self.key, self.os_id, self.os_secret,
                  self.host, self.port, self.fmt_combo):
            w.setMaximumWidth(420)
        self.credits = wrap_label()
        self.credits.setTextFormat(Qt.TextFormat.RichText)
        self.credits.setOpenExternalLinks(True)
        self.credits.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        iv.addWidget(self.credits)
        v.addWidget(self.inet_box)

        srow = QHBoxLayout()
        self.save_btn = QPushButton()
        self.save_btn.clicked.connect(self.save)
        self.saved_lbl = QLabel()
        srow.addWidget(self.save_btn)
        srow.addWidget(self.saved_lbl, 1)
        v.addLayout(srow)
        v.addWidget(LearnChips(["rtlsdr", "dump1090", "gain", "antenna_1090", "internet_sources", "mlat"]))
        v.addStretch(1)
        self._vbox = v
        self._active = None
        self.setWidget(inner)
        self.exe = str(self.settings.get("dump1090_path", ""))
        register(self)

    # ---------------------------------------------------------- texts
    def retranslate(self) -> None:
        bold = QFont(self.font())
        bold.setBold(True)
        self._titles()
        self.d1_intro.setText(tr("rx_dongle_intro"))
        self.find_btn.setText(tr("rx_find"))
        self.choose_btn.setText(tr("rx_choose"))
        self.dl_btn.setText(tr("rx_download"))
        self.chk_title.setFont(bold)
        self.chk_title.setText(tr("rx_checklist"))
        for key, cb in self.checks.items():
            cb.setText(tr(key))
        self.zadig_btn.setText(tr("rx_zadig"))
        self.gain_lbl.setText(tr("rx_gain"))
        self.gain_auto.setText(tr("rx_gain_auto"))
        self.bias.setText(tr("rx_bias"))
        self.bias_warn.setText(tr("rx_bias_warn"))
        self.bias_warn.setVisible(self.bias.isChecked())
        self.test_btn.setText(tr("rx_test"))
        self.log_btn.setText(tr("rx_log"))
        self.net_intro.setText(tr("rx_net_intro"))
        self.l_host.setText(tr("rx_host"))
        self.l_port.setText(tr("rx_port"))
        self.l_fmt.setText(tr("rx_format"))
        cur = self.settings.get("net_format", "beast")
        self.fmt_combo.blockSignals(True)
        self.fmt_combo.clear()
        for code in ("beast", "avr", "sbs"):
            self.fmt_combo.addItem(tr("fmt_" + code), code)
        self.fmt_combo.setCurrentIndex(max(0, self.fmt_combo.findData(cur)))
        self.fmt_combo.blockSignals(False)
        self.inet_intro.setText(tr("rx_inet_intro"))
        self.l_poll.setText(tr("rx_poll"))
        self.poll.setSuffix(" " + tr("u_seconds"))
        self.l_radius.setText(tr("rx_radius"))
        self.radius.setSuffix(" km")
        self.l_place.setText(tr("rx_place"))
        self.pause.setText(tr("rx_pause"))
        self.l_key.setText(tr("rx_key"))
        self.key.setPlaceholderText(tr("rx_optional"))
        self.l_osid.setText(tr("rx_osid"))
        self.l_ossec.setText(tr("rx_ossecret"))
        self.os_id.setPlaceholderText(tr("rx_optional"))
        self.os_secret.setPlaceholderText(tr("rx_optional"))
        self.credits.setText(tr("rx_credits"))
        self.save_btn.setText(tr("rx_save"))
        self._gain_changed()
        self._show_d1()
        self.update_usage()

    # ------------------------------------------------------ layout
    def _box_for(self, kind):
        return {"dongle": self.dongle_box, "network": self.net_box,
                "adsblol": self.inet_box, "opensky": self.inet_box}.get(kind)

    def _titles(self) -> None:
        active = self._box_for(self._active)
        for box, key in ((self.dongle_box, "rx_dongle_box"), (self.net_box, "rx_net_box"),
                         (self.inet_box, "rx_inet_box")):
            box.setTitle(tr(key) + (f"   ●  {tr('rx_in_use')}" if box is active else ""))

    def arrange(self, kind: str) -> None:
        """Put the box for the source in use first, so a beginner sees it without scrolling."""
        self._active = kind
        first = self._box_for(kind)
        order = [self.dongle_box, self.net_box, self.inet_box]
        if first is not None:
            order.remove(first)
            order.insert(0, first)
        for box in order:
            self._vbox.removeWidget(box)
        for i, box in enumerate(order):
            self._vbox.insertWidget(i, box)
        self._titles()
        self.verticalScrollBar().setValue(0)

    # -------------------------------------------------------- dump1090
    def start_probe(self) -> None:
        self.d1_status.setText(tr("rx_searching"))
        self.d1_status.setStyleSheet(TIP)
        saved = self.exe

        def work():
            paths = d1.candidate_paths(saved)
            for path in paths:
                ok, ver = d1.probe(path)
                if ok:
                    self.bridge.probed.emit(path, True, ver)
                    return
            self.bridge.probed.emit(paths[0] if paths else "", False, "d1_err_missing" if not paths else "d1_err_start")

        threading.Thread(target=work, daemon=True).start()

    def _on_probed(self, path: str, ok: bool, ver: str) -> None:
        if ok:
            self.exe, self.version = path, ver
            self._err = None
            self.settings["dump1090_path"] = path
            self.settings.save()
            if self.main.source_kind() == "dongle" and not self.main.source_running():
                self.main.start_source()
        else:
            self.version = ""
            self._err = ver
        self._show_d1()

    def _show_d1(self) -> None:
        if self.exe and self.version:
            self.d1_status.setText(tr("rx_found", path=self.exe, ver=self.version))
            self.d1_status.setStyleSheet(OK)
        elif getattr(self, "_err", None):
            self.d1_status.setText(tr(self._err))
            self.d1_status.setStyleSheet(WARN)
        else:
            self.d1_status.setText(tr("rx_not_checked"))
            self.d1_status.setStyleSheet(TIP)

    def _choose(self) -> None:
        start = os.path.dirname(self.exe) if self.exe else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, tr("rx_choose"), start, "dump1090 (dump1090*.exe dump1090*)")
        if path:
            self.exe = path
            self.settings["dump1090_path"] = path
            self.settings.save()
            self.start_probe()

    def ready(self) -> bool:
        return bool(self.exe and self.version)

    # -------------------------------------------------------- settings
    def _save_checks(self) -> None:
        self.settings["rx_checks"] = [k for k, cb in self.checks.items() if cb.isChecked()]
        self.settings.save()

    def _gain_changed(self, *_a) -> None:
        auto = self.gain_auto.isChecked()
        self.gain_slider.setEnabled(not auto)
        self.gain_val.setText(tr("rx_gain_auto_short") if auto else f"{self.gain_slider.value() / 10:.1f} dB")
        self.settings["gain"] = "auto" if auto else f"{self.gain_slider.value() / 10:.1f}"

    def _bias_changed(self, on: bool) -> None:
        self.settings["bias_tee"] = on
        self.bias_warn.setVisible(on)

    def _fmt_changed(self) -> None:
        code = self.fmt_combo.currentData()
        if code:
            self.port.setValue({"beast": 30005, "avr": 30002, "sbs": 30003}[code])

    def save(self) -> None:
        s = self.settings
        s["net_host"] = self.host.text().strip()
        s["net_port"] = self.port.value()
        s["net_format"] = self.fmt_combo.currentData() or "beast"
        s["poll_s"] = self.poll.value()
        s["net_radius_km"] = self.radius.value()
        s["internet_place"] = self.place.currentData() or "home"
        s["pause_hidden"] = self.pause.isChecked()
        s["adsblol_key"] = self.key.text().strip()
        s["opensky_id"] = self.os_id.text().strip()
        s["opensky_secret"] = self.os_secret.text().strip()
        s.save()
        self.saved_lbl.setText(tr("rx_saved"))
        self.main.on_settings_changed(restart=True)

    def update_usage(self) -> None:
        q = Quota(self.settings)
        self.usage.setText(tr("rx_usage", lol=q.used("adsblol"),
                              lol_max=ADSBLOL_DAILY_KEY if self.settings.get("adsblol_key") else ADSBLOL_DAILY,
                              os=q.used("opensky"),
                              os_max=OPENSKY_DAILY_ACCOUNT if self.settings.get("opensky_id") else OPENSKY_DAILY))

    # ------------------------------------------------------------ test
    def add_log(self, line: str) -> None:
        self.log.appendPlainText(line)

    def run_test(self) -> None:
        if not self.ready():
            self.test_result.setText(tr("rx_test_need_d1"))
            self.test_result.setStyleSheet(WARN)
            return
        if self.main.source_running() and self.main.source_kind() == "dongle":
            self.test_result.setText(tr("rx_test_busy"))
            self.test_result.setStyleSheet(WARN)
            return
        s = self.settings
        self.test_src = Dump1090Source(self.exe, float(s["lat"]), float(s["lon"]), s.get("gain", "auto"),
                                       bool(s.get("bias_tee")), test_seconds=20)
        self.test_src.log.connect(self.add_log)
        self.test_src.finished.connect(self._test_done)
        self.test_src.status.connect(lambda k, v: self.test_result.setText(tr("rx_testing") + "  " + tr(k, **v)))
        self.test_btn.setEnabled(False)
        self.test_result.setText(tr("rx_testing"))
        self.test_result.setStyleSheet(TIP)
        self.test_src.start()

    def _test_done(self, key: str, values) -> None:
        self.test_btn.setEnabled(True)
        src, self.test_src = self.test_src, None
        if key == "d1_test_done":
            n = values.get("messages", 0)
            errs = values.get("errors") or []
            if n > 0:
                self.test_result.setText(tr("rx_test_ok", n=n))
                self.test_result.setStyleSheet(OK)
            elif errs:
                self.test_result.setText(tr(errs[0]))
                self.test_result.setStyleSheet(WARN)
            else:
                self.test_result.setText(tr("rx_test_silent"))
                self.test_result.setStyleSheet(WARN)
        else:
            self.test_result.setText(tr(key, **(values or {})))
            self.test_result.setStyleSheet(WARN)
        if src is not None:
            src.stop()
