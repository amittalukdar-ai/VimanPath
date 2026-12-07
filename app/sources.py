"""Where aircraft data comes from. Every source runs in its own thread and hands
its results to the window through Qt signals.

* DemoSource      - the practice sky (no radio, no internet)
* Dump1090Source  - your RTL-SDR dongle, through dump1090.exe
* TcpSource       - a receiver on your network (Raspberry Pi etc.): Beast, AVR or SBS
* InternetSource  - adsb.lol or OpenSky, when you have no radio yet

What every source promises (part of the safety design):
* nothing is ever sent anywhere: sources only read;
* only positions that aircraft broadcast themselves (ADS-B) are used; positions
  worked out by multilateration (MLAT) or re-broadcast by radar (TIS-B) are dropped;
* the military lists offered by some services are never requested.
"""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PySide6.QtCore import QObject, QTimer, Signal

from . import dump1090 as d1
from .demo import DemoSky

USER_AGENT = "VimanPath/1.0 (educational aircraft tracker)"
ADSBLOL_URL = "https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{nm}"
OPENSKY_URL = "https://opensky-network.org/api/states/all"
OPENSKY_TOKEN_URL = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
ADSBLOL_DAILY = 500          # requests per day without a key (adsb.lol, December 2026)
ADSBLOL_DAILY_KEY = 1000     # with a free key
OPENSKY_DAILY = 400          # credits per day without an account
OPENSKY_DAILY_ACCOUNT = 4000
ADSB_TYPES = {"adsb_icao", "adsb_icao_nt"}  # broadcast by the aircraft itself

_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Source(QObject):
    # 'object' instead of dict: Qt would try to turn a dict into a QVariantMap,
    # which only allows text keys.
    raw = Signal(object)            # [(hex text, rssi dBFS or None, time)]
    states = Signal(object, str)    # [state dict], source name
    status = Signal(str, object)    # translation key, values
    log = Signal(str)
    rssi = Signal(object)           # {icao: rssi} from dump1090's web page
    finished = Signal(str, object)  # reason key, values

    name = "source"

    def __init__(self) -> None:
        super().__init__()
        self._stop = threading.Event()
        self.running = False

    def start(self) -> None:
        self._stop.clear()
        self.running = True

    def stop(self) -> None:
        self._stop.set()
        self.running = False


# ------------------------------------------------------------------ demo
class DemoSource(Source):
    name = "demo"

    def __init__(self, lat: float, lon: float, h_m: float, antenna_m: float) -> None:
        super().__init__()
        self.sky = DemoSky(lat, lon, h_m, antenna_m)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)

    def start(self) -> None:
        super().start()
        self.sky.last = time.time()
        self.timer.start(200)
        self.status.emit("st_demo", {})

    def stop(self) -> None:
        super().stop()
        self.timer.stop()

    def _step(self) -> None:
        now = time.time()
        msgs = self.sky.step(now)
        if msgs:
            self.raw.emit([(text, rssi, now) for text, rssi in msgs])


# ------------------------------------------------------------- parsers
class BeastParser:
    """Mode-S Beast binary frames: 0x1A, type, 6-byte clock, signal, message.
    A 0x1A byte inside a frame is sent twice."""

    LENGTHS = {0x31: 2, 0x32: 7, 0x33: 14}

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[tuple[str, float | None]]:
        self.buf += data
        b = self.buf
        out = []
        i = 0
        keep_from = None
        while True:
            start = b.find(0x1A, i)
            if start < 0:
                i = len(b)
                break
            if start + 1 >= len(b):
                keep_from = start
                break
            typ = b[start + 1]
            n = self.LENGTHS.get(typ)
            if n is None:
                i = start + 1
                continue
            need = 7 + n
            payload = bytearray()
            j = start + 2
            broken = False
            while len(payload) < need and j < len(b):
                c = b[j]
                if c == 0x1A:
                    if j + 1 >= len(b):
                        break
                    if b[j + 1] == 0x1A:
                        payload.append(0x1A)
                        j += 2
                        continue
                    broken = True
                    break
                payload.append(c)
                j += 1
            if broken:
                i = j
                continue
            if len(payload) < need:
                keep_from = start
                break
            sig = payload[6]
            msg = bytes(payload[7:])
            if typ in (0x32, 0x33):
                rssi = 20.0 * math.log10(sig / 255.0) if sig > 0 else -50.0
                out.append((msg.hex().upper(), rssi))
            i = j
        self.buf = b[keep_from:] if keep_from is not None else b[i:]
        if len(self.buf) > 1 << 20:
            self.buf = bytearray()
        return out


