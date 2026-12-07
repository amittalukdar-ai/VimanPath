"""Facts about airlines, aircraft types and call signs, used to explain what is flying.

Airline names come from the airline's three-letter ICAO code at the start of a
call sign (IGO123 = IndiGo flight 6E 123). Aircraft type facts are rounded,
typical numbers for teaching, not exact figures for every version.
"""

from __future__ import annotations

import re

# ICAO airline code -> (English, Assamese, Hindi, IATA code shown on tickets)
AIRLINES = {
    "IGO": ("IndiGo", "ইণ্ডিগো", "इंडिगो", "6E"),
    "AIC": ("Air India", "এয়াৰ ইণ্ডিয়া", "एयर इंडिया", "AI"),
    "AXB": ("Air India Express", "এয়াৰ ইণ্ডিয়া এক্সপ্ৰেছ", "एयर इंडिया एक्सप्रेस", "IX"),
    "IAD": ("AirAsia India (now Air India Express)", "এয়াৰএছিয়া ইণ্ডিয়া", "एयरएशिया इंडिया", "I5"),
    "VTI": ("Vistara (now Air India)", "ভিস্তাৰা", "विस्तारा", "UK"),
    "SEJ": ("SpiceJet", "স্পাইচজেট", "स्पाइसजेट", "SG"),
    "AKJ": ("Akasa Air", "আকাসা এয়াৰ", "अकासा एयर", "QP"),
    "LLR": ("Alliance Air", "এলায়েন্স এয়াৰ", "एलायंस एयर", "9I"),
    "SDG": ("Star Air", "ষ্টাৰ এয়াৰ", "स्टार एयर", "S5"),
    "BDA": ("Blue Dart Aviation (cargo)", "ব্লু ডাৰ্ট (মালবাহী)", "ब्लू डार्ट (कार्गो)", "BZ"),
    "QTR": ("Qatar Airways", "কাতাৰ এয়াৰৱেজ", "क़तर एयरवेज़", "QR"),
    "UAE": ("Emirates", "এমিৰেটছ", "एमिरेट्स", "EK"),
    "ETD": ("Etihad Airways", "এতিহাদ এয়াৰৱেজ", "एतिहाद एयरवेज़", "EY"),
    "SIA": ("Singapore Airlines", "ছিংগাপুৰ এয়াৰলাইনছ", "सिंगापुर एयरलाइंस", "SQ"),
    "THA": ("Thai Airways", "থাই এয়াৰৱেজ", "थाई एयरवेज़", "TG"),
    "BBC": ("Biman Bangladesh Airlines", "বিমান বাংলাদেশ", "बिमान बांग्लादेश", "BG"),
    "DRK": ("Drukair (Bhutan)", "ড্ৰুক এয়াৰ (ভূটান)", "ड्रुक एयर (भूटान)", "KB"),
    "BTN": ("Bhutan Airlines", "ভূটান এয়াৰলাইনছ", "भूटान एयरलाइंस", "B3"),
    "RNA": ("Nepal Airlines", "নেপাল এয়াৰলাইনছ", "नेपाल एयरलाइंस", "RA"),
    "ALK": ("SriLankan Airlines", "শ্ৰীলংকান এয়াৰলাইনছ", "श्रीलंकन एयरलाइंस", "UL"),
    "MAS": ("Malaysia Airlines", "মালয়েছিয়া এয়াৰলাইনছ", "मलेशिया एयरलाइंस", "MH"),
    "AXM": ("AirAsia", "এয়াৰএছিয়া", "एयरएशिया", "AK"),
    "TGW": ("Scoot", "স্কুট", "स्कूट", "TR"),
    "CPA": ("Cathay Pacific", "কেথে পেচিফিক", "कैथे पैसिफ़िक", "CX"),
    "CES": ("China Eastern", "চায়না ইষ্টাৰ্ণ", "चाइना ईस्टर्न", "MU"),
    "CSN": ("China Southern", "চায়না চাউদাৰ্ণ", "चाइना सदर्न", "CZ"),
    "CCA": ("Air China", "এয়াৰ চায়না", "एयर चाइना", "CA"),
    "THY": ("Turkish Airlines", "টাৰ্কিছ এয়াৰলাইনছ", "टर्किश एयरलाइंस", "TK"),
    "BAW": ("British Airways", "ব্ৰিটিছ এয়াৰৱেজ", "ब्रिटिश एयरवेज़", "BA"),
    "DLH": ("Lufthansa", "লুফথান্সা", "लुफ़्थांसा", "LH"),
    "AFR": ("Air France", "এয়াৰ ফ্ৰান্স", "एयर फ़्रांस", "AF"),
    "KLM": ("KLM", "কে এল এম", "केएलएम", "KL"),
    "FDB": ("flydubai", "ফ্লাইদুবাই", "फ्लाईदुबई", "FZ"),
    "ABY": ("Air Arabia", "এয়াৰ এৰাবিয়া", "एयर अरेबिया", "G9"),
    "OMA": ("Oman Air", "অ'মান এয়াৰ", "ओमान एयर", "WY"),
    "GFA": ("Gulf Air", "গাল্ফ এয়াৰ", "गल्फ़ एयर", "GF"),
    "SVA": ("Saudia", "চৌদিয়া", "सऊदिया", "SV"),
    "KAL": ("Korean Air", "কোৰিয়ান এয়াৰ", "कोरियन एयर", "KE"),
    "JAL": ("Japan Airlines", "জাপান এয়াৰলাইনছ", "जापान एयरलाइंस", "JL"),
    "ANA": ("All Nippon Airways", "অল নিপ্পন এয়াৰৱেজ", "ऑल निप्पॉन एयरवेज़", "NH"),
    "FDX": ("FedEx (cargo)", "ফেডএক্স (মালবাহী)", "फ़ेडएक्स (कार्गो)", "FX"),
    "UPS": ("UPS (cargo)", "ইউ পি এছ (মালবাহী)", "यूपीएस (कार्गो)", "5X"),
}

