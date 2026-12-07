"""Core tests: decoder, demo encoder round trip, tracker + safety gate, parsers."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = os.path.join(__import__("tempfile").gettempdir(), "vp_test_appdata")
# Optional real data (not included in this repository):
#   VIMANPATH_TESTDATA/long_flight.csv  - testfiles/long_flight.csv from github.com/gvanem/Dump1090 (MIT)
#   VIMANPATH_TESTDATA/aircraft.csv.gz  - the tar1090-db file that the app downloads
TESTDATA = os.environ.get("VIMANPATH_TESTDATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
LONG_FLIGHT = os.path.join(TESTDATA, "long_flight.csv")
AIRCRAFT_DB = os.path.join(TESTDATA, "aircraft.csv.gz")
from app import modes, demo, geo
from app.aircraftdb import AircraftDB
from app.safety import SafetyFilter, SHOW, WAIT, HIDE
from app.tracker import Tracker
from app import sources

class FakeDB:
    ready = True
    def __init__(self, recs): self.recs = recs; self.flagged = {k: v[3] for k, v in recs.items() if v[3]}
    def flags(self, icao): return self.flagged.get(icao, 0)
    def lookup(self, icao): return self.recs.get(icao)

def test_published_vectors():
    m = modes.decode("8D4840D6202CC371C32CE0576098"); assert m.callsign == "KLM1023" and m.crc_ok
    e = modes.decode("8D40621D58C382D690C8AC2863A7"); o = modes.decode("8D40621D58C386435CC412692AD6")
    lat, lon = modes.cpr_global((e.cpr_lat, e.cpr_lon), (o.cpr_lat, o.cpr_lon), False)
    assert abs(lat - 52.2572) < 1e-4 and abs(lon - 3.91937) < 1e-4 and e.alt == 38000
    v = modes.decode("8D485020994409940838175B284F")
    assert abs(v.gs - 159.2) < 0.1 and abs(v.track - 182.88) < 0.01 and v.vrate == -832
    v = modes.decode("8DA05F219B06B6AF189400CBC33F")
    assert abs(v.heading - 243.98) < 0.01 and v.airspeed == 375 and v.vrate == -2304
    t = modes.decode("8DA05629EA21485CBF3F8CADAEEB"); assert t.sel_alt == 16992 and abs(t.qnh - 1012.8) < 0.01
    bad = modes.decode("8D4840D6202CC371C32CE0576099"); assert bad is not None and not bad.crc_ok

def test_demo_roundtrip():
    icao = 0xF0D00A
    m = modes.decode(demo.ident_msg(icao, "IGO9123", "A3")); assert m.crc_ok and m.callsign == "IGO9123" and m.category == "A3"
    for odd in (False, True):
        m = modes.decode(demo.airpos_msg(icao, 12350, 27.48, 94.91, odd)); assert m.crc_ok and m.alt == 12350
    m = modes.decode(demo.velocity_msg(icao, 250, 45, -1280)); assert m.crc_ok and abs(m.gs - 250) < 1 and abs(m.track - 45) < 0.5 and m.vrate == -1280
    m = modes.decode(demo.status_msg(icao, "4521")); assert m.squawk == "4521"
    m = modes.decode(demo.allcall_msg(icao)); assert m.crc_ok and m.icao == icao
    m = modes.decode(demo.altreply_msg(icao, 9000), {icao: 1}); assert m.crc_ok and m.icao == icao and m.alt == 9000
    m = modes.decode(demo.idreply_msg(icao, "7700"), {icao: 1}); assert m.crc_ok and m.squawk == "7700"
    m = modes.decode(demo.surfpos_msg(icao, 12, 90, 27.4839, 95.0169, True)); assert m.crc_ok and m.gs == 12
    assert modes.decode(demo.opstatus_msg(icao)).version == 2

def test_safety_rules():
    db = FakeDB({0x800187: ("VT-BSF", "E35L", "", 1), 0x8001AA: ("VT-ABC", "A20N", "", 0), 0x8002AA: ("VU-XYZ", "B737", "", 0),
                 0x800300: ("K3077", "IL76", "", 0)})
    sf = SafetyFilter(db)
    assert sf.decide(0x800187) == HIDE                         # flagged military
    assert sf.decide(0x8001AA) == SHOW                         # known civil
    assert sf.decide(0x8001AA, "IFC123") == HIDE               # air force call sign
    assert sf.decide(0x8002AA) == HIDE                         # VU- registration
    assert sf.decide(0x800300) == HIDE                         # military type
    assert sf.decide(0x800999) == WAIT                         # unknown Indian: wait for call sign
    assert sf.decide(0x800999, "IGO123") == SHOW
    assert sf.decide(0x800999, "ABC12") == HIDE
    assert sf.decide(0x800999, "K3077") == HIDE
    assert sf.decide(0x4840D6) == SHOW                         # foreign, db ready
    assert sf.decide(0x4840D6, flags=8) == HIDE                # LADD
    db.ready = False
    assert sf.decide(0x4840D6) == WAIT and sf.decide(0x4840D6, "KLM1023") == SHOW

def test_tracker_with_demo():
    sky = demo.DemoSky(27.4728, 94.9120, 108, 6.0, seed=3)
    db = FakeDB({}); db.ready = False
    tr = Tracker(SafetyFilter(db), (27.4728, 94.9120, 108))
    t0 = time.time()
    for i in range(300):
        now = t0 + i * 0.2
        for text, rssi in sky.step(now):
            m = modes.decode(text, tr.known); m.rssi = rssi
            tr.handle_message(m, now, demo=True)
    tr.tick(t0 + 60)
    vis = tr.visible()
    withpos = [a for a in vis if a.has_position]
    assert len(vis) >= 7, len(vis)
    for a in withpos:
        f = next(f for f in sky.flights if f.icao == a.icao)
        assert geo.distance_km(a.lat, a.lon, f.lat, f.lon) < 3.0, (a.callsign, a.lat, f.lat)
    print("demo visible", len(vis), "with position", len(withpos), "msgs", tr.stats.messages, "rate", round(tr.stats.rate(t0 + 60), 1))

def test_beast_parser():
    if not os.path.exists(LONG_FLIGHT):
        print("skip: no", LONG_FLIGHT); return
    p = sources.BeastParser()
    frames = []
    for ln in open(LONG_FLIGHT).read().split()[:2000]:
        raw = bytes.fromhex(ln.split(",")[1])
        esc = raw[:1] + raw[1:].replace(b"\x1a", b"\x1a\x1a")
        frames.append(esc)
    blob = b"".join(frames)
    out = []
    for i in range(0, len(blob), 37):  # odd chunk size to test split frames
        out += p.feed(blob[i:i + 37])
    good = sum(1 for t, r in out if modes.decode(t) is not None)
    assert len(out) >= 1990 and good == len(out), (len(out), good)

def test_internet_parsers():
    lol = {"ac": [
        {"hex": "800abc", "type": "adsb_icao", "flight": "IGO6123 ", "r": "VT-IZA", "t": "A20N", "alt_baro": 12000, "gs": 300.5,
         "track": 90, "baro_rate": -1200, "lat": 27.1, "lon": 94.5, "seen_pos": 1.2, "seen": 0.5, "rssi": -12.3},
        {"hex": "800def", "type": "mlat", "flight": "XYZ", "lat": 27, "lon": 94},
        {"hex": "~123456", "type": "tisb_other", "lat": 27, "lon": 94},
        {"hex": "800001", "type": "adsb_icao", "dbFlags": 1, "lat": 27, "lon": 94},
        {"hex": "800002", "type": "adsb_icao", "alt_baro": "ground", "mlat": ["lat", "lon"], "lat": 27, "lon": 94}],
        "msg": "No error", "now": 1, "total": 5}
    st = sources.adsblol_states(lol)
    assert [hex(s["icao"]) for s in st] == ["0x800abc", "0x800001", "0x800002"]
    assert st[0]["callsign"] == "IGO6123" and st[0]["alt"] == 12000 and st[0]["lat"] == 27.1
    assert st[1]["flags"] == 1 and "lat" not in st[2] and st[2]["on_ground"]
    now = 1000.0
    osk = {"time": 1000, "states": [["800abc", "IGO6123 ", "India", 999, 999.5, 94.5, 27.1, 3657.6, False, 154.3, 90.0, -6.1, None, 3700, "4521", False, 0, 4],
                                     ["800def", "XYZ", "India", 999, 999, 94, 27, 1000, False, 100, 0, 0, None, 1000, None, False, 2, 0]]}
    st = sources.opensky_states(osk, now)
    assert len(st) == 1 and abs(st[0]["alt"] - 12000) < 1 and abs(st[0]["gs"] - 300) < 1 and st[0]["category"] == "A3"
    box = sources.opensky_box(27.47, 94.91, 250); assert sources.opensky_cost(box) == 1, box

def test_sbs_avr():
    assert sources.parse_avr("*8D4840D6202CC371C32CE0576098;") == "8D4840D6202CC371C32CE0576098"
    assert sources.parse_avr("@0123456789AB8D4840D6202CC371C32CE0576098;") == "8D4840D6202CC371C32CE0576098"
    d = sources.parse_sbs("MSG,3,1,1,800ABC,1,2026/12/07,10:00:00.000,2026/12/07,10:00:00.000,,12000,,,27.1,94.5,,,0,0,0,0")
    assert d["icao"] == 0x800ABC and d["alt"] == 12000 and d["lat"] == 27.1 and d["on_ground"] is False

def test_real_db_file():
    if not os.path.exists(AIRCRAFT_DB):
        print("skip: no", AIRCRAFT_DB); return
    path = os.path.join(os.environ["APPDATA"], "aircraft.sqlite")
    db = AircraftDB(path)
    n = db.import_csv_gz(open(AIRCRAFT_DB, "rb").read())
    assert db.load() and db.count == n and n > 600000
    assert db.flags(0x800204) & 1  # an Indian Air Force An-32 in the database
    rec = db.lookup(0x4840D6); print("db", n, "aircraft;", len(db.flagged), "flagged; 4840D6 =", rec)
    sf = SafetyFilter(db)
    assert sf.decide(0x800204) == HIDE




def test_real_corpus():
    """172,000 real recorded messages: all checksums pass and positions never jump."""
    if not os.path.exists(LONG_FLIGHT):
        print("skip: no", LONG_FLIGHT); return
    known, pairs, last, jumps, n_pos = {}, {}, {}, 0, 0
    for ln in open(LONG_FLIGHT).read().split():
        ts, hx = ln.split(",")
        fr = bytes.fromhex(hx)
        if fr[1] == 0x31:
            continue
        m = modes.decode(fr[2 + 7:].hex(), known)
        if m is None or not m.crc_ok:
            continue
        t = float(ts)
        if m.df in (11, 17, 18):
            known[m.icao] = t
        if m.kind == "airpos" and m.alt is not None:
            p = pairs.setdefault(m.icao, {})
            p["o" if m.cpr_odd else "e"] = (m.cpr_lat, m.cpr_lon, t)
            if "e" in p and "o" in p and abs(p["e"][2] - p["o"][2]) < 10:
                got = modes.cpr_global(p["e"][:2], p["o"][:2], m.cpr_odd)
                if got:
                    n_pos += 1
                    if m.icao in last:
                        t0, la, lo = last[m.icao]
                        if t > t0 and geo.distance_km(la, lo, got[0], got[1]) / (t - t0) * 3600 > 1500 \
                                and geo.distance_km(la, lo, got[0], got[1]) > 2:
                            jumps += 1
                    last[m.icao] = (t, got[0], got[1])
    print("real corpus positions", n_pos, "jumps", jumps)
    assert n_pos > 5000 and jumps == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            t = time.time(); fn(); print("ok", name, f"{time.time() - t:.2f}s")