class LineParser:
    def __init__(self) -> None:
        self.buf = b""

    def feed(self, data: bytes) -> list[str]:
        self.buf += data
        *lines, self.buf = self.buf.split(b"\n")
        if len(self.buf) > 1 << 16:
            self.buf = b""
        return [ln.decode("ascii", "replace").strip() for ln in lines if ln.strip()]


def parse_avr(line: str) -> str | None:
    """'*8D....;' or '@<12 hex clock>8D....;' -> message hex."""
    line = line.strip()
    if line.startswith("*"):
        text = line[1:].rstrip(";")
    elif line.startswith("@") and len(line) > 13:
        text = line[13:].rstrip(";")
    else:
        return None
    return text if len(text) in (14, 28) else None


def parse_sbs(line: str) -> dict | None:
    """One BaseStation (port 30003) line -> partial aircraft state."""
    f = line.split(",")
    if len(f) < 22 or f[0] != "MSG":
        return None
    hx = f[4].strip()
    if not hx or hx.startswith("~"):
        return None
    try:
        d = {"icao": int(hx, 16)}
    except ValueError:
        return None

    def num(i, cast=float):
        try:
            return cast(f[i]) if f[i].strip() else None
        except ValueError:
            return None

    cs = f[10].strip()
    if cs:
        d["callsign"] = cs
    for key, idx in (("alt", 11), ("gs", 12), ("track", 13), ("lat", 14), ("lon", 15), ("vrate", 16)):
        v = num(idx)
        if v is not None:
            d[key] = v
    if f[17].strip():
        d["squawk"] = f[17].strip()
    if f[21].strip() in ("-1", "1"):
        d["on_ground"] = True
    elif f[21].strip() == "0":
        d["on_ground"] = False
    return d


# ------------------------------------------------------------ TCP feeds
class TcpSource(Source):
    """Reads a receiver's output over TCP and keeps reconnecting."""

    name = "network"

    def __init__(self, host: str, port: int, fmt: str = "beast", quiet: bool = False) -> None:
        super().__init__()
        self.host, self.port, self.fmt = host, int(port), fmt
        self.quiet = quiet
        self.connected = False
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        super().start()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        delay = 1.0
        while not self._stop.is_set():
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5)
            except OSError as e:
                self.connected = False
                if not self.quiet:
                    self.status.emit("st_net_wait", {"host": self.host, "port": self.port, "err": str(e)[:80]})
                if self._stop.wait(delay):
                    break
                delay = min(10.0, delay * 1.6)
                continue
            delay = 1.0
            self.connected = True
            self.status.emit("st_net_ok", {"host": self.host, "port": self.port})
            self.log.emit(f"connected to {self.host}:{self.port} ({self.fmt})")
            sock.settimeout(1.0)
            beast, lines = BeastParser(), LineParser()
            batch_raw, batch_states = [], []
            last_emit = time.time()
            try:
                while not self._stop.is_set():
                    try:
                        data = sock.recv(65536)
                    except socket.timeout:
                        data = None
                    if data == b"":
                        break
                    now = time.time()
                    if data:
                        if self.fmt == "beast":
                            batch_raw += [(t, r, now) for t, r in beast.feed(data)]
                        elif self.fmt == "sbs":
                            for ln in lines.feed(data):
                                st = parse_sbs(ln)
                                if st:
                                    batch_states.append(st)
                        else:
                            for ln in lines.feed(data):
                                t = parse_avr(ln)
                                if t:
                                    batch_raw.append((t, None, now))
                    if now - last_emit >= 0.2:
                        if batch_raw:
                            self.raw.emit(batch_raw)
                            batch_raw = []
                        if batch_states:
                            self.states.emit(batch_states, self.name)
                            batch_states = []
                        last_emit = now
            finally:
                sock.close()
                self.connected = False
            if not self._stop.is_set():
                self.status.emit("st_net_lost", {"host": self.host, "port": self.port})
                self._stop.wait(2.0)


