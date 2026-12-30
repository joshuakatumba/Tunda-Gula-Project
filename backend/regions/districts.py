"""
The one list of Uganda's districts and the region each one belongs to.

Source: the official list of districts (Ministry of Local Government / UBOS), 135 districts
plus Kampala Capital City, as operational from 1 July 2020 (cross-checked with the
"Districts of Uganda" table). UBOS publishes statistics "for 146 districts": that count is
these 135 districts plus Kampala plus the 10 cities (Arua, Gulu, Lira, Mbale, Jinja, Soroti,
Masaka, Mbarara, Hoima, Fort Portal), each of which lies inside a district already listed here.

The four regions are the official ones: Central, Eastern, Northern, Western. Sub-regions
(Buganda, Busoga, Teso, Acholi, Ankole...) are not used yet; they can be added later as a
second mapping beside this one without changing it.

Every other part of the code asks this module, never its own list:

    from regions.districts import region_of
    region_of("Ssembabule District")   # -> "central"
    region_of("Atlantis")              # -> None   (unknown: no region, never a guess)
"""

import re
import unicodedata

CENTRAL, EASTERN, NORTHERN, WESTERN = "central", "eastern", "northern", "western"
REGIONS = (CENTRAL, EASTERN, NORTHERN, WESTERN)
REGION_LABELS = {CENTRAL: "Central", EASTERN: "Eastern", NORTHERN: "Northern", WESTERN: "Western"}
REGION_CHOICES = [(r, REGION_LABELS[r]) for r in REGIONS]

_BY_REGION = {
    CENTRAL: [
        "Buikwe", "Bukomansimbi", "Butambala", "Buvuma", "Gomba", "Kalangala", "Kalungu", "Kampala",
        "Kasanda", "Kayunga", "Kiboga", "Kyankwanzi", "Kyotera", "Luweero", "Lwengo", "Lyantonde",
        "Masaka", "Mityana", "Mpigi", "Mubende", "Mukono", "Nakaseke", "Nakasongola", "Rakai",
        "Sembabule", "Wakiso",
    ],
    EASTERN: [
        "Amuria", "Budaka", "Bududa", "Bugiri", "Bugweri", "Bukedea", "Bukwo", "Bulambuli", "Busia",
        "Butaleja", "Butebo", "Buyende", "Iganga", "Jinja", "Kaberamaido", "Kalaki", "Kaliro", "Kamuli",
        "Kapchorwa", "Kapelebyong", "Katakwi", "Kibuku", "Kumi", "Kween", "Luuka", "Manafwa", "Mayuge",
        "Mbale", "Namayingo", "Namisindwa", "Namutumba", "Ngora", "Pallisa", "Serere", "Sironko",
        "Soroti", "Tororo",
    ],
    NORTHERN: [
        "Abim", "Adjumani", "Agago", "Alebtong", "Amolatar", "Amudat", "Amuru", "Apac", "Arua", "Dokolo",
        "Gulu", "Kaabong", "Karenga", "Kitgum", "Koboko", "Kole", "Kotido", "Kwania", "Lamwo", "Lira",
        "Madi-Okollo", "Maracha", "Moroto", "Moyo", "Nabilatuk", "Nakapiripirit", "Napak", "Nebbi",
        "Nwoya", "Obongi", "Omoro", "Otuke", "Oyam", "Pader", "Pakwach", "Terego", "Yumbe", "Zombo",
    ],
    WESTERN: [
        "Buhweju", "Buliisa", "Bundibugyo", "Bunyangabu", "Bushenyi", "Hoima", "Ibanda", "Isingiro",
        "Kabale", "Kabarole", "Kagadi", "Kakumiro", "Kamwenge", "Kanungu", "Kasese", "Kazo", "Kibaale",
        "Kikuube", "Kiruhura", "Kiryandongo", "Kisoro", "Kitagwenda", "Kyegegwa", "Kyenjojo", "Masindi",
        "Mbarara", "Mitooma", "Ntoroko", "Ntungamo", "Rubanda", "Rubirizi", "Rukiga", "Rukungiri",
        "Rwampara", "Sheema",
    ],
}

# Canonical district name -> region, in region order then alphabetical.
DISTRICTS = {d: region for region in REGIONS for d in sorted(_BY_REGION[region])}

# Other names people use for a district, beyond case, spacing, "District" and doubled
# letters (Ssembabule, Luwero, Kassanda, Kibale, Kabong... are already matched by normalize).
ALIASES = {
    "Kampala Capital City": "Kampala",
    "KCCA": "Kampala",
    "Fort Portal": "Kabarole",  # the city lies in Kabarole, Western
    "Kapelabyong": "Kapelebyong",
    "Bunyangabo": "Bunyangabu",
}

# Words dropped from the end of a name: "Gulu City", "Mbale District", "Arua Municipality".
_SUFFIXES = {"district", "city", "municipality", "town", "council", "dlg", "lg"}


def normalize(name):
    """A matching key for a district name: lower case, letters only, no trailing "District"
    or "City", doubled letters collapsed (Ssembabule -> sembabule, Luweero -> luwero).
    Idempotent: normalize(normalize(x)) == normalize(x)."""
    s = unicodedata.normalize("NFKD", str(name or "").lower())
    words = re.sub(r"[^a-z]+", " ", s).split()
    while words and words[-1] in _SUFFIXES:
        words.pop()
    key = re.sub(r"(.)\1+", r"\1", "".join(words))
    return "" if key in _SUFFIXES else key


_KEY_TO_DISTRICT = {normalize(d): d for d in DISTRICTS}
for _alias, _district in ALIASES.items():
    _KEY_TO_DISTRICT.setdefault(normalize(_alias), _district)


def canonical_district(name):
    """The official spelling of a district, or None when the name is not a known district."""
    return _KEY_TO_DISTRICT.get(normalize(name))


def region_of(district):
    """The region slug ("central", "eastern", "northern", "western") of a district name,
    or None when the district is unknown or empty. Never guesses."""
    d = canonical_district(district)
    return DISTRICTS[d] if d else None


def districts_in(region):
    """Official district names in a region, alphabetical; [] for anything that is not a region."""
    return [d for d, r in DISTRICTS.items() if r == region]


def parse_region(value):
    """A region slug from user input ("Central", " northern "), None for empty or "All".
    Raises ValueError for anything else."""
    v = str(value or "").strip().lower()
    if v in ("", "all"):
        return None
    if v not in REGIONS:
        raise ValueError(f"Unknown region {value!r}. Use one of: {', '.join(REGIONS)}.")
    return v
