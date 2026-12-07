"""The safety and privacy gate. It cannot be switched off.

VimanPath is for learning about civil flying. An aircraft is shown only if
nothing suggests that it is military, government-special or privacy-protected:

1. Database flags: military, 'interesting' (government/VIP), PIA and LADD
   (owners who asked not to be shown) -> hidden.
2. Call signs of air forces (IFC = Indian Air Force, and others), Indian
   government registrations (VU-...) and serial-number call signs -> hidden.
3. Military-only aircraft types (transport and combat types) -> hidden.
4. An Indian aircraft (address 800000-83FFFF) that the database does not know
   is shown only after it sends the call sign of a known airline or a civil
   VT- registration. Without the database, every aircraft must first send a
   civil call sign.
5. Positions that were not broadcast by the aircraft itself (multilateration,
   radar re-broadcasts, non-ICAO addresses) are never used - see the sources.

Hidden aircraft are not stored, logged, counted or drawn anywhere. This is a
best-effort filter built on community data: it can miss an aircraft that the
database does not know yet.
"""

from __future__ import annotations

from .aviation import callsign_is_known_civil, callsign_is_military, is_indian_address

SHOW, WAIT, HIDE = "show", "wait", "hide"

MILITARY_TYPES = {
    "C17", "C130", "C30J", "C27J", "C5M", "A400", "IL76", "IL78", "AN12", "AN32", "AN26", "SU30", "MG29", "RFAL",
    "M2KC", "JAGR", "HAWK", "HT40", "TEJS", "F16", "F18", "F35", "EUFI", "TOR", "P8", "E3CF", "E3TF", "K35R",
    "KC10", "MI8", "MI17", "MI24", "MI26", "MI35", "H64", "H47", "CH47", "UH60", "V22",
}


def record_is_military(reg: str | None, type_code: str | None) -> bool:
    reg = (reg or "").upper()
    if reg.startswith("VU-") or reg.startswith("VU"):
        return True
    return (type_code or "").upper() in MILITARY_TYPES


class SafetyFilter:
    def __init__(self, db) -> None:
        self.db = db

    def decide(self, icao: int, callsign: str | None = None, flags: int = 0,
               reg: str | None = None, type_code: str | None = None) -> str:
        """SHOW, WAIT (not yet: need a call sign first) or HIDE."""
        if flags & 0x0F:
            return HIDE
        if self.db.flags(icao) & 0x0F:
            return HIDE
        if callsign and callsign_is_military(callsign):
            return HIDE
        if record_is_military(reg, type_code):
            return HIDE
        rec = self.db.lookup(icao) if self.db.ready else None
        if rec is not None:
            if (rec[3] or 0) & 0x0F or record_is_military(rec[0], rec[1]):
                return HIDE
            return SHOW
        if is_indian_address(icao):
            if not callsign:
                return WAIT
            return SHOW if callsign_is_known_civil(callsign) else HIDE
        if self.db.ready:
            return SHOW
        return SHOW if callsign else WAIT
