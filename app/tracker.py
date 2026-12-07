"""Keeps the list of aircraft: joins messages into positions, applies the safety
gate, works out distance and sky angles, and collects statistics."""

from __future__ import annotations

import collections
import time

from . import geo
from . import modes
from .aviation import airline_of, type_info
from .places import AIRPORTS
from .safety import HIDE, SHOW, WAIT

MAX_RANGE_KM = 650          # nothing further away can be heard on 1090 MHz
TRAIL_MAX_POINTS = 900
STALE_LOCAL_S = 60
PENDING_TIMEOUT_S = 180
KNOWN_TIMEOUT_S = 120
HIDDEN_FORGET_S = 3600


class Aircraft:
    __slots__ = ("icao", "hex", "callsign", "category", "squawk", "emergency", "alt", "alt_geom", "alt_time",
                 "on_ground", "gs", "track", "heading", "airspeed", "airspeed_type", "vrate", "lat", "lon",
                 "pos_time", "first_seen", "last_seen", "messages", "rssi", "even", "odd", "trail", "reg",
                 "type", "desc", "version", "sel_alt", "qnh", "source", "dist_km", "bearing", "elev",
                 "slant_km", "verdict", "demo", "gnss_diff", "alerted")

    def __init__(self, icao: int, now: float, source: str) -> None:
        for name in self.__slots__:
            setattr(self, name, None)
        self.icao = icao
        self.hex = f"{icao:06X}"
        self.first_seen = now
        self.last_seen = now
        self.messages = 0
        self.trail = collections.deque(maxlen=TRAIL_MAX_POINTS)
        self.source = source
        self.demo = False
        self.alerted = 0.0

    # ----------------------------------------------------------- helpers
    @property
    def has_position(self) -> bool:
        return self.lat is not None and self.lon is not None

    def label(self) -> str:
        return self.callsign or self.reg or self.hex

    def airline(self):
        return airline_of(self.callsign)

    def type_info(self):
        return type_info(self.type)

    def is_heli(self) -> bool:
        if self.category == "A7":
            return True
        info = type_info(self.type)
        return bool(info and info[1] == "heli")

    def best_alt_ft(self) -> float | None:
        if self.alt_geom is not None:
            return self.alt_geom
        return self.alt


class Stats:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.started = time.time()
        self.messages = 0
        self.bad = 0
        self.per_second = collections.deque(maxlen=120)  # (second, count)
        self.range_by_bearing = [0.0] * 36
        self.farthest = (0.0, "", 0.0)  # km, label, time
        self.history = collections.deque(maxlen=120)  # (minute start, aircraft, messages per second)
        self.seen = {}  # hex -> logbook entry (civil aircraft only)

    def count(self, now: float, good: bool = True) -> None:
        if not good:
            self.bad += 1
            return
        self.messages += 1
        sec = int(now)
        if self.per_second and self.per_second[-1][0] == sec:
            self.per_second[-1] = (sec, self.per_second[-1][1] + 1)
        else:
            self.per_second.append((sec, 1))

    def rate(self, now: float, window: int = 10) -> float:
        start = int(now) - window
        total = sum(c for s, c in self.per_second if start <= s < int(now))
        return total / float(window)