# ICAO type code -> (name, kind, engines, typical seats, cruise km/h)
# kind: jet, turboprop, piston, heli
TYPES = {
    "A20N": ("Airbus A320neo", "jet", 2, 186, 830),
    "A21N": ("Airbus A321neo", "jet", 2, 222, 830),
    "A320": ("Airbus A320", "jet", 2, 180, 830),
    "A321": ("Airbus A321", "jet", 2, 220, 830),
    "A319": ("Airbus A319", "jet", 2, 144, 830),
    "A332": ("Airbus A330-200", "jet", 2, 250, 870),
    "A333": ("Airbus A330-300", "jet", 2, 290, 870),
    "A339": ("Airbus A330-900neo", "jet", 2, 290, 870),
    "A359": ("Airbus A350-900", "jet", 2, 315, 900),
    "A35K": ("Airbus A350-1000", "jet", 2, 350, 900),
    "A388": ("Airbus A380", "jet", 4, 500, 900),
    "B737": ("Boeing 737-700", "jet", 2, 140, 830),
    "B738": ("Boeing 737-800", "jet", 2, 189, 830),
    "B739": ("Boeing 737-900", "jet", 2, 200, 830),
    "B38M": ("Boeing 737 MAX 8", "jet", 2, 189, 840),
    "B39M": ("Boeing 737 MAX 9", "jet", 2, 200, 840),
    "B752": ("Boeing 757-200", "jet", 2, 200, 850),
    "B763": ("Boeing 767-300", "jet", 2, 250, 850),
    "B772": ("Boeing 777-200", "jet", 2, 310, 900),
    "B77W": ("Boeing 777-300ER", "jet", 2, 350, 900),
    "B77L": ("Boeing 777-200LR / 777F", "jet", 2, 300, 900),
    "B788": ("Boeing 787-8 Dreamliner", "jet", 2, 240, 900),
    "B789": ("Boeing 787-9 Dreamliner", "jet", 2, 290, 900),
    "B78X": ("Boeing 787-10 Dreamliner", "jet", 2, 330, 900),
    "B744": ("Boeing 747-400", "jet", 4, 400, 910),
    "B748": ("Boeing 747-8", "jet", 4, 410, 910),
    "E190": ("Embraer E190", "jet", 2, 100, 820),
    "E195": ("Embraer E195", "jet", 2, 120, 820),
    "E75L": ("Embraer E175", "jet", 2, 78, 820),
    "CRJ7": ("Bombardier CRJ700", "jet", 2, 70, 830),
    "CRJ9": ("Bombardier CRJ900", "jet", 2, 86, 830),
    "AT76": ("ATR 72-600", "turboprop", 2, 72, 510),
    "AT75": ("ATR 72-500", "turboprop", 2, 70, 510),
    "AT72": ("ATR 72", "turboprop", 2, 70, 510),
    "AT46": ("ATR 42-600", "turboprop", 2, 48, 550),
    "AT45": ("ATR 42-500", "turboprop", 2, 48, 550),
    "DH8D": ("De Havilland Dash 8-400", "turboprop", 2, 78, 660),
    "DHC6": ("De Havilland Twin Otter", "turboprop", 2, 19, 300),
    "D228": ("Dornier 228", "turboprop", 2, 19, 400),
    "C208": ("Cessna 208 Caravan", "turboprop", 1, 12, 340),
    "PC12": ("Pilatus PC-12", "turboprop", 1, 9, 500),
    "B350": ("Beechcraft King Air 350", "turboprop", 2, 9, 560),
    "BE20": ("Beechcraft King Air 200", "turboprop", 2, 8, 500),
    "C172": ("Cessna 172", "piston", 1, 4, 220),
    "C152": ("Cessna 152", "piston", 1, 2, 200),
    "P28A": ("Piper Cherokee", "piston", 1, 4, 220),
    "DA40": ("Diamond DA40", "piston", 1, 4, 260),
    "DA42": ("Diamond DA42", "piston", 2, 4, 300),
    "TB20": ("Socata TB-20", "piston", 1, 4, 290),
    "EC35": ("Airbus H135 helicopter", "heli", 2, 6, 250),
    "EC45": ("Airbus H145 helicopter", "heli", 2, 9, 245),
    "AS50": ("Airbus H125 (Ecureuil) helicopter", "heli", 1, 5, 245),
    "AS65": ("Airbus AS365 Dauphin helicopter", "heli", 2, 11, 280),
    "A139": ("Leonardo AW139 helicopter", "heli", 2, 15, 290),
    "B407": ("Bell 407 helicopter", "heli", 1, 6, 245),
    "B412": ("Bell 412 helicopter", "heli", 2, 13, 230),
    "S76": ("Sikorsky S-76 helicopter", "heli", 2, 12, 280),
}

