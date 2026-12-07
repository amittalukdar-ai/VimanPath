"""The Messages tab: the raw messages your radio hears, and the 'bit explorer'
that takes one message apart, field by field, in your language."""

from __future__ import annotations

import collections
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import fmt, modes
from .i18n import tr
from .learn import InfoButton, LearnChips, open_concept, register, wrap_label

SEG_COLORS = ["#4C8BF5", "#9B59B6", "#E67E22", "#16A085", "#7F8C8D", "#27AE60", "#C0392B", "#2C3E50"]
FIELD_CONCEPT = {"f_df": "downlink_format", "f_icao": "icao_address", "f_tc": "type_code", "f_char": "callsign",
                 "f_alt": "altitude", "f_cprlat": "cpr", "f_cprlon": "cpr", "f_cprf": "cpr", "f_parity": "crc",
                 "f_ap": "crc", "f_vr": "vertical_rate", "f_vew": "ground_speed", "f_vns": "ground_speed",
                 "f_hdg": "track_heading", "f_as": "airspeed", "f_squawk": "squawk", "f_cat": "category",
                 "f_mov": "ground_speed"}
COLS = ["mc_time", "mc_aircraft", "mc_df", "mc_kind", "mc_says", "mc_raw"]


def summary(m) -> str:
    """One plain sentence for what a message says."""
    k = m.kind
    if k == "ident":
        return tr("ms_ident", cs=m.callsign or "?")
    if k == "airpos":
        return tr("ms_airpos", alt=fmt.alt(m.alt), f=tr("ms_odd") if m.cpr_odd else tr("ms_even"))
    if k == "surfpos":
        return tr("ms_surfpos", gs=fmt.speed(m.gs))
    if k == "velocity":
        if m.gs is not None:
            return tr("ms_velocity", gs=fmt.speed(m.gs), trk=fmt.degrees(m.track), vr=fmt.vrate(m.vrate))
        return tr("ms_airspeed", hdg=fmt.degrees(m.heading), asp=fmt.speed(m.airspeed), vr=fmt.vrate(m.vrate))
    if k == "status":
        return tr("ms_status", sq=m.squawk or "–")
    if k == "target":
        return tr("ms_target", alt=fmt.alt(m.sel_alt))
    if k == "opstatus":
        return tr("ms_opstatus", v=m.version if m.version is not None else "?")
    if k == "allcall":
        return tr("ms_allcall")
    if k == "altreply":
        return tr("ms_altreply", alt=fmt.alt(m.alt))
    if k == "idreply":
        return tr("ms_idreply", sq=m.squawk or "–")
    return tr("ms_other", tc=m.tc if m.tc is not None else "–")


