"""
Free public food prices for Uganda, turned into RegionalPrice rows.

Sources (all free, no key):
  wfp        WFP VAM food prices on HDX, CSV. The main source: measured prices, monthly.
             https://data.humdata.org/dataset/wfp-food-prices-for-uganda
  worldbank  World Bank Real-Time Food Prices on HDX, CSV. Modelled ("close") prices, so every
             row is marked as an estimate.
             https://data.humdata.org/dataset/uganda-real-time-prices
  fewsnet    FEWS NET Data Warehouse, JSON API.  https://fdw.fews.net/api/marketpricefacts/
  fao        FAO GIEWS FPMA tool, JSON API.      https://fpma.fao.org/giews/v4/global/price_module/api/v1/

Each adapter yields plain dicts; save_rows() writes them. An adapter that cannot reach its
source raises SourceUnavailable, and the command reports it and goes on with the others, so
the import works offline (it then imports nothing and says so). A source URL can be changed
without a code change by setting PRICE_SOURCE_<NAME>_URL in the environment.
"""

import csv
import io
import os
import statistics
from datetime import date, timedelta

from regions.districts import canonical_district, region_of

from .crops import DEFAULT_UNIT, canonical_crop, norm_unit

TIMEOUT = 30
USER_AGENT = "TundaGula-price-importer/1.0"

URLS = {
    "wfp": "https://data.humdata.org/dataset/883929b1-521e-4834-97f5-0ccc2df75b89/resource/"
           "e082d683-cad5-4dcd-bf54-db76ae254d33/download/wfp_food_prices_uga.csv",
    "worldbank": "https://data.humdata.org/dataset/9fab0a16-4026-49fe-8731-b6503379bc28/resource/"
                 "f571d255-2edb-4977-8c41-8de32cf24778/download/real-time-food-prices-for-uganda.csv",
    "fewsnet": "https://fdw.fews.net/api/marketpricefacts/",
    "fao": "https://fpma.fao.org/giews/v4/global/price_module/api/v1/",
}

# The markets in the WFP / World Bank / FEWS NET / FAO data, and the district each is in.
# Refugee settlements are placed in the district that hosts them. A market not listed here
# falls back to the district the source gives, then to the market's own name.
MARKET_DISTRICT = {
    "owino": "Kampala", "kampala": "Kampala", "kalerwe": "Kampala", "nakasero": "Kampala",
    "kisenyi": "Kampala", "nakawa": "Kampala", "national average": "", "market average": "",
    "wakiso": "Wakiso", "mukono": "Mukono", "masaka": "Masaka", "kiboga": "Kiboga", "mubende": "Mubende",
    "gulu": "Gulu", "lira": "Lira", "arua": "Arua", "kitgum": "Kitgum", "abim": "Abim", "makaratin": "Abim",
    "kotido": "Kotido", "kaabong": "Kaabong", "karenga": "Karenga", "moroto": "Moroto", "napak": "Napak",
    "nabilatuk": "Nabilatuk", "namalu": "Nakapiripirit", "karita": "Amudat", "amudat": "Amudat",
    "mbale": "Mbale", "soroti": "Soroti", "tororo": "Tororo", "busia": "Busia", "iganga": "Iganga",
    "jinja": "Jinja", "kapchorwa": "Kapchorwa", "kamuli": "Kamuli",
    "masindi": "Masindi", "kabale": "Kabale", "mbarara": "Mbarara", "hoima": "Hoima", "kasese": "Kasese",
    "fort portal": "Kabarole", "kabarole": "Kabarole",
    "adjumani": "Adjumani", "bidibidi": "Yumbe", "imvepi": "Terego", "kiryandongo": "Kiryandongo",
    "kyaka ii": "Kyegegwa", "kyaka": "Kyegegwa", "kyangwali": "Kikuube", "lobule": "Koboko",
    "nakivale": "Isingiro", "oruchinga": "Isingiro", "palabek": "Lamwo", "palorinya": "Obongi",
    "rhino camp": "Madi-Okollo", "rwamwanja": "Kamwenge",
}


class SourceUnavailable(Exception):
    """The source could not be reached or read. The import skips it."""


def market_key(market):
    m = str(market or "").lower().split("(")[0]
    return " ".join(m.replace(",", " ").split())


def place_of(market, *hints):
    """(district, region) of a market: the built-in map first, then the source's own admin
    names, then the market name. ("", None) when none of them is a known district."""
    key = market_key(market)
    if key in MARKET_DISTRICT:
        d = MARKET_DISTRICT[key]
        return (d, region_of(d)) if d else ("", None)
    for name in (*hints, market):
        d = canonical_district(name)
        if d:
            return d, region_of(d)
    return "", None


def _url(name):
    return os.environ.get(f"PRICE_SOURCE_{name.upper()}_URL", "").strip() or URLS[name]


