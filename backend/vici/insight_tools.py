"""
Vici explains where and when to sell (Phase 3.4), from market_data.insights only.

Each tool returns the insight numbers as they are, or {"available": false, "reason": ...} in
plain words. Vici must take every number it says from these results; when there is no data
the reason says so. insight_intent() picks one of these tools from keywords in English,
Luganda, Runyankore or Kiswahili, so the small model does not have to.
"""

import re

from market_data import insights
from market_data.crops import canonical_crop
from organizations.permissions import ALL_ROLES
from regions.districts import REGION_LABELS, REGIONS, region_of

NO_PLAN = "Where and when to sell is part of the Premium plan. An owner can upgrade in Settings, Billing."


def _owner(org, role, args):
    """The organization's insights, or the plain refusal when its plan does not include them."""
    if org is None or not insights.has_access(None, org):
        return None, {"available": False, "reason": NO_PLAN}
    return insights.Owner(None, org), None


def _crop(owner, args):
    crop = insights.crop_name(args.get("crop") or "")
    if crop:
        return crop
    mine = owner.crops()
    return mine[0] if mine else None


def _region(value):
    v = (value or "").strip().lower()
    if v in REGIONS:
        return v
    return region_of(value or "")


def _no(reason):
    return {"available": False, "reason": reason}


def where_to_sell(org, role, args):
    owner, refused = _owner(org, role, args)
    if refused:
        return refused
    crop = _crop(owner, args)
    if not crop:
        return _no("Which crop? You have nothing in stock, so tell me the crop.")
    try:
        qty = int(args.get("quantity") or 0) or None
    except (TypeError, ValueError):
        qty = None
    try:
        r = insights.where_to_sell(owner, crop, qty)
    except ValueError as e:
        return _no(str(e))
    if not r["best"]:
        return _no(f"No region has a {crop} price from the last {r['fresh_days']} days, so I cannot compare.")
    return {"available": True, "crop": r["crop"], "unit": r["unit"], "quantity": r["quantity"],
            "quantity_is_your_stock": r["quantity_from_stock"], "home_region": REGION_LABELS[r["home_region"]],
            "fee_percent": r["fee_rate"],
            "best_regions": [{"rank": o["rank"], "region": o["region_name"], "price_per_unit": o["price"],
                              "price_date": o["price_date"], "money_you_keep_ugx": o["net"], "fee_ugx": o["fee"],
                              "transport_ugx": o["transport"], "lost_on_the_way": o["lost_quantity"],
                              "more_than_selling_at_home_ugx": o["more_than_home"],
                              "costs_are_estimates": o["costs_are_estimates"]} for o in r["best"]],
            "open_in_app": "marketplace/insights"}


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def price_pattern(org, role, args):
    owner, refused = _owner(org, role, args)
    if refused:
        return refused
    crop = _crop(owner, args)
    region = _region(args.get("region")) or owner.region
    if not crop or not region:
        return _no("Tell me the crop and the region.")
    s = insights.season(crop, region)
    if not s["enough_history"]:
        return _no(f"Not enough price history yet for {crop} in {REGION_LABELS[region]}: "
                   f"each month needs at least {s['min_years']} years of prices.")
    name = lambda m: MONTHS[m - 1] if m else None  # noqa: E731
    return {"available": True, "crop": s["crop"], "unit": s["unit"], "region": REGION_LABELS[region],
            "usually_highest_in": name(s["high_month"]), "usually_lowest_in": name(s["low_month"]),
            "usually_rises_in": name(s["rise_month"]), "rise_percent": s["rise_pct"],
            "months": [{"month": name(m["month"]), "usual_price": m["median"], "years_of_data": m["years"]}
                       for m in s["months"] if m["median"] is not None]}


def price_trends(org, role, args):
    owner, refused = _owner(org, role, args)
    if refused:
        return refused
    region = _region(args.get("region"))
    crop = insights.crop_name(args.get("crop") or "")
    r = insights.trends(region, [crop] if crop else None)
    if not r["trends"]:
        return _no("No crop has clearly gone up or down in the last 4 weeks, or there are not enough prices to tell.")
    return {"available": True, "compares": "last 4 weeks against the 4 weeks before",
            "trends": [{"crop": t["crop"], "region": REGION_LABELS[t["region"]], "direction": t["direction"],
                        "change_percent": t["change_pct"], "price_now": t["price_now"], "unit": t["unit"]}
                       for t in r["trends"][:10]]}


