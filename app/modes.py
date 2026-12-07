"""Mode S and ADS-B messages: checking, decoding and explaining them.

Written for VimanPath from the public description of the messages
(ICAO Annex 10 / RTCA DO-260 as explained in Junzi Sun's open book
"The 1090 MHz Riddle", https://mode-s.org/decode/).

A message is 56 or 112 bits, shown as 14 or 28 hexadecimal letters.
Bits are numbered from 1 (the first, leftmost bit), as in the standard.

    decode(hex_text, known_addresses) -> Message or None
    segments(message)                 -> the coloured parts, for the Learn tab
"""

from __future__ import annotations

import math

# 6-bit letters used for call signs. '#' marks codes that are never used.
CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"

SHORT_DF = {0, 4, 5, 11}
LONG_DF = {16, 17, 18, 19, 20, 21, 24}

EMERGENCY = {0: "none", 1: "general", 2: "medical", 3: "fuel", 4: "nordo", 5: "unlawful", 6: "downed"}

# --------------------------------------------------------------------- CRC
_GENERATOR = 0xFFF409  # x^24 + x^23 + ... the Mode S parity polynomial (without x^24)


def _make_table() -> list[int]:
    table = []
    for i in range(256):
        c = i << 16
        for _ in range(8):
            c = ((c << 1) ^ _GENERATOR) if c & 0x800000 else (c << 1)
            c &= 0xFFFFFF
        table.append(c)
    return table


_TABLE = _make_table()


def crc24(data: bytes) -> int:
    """The 24-bit Mode S checksum of some bytes."""
    crc = 0
    for b in data:
        crc = ((crc << 8) & 0xFFFFFF) ^ _TABLE[((crc >> 16) ^ b) & 0xFF]
    return crc


def residual(msg: bytes) -> int:
    """Checksum of the message body XOR the parity field: 0 when nothing is damaged
    (for DF17/18), or the aircraft address for replies whose parity hides it."""
    return crc24(msg[:-3]) ^ int.from_bytes(msg[-3:], "big")


def with_parity(body: bytes, overlay: int = 0) -> bytes:
    """Add the parity field to a message body (used by the demo radio)."""
    return body + (crc24(body) ^ overlay).to_bytes(3, "big")


# ------------------------------------------------------------- bit helpers
def bits(value: int, total: int, start: int, length: int) -> int:
    """Bits start..start+length-1 (1 = leftmost) of a total-bit number."""
    return (value >> (total - start - length + 1)) & ((1 << length) - 1)


# ----------------------------------------------------------------- altitude
def _gillham_to_100ft(code: int) -> int | None:
    """Old 'Gillham' altitude code (as used by Mode C) to hundreds of feet.

    code holds the pulses as A4 A2 A1 B4 B2 B1 C4 C2 C1 D4 D2 D1 in the usual
    'squawk-like' order (A=bits 11-9, B=8-6, C=5-3, D=2-0)."""
    a = (code >> 9) & 7
    b = (code >> 6) & 7
    c = (code >> 3) & 7
    d = code & 7
    if c == 0 or d & 1:  # C pulses can't all be off, D1 is never used
        return None
    # 100 ft part: C1 C2 C4 form a small reflected code with 5 valid values.
    one = 0
    if c & 1:
        one ^= 7  # C1
    if c & 2:
        one ^= 3  # C2
    if c & 4:
        one ^= 1  # C4
    if one & 5 == 5:
        one ^= 2
    if one > 5:
        return None
    # 500 ft part: D2 D4 A1 A2 A4 B1 B2 B4 form a Gray code; each pulse flips
    # all the lower binary digits, which turns Gray into ordinary binary.
    five = 0
    for pulse, mask in ((d & 2, 0xFF), (d & 4, 0x7F), (a & 1, 0x3F), (a & 2, 0x1F), (a & 4, 0x0F),
                        (b & 1, 0x07), (b & 2, 0x03), (b & 4, 0x01)):
        if pulse:
            five ^= mask
    if five & 1:  # every other 500 ft band counts the hundreds backwards
        one = 6 - one
    return five * 5 + one - 13


