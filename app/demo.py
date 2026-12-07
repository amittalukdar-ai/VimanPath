"""The practice sky: pretend aircraft around you, sent as real ADS-B messages.

Nothing here is real. Every pretend aircraft has a DEMO registration and an
address from a block that real aircraft don't use, so it can never be mixed up
with a real flight. The messages are built bit by bit with the same rules real
aircraft use, so the whole app (decoder, map, sky view, message view) works
exactly as it will with a real radio - and you can learn before your antenna
is ready.
"""

from __future__ import annotations

import math
import random
import time

from . import geo
from . import modes
from .places import AIRPORTS
from .safety import SHOW

DEMO_BASE = 0xF0D000  # pretend addresses: F0D001, F0D002, ...


# ------------------------------------------------------------ encoding
def _df17(icao: int, me: int, ca: int = 5) -> str:
    body = bytes([(17 << 3) | ca]) + icao.to_bytes(3, "big") + me.to_bytes(7, "big")
    return modes.with_parity(body).hex().upper()


def ident_msg(icao: int, callsign: str, category: str = "A3") -> str:
    tc = {"A": 4, "B": 3, "C": 2, "D": 1}[category[0]]
    me = tc << 51 | int(category[1]) << 48
    text = (callsign.upper() + "        ")[:8]
    for k, ch in enumerate(text):
        idx = modes.CHARSET.find(ch)
        if idx < 0:
            idx = 32
        me |= idx << (42 - 6 * k)
    return _df17(icao, me)


def airpos_msg(icao: int, alt_ft: float, lat: float, lon: float, odd: bool) -> str:
    yz, xz = modes.cpr_encode(lat, lon, odd)
    me = 11 << 51 | modes.ac12_from_altitude(alt_ft) << 36 | int(odd) << 34 | yz << 17 | xz
    return _df17(icao, me)


def surfpos_msg(icao: int, gs_kt: float, track: float, lat: float, lon: float, odd: bool) -> str:
    if gs_kt < 0.125:
        mov = 1
    elif gs_kt < 1:
        mov = 2 + int(gs_kt / 0.125) - 1
    elif gs_kt < 2:
        mov = 9 + int((gs_kt - 1) / 0.25)
    elif gs_kt < 15:
        mov = 13 + int((gs_kt - 2) / 0.5)
    elif gs_kt < 70:
        mov = 39 + int(gs_kt - 15)
    else:
        mov = 94 + min(14, int((gs_kt - 70) / 2))
    trk = int(round(track * 128 / 360.0)) & 0x7F
    yz, xz = modes.cpr_encode(lat, lon, odd, surface=True)
    me = 7 << 51 | mov << 44 | 1 << 43 | trk << 36 | int(odd) << 34 | yz << 17 | xz
    return _df17(icao, me, ca=4)


def velocity_msg(icao: int, gs_kt: float, track: float, vrate_fpm: float) -> str:
    vx = gs_kt * math.sin(math.radians(track))
    vy = gs_kt * math.cos(math.radians(track))
    vew = min(1023, int(round(abs(vx))) + 1)
    vns = min(1023, int(round(abs(vy))) + 1)
    vr = min(511, int(round(abs(vrate_fpm) / 64.0)) + 1)
    me = 19 << 51 | 1 << 48
    me |= int(vx < 0) << 42 | vew << 32 | int(vy < 0) << 31 | vns << 21
    me |= 1 << 20 | int(vrate_fpm < 0) << 19 | vr << 10
    return _df17(icao, me)


def status_msg(icao: int, squawk: str) -> str:
    me = 28 << 51 | 1 << 48 | modes.id13_from_squawk(squawk) << 32
    return _df17(icao, me)


def opstatus_msg(icao: int, version: int = 2) -> str:
    me = 31 << 51 | version << 13
    return _df17(icao, me)


def allcall_msg(icao: int, airborne: bool = True) -> str:
    body = bytes([(11 << 3) | (5 if airborne else 4)]) + icao.to_bytes(3, "big")
    return modes.with_parity(body).hex().upper()


def altreply_msg(icao: int, alt_ft: float) -> str:
    n = max(0, min(2047, int(round((alt_ft + 1000) / 25.0))))
    ac13 = ((n & 0x7E0) << 2) | ((n & 0x10) << 1) | 0x10 | (n & 0x0F)
    first = (4 << 27) | ac13  # DF4, FS=0, DR=0, UM=0
    body = first.to_bytes(4, "big")
    return modes.with_parity(body, overlay=icao).hex().upper()


def idreply_msg(icao: int, squawk: str) -> str:
    first = (5 << 27) | modes.id13_from_squawk(squawk)
    body = first.to_bytes(4, "big")
    return modes.with_parity(body, overlay=icao).hex().upper()