# Call-sign beginnings used by air forces and other military flying.
# Matching aircraft are never shown, whatever the database says.
MILITARY_PREFIXES = {
    "IFC",   # Indian Air Force
    "RCH", "PAT", "CNV",  # United States air mobility, army, navy
    "RRR",   # United Kingdom Royal Air Force
    "CFC",   # Canadian forces
    "ASY",   # Royal Australian Air Force
    "GAF", "CTM", "IAM", "BAF", "PLF", "SUI",  # European air forces
    "NATO",
}

_AIRLINE_CS = re.compile(r"^([A-Z]{3})(\d{1,4}[A-Z]{0,2})$")
_VT_REG_CS = re.compile(r"^VT[A-Z]{3}$")          # Indian civil registration used as call sign
_VU_CS = re.compile(r"^VU[A-Z0-9]{1,4}$")         # VU- is used by Indian government/military aircraft
_SERIAL_CS = re.compile(r"^[A-Z]\d{3,4}$")          # looks like a military serial number (K3077, Z1234)

INDIA_FIRST, INDIA_LAST = 0x800000, 0x83FFFF


def is_indian_address(icao: int) -> bool:
    return INDIA_FIRST <= icao <= INDIA_LAST


def airline_of(callsign: str | None):
    """(airline tuple, flight number text) for an airline call sign, else (None, None)."""
    if not callsign:
        return None, None
    m = _AIRLINE_CS.match(callsign)
    if not m:
        return None, None
    info = AIRLINES.get(m.group(1))
    if info is None:
        return None, None
    return info, f"{info[3]} {m.group(2)}"


def callsign_is_military(callsign: str | None) -> bool:
    if not callsign:
        return False
    cs = callsign.upper().strip()
    if any(cs.startswith(p) for p in MILITARY_PREFIXES):
        return True
    return bool(_VU_CS.match(cs) or _SERIAL_CS.match(cs))


def callsign_is_known_civil(callsign: str | None) -> bool:
    """A call sign of a known airline or an Indian civil registration (VTxxx)."""
    if not callsign:
        return False
    cs = callsign.upper().strip()
    if _VT_REG_CS.match(cs):
        return True
    m = _AIRLINE_CS.match(cs)
    return bool(m and m.group(1) in AIRLINES)


def type_info(code: str | None):
    if not code:
        return None
    return TYPES.get(code.upper())


# Emitter category from ADS-B identification messages -> translation key
CATEGORY_KEYS = {
    "A1": "cat_light", "A2": "cat_small", "A3": "cat_large", "A4": "cat_b757", "A5": "cat_heavy",
    "A6": "cat_fast", "A7": "cat_heli", "B1": "cat_glider", "B2": "cat_balloon", "B3": "cat_parachute",
    "B4": "cat_ultralight", "B6": "cat_drone", "B7": "cat_space", "C1": "cat_emergency_vehicle",
    "C2": "cat_service_vehicle", "C3": "cat_obstacle",
}

SPECIAL_SQUAWKS = {"7500": "sq_7500", "7600": "sq_7600", "7700": "sq_7700"}