def _id13_to_abcd(id13: int) -> int:
    """The 13-bit identity/altitude field (C1 A1 C2 A2 C4 A4 X B1 D1 B2 D2 B4 D4)
    to A4A2A1 B4B2B1 C4C2C1 D4D2D1 (12 bits)."""
    c1, a1, c2, a2, c4, a4 = (id13 >> 12) & 1, (id13 >> 11) & 1, (id13 >> 10) & 1, (id13 >> 9) & 1, \
        (id13 >> 8) & 1, (id13 >> 7) & 1
    b1, d1, b2, d2, b4, d4 = (id13 >> 5) & 1, (id13 >> 4) & 1, (id13 >> 3) & 1, (id13 >> 2) & 1, \
        (id13 >> 1) & 1, id13 & 1
    a = a4 << 2 | a2 << 1 | a1
    b = b4 << 2 | b2 << 1 | b1
    c = c4 << 2 | c2 << 1 | c1
    d = d4 << 2 | d2 << 1 | d1
    return a << 9 | b << 6 | c << 3 | d


def squawk_from_id13(id13: int) -> str:
    code = _id13_to_abcd(id13)
    return f"{code >> 9 & 7}{code >> 6 & 7}{code >> 3 & 7}{code & 7}"


def id13_from_squawk(squawk: str) -> int:
    a, b, c, d = (int(ch) for ch in squawk)
    out = 0
    for value, bit, pos in ((c, 1, 12), (a, 1, 11), (c, 2, 10), (a, 2, 9), (c, 4, 8), (a, 4, 7),
                            (b, 1, 5), (d, 1, 4), (b, 2, 3), (d, 2, 2), (b, 4, 1), (d, 4, 0)):
        if value & bit:
            out |= 1 << pos
    return out


def altitude_ac13(ac13: int) -> int | None:
    """13-bit altitude code of DF0/4/16/20 replies, in feet."""
    if ac13 == 0:
        return None
    m_bit = ac13 & 0x40
    q_bit = ac13 & 0x10
    if m_bit:
        return None  # metric altitude: practically never used
    if q_bit:
        n = ((ac13 & 0x1F80) >> 2) | ((ac13 & 0x20) >> 1) | (ac13 & 0x0F)
        return n * 25 - 1000
    h = _gillham_to_100ft(_id13_to_abcd(ac13))
    return None if h is None or h < -12 else h * 100


def altitude_ac12(ac12: int) -> int | None:
    """12-bit altitude code inside ADS-B position messages, in feet."""
    if ac12 == 0:
        return None
    if ac12 & 0x10:  # Q bit: 25 ft steps
        n = ((ac12 & 0x0FE0) >> 1) | (ac12 & 0x0F)
        return n * 25 - 1000
    ac13 = ((ac12 & 0x0FC0) << 1) | (ac12 & 0x3F)  # put the missing M bit back
    h = _gillham_to_100ft(_id13_to_abcd(ac13))
    return None if h is None or h < -12 else h * 100


def ac12_from_altitude(alt_ft: float) -> int:
    n = max(0, min(2047, int(round((alt_ft + 1000) / 25))))
    return ((n & 0x7F0) << 1) | 0x10 | (n & 0x0F)


# ---------------------------------------------------------------------- CPR
NZ = 15


def nl(lat: float) -> int:
    """Number of longitude zones at a latitude (CPR)."""
    a = abs(lat)
    if a < 1e-9:
        return 59
    if abs(a - 87.0) < 1e-9:
        return 2
    if a > 87.0:
        return 1
    t = 1.0 - math.cos(math.pi / (2.0 * NZ))
    c = math.cos(math.radians(a))
    x = 1.0 - t / (c * c)
    if x <= -1.0:
        return 1
    return int(math.floor(2.0 * math.pi / math.acos(x)))


def _mod(a: float, b: float) -> float:
    return a - b * math.floor(a / b)