class BitExplorer(QFrame):
    """Shows one message as coloured groups of bits with their meaning."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.m = None
        self.pair_text = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.head = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        self.head.setFont(f)
        self.head.setWordWrap(True)
        self.hex_lbl = QLabel()
        self.hex_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.hex_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.bits_lbl = QLabel()
        self.bits_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.bits_lbl.setWordWrap(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.hex_lbl.setFont(mono)
        self.bits_lbl.setFont(mono)
        self.table = QTableWidget(0, 5)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellClicked.connect(self._open_field)
        self.plain = wrap_label()
        self.plain.setStyleSheet("QLabel { background: rgba(46,160,67,0.12); border-left: 4px solid #2EA043;"
                                 " border-radius: 4px; padding: 6px 8px; }")
        for w in (self.head, self.hex_lbl, self.bits_lbl, self.plain, self.table):
            v.addWidget(w)
        register(self)
        self.retranslate()

    def show_message(self, m, pair_text: str = "") -> None:
        self.m = m
        self.pair_text = pair_text
        self.retranslate()

    def retranslate(self) -> None:
        self.table.setHorizontalHeaderLabels([tr("bx_bits"), tr("bx_part"), tr("bx_binary"), tr("bx_value"),
                                              tr("bx_means")])
        m = self.m
        empty = m is None
        for w in (self.hex_lbl, self.bits_lbl, self.plain, self.table):
            w.setVisible(not empty)
        self.head.setStyleSheet("QLabel { background: rgba(240,180,20,0.16); border-left: 4px solid #f0b414;"
                                " border-radius: 4px; padding: 10px; }" if empty else "")
        if empty:
            self.head.setText(tr("bx_pick"))
            for w in (self.hex_lbl, self.bits_lbl, self.plain):
                w.setText("")
            self.table.setRowCount(0)
            return
        self.head.setText(tr("bx_head", n=m.nbits, df=m.df, kind=tr("mk_" + (m.kind or "other"))))
        segs = modes.segments(m)
        value = int(m.raw, 16)
        total = m.nbits
        bitstr = format(value, f"0{total}b")
        self.hex_lbl.setText(f"<b>{tr('bx_hex')}</b> " + " ".join(m.raw[i:i + 2] for i in range(0, len(m.raw), 2)))
        parts = []
        for start, length, _key, colour, _text in segs:
            chunk = bitstr[start - 1:start - 1 + length]
            parts.append(f"<span style='background:{SEG_COLORS[colour % 8]}; color:white; padding:1px;'>"
                         f"{chunk}</span>")
        self.bits_lbl.setText(" ".join(parts))
        self.table.setRowCount(len(segs))
        for row, (start, length, key, colour, text) in enumerate(segs):
            chunk = bitstr[start - 1:start - 1 + length]
            cells = [f"{start}–{start + length - 1}" if length > 1 else str(start),
                     tr(key) + ("  ⓘ" if key in FIELD_CONCEPT else ""),
                     chunk if length <= 24 else chunk[:24] + "…", text, tr(key + "_m")]
            for col, val in enumerate(cells):
                item = QTableWidgetItem(val)
                if col == 1:
                    item.setForeground(Qt.GlobalColor.white)
                    item.setBackground(_qcolor(SEG_COLORS[colour % 8]))
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.table.setFixedHeight(min(420, 30 + 26 * len(segs)))
        plain = summary(m)
        if m.icao is not None:
            plain = tr("bx_plain", icao=f"{m.icao:06X}", says=plain)
        if not m.crc_ok:
            plain += "  " + tr("bx_crc_bad")
        if self.pair_text:
            plain += "\n" + self.pair_text
        self.plain.setText(plain)

    def _open_field(self, row: int, _col: int) -> None:
        if self.m is None:
            return
        segs = modes.segments(self.m)
        if 0 <= row < len(segs):
            cid = FIELD_CONCEPT.get(segs[row][2])
            if cid:
                open_concept(cid, self.window())


def _qcolor(hex_text: str):
    from PySide6.QtGui import QColor
    return QColor(hex_text)


class MessagesTab(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.buffer = collections.deque(maxlen=400)
        self.frozen = False
        self._shown = []
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.title = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        self.title.setFont(f)
        top.addWidget(self.title)
        top.addWidget(InfoButton("message_bits"))
        top.addStretch(1)
        self.only_sel = QCheckBox()
        self.only_adsb = QCheckBox()
        self.freeze_btn = QPushButton()
        self.freeze_btn.setCheckable(True)
        self.freeze_btn.toggled.connect(self._freeze)
        self.count_lbl = QLabel()
        for w in (self.only_sel, self.only_adsb, self.freeze_btn, self.count_lbl):
            top.addWidget(w)
        v.addLayout(top)
        self.note = wrap_label()
        self.note.setStyleSheet("QLabel { background: rgba(240,180,20,0.16); border-left: 4px solid #f0b414;"
                                " border-radius: 4px; padding: 6px 8px; }")
        v.addWidget(self.note)
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, len(COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._picked)
        for col, width in enumerate((80, 110, 40, 150, 430)):
            self.table.setColumnWidth(col, width)
        split.addWidget(self.table)
        box = QWidget()
        bv = QVBoxLayout(box)
        bv.setContentsMargins(0, 0, 0, 0)
        self.explorer = BitExplorer()
        bv.addWidget(self.explorer)
        bv.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(box)
        split.addWidget(area)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setSizes([330, 400])
        v.addWidget(split, 1)
        v.addWidget(LearnChips(["message_bits", "downlink_format", "type_code", "crc", "cpr"]))
        register(self)

    def retranslate(self) -> None:
        self.title.setText(tr("msg_title"))
        self.only_sel.setText(tr("msg_only_sel"))
        self.only_adsb.setText(tr("msg_only_adsb"))
        self.freeze_btn.setText(tr("msg_frozen") if self.frozen else tr("msg_freeze"))
        self.table.setHorizontalHeaderLabels([tr(k) for k in COLS])
        self.set_mode(self.main.source_kind() if hasattr(self.main, "source_kind") else "demo")

    def set_mode(self, kind: str) -> None:
        if kind in ("adsblol", "opensky"):
            self.note.setText(tr("msg_internet_note"))
            self.note.show()
        elif kind == "network_sbs":
            self.note.setText(tr("msg_sbs_note"))
            self.note.show()
        else:
            self.note.hide()

    def add(self, m, ac) -> None:
        self.buffer.append((time.time(), m, ac.label()))

    def _freeze(self, on: bool) -> None:
        self.frozen = on
        self.freeze_btn.setText(tr("msg_frozen") if on else tr("msg_freeze"))

    def refresh(self) -> None:
        if self.frozen or not self.isVisible():
            return
        sel = self.main.selected_icao if self.only_sel.isChecked() else None
        rows = []
        for t, m, label in reversed(self.buffer):
            if sel is not None and m.icao != sel:
                continue
            if self.only_adsb.isChecked() and m.df not in (17, 18):
                continue
            rows.append((t, m, label))
            if len(rows) >= 200:
                break
        keep = None
        cur = self.table.currentRow()
        if 0 <= cur < len(self._shown):
            keep = id(self._shown[cur][1])
        self._shown = rows
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        self.table.setWordWrap(False)
        for r, (t, m, label) in enumerate(rows):
            vals = [time.strftime("%H:%M:%S", time.localtime(t)), label, str(m.df), tr("mk_" + (m.kind or "other")),
                    summary(m), m.raw]
            for c, val in enumerate(vals):
                item = self.table.item(r, c)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(r, c, item)
                item.setText(val)
            if keep is not None and id(m) == keep:
                self.table.selectRow(r)
        self.table.blockSignals(False)
        self.count_lbl.setText(tr("msg_count", n=len(self.buffer)))

    def _picked(self) -> None:
        r = self.table.currentRow()
        if 0 <= r < len(self._shown):
            self.freeze_btn.setChecked(True)
            self.explorer.show_message(self._shown[r][1])
