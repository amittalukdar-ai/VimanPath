"""The first-start welcome: pick a language and your town, then one of the three ways to see aircraft."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .i18n import LANGUAGES, T, tr
from .places import PRESETS


class ChoiceButton(QPushButton):
    """A big button with a bold first line and a plain explanation under it."""

    def __init__(self, colour: str) -> None:
        super().__init__()
        self.setStyleSheet(f"QPushButton {{ text-align: left; border: 1px solid #d0d7de;"
                           f" border-left: 6px solid {colour}; border-radius: 6px; }}"
                           f" QPushButton:hover {{ background: rgba(9,105,218,0.08); }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 12, 8)
        lay.setSpacing(2)
        self.head = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 1)
        self.head.setFont(f)
        self.sub = QLabel()
        self.sub.setWordWrap(True)
        for lbl in (self.head, self.sub):
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lbl.setStyleSheet("background: transparent;")
            lay.addWidget(lbl)

    def set_texts(self, text: str) -> None:
        head, _, sub = text.partition("\n")
        self.head.setText(head)
        self.sub.setText(sub)
        self._fit()

    def _fit(self) -> None:
        w = max(200, self.width() - 30)
        self.setMinimumHeight(16 + self.head.heightForWidth(w) + self.sub.heightForWidth(w) + 4)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()


class WelcomeDialog(QDialog):
    def __init__(self, main) -> None:
        super().__init__(main)
        self.main = main
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.lang_btns = []
        for code, name in LANGUAGES:
            b = QPushButton(name)
            b.setCheckable(True)
            b.setChecked(code == T.lang)
            b.clicked.connect(lambda _c=False, code=code: self._lang(code))
            row.addWidget(b)
            self.lang_btns.append((b, code))
        v.addLayout(row)
        self.title = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 6)
        self.title.setFont(f)
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.body)
        prow = QHBoxLayout()
        self.place_lbl = QLabel()
        self.place = QComboBox()
        prow.addWidget(self.place_lbl)
        prow.addWidget(self.place, 1)
        v.addLayout(prow)
        self.safety = QLabel()
        self.safety.setWordWrap(True)
        self.safety.setStyleSheet("QLabel { background: rgba(46,160,67,0.12); border-left: 4px solid #2EA043;"
                                  " border-radius: 4px; padding: 6px 8px; }")
        # Three big buttons: the three ways to start, each explained in one line.
        self.go_btns = {}
        for kind, colour in (("demo", "#BF8700"), ("inet", "#1A7F37"), ("dongle", "#0969DA")):
            b = ChoiceButton(colour)
            b.clicked.connect(lambda _c=False, kind=kind: self._start(kind))
            v.addWidget(b)
            self.go_btns[kind] = b
        v.addWidget(self.safety)
        self.go_btns["demo"].setDefault(True)
        self.go = self.go_btns["demo"]
        self.retranslate()

    def _lang(self, code: str) -> None:
        for b, c in self.lang_btns:
            b.setChecked(c == code)
        self.main.set_language(code)
        self.retranslate()

    def retranslate(self) -> None:
        self.setWindowTitle(tr("app_title"))
        self.title.setText(tr("wel_title"))
        self.body.setText(tr("wel_body"))
        self.place_lbl.setText(tr("wel_place"))
        cur = self.place.currentData() or self.main.settings.get("preset", "dibrugarh")
        self.place.clear()
        for key in PRESETS:
            self.place.addItem(tr("city_" + key), key)
        self.place.setCurrentIndex(max(0, self.place.findData(cur)))
        self.safety.setText(tr("wel_safety"))
        for kind, b in self.go_btns.items():
            b.set_texts(tr("wel_go_" + kind))

    def _start(self, kind: str) -> None:
        s = self.main.settings
        if kind == "inet":
            s["source"], s["internet_place"] = "adsblol", "delhi"
        else:
            s["source"] = kind
        self._done()
        if kind == "dongle":
            self.main.go_tab("radio")

    def _done(self) -> None:
        key = self.place.currentData()
        if key in PRESETS:
            lat, lon, h = PRESETS[key]
            s = self.main.settings
            s["preset"], s["lat"], s["lon"], s["alt_m"] = key, lat, lon, h
        self.main.settings["first_run_done"] = True
        self.main.settings.save()
        self.main.on_settings_changed(restart=True)
        self.accept()