def cpr_global(even: tuple[int, int], odd: tuple[int, int], newest_is_odd: bool) -> tuple[float, float] | None:
    """Exact airborne position from one even and one odd message (17-bit numbers)."""
    lat_e, lon_e = even[0] / 131072.0, even[1] / 131072.0
    lat_o, lon_o = odd[0] / 131072.0, odd[1] / 131072.0
    j = math.floor(59.0 * lat_e - 60.0 * lat_o + 0.5)
    rlat_e = (360.0 / 60.0) * (_mod(j, 60) + lat_e)
    rlat_o = (360.0 / 59.0) * (_mod(j, 59) + lat_o)
    if rlat_e >= 270.0:
        rlat_e -= 360.0
    if rlat_o >= 270.0:
        rlat_o -= 360.0
    if abs(rlat_e) > 90 or abs(rlat_o) > 90:
        return None
    if nl(rlat_e) != nl(rlat_o):
        return None  # the two messages are from different latitude bands: wait for a new pair
    if newest_is_odd:
        lat = rlat_o
        ni = max(nl(lat) - 1, 1)
        m = math.floor(lon_e * (nl(lat) - 1) - lon_o * nl(lat) + 0.5)
        lon = (360.0 / ni) * (_mod(m, ni) + lon_o)
    else:
        lat = rlat_e
        ni = max(nl(lat), 1)
        m = math.floor(lon_e * (nl(lat) - 1) - lon_o * nl(lat) + 0.5)
        lon = (360.0 / ni) * (_mod(m, ni) + lon_e)
    if lon >= 180.0:
        lon -= 360.0
    return lat, lon


def cpr_local(lat_cpr: int, lon_cpr: int, odd: bool, ref_lat: float, ref_lon: float,
              surface: bool = False) -> tuple[float, float]:
    """Position from one message and a known nearby point (the receiver, or the
    aircraft's last position). Valid within about 300 km (45 km on the ground)."""
    span = 90.0 if surface else 360.0
    i = 1 if odd else 0
    y = lat_cpr / 131072.0
    x = lon_cpr / 131072.0
    dlat = span / (60 - i)
    j = math.floor(ref_lat / dlat) + math.floor(0.5 + _mod(ref_lat, dlat) / dlat - y)
    lat = dlat * (j + y)
    ni = nl(lat) - i
    dlon = span / ni if ni > 0 else span
    m = math.floor(ref_lon / dlon) + math.floor(0.5 + _mod(ref_lon, dlon) / dlon - x)
    lon = dlon * (m + x)
    if lon >= 180.0:
        lon -= 360.0
    return lat, lon


def cpr_encode(lat: float, lon: float, odd: bool, surface: bool = False) -> tuple[int, int]:
    """17-bit CPR numbers for a position (used by the demo radio)."""
    span = 90.0 if surface else 360.0
    i = 1 if odd else 0
    dlat = span / (60 - i)
    yz = math.floor(131072.0 * _mod(lat, dlat) / dlat + 0.5)
    rlat = dlat * (yz / 131072.0 + math.floor(lat / dlat))
    ni = nl(rlat) - i
    dlon = span / ni if ni > 0 else span
    xz = math.floor(131072.0 * _mod(lon, dlon) / dlon + 0.5)
    return yz & 0x1FFFF, xz & 0x1FFFF


# ------------------------------------------------------------------ message
class Message:
    """One received message, decoded. Fields that a message doesn't carry stay None."""

    __slots__ = ("raw", "nbits", "df", "icao", "crc_ok", "from_parity", "anonymous", "ca", "fs", "tc", "kind",
                 "callsign", "category", "alt", "alt_gnss", "on_ground", "cpr_lat", "cpr_lon", "cpr_odd",
                 "surface", "gs", "track", "heading", "airspeed", "airspeed_type", "vrate", "vrate_baro",
                 "squawk", "emergency", "sel_alt", "sel_alt_src", "qnh", "sel_hdg", "version", "nic_sb",
                 "gnss_diff", "rssi", "time", "me", "value")

    def __init__(self) -> None:
        for name in self.__slots__:
            setattr(self, name, None)


