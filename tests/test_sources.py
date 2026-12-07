"""Sources end to end: pretend dump1090, network feed, internet service (local mock)."""
import http.server, json, os, socketserver, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = os.path.join(__import__("tempfile").gettempdir(), "vp_test_appdata")
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
# Optional real data (not included in this repository):
#   VIMANPATH_TESTDATA/long_flight.csv  - testfiles/long_flight.csv from github.com/gvanem/Dump1090 (MIT)
#   VIMANPATH_TESTDATA/aircraft.csv.gz  - the tar1090-db file that the app downloads
TESTDATA = os.environ.get("VIMANPATH_TESTDATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
LONG_FLIGHT = os.path.join(TESTDATA, "long_flight.csv")
AIRCRAFT_DB = os.path.join(TESTDATA, "aircraft.csv.gz")
from app import modes, sources, dump1090 as d1
from app.safety import SafetyFilter
from app.tracker import Tracker

app = QCoreApplication([])
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_dump1090", "dump1090")

class NoDB:
    ready = False
    def flags(self, i): return 0
    def lookup(self, i): return None

def run_for(seconds):
    loop = QEventLoop(); QTimer.singleShot(int(seconds * 1000), loop.quit); loop.exec()

def test_probe_and_cfg():
    ok, ver = d1.probe(FAKE); assert ok and ver == "1.0.2", (ok, ver)
    cfg = d1.write_config(FAKE, 27.4728, 94.912, "auto", False, 18090)
    text = open(cfg).read()
    for line in ("homepos = 27.47280,94.91200", "location = false", "aircrafts = NUL", "silent = true", "gain = auto"):
        assert line in text, line
    assert d1.explain_line("No supported RTLSDR devices found. Error: x")[0] == "d1_err_no_dongle"
    assert d1.explain_line("Tuned to 1090.000 MHz.") == ("d1_tuned", "1090.000")

def test_dongle_ok():
    tr = Tracker(SafetyFilter(NoDB()), (27.4728, 94.912, 108))
    src = sources.Dump1090Source(FAKE, 27.4728, 94.912, "auto", False)
    got = {"raw": 0, "status": [], "rssi": 0, "fin": None}
    def on_raw(batch):
        got["raw"] += len(batch)
        for text, rssi, t in batch:
            m = modes.decode(text, tr.known)
            tr.handle_message(m, t)
    src.raw.connect(on_raw)
    src.status.connect(lambda k, v: got["status"].append(k))
    src.rssi.connect(lambda d: got.__setitem__("rssi", len(d)))
    src.finished.connect(lambda k, v: got.__setitem__("fin", k))
    src.start(); run_for(9); src.stop(); run_for(0.5)
    vis = tr.visible()
    print("dongle: messages", got["raw"], "visible", len(vis), "rssi entries", got["rssi"], "status", got["status"][:6])
    assert got["raw"] > 100 and len(vis) >= 5 and got["rssi"] > 0 and got["fin"] is None
    assert "d1_tuned" in got["status"] and "st_d1_listening" in got["status"]

def fail_case(kind, expect):
    os.environ["FAKE_D1_FAIL"] = kind
    try:
        src = sources.Dump1090Source(FAKE, 27.4728, 94.912, "auto", False)
        got = {}
        src.finished.connect(lambda k, v: got.__setitem__("fin", k))
        src.start(); run_for(6 if kind == "crash" else 3); src.stop()
        assert got.get("fin") == expect, (kind, got)
    finally:
        os.environ.pop("FAKE_D1_FAIL", None)

def test_dongle_failures():
    fail_case("nodongle", "d1_err_no_dongle")
    fail_case("busy", "d1_err_busy")
    fail_case("crash", "d1_err_unplugged")

def test_internet_mock():
    calls = {"n": 0}
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            calls["n"] += 1
            if calls["n"] == 2:
                self.send_response(429); self.send_header("Retry-After", "1"); self.end_headers(); return
            body = json.dumps({"ac": [{"hex": "800abc", "type": "adsb_icao", "flight": "IGO6123", "alt_baro": 9000,
                                       "lat": 27.2, "lon": 94.7, "gs": 280, "track": 45, "seen_pos": 1, "seen": 0},
                                      {"hex": "800bcd", "type": "mlat", "flight": "AIC1", "lat": 27.0, "lon": 94.0}],
                               "msg": "No error"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.TCPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = sources.ADSBLOL_URL
    sources.ADSBLOL_URL = f"http://127.0.0.1:{port}" + "/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{nm}"
    settings = {"quota": {}}
    src = sources.InternetSource("adsblol", settings, 27.47, 94.91, 250, 15)
    src._open = lambda req, timeout=20: sources._NO_PROXY.open(req, timeout=timeout)
    got = {"states": [], "status": []}
    src.states.connect(lambda s, name: got["states"].append(len(s)))
    src.status.connect(lambda k, v: got["status"].append((k, v)))
    src.poll_s = 1  # speed up for the test
    src.start(); run_for(4.5); src.stop()
    sources.ADSBLOL_URL = old; srv.shutdown()
    keys = [k for k, v in got["status"]]
    print("internet: polls", calls["n"], "state batches", got["states"], "status", keys[:5], "quota", settings["quota"])
    assert got["states"] and got["states"][0] == 1 and "st_quota_wait" in keys
    assert settings["quota"]["adsblol"][1] >= 1

def test_tcp_beast():
    if not os.path.exists(LONG_FLIGHT):
        print("skip: no", LONG_FLIGHT); return
    import socket
    frames = []
    for ln in open(LONG_FLIGHT).read().split()[:3000]:
        raw = bytes.fromhex(ln.split(",")[1]); frames.append(raw[:1] + raw[1:].replace(b"\x1a", b"\x1a\x1a"))
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    port = srv.getsockname()[1]
    def serve():
        c, _ = srv.accept(); blob = b"".join(frames)
        for i in range(0, len(blob), 500): c.sendall(blob[i:i + 500]); time.sleep(0.002)
        time.sleep(1); c.close()
    threading.Thread(target=serve, daemon=True).start()
    src = sources.TcpSource("127.0.0.1", port, "beast")
    got = {"n": 0}
    src.raw.connect(lambda b: got.__setitem__("n", got["n"] + len(b)))
    src.start(); run_for(3); src.stop()
    print("tcp beast frames", got["n"]); assert got["n"] >= 2990

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            t = time.time(); fn(); print("ok", name, f"{time.time() - t:.1f}s")