def price_forecast(org, role, args):
    owner, refused = _owner(org, role, args)
    if refused:
        return refused
    crop = _crop(owner, args)
    if not crop:
        return _no("Which crop?")
    region = _region(args.get("region"))
    rows = [f for f in insights.forecasts(crop, region)["forecasts"] if f["shown"]]
    if not rows:
        return _no(f"No forecast for {crop}: our method is not yet more accurate than last year's price, "
                   "or there is not enough history.")
    return {"available": True, "forecasts": [
        {"crop": f["crop"], "unit": f["unit"], "region": REGION_LABELS[f["region"]],
         "month": f"{MONTHS[f['month'] - 1]} {f['year']}", "about": f["forecast"], "lowest_likely": f["low"],
         "highest_likely": f["high"], "past_average_error": f["backtest"]["mae_model"],
         "last_year_guess_average_error": f["backtest"]["mae_naive"]} for f in rows]}


def buyers_waiting(org, role, args):
    owner, refused = _owner(org, role, args)
    if refused:
        return refused
    crop = insights.crop_name(args.get("crop") or "") or None
    r = insights.buyers_waiting(owner, crop)
    if not r["crops"]:
        return _no("Tell me the crop, or add your stock first.")
    if not r["groups"]:
        return _no("No buyer is asking for these crops right now.")
    return {"available": True, "groups": [
        {"crop": g["crop"], "region": REGION_LABELS.get(g["region"], "Unknown region"), "buyers": g["buyers"],
         "requests": g["request_count"], "districts": g["districts"], "quantity": g["quantity"]}
        for g in r["groups"][:8]], "open_in_app": "marketplace/requests"}


def _schema(props):
    return {"type": "object", "properties": props, "required": [], "additionalProperties": False}


CROP = {"type": "string", "description": "Crop name, e.g. beans. Leave out to use the crop with the most stock."}
REGION = {"type": "string", "enum": list(REGIONS)}

TOOLS = [
    {"name": "where_to_sell",
     "description": "The best regions to sell a crop this week, ranked by the money left after the TundaGula fee, transport and spoilage, for a quantity (default: the organization's stock). Use for 'where should I sell'.",
     "input_schema": _schema({"crop": CROP, "quantity": {"type": "integer", "description": "Amount in the crop's unit."}}),
     "roles": ALL_ROLES, "run": where_to_sell},
    {"name": "price_pattern",
     "description": "The usual price of a crop in each month in a region, from past years, and the month it usually rises. Use for 'when should I sell'.",
     "input_schema": _schema({"crop": CROP, "region": REGION}),
     "roles": ALL_ROLES, "run": price_pattern},
    {"name": "price_trends",
     "description": "Crops whose price went up or down in the last 4 weeks compared with the 4 weeks before, by region.",
     "input_schema": _schema({"crop": CROP, "region": REGION}),
     "roles": ALL_ROLES, "run": price_trends},
    {"name": "price_forecast",
     "description": "Next month's likely price of a crop with a low and high value, only where the method has been more accurate than last year's price.",
     "input_schema": _schema({"crop": CROP, "region": REGION}),
     "roles": ALL_ROLES, "run": price_forecast},
    {"name": "buyers_waiting",
     "description": "Buyers who posted open requests for the organization's crops, grouped by region. Never gives buyer contacts.",
     "input_schema": _schema({"crop": CROP}),
     "roles": ALL_ROLES, "run": buyers_waiting},
]


# ── keywords for the small brain, in English, Luganda, Runyankore and Kiswahili ─────