def _decode_me(m: Message, me: int) -> None:
    tc = bits(me, 56, 1, 5)
    m.tc = tc
    m.me = me
    if 1 <= tc <= 4:
        m.kind = "ident"
        cat = bits(me, 56, 6, 3)
        m.category = ("D", "C", "B", "A")[tc - 1] + str(cat) if cat else None
        chars = [CHARSET[bits(me, 56, 9 + 6 * k, 6)] for k in range(8)]
        m.callsign = "".join(chars).replace("#", "").strip()
    elif 5 <= tc <= 8:
        m.kind = "surfpos"
        m.surface = True
        m.on_ground = True
        mov = bits(me, 56, 6, 7)
        m.gs = _movement(mov)
        if bits(me, 56, 13, 1):
            m.track = bits(me, 56, 14, 7) * 360.0 / 128.0
        m.cpr_odd = bool(bits(me, 56, 22, 1))
        m.cpr_lat = bits(me, 56, 23, 17)
        m.cpr_lon = bits(me, 56, 40, 17)
    elif 9 <= tc <= 18 or 20 <= tc <= 22:
        m.kind = "airpos"
        m.surface = False
        m.nic_sb = bits(me, 56, 8, 1)
        m.alt = altitude_ac12(bits(me, 56, 9, 12))
        m.alt_gnss = tc >= 20
        m.cpr_odd = bool(bits(me, 56, 22, 1))
        m.cpr_lat = bits(me, 56, 23, 17)
        m.cpr_lon = bits(me, 56, 40, 17)
        m.on_ground = False
    elif tc == 19:
        m.kind = "velocity"
        st = bits(me, 56, 6, 3)
        m.value = st
        if st in (1, 2):
            scale = 4 if st == 2 else 1
            vew = bits(me, 56, 15, 10)
            vns = bits(me, 56, 26, 10)
            if vew and vns:
                vx = (vew - 1) * scale * (-1 if bits(me, 56, 14, 1) else 1)
                vy = (vns - 1) * scale * (-1 if bits(me, 56, 25, 1) else 1)
                m.gs = math.hypot(vx, vy)
                m.track = math.degrees(math.atan2(vx, vy)) % 360.0
        elif st in (3, 4):
            if bits(me, 56, 14, 1):
                m.heading = bits(me, 56, 15, 10) * 360.0 / 1024.0
            asp = bits(me, 56, 26, 10)
            if asp:
                m.airspeed = (asp - 1) * (4 if st == 4 else 1)
                m.airspeed_type = "TAS" if bits(me, 56, 25, 1) else "IAS"
        if st in (1, 2, 3, 4):
            vr = bits(me, 56, 38, 9)
            if vr:
                m.vrate = (vr - 1) * 64 * (-1 if bits(me, 56, 37, 1) else 1)
                m.vrate_baro = bool(bits(me, 56, 36, 1))
            diff = bits(me, 56, 50, 7)
            if diff:
                m.gnss_diff = (diff - 1) * 25 * (-1 if bits(me, 56, 49, 1) else 1)
    elif tc == 28:
        m.kind = "status"
        st = bits(me, 56, 6, 3)
        m.value = st
        if st == 1:
            m.emergency = EMERGENCY.get(bits(me, 56, 9, 3), "none")
            id13 = bits(me, 56, 12, 13)
            if id13:
                m.squawk = squawk_from_id13(id13)
    elif tc == 29:
        m.kind = "target"
        st = bits(me, 56, 6, 2)
        m.value = st
        if st == 1:
            alt = bits(me, 56, 10, 11)
            if alt:
                m.sel_alt = (alt - 1) * 32
                m.sel_alt_src = "FMS" if bits(me, 56, 9, 1) else "MCP"
            qnh = bits(me, 56, 21, 9)
            if qnh:
                m.qnh = 800.0 + (qnh - 1) * 0.8
            if bits(me, 56, 30, 1):
                m.sel_hdg = (bits(me, 56, 32, 8) * 180.0 / 256.0 + (180.0 if bits(me, 56, 31, 1) else 0.0)) % 360
    elif tc == 31:
        m.kind = "opstatus"
        m.value = bits(me, 56, 6, 3)
        m.version = bits(me, 56, 41, 3)
    else:
        m.kind = "other"


