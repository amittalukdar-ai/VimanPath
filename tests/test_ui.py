"""The beginner-facing parts of the window, run offscreen: the real/pretend badge,
the place to watch, the empty-map hints, the welcome buttons and the aircraft list."""
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="vp_ui_")
os.environ["HOME"] = os.environ["APPDATA"]

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import sources  # noqa: E402
from app.config import Settings  # noqa: E402
from app.i18n import LANGUAGES, T, tr  # noqa: E402
from app.mainwindow import MainWindow  # noqa: E402
from app.onboarding import WelcomeDialog  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = QApplication.instance() or QApplication([])

# No internet from tests: the internet source answers with whatever FEED holds.
FEED = {"states": None}


def _fake_start(self):
    self.running = True
    if FEED["states"] is not None:
        QTimer.singleShot(50, lambda: self.states.emit(FEED["states"], self.name))


sources.InternetSource.start = _fake_start


def run_for(seconds):
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def make_window():
    s = Settings.load()
    s["first_run_done"] = True
    s["language"] = "en"
    s["source"], s["internet_place"] = "demo", "home"
    T.set_language("en")
    win = MainWindow(app, s, QIcon())
    win.resize(1366, 768)
    win.show()
    run_for(0.8)
    return win


def close(win):
    win._really_quit = True
    win.stop_source()
    win.close()
    run_for(0.1)


def test_translations_complete():
    """Every key the code asks for exists in all three languages, with the same {placeholders}."""
    tables = {code: json.load(open(os.path.join(ROOT, "translations", f"{code}.json"), encoding="utf-8"))
              for code, _ in LANGUAGES}
    used = set()
    for folder in ("app",):
        for name in os.listdir(os.path.join(ROOT, folder)):
            if name.endswith(".py"):
                text = open(os.path.join(ROOT, folder, name), encoding="utf-8").read()
                used |= set(re.findall(r'tr\("([a-z0-9_]+)"', text))
    for key in sorted(k for k in used if not k.endswith("_")):  # "place_" + code etc. are prefixes
        for code, table in tables.items():
            assert key in table, (code, key)
    for key, en in tables["en"].items():
        want = set(re.findall(r"{(\w+)}", en))
        for code in ("as", "hi"):
            if key in tables[code]:
                got = set(re.findall(r"{(\w+)}", tables[code][key]))
                assert got == want, (code, key, got, want)


def test_badge_and_watch():
    win = make_window()
    try:
        assert win.source_kind() == "demo"
        assert win.badge.text() == tr("badge_demo")
        assert not win.watch_combo.isVisible()
        win.stop_source()
        assert win.badge.text() == tr("badge_stopped")
        FEED["states"] = []
        win.choose_source("adsblol")
        run_for(0.3)
        assert win.badge.text() == tr("badge_inet", s=30)
        assert win.watch_combo.isVisible()
        # Choosing Delhi in the header moves the map there and tells the radio tab too.
        win.watch_combo.setCurrentIndex(win.watch_combo.findData("delhi"))
        run_for(0.3)
        assert win.settings["internet_place"] == "delhi"
        assert win.radio_tab.place.currentData() == "delhi"
        assert abs(win.radar.home[0] - 28.5562) < 0.01
        assert win.radar.note == tr("map_practice_note", place=tr("place_delhi"))
        assert win.radar.note_live and "Live" in win.radar.note
        # ...and the radio tab's own box works the same way, straight away.
        win.radio_tab.place.setCurrentIndex(win.radio_tab.place.findData("home"))
        run_for(0.3)
        assert win.settings["internet_place"] == "home"
        assert win.watch_combo.currentData() == "home"
        assert win.radar.note == ""
        # The box for the source in use comes first in the Radio tab.
        assert win.radio_tab._vbox.indexOf(win.radio_tab.inet_box) == 0
        assert tr("rx_in_use") in win.radio_tab.inet_box.title()
    finally:
        close(win)