# ---------------------------------------------------------- the flights
class DemoFlight:
    def __init__(self, n: int, callsign: str, type_code: str, category: str, lat: float, lon: float,
                 alt: float, gs: float, track: float, vrate: float = 0.0, target_alt: float | None = None,
                 squawk: str = "2000", turn: float = 0.0, on_ground: bool = False) -> None:
        self.icao = DEMO_BASE + n
        self.reg = f"DEMO-{n:02d}"
        self.callsign = callsign
        self.type = type_code
        self.category = category
        self.lat, self.lon, self.alt = lat, lon, alt
        self.gs, self.track, self.vrate = gs, track, vrate
        self.target_alt = target_alt
        self.squawk = squawk
        self.turn = turn  # degrees per second
        self.on_ground = on_ground
        self.odd = False
        self.next = {"pos": 0.0, "vel": 0.2, "id": 0.4, "st": 1.0, "op": 3.0, "dfx": 0.7}

    def step(self, dt: float) -> None:
        self.track = (self.track + self.turn * dt) % 360.0
        if self.target_alt is not None:
            if abs(self.target_alt - self.alt) < abs(self.vrate) * dt / 60.0 + 1:
                self.alt = self.target_alt
                self.vrate = 0.0
                self.target_alt = None
            else:
                self.alt += self.vrate * dt / 60.0
        self.lat, self.lon = geo.destination(self.lat, self.lon, self.track, self.gs * geo.KT_KMH * dt / 3600.0)

    def messages(self, now: float) -> list[str]:
        out = []
        nx = self.next
        if now >= nx["pos"]:
            nx["pos"] = now + 0.5
            self.odd = not self.odd
            if self.on_ground:
                out.append(surfpos_msg(self.icao, self.gs, self.track, self.lat, self.lon, self.odd))
            else:
                out.append(airpos_msg(self.icao, self.alt, self.lat, self.lon, self.odd))
        if now >= nx["vel"] and not self.on_ground:
            nx["vel"] = now + 0.5
            out.append(velocity_msg(self.icao, self.gs, self.track, self.vrate))
        if now >= nx["id"]:
            nx["id"] = now + 5.0
            out.append(ident_msg(self.icao, self.callsign, self.category))
        if now >= nx["st"]:
            nx["st"] = now + 7.0
            out.append(status_msg(self.icao, self.squawk))
        if now >= nx["op"]:
            nx["op"] = now + 12.0
            out.append(opstatus_msg(self.icao))
        if now >= nx["dfx"]:
            nx["dfx"] = now + random.uniform(0.8, 2.5)
            pick = random.random()
            if pick < 0.5:
                out.append(allcall_msg(self.icao, not self.on_ground))
            elif pick < 0.85:
                out.append(altreply_msg(self.icao, self.alt))
            else:
                out.append(idreply_msg(self.icao, self.squawk))
        return out


