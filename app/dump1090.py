"""Working with dump1090 for Windows (https://github.com/gvanem/Dump1090).

dump1090.exe talks to the RTL-SDR dongle and finds the Mode S messages in the
radio signal. VimanPath starts it with a settings file written for you, reads
every message it finds on TCP port 30002, and decodes the messages itself.

The written settings avoid three known problems:
* homepos is set to your station, and the Windows Location API is switched
  off, so dump1090 never waits for its setup program and never stays silent;
* aircrafts = NUL stops it downloading an 82 MB database on the first run;
* silent = true stops it printing every message (VimanPath reads them on 30002).
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import socket
import subprocess
import sys

from .config import data_dir

DOWNLOAD_URL = "https://github.com/gvanem/Dump1090/releases"
ZADIG_URL = "https://zadig.akeo.ie/"
RAW_PORT = 30002
NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0

# Windows exit codes that mean "a DLL is missing", usually the Visual C++ runtime
DLL_CODES = {0xC0000135, 0xC0000139, 0xC000007B, -1073741515, -1073741511, -1073741701}

# (pattern in dump1090's output, explanation key)
ERROR_PATTERNS = [
    (re.compile(r"No supported RTLSDR devices found", re.I), "d1_err_no_dongle"),
    (re.compile(r"usb_claim_interface|LIBUSB_ERROR_ACCESS|LIBUSB_ERROR_BUSY", re.I), "d1_err_busy"),
    (re.compile(r"LIBUSB_ERROR_NOT_SUPPORTED|WinUSB|driver", re.I), "d1_err_driver"),
    (re.compile(r"Error opening the RTLSDR device", re.I), "d1_err_open"),
    (re.compile(r"Illegal|Unknown option|unrecognized option", re.I), "d1_err_args"),
    (re.compile(r"bind\(\)|Address already in use|failed to listen|net_init\(\) failed", re.I), "d1_err_port"),
    (re.compile(r"rtlsdr_read_async\(\)", re.I), "d1_err_unplugged"),
]
OK_PATTERNS = [
    (re.compile(r"Found (\d+) device", re.I), "d1_found"),
    (re.compile(r"Tuned to ([\d.]+) MHz", re.I), "d1_tuned"),
    (re.compile(r"Gain reported by device: (AUTO|[\d.]+)", re.I), "d1_gain"),
]


def explain_line(line: str):
    """(key, matched text) if a line of dump1090 output means something to the user."""
    for pat, key in ERROR_PATTERNS:
        m = pat.search(line)
        if m:
            return key, m.group(0)
    for pat, key in OK_PATTERNS:
        m = pat.search(line)
        if m:
            return key, m.group(1) if m.groups() else m.group(0)
    return None


def candidate_paths(saved: str = "") -> list[str]:
    names = ["dump1090.exe"] if sys.platform.startswith("win") else ["dump1090", "dump1090.exe"]
    out = []
    for p in (saved, os.environ.get("VIMANPATH_DUMP1090", "")):
        if p:
            out.append(p)
    for name in names:
        found = shutil.which(name)
        if found:
            out.append(found)
    home = os.path.expanduser("~")
    roots = [home, os.path.join(home, "Downloads"), os.path.join(home, "Documents"), os.path.join(home, "Desktop"),
             "C:\\", "C:\\Program Files", "C:\\Program Files (x86)"]
    here = os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else __file__))
    roots.insert(0, here)
    for root in roots:
        for pattern in ("dump1090*", "Dump1090*", os.path.join("dump1090*", "dump1090*"),
                        os.path.join("Dump1090*", "Dump1090*")):
            for folder in glob.glob(os.path.join(root, pattern)):
                for name in names:
                    p = os.path.join(folder, name)
                    if os.path.isfile(p):
                        out.append(p)
        for name in names:
            p = os.path.join(root, name)
            if os.path.isfile(p):
                out.append(p)
    seen, unique = set(), []
    for p in out:
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen and os.path.isfile(p):
            seen.add(key)
            unique.append(p)
    return unique


def find() -> str:
    paths = candidate_paths()
    return paths[0] if paths else ""


def probe(path: str, timeout: float = 15.0) -> tuple[bool, str]:
    """(works, version text or error key)."""
    if not path or not os.path.isfile(path):
        return False, "d1_err_missing"
    try:
        r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=timeout,
                           cwd=os.path.dirname(path) or None, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False, "d1_err_start"
    if r.returncode in DLL_CODES or (r.returncode & 0xFFFFFFFF) in DLL_CODES:
        return False, "d1_err_vcredist"
    text = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"(?i)dump1090[^\n]*?(\d+\.\d+(?:\.\d+)?)", text)
    if m:
        return True, m.group(1)
    if "dump1090" in text.lower() or r.returncode == 0:
        first = text.strip().splitlines()[0][:60] if text.strip() else "?"
        return True, first
    return False, "d1_err_start"


def _safe_dir() -> str:
    """A folder whose path has only plain letters: dump1090 is an old-style
    program and can fail on paths with Assamese or Hindi letters in them."""
    d = data_dir()
    try:
        d.encode("ascii")
        return d
    except UnicodeEncodeError:
        alt = "C:\\VimanPath" if sys.platform.startswith("win") else os.path.join("/tmp", "VimanPath")
        os.makedirs(alt, exist_ok=True)
        return alt


def write_config(exe: str, lat: float, lon: float, gain: str, bias_tee: bool, http_port: int) -> str:
    """Write our settings file and return its path."""
    folder = _safe_dir()
    path = os.path.join(folder, "dump1090-vimanpath.cfg")
    gain_text = "auto" if str(gain).lower() == "auto" else f"{float(gain):.1f}"
    lines = [
        "# Written by VimanPath. Changes here are replaced the next time VimanPath starts dump1090.",
        "# Read dump1090's own settings first (relative to its folder), then change a few of them.",
        "include = ?dump1090.cfg",
        f"homepos = {lat:.5f},{lon:.5f}",
        "location = false",
        "aircrafts = NUL",
        "silent = true",
        "speech-enable = false",
        "freq = 1090.0M",
        "samplerate = 2.4M",
        f"gain = {gain_text}",
        f"bias-t = {'true' if bias_tee else 'false'}",
        f"http-url4 = tcp://localhost:{http_port}",
        f"http-url6 = tcp://localhost:{http_port}",
        "web-send-rssi = true",
        "",
    ]
    with open(path, "w", encoding="ascii", errors="replace") as f:
        f.write("\n".join(lines))
    return path


def command(exe: str, cfg: str) -> list[str]:
    return [exe, "--config", cfg, "--net"]


def port_busy(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def free_port(start: int = 18090) -> int:
    for port in range(start, start + 200):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    return start