class Tracker:
    def __init__(self, safety, home: tuple[float, float, float]) -> None:
        self.safety = safety
        self.home = home
        self.aircraft: dict[int, Aircraft] = {}
        self.hidden: dict[int, float] = {}
        self.known: dict[int, float] = {}
        self.stats = Stats()
        self.stale_s = STALE_LOCAL_S
        self._last_minute = 0
        self.message_sink = None  # callback(msg, aircraft) for the live message view

    # ------------------------------------------------------------ setup
    def set_home(self, lat: float, lon: float, h_m: float) -> None:
        self.home = (lat, lon, h_m)
        for ac in self.aircraft.values():
            self._derive(ac)

    def clear(self) -> None:
        self.aircraft.clear()
        self.hidden.clear()
        self.known.clear()
        self.stats.reset()

    def forget_hidden(self) -> None:
        """After the database changes, decide again about aircraft held back."""
        self.hidden.clear()
        for icao in list(self.aircraft):
            ac = self.aircraft[icao]
            self._judge(ac)

    def known_addresses(self) -> dict:
        return self.known

    # ------------------------------------------------------------ gate
    def _judge(self, ac: Aircraft, flags: int = 0) -> bool:
        """Apply the safety gate. Returns False if the aircraft was removed."""
        if ac.demo:
            ac.verdict = SHOW
            return True
        verdict = self.safety.decide(ac.icao, ac.callsign, flags, ac.reg, ac.type)
        if verdict == HIDE:
            self.aircraft.pop(ac.icao, None)
            self.hidden[ac.icao] = time.time()
            self.stats.seen.pop(ac.hex, None)
            return False
        ac.verdict = verdict
        if verdict == SHOW and self.safety.db.ready and ac.reg is None:
            rec = self.safety.db.lookup(ac.icao)
            if rec is not None:
                ac.reg, ac.type, ac.desc = rec[0] or None, rec[1] or None, rec[2] or None
        return True

    # ---------------------------------------------------- raw messages
    def handle_message(self, m, now: float, demo: bool = False, source: str = "radio") -> None:
        if m is None:
            self.stats.count(now, good=False)
            return
        if not m.crc_ok or m.anonymous:
            self.stats.count(now, good=m.crc_ok)
            return
        self.stats.count(now)
        icao = m.icao
        if m.df in (11, 17, 18):
            self.known[icao] = now
        if icao in self.hidden:
            return
        ac = self.aircraft.get(icao)
        if ac is None:
            if m.df not in (17, 18):
                return  # only aircraft that broadcast ADS-B themselves are tracked
            ac = Aircraft(icao, now, source)
            ac.demo = demo
            self.aircraft[icao] = ac
            if not self._judge(ac):
                return
        ac.last_seen = now
        ac.messages += 1
        if m.rssi is not None:
            ac.rssi = m.rssi if ac.rssi is None else 0.7 * ac.rssi + 0.3 * m.rssi
        kind = m.kind
        if kind == "ident":
            if m.category:
                ac.category = m.category
            if m.callsign and m.callsign != ac.callsign:
                ac.callsign = m.callsign
                if not self._judge(ac):
                    return
        elif kind in ("airpos", "surfpos"):
            if m.alt is not None:
                if m.alt_gnss:
                    ac.alt_geom = m.alt
                else:
                    ac.alt = m.alt
                ac.alt_time = now
            if kind == "surfpos":
                ac.on_ground = True
                if m.gs is not None:
                    ac.gs = m.gs
                if m.track is not None:
                    ac.track = m.track
            else:
                ac.on_ground = False
            self._cpr(ac, m, now)
        elif kind == "velocity":
            if m.gs is not None:
                ac.gs, ac.track = m.gs, m.track
            if m.heading is not None:
                ac.heading = m.heading
            if m.airspeed is not None:
                ac.airspeed, ac.airspeed_type = m.airspeed, m.airspeed_type
            if m.vrate is not None:
                ac.vrate = m.vrate
            if m.gnss_diff is not None:
                ac.gnss_diff = m.gnss_diff
                if ac.alt is not None:
                    ac.alt_geom = ac.alt + m.gnss_diff
        elif kind == "status":
            if m.squawk:
                ac.squawk = m.squawk
            ac.emergency = m.emergency
        elif kind == "target":
            if m.sel_alt is not None:
                ac.sel_alt = m.sel_alt
            if m.qnh is not None:
                ac.qnh = m.qnh
        elif kind == "opstatus":
            if m.version is not None:
                ac.version = m.version
        elif kind == "altreply":
            if m.alt is not None and (ac.alt_time is None or now - ac.alt_time > 10):
                ac.alt = m.alt
        elif kind == "idreply":
            if m.squawk:
                ac.squawk = m.squawk
        if m.on_ground is not None and kind in ("allcall", "altreply", "idreply"):
            ac.on_ground = m.on_ground
        if self.message_sink is not None and ac.verdict == SHOW:
            self.message_sink(m, ac)

    def _accept_position(self, ac: Aircraft, lat: float, lon: float, now: float) -> bool:
        if ac.lat is not None and ac.pos_time is not None:
            dt = max(0.0, now - ac.pos_time)
            jump = geo.distance_km(ac.lat, ac.lon, lat, lon)
            if jump > 5.0 + dt * 0.45:  # faster than about 1600 km/h: a bad decode
                return False
        return True

    def _cpr(self, ac: Aircraft, m, now: float) -> None:
        home_lat, home_lon, _h = self.home
        pos = None
        if m.surface:
            if ac.lat is not None and ac.pos_time and now - ac.pos_time < 60:
                ref = (ac.lat, ac.lon)
            else:
                ref = (home_lat, home_lon)
            lat, lon = modes.cpr_local(m.cpr_lat, m.cpr_lon, m.cpr_odd, ref[0], ref[1], surface=True)
            if geo.distance_km(ref[0], ref[1], lat, lon) < 60:
                pos = (lat, lon)
        else:
            frame = (m.cpr_lat, m.cpr_lon, now)
            if m.cpr_odd:
                ac.odd = frame
            else:
                ac.even = frame
            if ac.lat is not None and ac.pos_time and now - ac.pos_time < 30:
                lat, lon = modes.cpr_local(m.cpr_lat, m.cpr_lon, m.cpr_odd, ac.lat, ac.lon)
                if self._accept_position(ac, lat, lon, now):
                    pos = (lat, lon)
            if pos is None and ac.even and ac.odd and abs(ac.even[2] - ac.odd[2]) <= 10.0:
                got = modes.cpr_global(ac.even[:2], ac.odd[:2], m.cpr_odd)
                if got is not None:
                    far = geo.distance_km(home_lat, home_lon, got[0], got[1])
                    if far <= MAX_RANGE_KM and (ac.lat is None or self._accept_position(ac, got[0], got[1], now)):
                        pos = got
                    elif ac.lat is not None and ac.pos_time and now - ac.pos_time > 60:
                        pos = got if far <= MAX_RANGE_KM else None
        if pos is not None:
            self._set_position(ac, pos[0], pos[1], now)

    def _set_position(self, ac: Aircraft, lat: float, lon: float, t: float) -> None:
        ac.lat, ac.lon, ac.pos_time = lat, lon, t
        alt = ac.best_alt_ft()
        if not ac.trail or t - ac.trail[-1][0] >= 2.0:
            ac.trail.append((t, lat, lon, alt if alt is not None else -1))
        self._derive(ac)
        if ac.verdict == SHOW and ac.dist_km is not None:
            st = self.stats
            b = int(ac.bearing // 10) % 36
            if ac.dist_km > st.range_by_bearing[b]:
                st.range_by_bearing[b] = ac.dist_km
            if ac.dist_km > st.farthest[0]:
                st.farthest = (ac.dist_km, ac.label(), t)

    # ------------------------------------------ internet / SBS states
    def handle_state(self, d: dict, now: float, source: str) -> None:
        """One aircraft as reported by an internet service or an SBS feed.

        d: icao (int), and any of callsign, lat, lon, alt, alt_geom, gs, track,
        vrate, squawk, emergency, on_ground, category, reg, type, desc, flags,
        rssi, seen_pos (seconds since the position), seen."""
        icao = d["icao"]
        self.stats.count(now)
        if icao in self.hidden:
            return
        ac = self.aircraft.get(icao)
        new = ac is None
        if new:
            ac = Aircraft(icao, now, source)
            self.aircraft[icao] = ac
        for key in ("reg", "type", "desc"):
            if d.get(key):
                setattr(ac, key, d[key])
        cs = d.get("callsign")
        if cs:
            ac.callsign = cs
        if new or cs or d.get("flags"):
            if not self._judge(ac, d.get("flags") or 0):
                return
        ac.last_seen = now - float(d.get("seen") or 0.0)
        ac.messages += 1
        for key in ("category", "squawk", "emergency", "gs", "track", "vrate", "rssi", "on_ground"):
            if d.get(key) is not None:
                setattr(ac, key, d[key])
        if d.get("alt") is not None:
            ac.alt = d["alt"]
            ac.alt_time = now
        if d.get("alt_geom") is not None:
            ac.alt_geom = d["alt_geom"]
        if d.get("lat") is not None and d.get("lon") is not None:
            t = now - float(d.get("seen_pos") or 0.0)
            if ac.pos_time is None or t > ac.pos_time:
                self._set_position(ac, d["lat"], d["lon"], t)
        else:
            self._derive(ac)

    # ------------------------------------------------------------ upkeep
    def _derive(self, ac: Aircraft) -> None:
        if ac.lat is None:
            return
        h_lat, h_lon, h_m = self.home
        alt_ft = ac.best_alt_ft()
        alt_m = h_m if (ac.on_ground or alt_ft is None) else alt_ft * geo.FT
        ac.dist_km = geo.distance_km(h_lat, h_lon, ac.lat, ac.lon)
        ac.bearing = geo.bearing_deg(h_lat, h_lon, ac.lat, ac.lon)
        el, _az, slant = geo.look_angles(h_lat, h_lon, h_m, ac.lat, ac.lon, alt_m)
        ac.elev, ac.slant_km = el, slant

    def tick(self, now: float, stale_s: float | None = None) -> None:
        """Remove aircraft not heard for a while; update the statistics."""
        stale = stale_s if stale_s is not None else self.stale_s
        for icao in list(self.aircraft):
            ac = self.aircraft[icao]
            limit = PENDING_TIMEOUT_S if ac.verdict == WAIT else stale
            if now - ac.last_seen > limit:
                del self.aircraft[icao]
                continue
            if ac.verdict == SHOW:
                self._log(ac)
        for icao in [i for i, t in self.known.items() if now - t > KNOWN_TIMEOUT_S]:
            del self.known[icao]
        for icao in [i for i, t in self.hidden.items() if now - t > HIDDEN_FORGET_S]:
            del self.hidden[icao]
        minute = int(now // 60) * 60
        if minute != self._last_minute:
            self._last_minute = minute
            self.stats.history.append((minute, len(self.visible()), self.stats.rate(now, 60)))

    def _log(self, ac: Aircraft) -> None:
        e = self.stats.seen.get(ac.hex)
        if e is None:
            e = {"hex": ac.hex, "first": ac.first_seen, "callsign": "", "reg": "", "type": "",
                 "min_km": None, "max_alt": None, "source": ac.source, "demo": ac.demo}
            self.stats.seen[ac.hex] = e
        e["last"] = ac.last_seen
        if ac.callsign:
            e["callsign"] = ac.callsign
        if ac.reg:
            e["reg"] = ac.reg
        if ac.type:
            e["type"] = ac.type
        if ac.dist_km is not None and (e["min_km"] is None or ac.dist_km < e["min_km"]):
            e["min_km"] = ac.dist_km
        alt = ac.best_alt_ft()
        if alt is not None and not ac.on_ground and (e["max_alt"] is None or alt > e["max_alt"]):
            e["max_alt"] = alt

    def visible(self) -> list[Aircraft]:
        return [ac for ac in self.aircraft.values() if ac.verdict == SHOW]

    # -------------------------------------------------------- describing
    @staticmethod
    def phase(ac: Aircraft):
        """(translation key, airport or None) describing what the aircraft is doing."""
        if ac.on_ground:
            ap = nearest_airport(ac.lat, ac.lon, 8) if ac.lat is not None else None
            return "ph_ground", ap
        alt = ac.best_alt_ft()
        vr = ac.vrate or 0
        if ac.lat is not None and alt is not None and alt < 15000 and ac.track is not None:
            ap = nearest_airport(ac.lat, ac.lon, 90)
            if ap is not None:
                to_ap = geo.bearing_deg(ac.lat, ac.lon, ap.lat, ap.lon)
                away = geo.bearing_deg(ap.lat, ap.lon, ac.lat, ac.lon)
                if vr < -300 and _angle(to_ap, ac.track) < 35:
                    return "ph_approach", ap
                if vr > 300 and _angle(away, ac.track) < 45 and geo.distance_km(ac.lat, ac.lon, ap.lat, ap.lon) < 60:
                    return "ph_departed", ap
        if vr > 500:
            return "ph_climb", None
        if vr < -500:
            return "ph_descend", None
        if alt is not None and alt >= 20000:
            return "ph_cruise", None
        return "ph_level", None


def _angle(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def nearest_airport(lat: float, lon: float, within_km: float):
    best, best_d = None, within_km
    for ap in AIRPORTS:
        d = geo.distance_km(lat, lon, ap.lat, ap.lon)
        if d <= best_d:
            best, best_d = ap, d
    return best