def _movement(mov: int) -> float | None:
    """Ground speed code of surface messages, in knots."""
    if mov == 0 or mov >= 125:
        return None
    if mov == 1:
        return 0.0
    if mov <= 8:
        return (mov - 1) * 0.125
    if mov <= 12:
        return 1.0 + (mov - 9) * 0.25
    if mov <= 38:
        return 2.0 + (mov - 13) * 0.5
    if mov <= 93:
        return 15.0 + (mov - 39) * 1.0
    if mov <= 108:
        return 70.0 + (mov - 94) * 2.0
    if mov <= 123:
        return 100.0 + (mov - 109) * 5.0
    return 175.0


def decode(text: str, known=None) -> Message | None:
    """Decode one message given as hexadecimal letters (spaces, * and ; are ignored).

    known: addresses of aircraft heard recently in messages with a full checksum.
    Replies whose parity hides the address (DF0/4/5/16/20/21) are accepted only
    for those aircraft, which filters out damaged messages."""
    text = text.strip().strip("*;@").replace(" ", "")
    if len(text) not in (14, 28):
        return None
    try:
        msg = bytes.fromhex(text)
    except ValueError:
        return None
    nbits = len(msg) * 8
    df = msg[0] >> 3
    if df >= 24:
        df = 24
    if (df in SHORT_DF and nbits != 56) or (df in LONG_DF and nbits != 112):
        return None
    if df not in SHORT_DF and df not in LONG_DF:
        return None
    m = Message()
    m.raw = text.upper()
    m.nbits = nbits
    m.df = df
    m.from_parity = False
    m.anonymous = False
    value = int.from_bytes(msg, "big")
    res = residual(msg)

    if df in (17, 18):
        m.icao = int.from_bytes(msg[1:4], "big")
        m.crc_ok = res == 0
        if df == 17:
            m.ca = msg[0] & 7
        else:
            m.ca = msg[0] & 7  # here it is the "CF" field
            m.anonymous = m.ca != 0  # not a normal ICAO aircraft (TIS-B, ADS-R, anonymous)
        _decode_me(m, int.from_bytes(msg[4:11], "big"))
        if df == 17 and m.ca in (4, 5) and m.on_ground is None:
            m.on_ground = m.ca == 4
    elif df == 11:
        m.kind = "allcall"
        m.icao = int.from_bytes(msg[1:4], "big")
        m.ca = msg[0] & 7
        m.crc_ok = (res & ~0x7F) == 0  # the last 7 bits may carry the radar's code
        if m.ca == 4:
            m.on_ground = True
        elif m.ca == 5:
            m.on_ground = False
    else:
        m.icao = res
        m.from_parity = True
        m.crc_ok = known is not None and res in known
        if df in (4, 20, 5, 21):
            m.fs = bits(value, nbits, 6, 3)
            if m.fs in (1, 3):
                m.on_ground = True
            elif m.fs == 0 or m.fs == 2:
                m.on_ground = False
        if df in (0, 4, 16, 20):
            m.kind = "altreply"
            m.alt = altitude_ac13(bits(value, nbits, 20, 13))
            if df == 0 and bits(value, nbits, 6, 1):
                m.on_ground = True
        elif df in (5, 21):
            m.kind = "idreply"
            id13 = bits(value, nbits, 20, 13)
            m.squawk = squawk_from_id13(id13)
        else:
            m.kind = "other"
    return m


# ----------------------------------------------------------- explanations
# For the Learn tab: (first bit, number of bits, part name key, colour index)
_DF17_HEAD = [(1, 5, "f_df", 0), (6, 3, "f_ca", 1), (9, 24, "f_icao", 2)]
_PARITY = [(89, 24, "f_parity", 7)]


