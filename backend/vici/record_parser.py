"""
Turn one spoken sentence into a farm record, with plain rules and no paid model.

    parse("Twakozeyo emitwalo kkumi", today=date(2026, 12, 30))
    -> {"kind": "sale", "amount": 100000, "quantity": None, "product": "", "date": "2026-12-30", ...}

It reads Luganda, English and Kiswahili, digits, and the most common Runyankore number words. It picks out:
  kind      sale, expense, harvest, loss or stock (stock added, without saying it was a harvest);
            None when it cannot tell
  amount    money in UGX
  quantity  how many (bags, kg, cows...)
  product   in English, matched to one of the person's products when it can
  date      today, yesterday or the day before (default today). A day still to come ("kesho",
            "enkya", "tomorrow") is never a record: it is flagged "future" and the card asks for the day.

Nothing here touches the database: give it the person's products as (id, name, unit) and it
returns a plain dict, so every rule can be tested with a sentence and a date.

Numbers
  English is prefix: "fifty million" = 50 × 1,000,000.
  Luganda and Kiswahili are postfix: the big word comes first and the count after it.
  "emitwalo kkumi" = 10 × 10,000 = 100,000. "obukadde bubiri n'emitwalo ttaano" = 2,050,000.
  "elfu hamsini" = 50,000. "ishirini na tano" = 25. A part added with "na/ne/mu" must be smaller
  than the part before it, so "obukadde ttaano n'emitwalo ebiri" is 5,020,000, not (5 + 20,000) million.
"""

import re
from datetime import date as Date, timedelta

# ── number words ───────────────────────────────────────────────────────────

# Luganda and Kiswahili words that are a number on their own.
ATOMS = {}
for value, words in {
    1: "emu omu limu kimu kamu gumu lumu wumu kumu bumu moja emwe",
    2: "bbiri biri abiri ebiri bibiri babiri abbiri ebbiri mbiri bubiri tubiri zibiri mbili ibiri wawili",
    3: "ssatu satu asatu esatu bisatu basatu nsatu busatu tusatu tatu ishatu watatu",
    4: "nnya ennya ena bina nne wanne",
    5: "ttaano taano ataano etaano bitaano bataano butaano tutaano tano itaano watano",
    6: "mukaaga mukaga sita",
    7: "musanvu saba mushanju",
    8: "munaana munana nane",
    9: "mwenda tisa",
    10: "kkumi kumi ekkumi ikumi",
    20: "ishirini",
    30: "thelathini",
    40: "arobaini",
    50: "hamsini",
    60: "nkaaga enkaaga sitini",
    70: "nsanvu ensanvu sabini",
    80: "kinaana ekinaana themanini",
    90: "kyenda ekyenda tisini",
    100: "kikumi ekikumi",
    600: "lukaaga olukaaga",
    700: "lusanvu olusanvu",
    800: "lunaana olunaana",
    900: "lwenda olwenda",
    1000: "lukumi olukumi rukumi orukumi",
    6000: "kakaaga akakaaga",
    7000: "kasanvu akasanvu",
    8000: "kanaana akanaana",
    9000: "kenda akenda",
}.items():
    for w in words.split():
        ATOMS[w] = value

# Luganda and Kiswahili "big words": the count comes after them. With no count they mean one.
POSTFIX = {}
for value, words in {
    10: "amakumi makumi",
    100: "ebikumi bikumi mia",
    1000: "enkumi nkumi elfu",
    10_000: "omutwalo mutwalo emitwalo mitwalo omutwaro mutwaro emitwaro mitwaro",
    100_000: "akasiriivu kasiriivu obusiriivu busiriivu laki",
    1_000_000: "akakadde kakadde obukadde bukadde milioni",
    1_000_000_000: "akawumbi kawumbi obuwumbi buwumbi bilioni",
}.items():
    for w in words.split():
        POSTFIX[w] = value