def _get(url, params=None):
    import requests

    try:
        r = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        # Only the exception type and host: never echo query strings or headers
        raise SourceUnavailable(f"{type(e).__name__} reaching {url.split('/')[2]}") from None


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def _row(crop, unit, price, market, district, region, day, source, estimate):
    return {"crop": crop, "unit": unit, "price": int(round(price)), "market": market[:120],
            "district": district, "region": region, "date": day, "source": source, "is_estimate": estimate}


def _csv_text(text_or_path, name):
    if text_or_path:
        with open(text_or_path, encoding="utf-8-sig") as f:
            return f.read()
    return _get(_url(name)).content.decode("utf-8-sig")


# ── WFP / HDX ─────────────────────────────────────────────────────────

def fetch_wfp(since, path=None):
    """WFP food prices (HDX CSV). Retail prices in UGX only; the second line is HXL tags."""
    for r in csv.DictReader(io.StringIO(_csv_text(path, "wfp"))):
        if (r.get("date") or "").startswith("#"):
            continue
        try:
            day = date.fromisoformat(r["date"][:10])
        except (KeyError, ValueError):
            continue
        crop = canonical_crop(r.get("commodity"))
        price = _num(r.get("price"))
        if day < since or not crop or not price or r.get("currency") != "UGX":
            continue
        if (r.get("pricetype") or "").lower() != "retail":
            continue
        district, region = place_of(r.get("market"), r.get("admin1"), r.get("admin2"))
        if not region:
            continue
        flag = (r.get("priceflag") or "actual").lower()
        yield _row(crop, norm_unit(r.get("unit")), price, r.get("market", ""), district, region, day,
                   "wfp", flag != "actual")


# ── World Bank Real-Time Food Prices (HDX CSV, wide) ──────────────────

def fetch_worldbank(since, path=None):
    """One row per market and month; a column per food. We read the modelled close price
    (c_<food>), so every price from this source is an estimate."""
    for r in csv.DictReader(io.StringIO(_csv_text(path, "worldbank"))):
        try:
            day = date.fromisoformat((r.get("DATES") or "")[:10])
        except ValueError:
            continue
        if day < since or r.get("currency") != "UGX":
            continue
        district, region = place_of(r.get("mkt_name"), r.get("adm2_name"), r.get("adm1_name"))
        if not region:
            continue
        for col, val in r.items():
            if not col or not col.startswith("c_") or col.endswith("_fao"):
                continue
            crop = canonical_crop(col[2:].replace("_", " "))
            price = _num(val)
            if crop and price:
                yield _row(crop, "kg", price, r.get("mkt_name", ""), district, region, day, "worldbank", True)


# ── FEWS NET Data Warehouse (JSON) ────────────────────────────────────

def fetch_fewsnet(since, path=None, max_pages=40):
    url, params = _url("fewsnet"), {"country_code": "UG", "format": "json", "page_size": 500,
                                    "start_date": since.isoformat()}
    pages = 0
    while url and pages < max_pages:
        try:
            data = _get(url, params).json()
        except ValueError:
            raise SourceUnavailable("FEWS NET did not answer with JSON") from None
        params, pages = None, pages + 1  # the "next" link carries its own query
        results = data.get("results", []) if isinstance(data, dict) else data
        for r in results:
            price = _num(r.get("value"))
            crop = canonical_crop(r.get("product") or r.get("cpcv2_description"))
            if not price or not crop or r.get("currency") != "UGX":
                continue
            if (r.get("price_type") or "").lower() != "retail":
                continue
            try:
                day = date.fromisoformat((r.get("period_date") or "")[:10])
            except ValueError:
                continue
            if day < since:
                continue
            district, region = place_of(r.get("market"), r.get("admin_2"))
            if region:
                yield _row(crop, norm_unit(r.get("unit")), price, r.get("market", ""), district, region, day,
                           "fewsnet", (r.get("status") or "").lower() not in ("", "collected", "published"))
        url = data.get("next") if isinstance(data, dict) else None


# ── FAO GIEWS FPMA (JSON) ─────────────────────────────────────────────

def fetch_fao(since, path=None):
    base = _url("fao").rstrip("/") + "/"
    try:
        series = _get(base + "FpmaSerieDomestic/", {"iso3_country_code": "UGA"}).json()
    except ValueError:
        raise SourceUnavailable("FAO FPMA did not answer with JSON") from None
    series = series.get("results", []) if isinstance(series, dict) else series
    for s in series:
        if s.get("iso3_country_code") != "UGA" or s.get("currency") != "UGX":
            continue
        crop = canonical_crop(s.get("commodity_name"))
        if not crop or (s.get("price_type") or "").upper() != "RETAIL":
            continue
        unit = (s.get("measure_unit_label") or "").lower()
        per_kg = 1000 if unit == "tonne" else 100 if unit == "100 kg" else 1 if unit == "kg" else None
        if per_kg is None:
            continue
        district, region = place_of(s.get("market_name"), s.get("admin_unit"))
        if not region:
            continue
        try:
            points = _get(f"{base}FpmaSeriePrice/{s['uuid']}/").json().get("datapoints", [])
        except (ValueError, AttributeError, KeyError):
            continue
        for p in points:
            price = _num(p.get("price_value"))
            try:
                day = date.fromisoformat((p.get("date") or "")[:10])
            except ValueError:
                continue
            if price and day >= since:
                yield _row(crop, "kg", price / per_kg, s.get("market_name", ""), district, region, day, "fao", False)