def segments(m: Message) -> list[tuple[int, int, str, int, str]]:
    """Split a decoded message into named parts: (first bit, length, key, colour, value text)."""
    total = m.nbits
    value = int(m.raw, 16)

    def raw(start, length):
        return bits(value, total, start, length)

    out: list[tuple[int, int, str, int, str]] = []

    def add(start, length, key, colour, text=None):
        out.append((start, length, key, colour, text if text is not None else str(raw(start, length))))

    if m.df in (17, 18):
        add(1, 5, "f_df", 0, str(m.df))
        add(6, 3, "f_ca", 1)
        add(9, 24, "f_icao", 2, f"{m.icao:06X}")
        add(33, 5, "f_tc", 3, str(m.tc))
        if m.kind == "ident":
            add(38, 3, "f_cat", 4, m.category or "-")
            for k in range(8):
                ch = CHARSET[raw(41 + 6 * k, 6)]
                add(41 + 6 * k, 6, "f_char", 5 + (k % 2), "␣" if ch == " " else ch.replace("#", "?"))
        elif m.kind == "airpos":
            add(38, 2, "f_ss", 4)
            add(40, 1, "f_nicsb", 4)
            add(41, 12, "f_alt", 5, f"{m.alt} ft" if m.alt is not None else "-")
            add(53, 1, "f_time", 4)
            add(54, 1, "f_cprf", 6, "odd" if m.cpr_odd else "even")
            add(55, 17, "f_cprlat", 5, str(m.cpr_lat))
            add(72, 17, "f_cprlon", 6, str(m.cpr_lon))
        elif m.kind == "surfpos":
            add(38, 7, "f_mov", 5, f"{m.gs:g} kt" if m.gs is not None else "-")
            add(45, 1, "f_trks", 4)
            add(46, 7, "f_trk", 6, f"{m.track:.0f}°" if m.track is not None else "-")
            add(53, 1, "f_time", 4)
            add(54, 1, "f_cprf", 6, "odd" if m.cpr_odd else "even")
            add(55, 17, "f_cprlat", 5, str(m.cpr_lat))
            add(72, 17, "f_cprlon", 6, str(m.cpr_lon))
        elif m.kind == "velocity":
            add(38, 3, "f_st", 4)
            if m.value in (1, 2):
                add(46, 1, "f_dew", 6, "W" if raw(46, 1) else "E")
                add(47, 10, "f_vew", 5)
                add(57, 1, "f_dns", 6, "S" if raw(57, 1) else "N")
                add(58, 10, "f_vns", 5)
            else:
                add(46, 1, "f_hdgs", 6)
                add(47, 10, "f_hdg", 5, f"{m.heading:.1f}°" if m.heading is not None else "-")
                add(57, 1, "f_ast", 6, m.airspeed_type or "-")
                add(58, 10, "f_as", 5, f"{m.airspeed} kt" if m.airspeed is not None else "-")
            add(68, 1, "f_vrsrc", 4, "baro" if raw(68, 1) else "GNSS")
            add(69, 1, "f_vrsign", 6, "down" if raw(69, 1) else "up")
            add(70, 9, "f_vr", 5, f"{m.vrate} ft/min" if m.vrate is not None else "-")
        else:
            add(38, 51, "f_data", 4, "")
        add(89, 24, "f_parity", 7, f"{raw(89, 24):06X}")
    elif m.df == 11:
        add(1, 5, "f_df", 0, "11")
        add(6, 3, "f_ca", 1)
        add(9, 24, "f_icao", 2, f"{m.icao:06X}")
        add(33, 24, "f_parity", 7, f"{raw(33, 24):06X}")
    elif m.df in (4, 20, 5, 21, 0, 16):
        add(1, 5, "f_df", 0, str(m.df))
        add(6, 14, "f_flags", 1, "")
        if m.kind == "altreply":
            add(20, 13, "f_alt", 5, f"{m.alt} ft" if m.alt is not None else "-")
        else:
            add(20, 13, "f_squawk", 5, m.squawk or "-")
        if total == 112:
            add(33, 56, "f_data", 4, "")
        add(total - 23, 24, "f_ap", 7, f"{m.icao:06X}")
    return out