# --------------------------------------------------------- dump1090.exe
class Dump1090Source(Source):
    """Starts dump1090.exe for the dongle and reads its messages on port 30002."""

    name = "dongle"

    def __init__(self, exe: str, lat: float, lon: float, gain: str, bias_tee: bool,
                 test_seconds: float | None = None) -> None:
        super().__init__()
        self.exe = exe
        self.lat, self.lon = lat, lon
        self.gain, self.bias_tee = gain, bias_tee
        self.test_seconds = test_seconds
        self.proc: subprocess.Popen | None = None
        self.tcp: TcpSource | None = None
        self.http_port = 0
        self.errors: list[str] = []
        self.oks: dict[str, str] = {}
        self.messages = 0

    def start(self) -> None:
        super().start()
        if d1.port_busy(d1.RAW_PORT):
            self.finished.emit("d1_err_port_used", {"port": d1.RAW_PORT})
            self.running = False
            return
        self.http_port = d1.free_port()
        try:
            cfg = d1.write_config(self.exe, self.lat, self.lon, self.gain, self.bias_tee, self.http_port)
            cmd = d1.command(self.exe, cfg)
            self.log.emit("> " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
            self.proc = subprocess.Popen(cmd, cwd=os.path.dirname(self.exe) or None, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         creationflags=d1.NO_WINDOW)
        except OSError as e:
            self.log.emit(str(e))
            self.finished.emit("d1_err_start", {})
            self.running = False
            return
        self.status.emit("st_d1_starting", {})
        threading.Thread(target=self._read_output, daemon=True).start()
        threading.Thread(target=self._poll_rssi, daemon=True).start()
        self.tcp = TcpSource("127.0.0.1", d1.RAW_PORT, "avr", quiet=True)
        self.tcp.raw.connect(self._on_raw)
        self.tcp.status.connect(self._on_tcp_status)
        self.tcp.log.connect(self.log)
        QTimer.singleShot(1500, self._start_tcp)
        if self.test_seconds:
            QTimer.singleShot(int(self.test_seconds * 1000), self._end_test)

    def _start_tcp(self) -> None:
        if self.running and self.tcp is not None:
            self.tcp.start()

    def _on_raw(self, batch: list) -> None:
        self.messages += len(batch)
        self.raw.emit(batch)

    def _on_tcp_status(self, key: str, values: dict) -> None:
        if key == "st_net_ok":
            self.status.emit("st_d1_listening", {})

    def _end_test(self) -> None:
        if self.running:
            self.stop()
            self.finished.emit("d1_test_done", {"messages": self.messages, "errors": list(self.errors),
                                                "oks": dict(self.oks)})

    def _read_output(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            self.log.emit(line)
            hit = d1.explain_line(line)
            if hit:
                key, value = hit
                if key.startswith("d1_err"):
                    if key not in self.errors:
                        self.errors.append(key)
                    self.status.emit(key, {"text": value})
                else:
                    self.oks[key] = value
                    self.status.emit(key, {"value": value})
        code = proc.wait()
        if self.running:  # it stopped by itself
            self.running = False
            if self.tcp is not None:
                self.tcp.stop()
            masked = code & 0xFFFFFFFF if code is not None else 0
            if code in d1.DLL_CODES or masked in d1.DLL_CODES:
                reason = "d1_err_vcredist"
            elif self.errors:
                reason = self.errors[0]
            else:
                reason = "d1_err_exit"
            self.log.emit(f"dump1090 stopped (exit code {code})")
            self.finished.emit(reason, {"code": code, "messages": self.messages})

    def _poll_rssi(self) -> None:
        url = f"http://127.0.0.1:{self.http_port}/data/aircraft.json"
        while not self._stop.wait(3.0):
            try:
                with _NO_PROXY.open(url, timeout=2) as resp:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
            except (OSError, ValueError, urllib.error.URLError):
                continue
            out = {}
            for a in data.get("aircraft", []) if isinstance(data, dict) else []:
                try:
                    if a.get("rssi") is not None and not str(a.get("hex", "")).startswith("~"):
                        out[int(a["hex"], 16)] = float(a["rssi"])
                except (KeyError, ValueError, TypeError):
                    continue
            if out:
                self.rssi.emit(out)

    def stop(self) -> None:
        super().stop()
        if self.tcp is not None:
            self.tcp.stop()
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass


# -------------------------------------------------------------- internet
class Quota:
    """Counts requests per service per day (adsb.lol counts days from midnight UTC)."""

    def __init__(self, settings) -> None:
        self.settings = settings

    def used(self, service: str) -> int:
        day = int(time.time() // 86400)
        rec = self.settings.get("quota", {}).get(service)
        return rec[1] if rec and rec[0] == day else 0

    def add(self, service: str, n: int = 1) -> int:
        day = int(time.time() // 86400)
        q = dict(self.settings.get("quota", {}))
        rec = q.get(service)
        count = (rec[1] if rec and rec[0] == day else 0) + n
        q[service] = [day, count]
        self.settings["quota"] = q
        return count


def adsblol_states(data: dict) -> list[dict]:
    """adsb.lol v2 answer -> aircraft states. Drops everything that the
    aircraft did not broadcast itself (MLAT, TIS-B, ADS-C, non-ICAO)."""
    out = []
    for a in data.get("ac", []) or []:
        hx = str(a.get("hex", ""))
        if not hx or hx.startswith("~"):
            continue
        if a.get("type") and a.get("type") not in ADSB_TYPES:
            continue
        try:
            d = {"icao": int(hx, 16)}
        except ValueError:
            continue
        if a.get("flight"):
            d["callsign"] = str(a["flight"]).strip()
        if a.get("r"):
            d["reg"] = str(a["r"]).strip()
        if a.get("t"):
            d["type"] = str(a["t"]).strip()
        if a.get("desc"):
            d["desc"] = str(a["desc"]).strip()
        d["flags"] = int(a.get("dbFlags") or 0)
        alt = a.get("alt_baro")
        if alt == "ground":
            d["on_ground"] = True
        elif isinstance(alt, (int, float)):
            d["alt"] = float(alt)
            d["on_ground"] = False
        if isinstance(a.get("alt_geom"), (int, float)):
            d["alt_geom"] = float(a["alt_geom"])
        for src, dst in (("gs", "gs"), ("track", "track"), ("rssi", "rssi")):
            if isinstance(a.get(src), (int, float)):
                d[dst] = float(a[src])
        rate = a.get("baro_rate", a.get("geom_rate"))
        if isinstance(rate, (int, float)):
            d["vrate"] = float(rate)
        if a.get("squawk"):
            d["squawk"] = str(a["squawk"])
        if a.get("emergency") and a.get("emergency") != "none":
            d["emergency"] = str(a["emergency"])
        if a.get("category"):
            d["category"] = str(a["category"])
        mlat = a.get("mlat") or []
        if isinstance(a.get("lat"), (int, float)) and isinstance(a.get("lon"), (int, float)) \
                and "lat" not in mlat and "lon" not in mlat:
            d["lat"], d["lon"] = float(a["lat"]), float(a["lon"])
            d["seen_pos"] = float(a.get("seen_pos") or 0.0)
        d["seen"] = float(a.get("seen") or 0.0)
        out.append(d)
    return out


OPENSKY_CATEGORY = {2: "A1", 3: "A2", 4: "A3", 5: "A4", 6: "A5", 7: "A6", 8: "A7", 9: "B1", 10: "B2", 11: "B3",
                    12: "B4", 14: "B6", 15: "B7", 16: "C1", 17: "C2", 18: "C3", 19: "C3", 20: "C3"}


def opensky_states(data: dict, now: float) -> list[dict]:
    """OpenSky state vectors -> aircraft states (ADS-B positions only)."""
    out = []
    for s in data.get("states") or []:
        try:
            if len(s) < 17 or s[16] != 0:  # 0 = ADS-B; skip ASTERIX, MLAT, FLARM
                continue
            d = {"icao": int(s[0], 16)}
        except (TypeError, ValueError):
            continue
        if s[1] and str(s[1]).strip():
            d["callsign"] = str(s[1]).strip()
        if s[5] is not None and s[6] is not None:
            d["lon"], d["lat"] = float(s[5]), float(s[6])
            d["seen_pos"] = max(0.0, now - float(s[3] or now))
        if s[7] is not None:
            d["alt"] = float(s[7]) / 0.3048
        d["on_ground"] = bool(s[8])
        if s[9] is not None:
            d["gs"] = float(s[9]) * 1.943844
        if s[10] is not None:
            d["track"] = float(s[10])
        if s[11] is not None:
            d["vrate"] = float(s[11]) * 196.8504
        if s[13] is not None:
            d["alt_geom"] = float(s[13]) / 0.3048
        if s[14]:
            d["squawk"] = str(s[14])
        if len(s) > 17 and s[17] in OPENSKY_CATEGORY:
            d["category"] = OPENSKY_CATEGORY[s[17]]
        d["seen"] = max(0.0, now - float(s[4] or now))
        out.append(d)
    return out


def opensky_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.2, math.cos(math.radians(lat))))
    return lat - dlat, lon - dlon, lat + dlat, lon + dlon


def opensky_cost(box) -> int:
    area = (box[2] - box[0]) * (box[3] - box[1])
    if area <= 25:
        return 1
    if area <= 100:
        return 2
    if area <= 400:
        return 3
    return 4


class InternetSource(Source):
    """Asks adsb.lol or OpenSky every few seconds, staying inside the free limits."""

    def __init__(self, service: str, settings, lat: float, lon: float, radius_km: float, poll_s: int) -> None:
        super().__init__()
        self.name = service
        self.settings = settings
        self.lat, self.lon = lat, lon
        self.radius_km = min(radius_km, 460.0)
        self.poll_s = max(15, int(poll_s))
        self.quota = Quota(settings)
        self.paused = False
        self._wake = threading.Event()
        self._token: tuple[str, float] | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        super().start()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        super().stop()
        self._wake.set()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if not paused:
            self._wake.set()

    def limit(self) -> int:
        if self.name == "adsblol":
            return ADSBLOL_DAILY_KEY if self.settings.get("adsblol_key") else ADSBLOL_DAILY
        return OPENSKY_DAILY_ACCOUNT if self.settings.get("opensky_id") else OPENSKY_DAILY

    def _sleep(self, seconds: float) -> bool:
        """Wait; True if we should stop."""
        self._wake.clear()
        self._wake.wait(seconds)
        return self._stop.is_set()

    def _run(self) -> None:
        backoff = 0.0
        while not self._stop.is_set():
            if self.paused:
                self.status.emit("st_paused", {})
                if self._sleep(3600):
                    break
                continue
            used = self.quota.used(self.name)
            if used >= self.limit():
                left = 86400 - time.time() % 86400
                self.status.emit("st_quota_day", {"used": used, "limit": self.limit(), "minutes": int(left // 60)})
                if self._sleep(min(left + 5, 1800)):
                    break
                continue
            try:
                states, cost = self._fetch()
                self.quota.add(self.name, cost)
                self.states.emit(states, self.name)
                self.status.emit("st_net_data", {"n": len(states), "used": self.quota.used(self.name),
                                                 "limit": self.limit(), "every": self.poll_s})
                backoff = 0.0
                wait = self.poll_s
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    retry = e.headers.get("Retry-After") or e.headers.get("X-Rate-Limit-Retry-After-Seconds")
                    try:
                        wait = max(30.0, float(retry))
                    except (TypeError, ValueError):
                        wait = 600.0
                    self.status.emit("st_quota_wait", {"minutes": max(1, int(wait // 60))})
                elif e.code in (401, 403):
                    self._token = None
                    self.status.emit("st_net_auth", {"code": e.code})
                    wait = 300.0
                else:
                    backoff = min(600.0, max(30.0, backoff * 2))
                    wait = backoff
                    self.status.emit("st_net_error", {"err": f"HTTP {e.code}", "seconds": int(wait)})
            except (OSError, ValueError, urllib.error.URLError) as e:
                backoff = min(600.0, max(30.0, backoff * 2))
                wait = backoff
                self.status.emit("st_net_error", {"err": str(e)[:80], "seconds": int(wait)})
            if self._sleep(wait):
                break

    def _open(self, req, timeout=20):
        return urllib.request.urlopen(req, timeout=timeout)

    def _fetch(self) -> tuple[list[dict], int]:
        now = time.time()
        if self.name == "adsblol":
            nm = max(1, min(250, int(round(self.radius_km / 1.852))))
            url = ADSBLOL_URL.format(lat=self.lat, lon=self.lon, nm=nm)
            headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
            if self.settings.get("adsblol_key"):
                headers["x-api-key"] = self.settings["adsblol_key"]
            with self._open(urllib.request.Request(url, headers=headers)) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            return adsblol_states(data), 1
        box = opensky_box(self.lat, self.lon, self.radius_km)
        q = urllib.parse.urlencode({"lamin": f"{box[0]:.4f}", "lomin": f"{box[1]:.4f}",
                                    "lamax": f"{box[2]:.4f}", "lomax": f"{box[3]:.4f}"})
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        token = self._opensky_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with self._open(urllib.request.Request(f"{OPENSKY_URL}?{q}", headers=headers)) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        return opensky_states(data, now), opensky_cost(box)

    def _opensky_token(self) -> str | None:
        cid, secret = self.settings.get("opensky_id"), self.settings.get("opensky_secret")
        if not cid or not secret:
            return None
        if self._token and time.time() < self._token[1]:
            return self._token[0]
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid,
                                       "client_secret": secret}).encode()
        req = urllib.request.Request(OPENSKY_TOKEN_URL, data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT})
        with self._open(req) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        token = data.get("access_token")
        life = float(data.get("expires_in") or 1800)
        self._token = (token, time.time() + max(60.0, life - 120.0))
        return token