ADAPTERS = {"wfp": fetch_wfp, "worldbank": fetch_worldbank, "fewsnet": fetch_fewsnet, "fao": fetch_fao}


def save_rows(rows):
    """Write rows, one per crop, unit, region, market, source and day (re-running an import
    updates instead of duplicating). Returns (created, updated)."""
    from .models import RegionalPrice

    created = updated = 0
    for r in rows:
        key = {k: r[k] for k in ("crop", "unit", "region", "market", "source", "date")}
        _, made = RegionalPrice.objects.update_or_create(
            **key, defaults={"price": max(1, r["price"]), "district": r.get("district", ""),
                             "is_estimate": r.get("is_estimate", False)})
        created, updated = created + made, updated + (not made)
    if created or updated:
        from .regional import prices_changed
        prices_changed()
    return created, updated


# ── Our own price sheets (CSV) ────────────────────────────────────────

SHEET_COLUMNS = "crop, price, unit, district or region, market, date (YYYY-MM-DD), estimate (yes/no)"


def parse_sheet(text):
    """Rows from a TundaGula price sheet. Returns (rows, errors): errors are plain-language
    messages with the line number, and a bad line never stops the good ones."""
    from regions.districts import parse_region

    rows, errors = [], []
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], ["The file is empty."]
    fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    if "crop" not in fields or "price" not in fields:
        return [], [f"The first line must name the columns: {SHEET_COLUMNS}."]

    def col(r, name):
        return (r.get(fields.get(name, ""), "") or "").strip()

    for n, r in enumerate(reader, start=2):
        crop = canonical_crop(col(r, "crop")) or col(r, "crop").strip().capitalize()
        price = _num(col(r, "price").replace(",", ""))
        if not crop or not price:
            errors.append(f"Line {n}: needs a crop and a price above 0.")
            continue
        district = canonical_district(col(r, "district")) or ""
        region = region_of(district) if district else None
        if not region:
            try:
                region = parse_region(col(r, "region"))
            except ValueError:
                region = None
        if not region:
            errors.append(f"Line {n}: give a known district or a region (central, eastern, northern, western).")
            continue
        raw_day = col(r, "date")
        try:
            day = date.fromisoformat(raw_day) if raw_day else date.today()
        except ValueError:
            errors.append(f"Line {n}: the date must look like 2026-12-30.")
            continue
        if day > date.today() + timedelta(days=1):
            errors.append(f"Line {n}: the date is in the future.")
            continue
        unit = norm_unit(col(r, "unit")) if col(r, "unit") else DEFAULT_UNIT.get(crop, "kg")
        est = col(r, "estimate").lower() in ("yes", "y", "true", "1", "estimate")
        rows.append(_row(crop, unit, price, col(r, "market") or district, district, region, day, "sheet", est))
    return rows, errors


# ── Prices from sales on the platform ─────────────────────────────────

def record_platform_sale(quotation):
    """After a quote is accepted: the day's platform price for its crop and region becomes the
    median unit price of the quotes accepted in the last 24 hours for that crop and region."""
    from trade.models import Quotation

    from .models import RegionalPrice

    crop = canonical_crop(quotation.product_name)
    region, district = _quote_place(quotation)
    if not crop or not region:
        return None
    from django.utils import timezone

    unit = norm_unit(quotation.unit)
    day = timezone.localdate()
    same = Quotation.objects.filter(status=Quotation.Status.ACCEPTED, order__created_at__gte=timezone.now() - timedelta(days=1)).select_related(
        "listing", "seller")
    prices = [q.unit_price for q in same if canonical_crop(q.product_name) == crop and norm_unit(q.unit) == unit
              and _quote_place(q)[0] == region] or [quotation.unit_price]
    row, _ = RegionalPrice.objects.update_or_create(
        crop=crop, unit=unit, region=region, market="", source=RegionalPrice.Source.PLATFORM, date=day,
        defaults={"price": int(statistics.median(prices)), "district": "", "is_estimate": False})
    from .regional import prices_changed
    prices_changed()
    return row


def _quote_place(q):
    """(region, district) of a sale: where the listing is, else where the seller is."""
    for d in (getattr(q.listing, "district", "") if q.listing_id else "", getattr(q.seller, "district", "")):
        r = region_of(d)
        if r:
            return r, canonical_district(d)
    return None, ""