class DemoSky:
    """A small, believable sky around a place: take-offs, landings, high
    overflights, a turboprop, a helicopter and a training aircraft."""

    def __init__(self, lat: float, lon: float, h_m: float, antenna_m: float = 6.0, seed: int | None = None) -> None:
        self.home = (lat, lon, h_m)
        self.antenna_m = antenna_m
        self.rng = random.Random(seed)
        self.flights: list[DemoFlight] = []
        self.count = 0
        self.last = time.time()
        self.airport = self._home_airport()
        for _ in range(11):
            self._spawn(first=True)

    def _home_airport(self):
        best, best_d = None, 120.0
        for ap in AIRPORTS:
            d = geo.distance_km(self.home[0], self.home[1], ap.lat, ap.lon)
            if d < best_d:
                best, best_d = ap, d
        return best

    def _spawn(self, first: bool = False, kind: str | None = None) -> None:
        rng = self.rng
        self.count += 1
        n = self.count
        lat0, lon0 = (self.airport.lat, self.airport.lon) if self.airport else self.home[:2]
        kinds = ["over", "over", "over", "over", "arrive", "depart", "turboprop", "heli", "trainer", "ground"]
        if kind is None:
            have = {f.callsign[:3] for f in self.flights}
            kind = kinds[(n - 1) % len(kinds)] if first else rng.choice(kinds[:7])
            if kind == "heli" and "VTH" in have:
                kind = "over"
        airline = rng.choice(["IGO", "IGO", "IGO", "AIC", "AXB", "AKJ", "SEJ"])
        num = rng.randint(9001, 9899)
        jet = rng.choice(["A20N", "A20N", "A21N", "B738", "B38M", "A320"])
        if kind == "over":
            brg = rng.uniform(0, 360)
            start = geo.destination(self.home[0], self.home[1], brg, rng.uniform(120, 260) if first else 300)
            track = (brg + 180 + rng.uniform(-35, 35)) % 360
            if first:
                start = geo.destination(start[0], start[1], track, rng.uniform(0, 250))
            alt = rng.choice([31000, 33000, 35000, 37000, 39000])
            big = rng.random() < 0.25
            f = DemoFlight(n, f"{rng.choice(['QTR', 'UAE', 'SIA', 'THA', 'BBC', 'DRK'])}{num}" if big
                           else f"{airline}{num}", rng.choice(["B77W", "A359", "B789"]) if big else jet,
                           "A5" if big else "A3", start[0], start[1], alt, rng.uniform(440, 490), track,
                           squawk=f"{rng.randint(1, 6)}{rng.randint(0, 7)}{rng.randint(0, 7)}{rng.randint(0, 7)}")
        elif kind == "arrive":
            brg = rng.uniform(0, 360)
            d = rng.uniform(90, 170)
            start = geo.destination(lat0, lon0, brg, d)
            alt = 6000 + d * 110
            f = DemoFlight(n, f"{airline}{num}", jet, "A3", start[0], start[1], alt, 280, (brg + 180) % 360,
                           vrate=-1100, target_alt=1500, squawk="4521")
        elif kind == "depart":
            track = rng.uniform(0, 360)
            start = geo.destination(lat0, lon0, track, rng.uniform(3, 25))
            f = DemoFlight(n, f"{airline}{num}", jet, "A3", start[0], start[1], 1500 + rng.uniform(0, 4000), 250,
                           track, vrate=2200, target_alt=rng.choice([33000, 35000, 37000]), squawk="4533")
        elif kind == "turboprop":
            brg = rng.uniform(0, 360)
            start = geo.destination(lat0, lon0, brg, rng.uniform(40, 150))
            f = DemoFlight(n, f"LLR{num}", "AT76", "A2", start[0], start[1], 17000, 270, (brg + 180 + 20) % 360,
                           squawk="4502")
        elif kind == "heli":
            start = geo.destination(self.home[0], self.home[1], rng.uniform(0, 360), rng.uniform(8, 35))
            f = DemoFlight(n, "VTHEL" + str(n % 10), "AS50", "A7", start[0], start[1], 1500, 100,
                           rng.uniform(0, 360), turn=0.6, squawk="0021")
        elif kind == "trainer":
            start = geo.destination(lat0, lon0, rng.uniform(0, 360), rng.uniform(10, 30))
            f = DemoFlight(n, "VTDEM", "C172", "A1", start[0], start[1], 3500, 95, rng.uniform(0, 360),
                           turn=1.5, squawk="2000")
        else:  # ground: an aircraft taxiing at the home airport
            start = geo.destination(lat0, lon0, rng.uniform(0, 360), 0.6)
            f = DemoFlight(n, f"{airline}{num}", jet, "A3", start[0], start[1], 0, 12, rng.uniform(0, 360),
                           turn=2.0, on_ground=True, squawk="1000")
        self.flights.append(f)

    def heard(self, f: DemoFlight) -> tuple[bool, float]:
        """Can our antenna hear this aircraft, and how strong is it (dBFS)?"""
        d = geo.distance_km(self.home[0], self.home[1], f.lat, f.lon)
        horizon = geo.radio_horizon_km(self.antenna_m, max(10.0, f.alt * geo.FT))
        if d > min(horizon, 380.0):
            return False, -40.0
        loss = geo.free_space_loss_db(max(d, 0.3))
        rssi = max(-38.0, min(-1.5, -3.0 - (loss - 85.0) * 0.55))
        chance = 1.0 - (d / min(horizon, 380.0)) ** 3 * 0.85
        return self.rng.random() < chance, rssi

    def step(self, now: float | None = None) -> list[tuple[str, float]]:
        now = now if now is not None else time.time()
        dt = max(0.0, min(5.0, now - self.last))
        self.last = now
        out = []
        for f in list(self.flights):
            f.step(dt)
            far = geo.distance_km(self.home[0], self.home[1], f.lat, f.lon)
            if far > 420 or (f.target_alt is None and f.vrate == 0 and f.alt <= 1500 and f.callsign[:3] != "VTH"
                             and not f.on_ground and f.type not in ("C172",)):
                self.flights.remove(f)
                self._spawn()
                continue
            ok, rssi = self.heard(f)
            for text in f.messages(now):
                if ok and self.rng.random() < 0.93:
                    out.append((text, rssi + self.rng.uniform(-1.5, 1.5)))
        return out

    def info(self, icao: int):
        """Registration and type of a pretend aircraft."""
        for f in self.flights:
            if f.icao == icao:
                return f.reg, f.type
        return None


def is_demo_address(icao: int) -> bool:
    return DEMO_BASE < icao <= DEMO_BASE + 0xFFF


__all__ = ["DemoSky", "is_demo_address", "SHOW"]
