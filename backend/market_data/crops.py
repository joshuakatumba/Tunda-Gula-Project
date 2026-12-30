"""
One name for each crop, whatever the source calls it.

WFP says "Maize (white)", FEWS NET "Maize Grain (White)", the World Bank "maize", a farmer
"fresh maize from Gulu". canonical_crop() turns all of them into "Maize". Anything that is
not a crop we trade (soap, pangas, flour, charcoal) gives None and is not imported.
"""

import re

# (canonical name, words that mean it, words that mean it is something else)
_CROPS = [
    ("Maize", ("maize", "corn"), ("flour", "meal", "bran", "posho")),
    ("Beans", ("bean",), ("flour", "soy", "coffee")),
    ("Cassava", ("cassava",), ("flour", "meal", "chips", "dry", "dried")),
    ("Millet", ("millet",), ("flour",)),
    ("Sorghum", ("sorghum",), ("flour", "food aid")),
    ("Rice", ("rice",), ()),
    ("Matooke", ("matooke", "matoke", "plantain", "banana"), ("sweet banana", "ndizi")),
    ("Tomatoes", ("tomato",), ("paste",)),
    ("Onions", ("onion",), ()),
    ("Irish potatoes", ("irish potato", "potatoes", "potato"), ("sweet",)),
    ("Sweet potatoes", ("sweet potato",), ()),
    ("Cabbage", ("cabbage",), ()),
    ("Groundnuts", ("groundnut", "peanut"), ("paste", "butter")),
    ("Simsim", ("simsim", "sesame"), ()),
    ("Pineapples", ("pineapple",), ()),
    ("Avocados", ("avocado",), ()),
    ("Mangoes", ("mango",), ()),
    ("Oranges", ("orange",), ()),
    ("Coffee", ("coffee",), ("instant",)),
]

CROP_NAMES = [c[0] for c in _CROPS]

# Default selling unit per crop when a source gives none.
DEFAULT_UNIT = {"Matooke": "bunch", "Pineapples": "piece", "Cabbage": "head"}


def _clean(name):
    return " " + re.sub(r"[^a-z]+", " ", str(name or "").lower()).strip() + " "


def canonical_crop(name):
    """The one name of the crop `name` talks about, or None when it is not a crop we know."""
    s = _clean(name)
    if not s.strip():
        return None
    for crop, words, unless in _CROPS:
        if any(" " + w in s for w in words) and not any(u in s for u in unless):
            # "sweet potato" must not be read as Irish potatoes
            if crop == "Irish potatoes" and " sweet " in s:
                continue
            return crop
    return None


def norm_unit(unit):
    """kg, bunch, piece, head, litre... from what a source writes ("KG", "Kilogram", "1 KG")."""
    u = re.sub(r"[^a-z]+", "", str(unit or "").lower())
    if u in ("kg", "kgs", "kilogram", "kilograms", "1kg", "kilo"):
        return "kg"
    if u in ("l", "litre", "liter", "litres", "liters"):
        return "litre"
    if u in ("unit", "piece", "pieces", "pc", "pcs", "each"):
        return "piece"
    return u or "kg"
