"""Distances, directions and 'where to look in the sky' on the round Earth."""

from __future__ import annotations

import math

R_EARTH_KM = 6371.0088
FT = 0.3048           # metres in one foot
KT_KMH = 1.852        # km/h in one knot
NM_KM = 1.852         # km in one nautical mile
SOUND_M_S = 343.0     # speed of sound near the ground

# WGS-84 ellipsoid, for accurate sky angles
_A = 6378137.0
_F = 1 / 298.257223563
_E2 = _F * (2 - _F)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Direction from point 1 to point 2, degrees clockwise from north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360.0


def destination(lat: float, lon: float, bearing: float, dist_km: float) -> tuple[float, float]:
    d = dist_km / R_EARTH_KM
    b = math.radians(bearing)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


def _ecef(lat: float, lon: float, h_m: float) -> tuple[float, float, float]:
    p, lam = math.radians(lat), math.radians(lon)
    n = _A / math.sqrt(1 - _E2 * math.sin(p) ** 2)
    return ((n + h_m) * math.cos(p) * math.cos(lam),
            (n + h_m) * math.cos(p) * math.sin(lam),
            (n * (1 - _E2) + h_m) * math.sin(p))


def look_angles(lat0: float, lon0: float, h0_m: float, lat: float, lon: float, h_m: float):
    """(elevation °, azimuth °, slant distance km) of a point as seen from the station.

    Elevation 0° = on the horizon, 90° = straight overhead. The Earth's curve is
    included, which is why far-away aircraft sit low on the horizon."""
    x0, y0, z0 = _ecef(lat0, lon0, h0_m)
    x1, y1, z1 = _ecef(lat, lon, h_m)
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    p, lam = math.radians(lat0), math.radians(lon0)
    e = -math.sin(lam) * dx + math.cos(lam) * dy
    n = -math.sin(p) * math.cos(lam) * dx - math.sin(p) * math.sin(lam) * dy + math.cos(p) * dz
    u = math.cos(p) * math.cos(lam) * dx + math.cos(p) * math.sin(lam) * dy + math.sin(p) * dz
    horiz = math.hypot(e, n)
    el = math.degrees(math.atan2(u, horiz))
    az = math.degrees(math.atan2(e, n)) % 360.0
    return el, az, math.sqrt(dx * dx + dy * dy + dz * dz) / 1000.0


def radio_horizon_km(h1_m: float, h2_m: float) -> float:
    """How far two antennas can 'see' each other over the curved Earth.

    Radio waves bend a little in the air, so we use the usual 4/3 Earth radius:
    d ≈ 4.12 × (√h1 + √h2) km, heights in metres."""
    return 4.12 * (math.sqrt(max(0.0, h1_m)) + math.sqrt(max(0.0, h2_m)))


def free_space_loss_db(dist_km: float, freq_mhz: float = 1090.0) -> float:
    """How much weaker a radio signal gets over a distance in empty space."""
    if dist_km <= 0:
        return 0.0
    return 20 * math.log10(dist_km) + 20 * math.log10(freq_mhz) + 32.44


def compass_key(bearing: float) -> str:
    """'dir_N', 'dir_NE', ... for an angle (8 directions)."""
    names = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return "dir_" + names[int(((bearing % 360) + 22.5) // 45) % 8]


def fists(elevation_deg: float) -> float:
    """A fist held at arm's length covers about 10° of the sky."""
    return max(0.0, elevation_deg) / 10.0