INTENTS = [
    ("buyers_waiting", ("buyers for", "buyer for", "any buyers", "buyers want", "buyers waiting", "who wants", "who is buying", "who will buy", "abaguzi", "omuguzi", "ani ayagala",
                        "ani agula", "wanunuzi", "mnunuzi", "nani anataka", "nani ananunua", "ningurisa ani")),
    ("price_forecast", ("next month", "forecast", "will the price", "predict", "omwezi ogujja",
                        "okwezi okurikwija", "okwezi okwija", "mwezi ujao", "utabiri", "bei itakuwa")),
    ("where_to_sell", ("where should i sell", "where to sell", "where can i sell", "where do i sell", "best place",
                       "which region", "ntunde wa", "nditunda wa", "nnyinza kutunda wa", "okutunda wa", "tunda wa",
                       "ningurisa nkahi", "ngurise nkahi", "kugurisa nkahi", "nkagurisa nkahi", "niuze wapi",
                       "kuuza wapi", "nauza wapi", "wapi kuuza", "wapi niuze")),
    ("price_pattern", ("when should i sell", "when to sell", "best month", "which month", "best time",
                       "ntunde ddi", "nditunda ddi", "okutunda ddi", "mwezi ki", "ningurisa ryari", "ngurise ryari",
                       "kugurisa ryari", "okwezi ki", "niuze lini", "kuuza lini", "nauza lini", "mwezi gani")),
    ("price_trends", ("going up", "going down", "rising", "falling", "trend", "price up", "price down",
                      "ebbeeyi erinnya", "ebbeeyi ekka", "ebbeeyi eyambuse", "beeyi neyeyongyera", "beeyi neegwa",
                      "omuhendo nigweyongyera", "bei inapanda", "bei inashuka", "mwenendo", "bei imepanda")),
]

# Crop names farmers use in Luganda (lg), Runyankore (nyn) and Kiswahili (sw).
LOCAL_CROPS = {
    "ebijanjaalo": "Beans", "ebinyebwa": "Groundnuts", "ebinyeebwa": "Groundnuts", "kasooli": "Maize",
    "muwogo": "Cassava", "lumonde": "Sweet potatoes", "ennanaansi": "Pineapples", "nnanaansi": "Pineapples", "nanaansi": "Pineapples",
    "amatooke": "Matooke", "obulo": "Millet", "omuceere": "Rice", "ennyaanya": "Tomatoes", "obutungulu": "Onions",
    "emicungwa": "Oranges", "emiyembe": "Mangoes", "ovakedo": "Avocados", "emmwanyi": "Coffee",
    "ebihimba": "Beans", "ebicooli": "Maize", "ebitookye": "Matooke", "ebinyobwa": "Groundnuts", "oburo": "Millet",
    "omugusha": "Sorghum", "enanasi": "Pineapples", "omwani": "Coffee", "ebitakuri": "Sweet potatoes",
    "enyanya": "Tomatoes", "maharage": "Beans", "mahindi": "Maize", "muhogo": "Cassava", "viazi vitamu": "Sweet potatoes",
    "nanasi": "Pineapples", "ndizi": "Matooke", "karanga": "Groundnuts", "mtama": "Sorghum", "mchele": "Rice",
    "nyanya": "Tomatoes", "vitunguu": "Onions", "machungwa": "Oranges", "maembe": "Mangoes", "parachichi": "Avocados",
    "kahawa": "Coffee", "kabichi": "Cabbage", "ulezi": "Millet",
}

REGION_WORDS = {"central": "central", "eastern": "eastern", "northern": "northern", "western": "western",
                "mu masekkati": "central", "buvanjuba": "eastern", "bukiikakkono": "northern", "bugwanjuba": "western",
                "kati kati": "central", "mashariki": "eastern", "kaskazini": "northern", "magharibi": "western"}


def find_crop(text):
    s = " " + re.sub(r"[^a-z ]+", " ", (text or "").lower()) + " "
    for word, crop in LOCAL_CROPS.items():
        if f" {word} " in s:
            return crop
    for w in s.split():
        crop = canonical_crop(w)
        if crop:
            return crop
    return None


def find_region(text):
    s = (text or "").lower()
    for word, region in REGION_WORDS.items():
        if re.search(rf"\b{word}\b", s):
            return region
    for w in re.findall(r"[a-z]+", s):
        r = region_of(w)
        if r:
            return r
    return None


def insight_intent(text, allowed=None):
    """(tool, args) when the text clearly asks one of the insight questions, else None."""
    s = " ".join((text or "").lower().split())
    for name, words in INTENTS:
        if (allowed is None or name in allowed) and any(w in s for w in words):
            args = {}
            crop = find_crop(s)
            if crop:
                args["crop"] = crop
            region = find_region(s)
            if region and name != "where_to_sell":
                args["region"] = region
            return name, args
    return None