# English: the count comes before.
EN_SMALL = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
EN_SMALL.update({"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                 "eighty": 80, "ninety": 90})
EN_SCALE = {"hundred": 100, "thousand": 1000, "k": 1000, "million": 1_000_000, "millions": 1_000_000,
            "m": 1_000_000, "mil": 1_000_000, "billion": 1_000_000_000, "bn": 1_000_000_000}
AND = {"na", "ne", "mu", "and", "n"}

# ── words that say what kind of record ─────────────────────────────────────

KINDS = {
    "loss": [r"lost", r"loss", r"spoil\w*", r"rott\w*", r"died", r"dead", r"stolen", r"damaged", r"wasted",
             r"\w*fudde", r"\w*fiir\w*", r"\w*vunz\w*", r"\w*vund\w*", r"\w*bbib\w*", r"\w*bbidd\w*", r"\w*onoon\w*",
             r"hasara", r"\w*potea", r"(?:ime|zime|ime|ku)?oza", r"\w*ibiwa", r"\w*kufa", r"\w*kafa", r"\w*zaafa"],
    "harvest": [r"harvest\w*", r"picked", r"\w*kungul\w*", r"\w*kungudd\w*", r"\w*makungula",
                r"\w*vuna", r"\w*vuno", r"\w*sharur\w*"],
    "expense": [r"bought", r"buy\w*", r"spent", r"spend\w*", r"cost\w*", r"expense\w*", r"hired",
                r"\w*gula", r"\w*guze", r"\w*gura", r"\w*gulidde", r"\w*guzire", r"\w*sasud\w*", r"\w*sasula", r"\w*saasaany\w*",
                r"\w*nunua", r"\w*nunuliwa", r"gharama", r"matumizi", r"\w*lipa", r"\w*lipia"],
    "sale": [r"sold", r"sell\w*", r"sale\w*", r"income",
             r"(?!matunda$)\w*tunda", r"\w*tunze\w*", r"\w*tundidd\w*", r"\w*kozeyo",
             r"(?:tume|nime|nili|tuli|wali|ame|ali|ku|tu)?uza", r"\w*meuzwa", r"uzwa", r"mauzo", r"\w*lipwa", r"\w*guza",
             r"\w*gurisa\w*", r"\w*gurisize", r"\w*guriise"],
    # Stock added without saying how it came: "add 50 kg to stock", "twongedde", "nimeongeza", "nkongyera".
    "stock": [r"add", r"added", r"adding", r"restock\w*", r"recorded", r"\w*ongedde", r"\w*yongera", r"\w*ongera",
              r"\w*ongeza", r"\w*ongyer\w*"],
    # Weak words for money in: they count only when nothing stronger was said ("10 kg got spoiled" is a loss).
    "sale_weak": [r"earn\w*", r"made", r"received", r"got", r"\w*funye", r"\w*funa", r"\w*funyeyo", r"\w*pata"],
}
KIND_RE = {kind: re.compile(r"^(?:" + "|".join(words) + r")$") for kind, words in KINDS.items()}
KIND_ORDER = ("loss", "harvest", "expense", "sale", "stock")
# "we paid" is a cost, "we were paid / got paid" is income.
PAID_TO_US = re.compile(r"\b(?:got|were|was|been|get) paid\b")
PAID = re.compile(r"\bpaid\b")

# ── money, units and products ──────────────────────────────────────────────

CURRENCY = {"ugx", "ushs", "shs", "sh", "shilling", "shillings", "ssente", "sente", "shilingi", "pesa", "bob",
            "money", "cash"}
UNITS = {}  # spoken unit -> the unit products use (Listing.Unit where there is one)
for unit, words in {
    "kg": "kg kgs kilo kilos kiro kilogram kilograms",
    "bag": "bag bags sack sacks ensawo nsawo gunia magunia",
    "bunch": "bunch bunches enkota nkota mkungu mikungu",
    "tray": "tray trays ebitereyi bitereyi trei",
    "head": "head heads",
    "crate": "crate crates",
    "litre": "litre litres liter liters lita",
    "tonne": "tonne tonnes ton tons tani",
    "basin": "basin basins",
    "bucket": "bucket buckets ndoobo",
    "tin": "tin tins debe",
    "piece": "piece pieces",
}.items():
    for w in words.split():
        UNITS[w] = unit
# Local words for things farmers sell, in English. Plurals and singulars both point at one name.
PRODUCTS = {}
for english, words in {
    "Cows": "cow cows cattle ente nte ng'ombe ngombe",
    "Goats": "goat goats embuzi mbuzi",
    "Sheep": "sheep endiga ndiga kondoo",
    "Pigs": "pig pigs embizzi mbizzi nguruwe",
    "Chickens": "chicken chickens hens hen enkoko nkoko kuku",
    "Eggs": "egg eggs amagi magi mayai",
    "Milk": "milk amata mata maziwa amate",
    "Maize": "maize corn kasooli kasoli mahindi",
    "Beans": "beans bean bijanjaalo ebijanjaalo bijanjalo maharage ebishyimbo bishyimbo",
    "Matooke": "matooke matoke gonja",
    "Bananas": "bananas banana ndizi",
    "Cassava": "cassava muwogo omuwogo muhogo mihogo",
    "Sweet potatoes": "lumonde lumoonde viazi",
    "Irish potatoes": "potatoes potato",
    "Coffee": "coffee emmwanyi mmwanyi kahawa",
    "Tomatoes": "tomatoes tomato ennyaanya nnyaanya nyaanya nyanya",
    "Groundnuts": "groundnuts groundnut ebinyeebwa binyeebwa karanga",
    "Onions": "onions onion obutungulu butungulu vitunguu",
    "Cabbages": "cabbages cabbage kabichi",
    "Rice": "rice omuceere muceere mchele mpunga",
    "Sorghum": "sorghum mtama",
    "Millet": "millet obulo bulo",
    "Pineapples": "pineapples pineapple nnanaasi nanasi mananasi",
    "Avocados": "avocados avocado ovakedo parachichi",
    "Soya": "soya soybeans",
    "Sugarcane": "sugarcane ebikajjo bikajjo miwa",
    "Fish": "fish ebyennyanja byennyanja samaki",
}.items():
    for w in words.split():
        PRODUCTS[w] = english

CATEGORIES = {
    "seeds": r"seed\w*|ensigo|nsigo|ensiigo|mbegu",
    "fertilizer": r"fertili[sz]\w*|manure|ebigimusa|bigimusa|nnakavundira|mbolea|samadi",
    "labor": r"labou?r\w*|workers?|wages?|abakozi|bakozi|abapakasi|bapakasi|wafanyakazi|vibarua|kibarua",
    "transport": r"transport\w*|boda|lorry|lorries|truck|fare|entambula|ntambula|usafiri|nauli",
}
CATEGORY_RE = {name: re.compile(r"^(?:" + words + r")$") for name, words in CATEGORIES.items()}

DAYS_AGO = [
    (2, re.compile(r"\b(?:day before yesterday|jjuuzi|juuzi|juzi)\b")),
    (1, re.compile(r"\b(?:yesterday|jjo|ggulo|eggulo|jana|nyekiro)\b")),
    (0, re.compile(r"\b(?:today|leero|lero|leo|erizooba)\b")),
]
# A day still to come. A record is what happened, so these are never saved as said.
FUTURE = re.compile(r"\b(?:tomorrow|next week|will|going to|kesho|enkya|nkya|nja|tuja|nditunda|ndikungula|"
                    r"nita\w+|tuta\w+|nyenkya)\b")

KIND_LABEL = {"sale": "Sale", "expense": "Expense", "harvest": "Harvest", "loss": "Loss", "stock": "Stock in"}
QUANTITY_KINDS = ("harvest", "loss", "stock")


# ── reading the words ──────────────────────────────────────────────────────

def normalize(text):
    s = (text or "").lower().replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    s = s.replace("ng'ombe", "ngombe")
    s = re.sub(r"/=", " ugx ", s)
    s = re.sub(r"(\d),(?=\d{3}\b)", r"\1", s)          # 100,000 -> 100000
    s = re.sub(r"(\d)\s+(?=\d{3}\b)", r"\1", s)         # 100 000 -> 100000
    s = re.sub(r"\b([a-z])'", r"\1 ", s)                 # n'emitwalo -> n emitwalo
    s = re.sub(r"(\d)([a-z])", r"\1 \2", s)              # 50k -> 50 k, 20kg -> 20 kg
    s = re.sub(r"([a-z])(\d)", r"\1 \2", s)              # ugx50000 -> ugx 50000
    s = re.sub(r"[^\w.'\- ]+", " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)            # keep 2.5, drop full stops
    return s.split()


def _digit(tok):
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok) if "." in tok else int(tok)
    return None


def _postfix_term(toks, i, below):
    """One part of a Luganda/Kiswahili number: an atom, digits, or a big word with its count after it."""
    if i >= len(toks):
        return None
    tok = toks[i]
    if tok in POSTFIX:
        scale = POSTFIX[tok]
        if scale >= below:
            return None
        count = _postfix_expr(toks, i + 1, scale)
        if count is None:
            return scale, i + 1
        return scale * count[0], count[1]
    value = ATOMS.get(tok)
    if value is None:
        value = _digit(tok)
    if value is None or value >= below or value == 0:
        return None
    return value, i + 1


def _postfix_expr(toks, i, below=float("inf")):
    first = _postfix_term(toks, i, below)
    if first is None:
        return None
    total, j = first
    last = total
    while j < len(toks):
        k = j + 1 if toks[j] in AND else j
        nxt = _postfix_term(toks, k, last)
        if nxt is None or nxt[0] >= last:
            break
        total += nxt[0]
        last, j = nxt
    return total, j


def _english(toks, i):
    """Digits and English words: "fifty million", "2.5 m", "one hundred and twenty thousand"."""
    total, current, j, seen = 0, 0, i, False
    while j < len(toks):
        tok, nxt = toks[j], toks[j + 1] if j + 1 < len(toks) else ""
        d = _digit(tok)
        if d is not None:
            if current:  # "20 50000" is two numbers
                break
            current = d
        elif tok in EN_SMALL:
            current += EN_SMALL[tok]
        elif tok in EN_SCALE and seen:
            if EN_SCALE[tok] == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * EN_SCALE[tok]
                current = 0
        elif tok == "a" and not seen and nxt in EN_SCALE and nxt not in ("k", "m"):
            current, seen, j = 1, True, j + 1
            continue
        elif tok == "and" and seen and (nxt in EN_SMALL or nxt in EN_SCALE):
            j += 1
            continue
        else:
            break
        seen = True
        j += 1
    if not seen:
        return None
    value = total + current
    # Code-switching: "50 obukadde", "20 emitwalo".
    if j < len(toks) and POSTFIX.get(toks[j], 0) >= 1000:
        value, j = value * POSTFIX[toks[j]], j + 1
    return value, j


def _starts_number(toks, i):
    tok = toks[i]
    if tok in POSTFIX or tok in ATOMS:
        return "postfix"
    if _digit(tok) is not None or tok in EN_SMALL:
        return "english"
    if tok == "a" and i + 1 < len(toks) and toks[i + 1] in EN_SCALE and toks[i + 1] not in ("k", "m"):
        return "english"
    return None


def _is_big(words):
    return any(POSTFIX.get(t, 0) >= 1000 or ATOMS.get(t, 0) >= 1000 or EN_SCALE.get(t, 0) >= 1000 for t in words)


def numbers(toks):
    """Every number in the sentence: [(value, start, end, said_with_a_big_word)]."""
    out, i = [], 0
    while i < len(toks):
        how = _starts_number(toks, i)
        found = None
        if how == "postfix":
            found = _postfix_expr(toks, i)
        elif how == "english":
            found = _english(toks, i)
        if found and found[0] > 0:
            out.append((int(round(found[0])), i, found[1], _is_big(toks[i:found[1]])))
            i = found[1]
        else:
            i += 1
    return out


# ── the parts of a record ──────────────────────────────────────────────────

def find_kind(toks, text):
    """The first word that says what happened decides. "We got paid" is income; "we paid" is a cost."""
    if PAID_TO_US.search(text):
        return "sale"
    for tok in toks:
        for kind in KIND_ORDER:
            if KIND_RE[kind].match(tok):
                return kind
    if PAID.search(text):
        return "expense"
    return "sale" if any(KIND_RE["sale_weak"].match(tok) for tok in toks) else None


def find_date(text, today):
    for days, pattern in DAYS_AGO:
        if pattern.search(text):
            return today - timedelta(days=days)
    return today


def _stem(word):
    """cows -> cow, tomatoes -> tomato, cabbages -> cabbage, bunches -> bunch."""
    word = word.lower().strip()
    if len(word) <= 3:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "sses", "zes", "oes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


NAME_STOP = {"the", "and", "for", "with", "fresh", "grade", "dry", "dried", "new", "local", "organic", "bag", "bags",
             "kg", "of", "big", "small", "best", "good", "quality"}


def find_product(toks, products):
    """(name in English, listing id or None, listing unit, positions of the words that named it)."""
    stems = [_stem(t) for t in toks]
    matches = {}
    for pid, name, unit in products:
        words = {_stem(w) for w in re.findall(r"[a-z']+", name.lower()) if len(w) >= 3 and w not in NAME_STOP}
        words.add(_stem(name))
        for pos, tok in enumerate(toks):
            local = PRODUCTS.get(tok)
            if stems[pos] in words or (local and (_stem(local) in words or local.lower() == name.lower())):
                matches[pid] = (name, unit, pos)
                break
    if len(matches) == 1:
        pid, (name, unit, pos) = next(iter(matches.items()))
        return name, pid, unit, {pos}
    for pos, tok in enumerate(toks):
        if tok in PRODUCTS:
            return PRODUCTS[tok], None, "", {pos}
    if matches:  # several of their products fit: the person picks one on the card
        name, _, pos = min(matches.values(), key=lambda m: m[2])
        return name, None, "", {pos}
    return "", None, "", set()


def find_category(toks):
    for tok in toks:
        for name, pattern in CATEGORY_RE.items():
            if pattern.match(tok):
                return name
    return "other"


def split_numbers(toks, kind, product_positions):
    """
    Which number is money and which is a count:
      money  said with a big word (million, emitwalo, elfu) or next to a currency word (UGX, ssente, shillings)
      count  next to a unit (kg, bags, ensawo) or a product (cows, ente)
      else   after "for/at/worth" it is money; a lone number is money in a sale or cost when it is 500 or more
    """
    amount = quantity = None
    unit = ""
    rest = []
    for value, start, end, big in numbers(toks):
        before = toks[start - 1] if start > 0 else ""
        after = toks[end] if end < len(toks) else ""
        currency = before in CURRENCY or after in CURRENCY
        by_unit = before in UNITS or after in UNITS
        by_product = after in PRODUCTS or end in product_positions or (
            value < 1000 and (before in PRODUCTS or (start - 1) in product_positions))
        if currency or (big and not by_unit):
            amount = value if amount is None else amount
        elif by_unit or by_product:
            if quantity is None:
                quantity, unit = value, UNITS.get(after) or UNITS.get(before) or ""
        elif before in ("for", "at", "worth", "za", "ya", "wa", "ga", "ku", "kwa", "aha"):
            amount = value if amount is None else amount
        else:
            rest.append(value)
    for value in rest:
        if kind in ("sale", "expense") and amount is None and (value >= 500 or quantity is not None):
            amount = value
        elif quantity is None:
            quantity = value
    if kind in QUANTITY_KINDS and quantity is None and amount is not None and not any(t in CURRENCY for t in toks):
        quantity, amount = amount, None  # "nkungudde emmwanyi lukumi": a harvest is counted, not paid
    return amount, quantity, unit


def plural(unit, n):
    if not unit or n == 1 or unit in ("kg", "head"):
        return unit
    return unit + ("es" if unit.endswith(("ch", "sh", "s", "x")) else "s")


def money(n):
    return f"UGX {n:,}"


def describe(record, today):
    """The line on the confirm card, in English: "Sale: 20 cows, UGX 50,000,000, today."."""
    parts = [KIND_LABEL.get(record["kind"], "Record")]
    bits = []
    if record.get("quantity"):
        bits.append(f"{record['quantity']:,} {plural(record.get('unit'), record['quantity']) or record.get('product') or ''}".strip())
        if record.get("unit") and record.get("product"):
            bits[-1] += f" of {record['product']}"
    elif record.get("product"):
        bits.append(record["product"])
    if record.get("kind") == "expense" and record.get("category") not in (None, "", "other"):
        bits.append(record["category"])
    if record.get("amount"):
        bits.append(money(record["amount"]))
    day = Date.fromisoformat(record["date"]) if isinstance(record.get("date"), str) else record.get("date")
    if day == today:
        bits.append("today")
    elif day == today - timedelta(days=1):
        bits.append("yesterday")
    elif day:
        bits.append(day.strftime("%-d %b %Y"))
    return f"{parts[0]}: {', '.join(bits)}." if bits else f"{parts[0]}."


def needs(record):
    """What must be filled in before this record can be saved."""
    kind = record.get("kind")
    if kind is None:
        return ["kind"]
    missing = []
    if kind in ("sale", "expense") and not record.get("amount"):
        missing.append("amount")
    if record.get("future"):
        missing.append("date")
    if kind in QUANTITY_KINDS:
        if not record.get("quantity"):
            missing.append("quantity")
        if not record.get("listing"):
            missing.append("listing")
    if kind == "sale" and record.get("quantity") and not record.get("listing") and not record.get("product"):
        missing.append("product")
    return missing


def parse(text, today=None, products=()):
    """
    text: what the person said (as Sunbird wrote it down).
    products: their own products, [(id, name, unit)], so "ente" can find their "Cows" listing.
    """
    today = today or Date.today()
    toks = normalize(text)
    flat = " ".join(toks)
    kind = find_kind(toks, flat)
    product, listing, listing_unit, positions = find_product(toks, list(products))
    amount, quantity, unit = split_numbers(toks, kind, positions)
    record = {
        "kind": kind,
        "amount": amount,
        "quantity": quantity,
        "unit": listing_unit or unit,
        # They said "bags" but the product is counted in kg: the card asks them to check the number.
        "unit_differs": bool(listing_unit and unit and unit != listing_unit),
        "product": product,
        "listing": listing,
        "category": find_category(toks) if kind == "expense" else "",
        "date": find_date(flat, today).isoformat(),
        "future": bool(FUTURE.search(flat)),
    }
    record["summary"] = describe(record, today)
    record["missing"] = needs(record)
    return record


# ── is it a record at all? ─────────────────────────────────────────────────

# Words that make a message a question about records, not a record: "how much did we sell?".
QUESTION_WORDS = {"how", "what", "which", "when", "where", "why", "who", "did", "does", "show", "list", "meka", "mmeka",
                  "bimeka", "kimeka", "ki", "kiki", "ddi", "ngapi", "gani", "nini", "lini", "wapi", "je", "ota",
                  "nkahi", "ryari", "zingapi", "ngahi"}
# "Buy 500 kg at 1,200 by March" is a buying target, not something already spent.
PLANS = {"buy", "buying", "order", "target", "nunua", "gula"}
# "Bought 200 kg from Sarah": a purchase from a registered farmer (prepare_purchase), not a farm expense.
FROM_FARMER = re.compile(r"\b(?:from|okuva ewa|okuva ku|ewa|kutoka kwa|kutoka|kuruga ahari)\s+[a-z]")


def task(text, today=None, products=()):
    """
    The record a message asks to save, or None when it is not one: a question, a purchase from a
    farmer, no number. Plain rules, no model, so the card shows at once and no model is paid for.
    """
    toks = normalize(text)
    if not toks or "?" in (text or "") or any(t in QUESTION_WORDS for t in toks):
        return None
    record = parse(text, today, products)
    kind = record["kind"]
    if kind is None or not (record["amount"] or record["quantity"]):
        return None
    if kind == "expense" and (PLANS.intersection(toks) or (record["unit"] == "kg" and FROM_FARMER.search(" ".join(toks)))):
        return None
    if kind in QUANTITY_KINDS and not (record["quantity"] and (record["product"] or record["unit"])):
        return None
    if kind in ("sale", "expense") and not record["amount"] and not record["product"]:
        return None
    return record
