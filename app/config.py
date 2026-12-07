"""User settings and data folders.

Settings live in %APPDATA%\\VimanPath\\settings.json on Windows.
The logbook (aircraft you have seen) goes to Documents\\VimanPath.
"""

import json
import os

from PySide6.QtCore import QStandardPaths

from . import APP_NAME
from .places import PRESETS

DEFAULTS = {
    "language": "as",
    "station_name": "VimanPath",
    "preset": "dibrugarh",
    "lat": PRESETS["dibrugarh"][0],
    "lon": PRESETS["dibrugarh"][1],
    "alt_m": PRESETS["dibrugarh"][2],
    "antenna_m": 6.0,              # antenna height above the ground
    "source": "demo",              # demo, dongle, network, adsblol, opensky
    "units": "metric",             # metric or aviation
    "first_run_done": False,
    "tray_hint_shown": False,
    "show_tips": True,
    # map
    "map_range_km": 250,
    "map_labels": True,
    "map_trails": True,
    "map_coverage": False,
    "trail_minutes": 10,
    # dongle (dump1090)
    "dump1090_path": "",
    "gain": "auto",                # "auto" or a number in dB
    "bias_tee": False,
    "rx_checks": [],
    # network receiver (e.g. a Raspberry Pi)
    "net_host": "192.168.1.50",
    "net_port": 30005,
    "net_format": "beast",         # beast, avr, sbs
    # internet
    "adsblol_key": "",
    "opensky_id": "",
    "opensky_secret": "",
    "poll_s": 30,
    "net_radius_km": 250,
    "pause_hidden": True,
    "internet_place": "home",      # home, or a busy far-away sky watched over the internet
    "quota": {},                   # requests counted per day and per service
    # safety and privacy (cannot be switched off)
    "db_last_update": 0,
    # alerts and logbook
    "alert_overhead": True,
    "alert_km": 8,
    "alert_sound": True,
    "logbook": True,
    # learning
    "learn_read": [],
    "quiz_ok": [],
}


def data_dir() -> str:
    root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    path = os.path.join(root, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def documents_dir() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    if not docs:
        docs = os.path.join(os.path.expanduser("~"), "Documents")
    path = os.path.join(docs, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


class Settings(dict):
    """A dict that knows how to load and save itself."""

    @property
    def path(self) -> str:
        return os.path.join(data_dir(), "settings.json")

    @classmethod
    def load(cls) -> "Settings":
        s = cls(DEFAULTS)
        try:
            with open(s.path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for key, value in saved.items():
                if key in DEFAULTS:
                    s[key] = value
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(self), f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass
