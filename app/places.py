"""Airports, towns and rivers drawn on the map, with names in three languages.

Airport positions: OurAirports (public domain), https://ourairports.com/data/
Town positions: rounded town-centre coordinates.
Rivers and land: Natural Earth (public domain), see tools/make_map_data.py.
No political borders are drawn anywhere in the app.
Military air stations are deliberately not listed.
"""

from __future__ import annotations

import json

from .i18n import T
from .resources import resource

# The area covered by data/land_region.json (lon min, lat min, lon max, lat max)
REGION_BOX = (78.0, 15.0, 102.0, 33.0)

# Station presets: latitude °N, longitude °E, height of the ground in metres.
PRESETS = {
    "dibrugarh": (27.4728, 94.9120, 108),
    "tinsukia": (27.4886, 95.3558, 120),
    "jorhat": (26.7509, 94.2037, 116),
    "tezpur": (26.6528, 92.7926, 80),
    "guwahati": (26.1445, 91.7362, 55),
    "silchar": (24.8333, 92.7789, 22),
    "shillong": (25.5788, 91.8933, 1525),
    "itanagar": (27.0844, 93.6053, 320),
    # Big cities elsewhere in India, for students and teachers outside the Northeast.
    "delhi": (28.6139, 77.2090, 216),
    "kolkata": (22.5726, 88.3639, 9),
    "mumbai": (19.0760, 72.8777, 14),
    "chennai": (13.0827, 80.2707, 6),
    "bengaluru": (12.9716, 77.5946, 920),
    "hyderabad": (17.3850, 78.4867, 542),
}

# (ICAO or local code, IATA code, lat, lon, elevation ft, size, English, Assamese, Hindi)
_AIRPORTS = [
    ("VEMN", "DIB", 27.4839, 95.0169, 362, "medium", "Dibrugarh (Mohanbari)", "ডিব্ৰুগড় (মোহনবাৰী)", "डिब्रूगढ़ (मोहनबाड़ी)"),
    ("VEGT", "GAU", 26.1067, 91.5852, 162, "large", "Guwahati (Lokpriya Gopinath Bordoloi)",
     "গুৱাহাটী (লোকপ্ৰিয় গোপীনাথ বৰদলৈ)", "गुवाहाटी (लोकप्रिय गोपीनाथ बोरदोलोई)"),
    ("VEJT", "JRH", 26.7305, 94.1754, 311, "medium", "Jorhat (Rowriah)", "যোৰহাট (ৰাউৰীয়া)", "जोरहाट (रोवरिया)"),
    ("VETZ", "TEZ", 26.7091, 92.7847, 240, "medium", "Tezpur (Salonibari)", "তেজপুৰ (চলনীবাৰী)", "तेजपुर (सलोनीबाड़ी)"),
    ("VEKU", "IXS", 24.9129, 92.9787, 352, "medium", "Silchar (Kumbhirgram)", "শিলচৰ (কুম্ভীৰগ্ৰাম)", "सिलचर (कुंभीरग्राम)"),
    ("VELR", "IXI", 27.2957, 94.0973, 330, "medium", "Lilabari (North Lakhimpur)", "লীলাবাৰী (উত্তৰ লখিমপুৰ)",
     "लीलाबाड़ी (उत्तर लखीमपुर)"),
    ("VERU", "RUP", 26.1419, 89.9079, 131, "small", "Rupsi (Dhubri)", "ৰূপসী (ধুবুৰী)", "रूपसी (धुबरी)"),
    ("HGI", "HGI", 26.9668, 93.6388, 328, "medium", "Itanagar (Donyi Polo, Hollongi)", "ইটানগৰ (দনি প'লো, হলংগী)",
     "ईटानगर (दोनी पोलो, होलोंगी)"),
    ("VEIM", "IMF", 24.7600, 93.8967, 2540, "large", "Imphal", "ইম্ফল", "इंफाल"),
    ("VEAT", "IXA", 23.8870, 91.2404, 46, "medium", "Agartala", "আগৰতলা", "अगरतला"),
    ("VEBI", "SHL", 25.7036, 91.9787, 2910, "medium", "Shillong (Umroi)", "শ্বিলং (উমৰয়)", "शिलांग (उमरोई)"),
    ("VEMR", "DMU", 25.8839, 93.7711, 487, "medium", "Dimapur", "ডিমাপুৰ", "दीमापुर"),
    ("VELP", "AJL", 23.8406, 92.6197, 1398, "medium", "Aizawl (Lengpui)", "আইজল (লেংপুই)", "आइजोल (लेंगपुई)"),
    ("VEPG", "IXT", 28.0648, 95.3370, 477, "small", "Pasighat", "পাছীঘাট", "पासीघाट"),
    ("VETJ", "TEI", 27.9412, 96.1344, 800, "small", "Tezu", "তেজু", "तेजू"),
    ("VEZO", "ZER", 27.5883, 93.8281, 5403, "small", "Ziro", "জিৰো", "ज़ीरो"),
    ("VEAN", "IXV", 28.1753, 94.8020, 900, "small", "Aalo (Along)", "আলো (আলং)", "आलो (आलोंग)"),
    ("VEDZ", "DEP", 27.9855, 94.2228, 750, "small", "Daporijo", "ডাপৰিজো", "डापोरिजो"),
    ("VEBD", "IXB", 26.6812, 88.3286, 412, "large", "Bagdogra (Siliguri)", "বাগডোগৰা (শিলিগুৰি)", "बागडोगरा (सिलीगुड़ी)"),
    ("PYG", "PYG", 27.2313, 88.5872, 4590, "small", "Pakyong (Sikkim)", "পাকিয়ং (ছিক্কিম)", "पाक्योंग (सिक्किम)"),
    ("VECO", "COH", 26.3305, 89.4672, 138, "small", "Cooch Behar", "কোচবিহাৰ", "कूचबिहार"),
    ("VEKR", "IXH", 24.3087, 92.0077, 79, "small", "Kailashahar", "কৈলাশহৰ", "कैलाशहर"),
    ("VECC", "CCU", 22.6540, 88.4476, 16, "large", "Kolkata", "কলকাতা", "कोलकाता"),
    ("VIDP", "DEL", 28.5556, 77.0952, 777, "large", "Delhi", "দিল্লী", "दिल्ली"),
    ("VABB", "BOM", 19.0887, 72.8679, 39, "large", "Mumbai", "মুম্বাই", "मुंबई"),
    ("VOBL", "BLR", 13.1979, 77.7063, 3000, "large", "Bengaluru", "বেংগালুৰু", "बेंगलुरु"),
    ("VOMM", "MAA", 12.9900, 80.1693, 52, "large", "Chennai", "চেন্নাই", "चेन्नई"),
    ("VOHS", "HYD", 17.2313, 78.4299, 2024, "large", "Hyderabad", "হায়দৰাবাদ", "हैदराबाद"),
    ("VEBS", "BBI", 20.2510, 85.8147, 138, "large", "Bhubaneswar", "ভুৱনেশ্বৰ", "भुवनेश्वर"),
    ("VEPT", "PAT", 25.5913, 85.0880, 170, "medium", "Patna", "পাটনা", "पटना"),
    ("VERC", "IXR", 23.3143, 85.3217, 2148, "medium", "Ranchi", "ৰাঁচী", "रांची"),
    ("VILK", "LKO", 26.7606, 80.8893, 410, "large", "Lucknow", "লক্ষ্ণৌ", "लखनऊ"),
    ("VEBN", "VNS", 25.4522, 82.8625, 266, "large", "Varanasi", "বাৰাণসী", "वाराणसी"),
    ("VAAH", "AMD", 23.0772, 72.6347, 189, "large", "Ahmedabad", "আহমেদাবাদ", "अहमदाबाद"),
    ("VGHS", "DAC", 23.8433, 90.3978, 30, "large", "Dhaka", "ঢাকা", "ढाका"),
    ("VQPR", "PBH", 27.4032, 89.4246, 7364, "large", "Paro", "পাৰো", "पारो"),
    ("VNKT", "KTM", 27.6966, 85.3591, 4390, "large", "Kathmandu", "কাঠমাণ্ডু", "काठमांडू"),
]

# (key, lat, lon, importance 1-3, English, Assamese, Hindi)
_TOWNS = [
    ("dibrugarh", 27.4728, 94.9120, 1, "Dibrugarh", "ডিব্ৰুগড়", "डिब्रूगढ़"),
    ("tinsukia", 27.4886, 95.3558, 2, "Tinsukia", "তিনিচুকীয়া", "तिनसुकिया"),
    ("duliajan", 27.3570, 95.3150, 3, "Duliajan", "দুলীয়াজান", "दुलियाजान"),
    ("digboi", 27.3933, 95.6181, 3, "Digboi", "ডিগবৈ", "डिगबोई"),
    ("naharkatia", 27.2890, 95.3420, 3, "Naharkatia", "নাহৰকটীয়া", "नाहरकटिया"),
    ("sivasagar", 26.9826, 94.6425, 2, "Sivasagar", "শিৱসাগৰ", "शिवसागर"),
    ("jorhat", 26.7509, 94.2037, 2, "Jorhat", "যোৰহাট", "जोरहाट"),
    ("golaghat", 26.5239, 93.9623, 3, "Golaghat", "গোলাঘাট", "गोलाघाट"),
    ("majuli", 26.9500, 94.1667, 3, "Majuli", "মাজুলী", "माजुली"),
    ("north_lakhimpur", 27.2360, 94.1028, 2, "North Lakhimpur", "উত্তৰ লখিমপুৰ", "उत्तर लखीमपुर"),
    ("dhemaji", 27.4833, 94.5833, 3, "Dhemaji", "ধেমাজি", "धेमाजी"),
    ("tezpur", 26.6338, 92.8000, 2, "Tezpur", "তেজপুৰ", "तेजपुर"),
    ("nagaon", 26.3464, 92.6840, 2, "Nagaon", "নগাঁও", "नगांव"),
    ("guwahati", 26.1445, 91.7362, 1, "Guwahati", "গুৱাহাটী", "गुवाहाटी"),
    ("mangaldoi", 26.4422, 92.0303, 3, "Mangaldoi", "মঙলদৈ", "मंगलदोई"),
    ("barpeta", 26.3230, 91.0057, 3, "Barpeta", "বৰপেটা", "बरपेटा"),
    ("bongaigaon", 26.4769, 90.5583, 2, "Bongaigaon", "বঙাইগাঁও", "बोंगाईगांव"),
    ("kokrajhar", 26.4012, 90.2716, 3, "Kokrajhar", "কোকৰাঝাৰ", "कोकराझार"),
    ("dhubri", 26.0207, 89.9743, 2, "Dhubri", "ধুবুৰী", "धुबरी"),
    ("goalpara", 26.1764, 90.6266, 3, "Goalpara", "গোৱালপাৰা", "गोलपारा"),
    ("diphu", 25.8434, 93.4323, 3, "Diphu", "ডিফু", "दीफू"),
    ("haflong", 25.1700, 93.0167, 3, "Haflong", "হাফলং", "हाफलोंग"),
    ("silchar", 24.8333, 92.7789, 2, "Silchar", "শিলচৰ", "सिलचर"),
    ("sribhumi", 24.8692, 92.3554, 3, "Sribhumi", "শ্ৰীভূমি", "श्रीभूमि"),
    ("hailakandi", 24.6840, 92.5610, 3, "Hailakandi", "হাইলাকান্দি", "हैलाकांदी"),
    ("itanagar", 27.0844, 93.6053, 1, "Itanagar", "ইটানগৰ", "ईटानगर"),
    ("pasighat", 28.0660, 95.3260, 3, "Pasighat", "পাছীঘাট", "पासीघाट"),
    ("tawang", 27.5861, 91.8594, 3, "Tawang", "তাৱাং", "तवांग"),
    ("shillong", 25.5788, 91.8933, 1, "Shillong", "শ্বিলং", "शिलांग"),
    ("kohima", 25.6751, 94.1086, 1, "Kohima", "কহিমা", "कोहिमा"),
    ("dimapur", 25.9063, 93.7276, 2, "Dimapur", "ডিমাপুৰ", "दीमापुर"),
    ("imphal", 24.8170, 93.9368, 1, "Imphal", "ইম্ফল", "इंफाल"),
    ("aizawl", 23.7271, 92.7176, 1, "Aizawl", "আইজল", "आइजोल"),
    ("agartala", 23.8315, 91.2868, 1, "Agartala", "আগৰতলা", "अगरतला"),
    ("gangtok", 27.3389, 88.6065, 1, "Gangtok", "গেংটক", "गंगटोक"),
    ("siliguri", 26.7271, 88.3953, 2, "Siliguri", "শিলিগুৰি", "सिलीगुड़ी"),
    ("kolkata", 22.5726, 88.3639, 1, "Kolkata", "কলকাতা", "कोलकाता"),
    ("dhaka", 23.8103, 90.4125, 1, "Dhaka", "ঢাকা", "ढाका"),
    ("thimphu", 27.4728, 89.6390, 1, "Thimphu", "থিম্পু", "थिम्पू"),
]

# Natural Earth river names -> (English, Assamese, Hindi)
RIVER_NAMES = {
    "Brahmaputra": ("Brahmaputra", "ব্ৰহ্মপুত্ৰ", "ब्रह्मपुत्र"),
    "Dihang": ("Siang", "চিয়াং", "सियांग"),
    "Luhit": ("Lohit", "লোহিত", "लोहित"),
    "Mamas": ("Manas", "মানাহ", "मानस"),
    "Tista": ("Teesta", "তিস্তা", "तीस्ता"),
    "Balak": ("Barak", "বৰাক", "बराक"),
    "Ganges": ("Ganga", "গংগা", "गंगा"),
}


class Airport:
    __slots__ = ("code", "iata", "lat", "lon", "elev_ft", "size", "names")

    def __init__(self, row) -> None:
        self.code, self.iata, self.lat, self.lon, self.elev_ft, self.size = row[:6]
        self.names = {"en": row[6], "as": row[7], "hi": row[8]}

    def name(self, lang: str | None = None) -> str:
        return self.names.get(lang or T.lang) or self.names["en"]


class Town:
    __slots__ = ("key", "lat", "lon", "rank", "names")

    def __init__(self, row) -> None:
        self.key, self.lat, self.lon, self.rank = row[:4]
        self.names = {"en": row[4], "as": row[5], "hi": row[6]}

    def name(self, lang: str | None = None) -> str:
        return self.names.get(lang or T.lang) or self.names["en"]


AIRPORTS = [Airport(r) for r in _AIRPORTS]
TOWNS = [Town(r) for r in _TOWNS]


def river_label(ne_name: str) -> str:
    names = RIVER_NAMES.get(ne_name)
    if not names:
        return ""
    return {"en": names[0], "as": names[1], "hi": names[2]}.get(T.lang, names[0])


def _load(name: str, key: str) -> list:
    try:
        with open(resource("data", name), "r", encoding="utf-8") as f:
            return json.load(f).get(key, [])
    except (OSError, ValueError):
        return []


_CACHE: dict[str, list] = {}


def land_world() -> list:
    if "world" not in _CACHE:
        _CACHE["world"] = _load("world_land_110m.json", "rings")
    return _CACHE["world"]


def land_region() -> list:
    if "region" not in _CACHE:
        _CACHE["region"] = _load("land_region.json", "rings")
    return _CACHE["region"]


def rivers() -> list:
    if "rivers" not in _CACHE:
        _CACHE["rivers"] = _load("rivers_region.json", "lines")
    return _CACHE["rivers"]
