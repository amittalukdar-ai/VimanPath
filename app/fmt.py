"""Numbers with units, written the way a learner can read them."""

from __future__ import annotations

from . import geo
from .i18n import tr

_UNITS = {"mode": "metric"}


def set_units(mode: str) -> None:
    _UNITS["mode"] = mode if mode in ("metric", "aviation") else "metric"


def aviation() -> bool:
    return _UNITS["mode"] == "aviation"


def num(value: float, digits: int = 0) -> str:
    return f"{value:,.{digits}f}"


def alt(ft, both: bool = False, ground_text: bool = True) -> str:
    if ft is None:
        return "–"
    m = ft * geo.FT
    if both:
        return tr("u_alt_both", ft=num(ft), m=num(m))
    return tr("u_ft", v=num(ft)) if aviation() else tr("u_m", v=num(m))


def flight_level(ft) -> str:
    if ft is None or ft < 3000:
        return ""
    return f"FL{int(round(ft / 100.0)):03d}"


def speed(kt, both: bool = False) -> str:
    if kt is None:
        return "–"
    kmh = kt * geo.KT_KMH
    if both:
        return tr("u_speed_both", kt=num(kt), kmh=num(kmh))
    return tr("u_kt", v=num(kt)) if aviation() else tr("u_kmh", v=num(kmh))


def vrate(fpm, both: bool = False) -> str:
    if fpm is None:
        return "–"
    ms = fpm * geo.FT / 60.0
    sign = "+" if fpm > 0 else ""
    if both:
        return tr("u_vr_both", fpm=sign + num(fpm), ms=sign + num(ms, 1))
    return tr("u_fpm", v=sign + num(fpm)) if aviation() else tr("u_ms", v=sign + num(ms, 1))


def dist(km, both: bool = False) -> str:
    if km is None:
        return "–"
    if both:
        return tr("u_dist_both", km=num(km, 1), nm=num(km / geo.NM_KM, 1))
    if aviation():
        return tr("u_nm", v=num(km / geo.NM_KM, 1))
    return tr("u_km", v=num(km, 1))


def direction(bearing) -> str:
    if bearing is None:
        return "–"
    return f"{tr(geo.compass_key(bearing))} ({bearing:.0f}°)"


def degrees(value, digits: int = 0) -> str:
    if value is None:
        return "–"
    if abs(value) < 0.5 * 10 ** -digits:
        value = 0.0
    return f"{value:.{digits}f}°"


def seconds_ago(s) -> str:
    if s is None:
        return "–"
    if s < 60:
        return tr("u_s_ago", v=num(s, 0 if s >= 10 else 1))
    return tr("u_min_ago", v=num(s / 60.0, 0))


def rssi(dbfs) -> str:
    return "–" if dbfs is None else tr("u_dbfs", v=num(dbfs, 1))