def test_map_hints():
    win = make_window()
    try:
        win.go_tab("map")
        # Practice sky: aircraft at once, so no hint.
        run_for(2.0)
        win.refresh_views(force=True)
        assert not win.map_hint.isVisible()
        # Stopped: say so, offer Start.
        win.stop_source()
        win.refresh_views(force=True)
        assert win.map_hint.isVisible() and win.hint_lbl.text() == tr("hint_stopped")
        assert win.hint_btns["start"].isVisible() and not win.hint_btns["delhi"].isVisible()
        # Internet, nothing near home: explain, offer Delhi.
        FEED["states"] = []
        win.settings["internet_place"] = "home"
        win.choose_source("adsblol")
        win.refresh_views(force=True)
        assert win.hint_lbl.text() == tr("hint_inet_wait")
        run_for(0.4)
        win.refresh_views(force=True)
        assert win.hint_lbl.text() == tr("hint_inet_empty_home")
        assert win.hint_btns["delhi"].isVisible()
        # The Delhi button: real aircraft over the internet, map moved, hint gone once they arrive.
        FEED["states"] = [{"icao": 0x800123, "callsign": "IGO123", "lat": 28.6, "lon": 77.1, "alt": 9000,
                           "gs": 300, "track": 90, "vrate": -640}]
        win.hint_btns["delhi"].click()
        run_for(0.4)
        win.refresh_views(force=True)
        assert win.settings["internet_place"] == "delhi" and win.source_kind() == "adsblol"
        assert not win.map_hint.isVisible()
        assert win.look_lbl.text().startswith(tr("look_title_remote", place=tr("place_delhi"), who="")[:10])
        win.go_tab("sky")
        win.refresh_views(force=True)
        assert win.sky_title.text() == tr("sky_title_remote", place=tr("place_delhi"))
        # Dongle without dump1090: the reason, plus two other ways to see aircraft.
        win.radio_tab.exe = ""
        win.settings["dump1090_path"] = ""
        win.choose_source("dongle")
        win.go_tab("map")
        win.refresh_views(force=True)
        assert win.hint_lbl.text() == tr("st_need_d1")
        assert win.hint_btns["delhi"].isVisible() and win.hint_btns["demo"].isVisible()
        win.hint_btns["demo"].click()
        run_for(0.3)
        assert win.source_kind() == "demo" and win.badge.text() == tr("badge_demo")
    finally:
        FEED["states"] = None
        close(win)


class _Listening:
    """Stands in for a running dongle that has heard nothing yet."""
    running = True

    def stop(self):
        self.running = False

    def deleteLater(self):
        pass


def test_dongle_listening_hints():
    win = make_window()
    try:
        win.stop_source()
        win.tracker.clear()
        win._kind = "dongle"
        win.source = _Listening()
        win._set_status("st_d1_listening", {})
        win._src_started = time.time()
        assert win._hint_for([])[0] == tr("hint_listen")
        win._src_started = time.time() - 30
        text, buttons = win._hint_for([])
        assert text == tr("hint_listen_long") and set(buttons) == {"delhi", "demo"}
        win._set_status("d1_err_no_dongle", {})
        assert win._hint_for([])[0] == tr("d1_err_no_dongle")
        win._update_badge()
        assert win.badge.text() == tr("badge_dongle")
    finally:
        close(win)


def test_list_words():
    win = make_window()
    try:
        assert win._updown(0) == tr("list_level")
        assert win._updown(None) == "–"
        down = win._updown(-640)
        assert down.startswith("↓ ") and "+" not in down and "-" not in down
        assert win._updown(1500).startswith("↑ ")
        assert win._signal(-5).startswith("●●●●") and win._signal(-35).startswith("●○○○")
        run_for(1.5)
        win.go_tab("list")
        win.refresh_views(force=True)
        assert win.table.rowCount() > 0
        assert win.table.horizontalHeaderItem(3).text() == tr("col_doing")
    finally:
        close(win)


def test_welcome_buttons_all_languages():
    win = make_window()
    try:
        for code, _ in LANGUAGES:
            dlg = WelcomeDialog(win)
            dlg._lang(code)
            for kind in ("demo", "inet", "dongle"):
                b = dlg.go_btns[kind]
                assert b.head.text() and b.sub.text(), (code, kind)
            dlg.close()
        dlg = WelcomeDialog(win)
        FEED["states"] = []
        dlg._start("inet")
        run_for(0.2)
        assert win.source_kind() == "adsblol" and win.settings["internet_place"] == "delhi"
        assert win.settings["first_run_done"]
        dlg = WelcomeDialog(win)
        dlg._start("demo")
        run_for(0.2)
        assert win.source_kind() == "demo"
    finally:
        FEED["states"] = None
        win.set_language("en")
        close(win)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            t = time.time()
            fn()
            print("ok", name, f"{time.time() - t:.1f}s")
