"""The Statistics tab: how busy the sky is, how far your antenna hears, and the logbook."""

from __future__ import annotations

import csv
import os
import time

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import fmt
from .config import documents_dir
from .i18n import tr
from .learn import InfoButton, LearnChips, register
from .widgets import CoveragePlot, LineChart

LOG_COLS = ["lc_callsign", "lc_reg", "lc_type", "lc_first", "lc_last", "lc_closest", "lc_highest"]
CARD = "#statCard { border: 1px solid rgba(127,127,127,0.35); border-radius: 8px; }"


def logbook_dir() -> str:
    path = os.path.join(documents_dir(), "logbook")
    os.makedirs(path, exist_ok=True)
    return path


def save_logbook(entries: dict, day: str | None = None) -> str | None:
    """Write the civil aircraft seen today to Documents\\VimanPath\\logbook\\YYYY-MM-DD.csv."""
    rows = [e for e in entries.values() if not e.get("demo")]
    if not rows:
        return None
    day = day or time.strftime("%Y-%m-%d")
    path = os.path.join(logbook_dir(), f"{day}.csv")
    old = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    old[r["address"]] = r
        except (OSError, KeyError, csv.Error):
            old = {}
    for e in rows:
        old[e["hex"]] = {
            "address": e["hex"], "callsign": e.get("callsign", ""), "registration": e.get("reg", ""),
            "type": e.get("type", ""),
            "first_seen": old.get(e["hex"], {}).get("first_seen") or time.strftime("%H:%M:%S", time.localtime(e["first"])),
            "last_seen": time.strftime("%H:%M:%S", time.localtime(e.get("last", e["first"]))),
            "closest_km": f"{e['min_km']:.1f}" if e.get("min_km") is not None else "",
            "highest_ft": f"{e['max_alt']:.0f}" if e.get("max_alt") is not None else "",
            "source": e.get("source", ""),
        }
    fields = ["address", "callsign", "registration", "type", "first_seen", "last_seen", "closest_km", "highest_ft",
              "source"]
    try:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in sorted(old.values(), key=lambda r: r["first_seen"]):
                w.writerow({k: r.get(k, "") for k in fields})
    except OSError:
        return None
    return path


class StatCard(QFrame):
    def __init__(self, cid: str) -> None:
        super().__init__()
        self.setObjectName("statCard")
        self.setStyleSheet(CARD)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.name = QLabel()
        self.name.setStyleSheet("QLabel { color: gray; }")
        top.addWidget(self.name, 1)
        top.addWidget(InfoButton(cid))
        v.addLayout(top)
        self.value = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 6)
        self.value.setFont(f)
        v.addWidget(self.value)


class StatsTab(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        v = QVBoxLayout(self)
        grid = QGridLayout()
        self.cards = {}
        for i, (key, cid) in enumerate((("st_rate", "message_bits"), ("st_now", "adsb"), ("st_today", "adsb"),
                                        ("st_far", "line_of_sight"))):
            c = StatCard(cid)
            grid.addWidget(c, 0, i)
            self.cards[key] = c
        v.addLayout(grid)
        split = QSplitter(Qt.Orientation.Horizontal)
        charts = QWidget()
        cv = QVBoxLayout(charts)
        cv.setContentsMargins(0, 0, 0, 0)
        self.chart_n = LineChart()
        self.chart_rate = LineChart()
        cv.addWidget(self.chart_n)
        cv.addWidget(self.chart_rate)
        split.addWidget(charts)
        cov = QWidget()
        covv = QVBoxLayout(cov)
        covv.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.cov_lbl = QLabel()
        row.addWidget(self.cov_lbl, 1)
        row.addWidget(InfoButton("coverage"))
        covv.addLayout(row)
        self.coverage = CoveragePlot()
        covv.addWidget(self.coverage, 1)
        split.addWidget(cov)
        split.setSizes([620, 380])
        v.addWidget(split, 2)
        lrow = QHBoxLayout()
        self.log_lbl = QLabel()
        bold = QFont(self.font())
        bold.setBold(True)
        self.log_lbl.setFont(bold)
        lrow.addWidget(self.log_lbl, 1)
        self.save_btn = QPushButton()
        self.save_btn.clicked.connect(self._save)
        self.open_btn = QPushButton()
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(logbook_dir())))
        lrow.addWidget(self.save_btn)
        lrow.addWidget(self.open_btn)
        v.addLayout(lrow)
        self.table = QTableWidget(0, len(LOG_COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table, 1)
        self.saved = QLabel()
        v.addWidget(self.saved)
        v.addWidget(LearnChips(["coverage", "line_of_sight", "antenna_1090", "gain"]))
        register(self)

    def retranslate(self) -> None:
        for key, c in self.cards.items():
            c.name.setText(tr(key))
        self.cov_lbl.setText(tr("st_coverage"))
        self.log_lbl.setText(tr("st_logbook"))
        self.save_btn.setText(tr("st_save"))
        self.open_btn.setText(tr("st_open"))
        self.table.setHorizontalHeaderLabels([tr(k) for k in LOG_COLS])
        self.refresh(force=True)

    def _save(self) -> None:
        path = save_logbook(self.main.tracker.stats.seen)
        self.saved.setText(tr("st_saved", path=path) if path else tr("st_nothing"))

    def refresh(self, force: bool = False) -> None:
        if not force and not self.isVisible():
            return
        tr_ = self.main.tracker
        st = tr_.stats
        now = time.time()
        self.cards["st_rate"].value.setText(tr("st_rate_val", v=f"{st.rate(now):.1f}"))
        self.cards["st_now"].value.setText(str(len(tr_.visible())))
        seen = [e for e in st.seen.values()]
        self.cards["st_today"].value.setText(str(len(seen)))
        far = st.farthest
        self.cards["st_far"].value.setText(f"{fmt.dist(far[0])} · {far[1]}" if far[0] > 0 else "–")
        hist = list(st.history)
        if hist:
            t0 = hist[-1][0]
            xs = [(t - t0) / 60.0 for t, _n, _r in hist]
            self.chart_n.set_data(xs, [n for _t, n, _r in hist], tr("st_minutes"), tr("st_aircraft"), tr("st_chart_n"))
            self.chart_rate.set_data(xs, [r for _t, _n, r in hist], tr("st_minutes"), tr("st_per_s"),
                                     tr("st_chart_rate"))
        else:
            self.chart_n.set_data([], [], "", "", tr("st_chart_n"))
            self.chart_rate.set_data([], [], "", "", tr("st_chart_rate"))
        self.coverage.set_values(st.range_by_bearing, "")
        rows = sorted(seen, key=lambda e: e.get("last", 0), reverse=True)
        self.table.setRowCount(len(rows))
        for r, e in enumerate(rows):
            vals = [e.get("callsign") or "–", e.get("reg") or "–", e.get("type") or "–",
                    time.strftime("%H:%M", time.localtime(e["first"])),
                    time.strftime("%H:%M", time.localtime(e.get("last", e["first"]))),
                    fmt.dist(e["min_km"]) if e.get("min_km") is not None else "–",
                    fmt.alt(e["max_alt"]) if e.get("max_alt") is not None else "–"]
            for c, val in enumerate(vals):
                item = self.table.item(r, c)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(r, c, item)
                item.setText(val)
