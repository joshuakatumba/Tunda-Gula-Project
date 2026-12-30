"""
Reading what people type or say, before any model sees it.

    read("Ntunde wa ebijanjaalo byange?")
    -> Reading(intent="where_to_sell", args={"crop": "Beans"}, lang="lg", ...)

Farmers write in English, Luganda, Runyankore and Kiswahili, often mixed, often misspelt,
and speech recognition adds its own mistakes. This module:

  1. normalises: lower case, no accents, curly quotes, repeated letters ("pleeease"), known
     misspellings ("wher", "prise", "mize"), and close misspellings of our own keywords;
  2. finds the crop (local names too), the region, the number of days, and the numbers
     (number words in any of the four languages, through record_parser);
  3. picks the request (intent) by weighted keywords in the four languages.

It is plain code: the small brain routes with it when no model is needed, Claude gets it
as a hint, and the eval in evals/ scores it. Synonyms that people approved in the admin
(ViciSynonym, proposed by `manage.py vici_improve`) are added to the keywords at run time.
"""

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from django.core.cache import cache

from market_data.crops import CROP_NAMES, canonical_crop
from regions.districts import REGION_LABELS, region_of

from . import record_parser
from .insight_tools import INTENTS as INSIGHT_INTENTS, LOCAL_CROPS, REGION_WORDS

# ── the requests Vici knows, with the words that ask for them ──────────────
# (intent, tool or None, phrases). A phrase of n words counts n; the best total wins.
# "none" tools are answered without a lookup (greeting, help).

INTENTS = [
    ("greeting", None, (
        "hello", "hi", "hey", "good morning", "good afternoon", "good evening", "thank you", "thanks",
        "oli otya", "gyebale ko", "gyebale", "wasuze otya", "osiibye otya", "nkulamusizza", "webale", "mwebale",
        "agandi", "oraire ota", "osiibire ota", "webare", "mwebare",
        "habari", "hujambo", "mambo", "salama", "jambo", "asante", "shikamoo", "sasa")),
    ("help", None, (
        "how do i", "how can i", "how to", "help me", "what can you do", "teach me",
        "nkola ntya", "nnyinza ntya", "nkole ntya", "kiki kye nkola", "nyamba",
        "ninkora nta", "nkore nta", "mbaasa nta", "nyamba",
        "nifanyeje", "jinsi ya", "nawezaje", "naweza vipi", "nisaidie", "unaweza kufanya nini")),
    ("workspace_overview", "workspace_overview", (
        "how are we doing", "how is business", "overview", "summary", "how did we do", "how is the business",
        "last 30 days", "this month so far", "how are things", "report on",
        "tukola tutya", "bizinensi etambula etya", "bizinesi etambula etya", "emirimu gitambula gitya",
        "eby'okutambula", "tutambula tutya", "bizinesi eri ota", "turi kukora ota", "emirimo neegyenda ota",
        "tunaendeleaje", "hali ya biashara", "biashara inaendaje", "muhtasari", "mambo yanaendaje")),
    ("payout_summary", "payout_summary", (
        "unpaid", "not paid", "not yet paid", "owe", "owed", "we owe", "pay farmers", "payout", "payouts",
        "payments to farmers", "money we owe", "who have we not paid", "balance", "pending payment",
        "tetubasasula", "tetunnabasasula", "tebasasulwa", "abatannasasulwa", "tubanjibwa", "ebbanja lya", "sasula",
        "tetunabasasura", "tibarasasurwa", "tukababanja", "sasura",
        "hatujawalipa", "hawajalipwa", "deni", "tunadaiwa", "malipo", "kulipa wakulima", "tunawadai")),
    ("find_farmers", "find_farmers", (
        "farmers", "farmer", "how many farmers", "find farmer", "registered farmers", "who grows", "grow",
        "abalimi", "omulimi", "balimi", "abahingi", "omuhingi", "bahingi",
        "wakulima", "mkulima", "wakulima wangapi", "wanaolima")),
    ("list_purchases", "list_purchases", (
        "what did we buy", "purchases", "how much did we buy", "collections", "deliveries", "delivered",
        "bought last", "we bought", "kilos did we", "kg did we", "buying this week",
        "twagula ki", "tugulidde", "twagula", "ebyaguliddwa", "byetwagula", "tukagura ki", "tukagura", "ebi twaguzire",
        "tulinunua nini", "tulinunua", "manunuzi", "tumenunua", "tumenunua kiasi", "ununuzi")),
    ("prepare_purchase", "prepare_purchase", (
        "record a purchase", "record purchase", "record", "bought from", "buy from", "i bought", "new purchase",
        "wandiika", "wandika", "nnaguze", "naguze", "nguze", "yandika", "nguzire", "naguzire",
        "andika", "rekodi", "nimenunua", "nimenunua kutoka", "nunua kutoka", "ingiza")),
    ("prepare_farmer", "prepare_farmer", (
        "add a farmer", "add farmer", "register", "new farmer", "register farmer", "sign up a farmer",
        "wandiisa", "omulimi omupya", "yingiza omulimi", "teekamu omulimi",
        "handiika omuhingi", "omuhingi omuhyaka", "yandiika omuhingi",
        "sajili", "sajili mkulima", "mkulima mpya", "andikisha", "ongeza mkulima")),
    ("get_batch", "get_batch", (
        "batch", "trace", "lot number", "where is batch",
        "ekibinja", "kibinja", "ekitereke", "kundi", "fuatilia", "ufuatiliaji")),
    ("list_shipments", "list_shipments", (
        "shipment", "shipments", "truck", "trucks", "lorry", "in transit", "delayed", "late delivery", "transport",
        "dispatch", "on the road",
        "emmotoka", "loole", "ebyatikkiddwa", "entambula", "ebirikutwarwa", "motoka",
        "lori", "mzigo", "usafirishaji", "usafiri", "imechelewa", "zimechelewa", "malori")),
    ("list_procurement_orders", "list_procurement_orders", (
        "buying target", "buying targets", "procurement", "target", "targets", "how much left to buy",
        "ekigendererwa", "ebigendererwa", "ekigyendererwa",
        "lengo", "malengo", "malengo ya kununua", "lengo la kununua")),
    ("input_credit", "input_credit", (
        "input credit", "inputs on credit", "on credit", "seeds on credit", "inputs given", "loan", "loans",
        "ebyokulima ku bbanja", "ku bbanja", "bbanja", "ebigimusa ku bbanja", "aha ibanja", "ibanja",
        "mkopo", "pembejeo", "pembejeo kwa mkopo", "deni la pembejeo")),
    ("list_projects", "list_projects", (
        "project", "projects", "programme", "programmes", "program", "training", "donor",
        "pulojekiti", "omushinga", "emishinga", "okutendekebwa",
        "mradi", "miradi", "mafunzo", "wafadhili")),
    ("my_stock", "my_stock", (
        "stock", "in stock", "out of stock", "sold out", "how much do we have", "what do we have", "store",
        "inventory", "our products", "products", "listings", "left in store",
        "sitoowa", "mu sitoowa", "tulina ki", "ebyamaguzi", "ebisigaddeyo", "ebituli nabyo", "stoo",
        "ebitwine", "ebiri omu stoo", "tuine ki",
        "bidhaa", "akiba", "ghala", "tuna nini", "zimeisha", "bidhaa zetu", "stoki")),
    ("quote_requests", "quote_requests", (
        "quote request", "quote requests", "quotation", "quotations", "quote", "quotes", "price request",
        "asked for a price", "request for quotation", "rfq",
        "okusaba ebbeeyi", "abasaba ebbeeyi", "kwotesheni", "okusaba omuhendo",
        "nukuu", "ombi la bei", "maombi ya bei", "wanaouliza bei", "kwotesheni")),
    ("market_orders", "market_orders", (
        "orders", "order", "new orders", "who ordered", "orders to deliver", "marketplace orders",
        "oda", "ebiragiro", "abaagala okugula", "aba oda",
        "maagizo", "agizo", "oda mpya", "oda zetu")),
    ("open_page", "open_page", (
        "open", "take me to", "go to", "show me the page", "open the page", "navigate",
        "ggulawo", "nzigulira", "ntwala", "genda ku", "nkingurira", "ntwara",
        "fungua", "nipeleke", "peleka", "nionyeshe ukurasa")),
]
INSIGHT = {name: words for name, words in INSIGHT_INTENTS}
EXTRA_INSIGHT = {
    "where_to_sell": ("sell where", "best market", "which market", "where to take", "who pays more", "best price where",
                      "ntunda wa", "ntwala wa", "akatale", "katale", "soko gani", "soko bora", "niuze kwa nani"),
    "price_pattern": ("which season", "best season", "when will prices", "when do prices", "season",
                      "ddi lwe", "sizoni", "omwaka gwonna", "msimu", "wakati gani"),
    "price_trends": ("price", "prices", "price of", "market price", "how much is", "how much does", "cost now",
                     "ebbeeyi", "beeyi", "omuhendo", "bei", "bei ya", "bei gani", "bei sasa", "ssente meka"),
    "price_forecast": ("will cost", "future price", "coming month", "after a month", "ennaku ezijja", "mbele"),
    "buyers_waiting": ("buyers", "buyer", "someone to buy", "market for", "wanunuzi wa", "abaguzi ba", "abagura"),
}
for _name, _tool in (("where_to_sell", 1), ("price_pattern", 1), ("price_trends", 1), ("price_forecast", 1),
                     ("buyers_waiting", 1)):
    INTENTS.append((_name, _name, tuple(INSIGHT[_name]) + EXTRA_INSIGHT[_name]))

# Two words anywhere in the message that together ask for a request ("where ... sell"), worth 2.
PAIRS = {
    "where_to_sell": [("where", "sell"), ("wapi", "uza"), ("wa", "tunda"), ("nkahi", "guris")],
    "price_pattern": [("when", "sell"), ("lini", "uza"), ("ddi", "tunda"), ("ryari", "guris")],
    "price_forecast": [("next", "month"), ("mwezi", "ujao"), ("omwezi", "ogujja"), ("okwezi", "kwija")],
    "payout_summary": [("not", "paid"), ("owe", "farmers"), ("tetu", "sasul"), ("hatuja", "lipa")],
}

TOOL_OF = {name: tool for name, tool, _ in INTENTS}
CROP_INTENTS = {"where_to_sell", "price_pattern", "price_trends", "price_forecast", "buyers_waiting", "find_farmers",
                "list_purchases", "prepare_purchase"}

# Pages for open_page, by the words people use for them.
PAGE_WORDS = [
    ("scm/payouts", ("payouts", "payout", "payments", "pay", "malipo", "okusasula", "okusasura")),
    ("scm/farmers", ("farmers", "farmer", "abalimi", "abahingi", "wakulima")),
    ("scm/collections", ("purchases", "collections", "buying", "manunuzi")),
    ("scm/centres", ("centres", "centers", "centre", "center", "collection centres", "vituo")),
    ("scm/procurement", ("targets", "procurement", "malengo")),
    ("scm/input-credit", ("input credit", "credit", "mkopo", "bbanja")),
    ("scm/inputs", ("inputs", "pembejeo")),
    ("trace/shipments", ("shipments", "trucks", "lorries", "transport", "usafirishaji")),
    ("trace/batches", ("batches", "batch", "trace")),
    ("marketplace/quotations", ("quotations", "quotes", "quote requests", "nukuu")),
    ("marketplace/orders", ("orders", "oda", "maagizo")),
    ("marketplace/products", ("products", "stock", "listings", "bidhaa")),
    ("marketplace/insights", ("insights", "where to sell", "prices", "price")),
    ("marketplace/requests", ("buyer requests", "requests")),
    ("messages", ("messages", "chats", "obubaka", "ujumbe")),
    ("reports", ("reports", "report", "lipoota", "ripoti")),
    ("projects", ("projects", "mradi", "miradi")),
    ("settings/team", ("team", "members", "staff")),
    ("settings/billing", ("billing", "plan", "subscription")),
    ("dashboard", ("dashboard", "home")),
]

# Misspellings and speech-recognition slips seen in farmers' messages, to the word meant.
MISSPELT = {
    "wher": "where", "whre": "where", "wear": "where", "sel": "sell", "sale": "sell", "seling": "selling",
    "prise": "price", "pric": "price", "prize": "price", "prices": "prices", "priz": "price", "bei": "bei",
    "mize": "maize", "maiz": "maize", "maze": "maize", "mayze": "maize", "beens": "beans", "bean": "beans",
    "cofee": "coffee", "coffe": "coffee", "kofi": "coffee", "tomatoe": "tomatoes", "tomato": "tomatoes",
    "casava": "cassava", "cassva": "cassava", "groundnut": "groundnuts", "g-nuts": "groundnuts", "gnuts": "groundnuts",
    "payd": "paid", "pais": "paid", "unpayed": "unpaid", "payed": "paid", "farmars": "farmers", "fermers": "farmers",
    "farmer's": "farmers", "shipmnt": "shipment", "shipmets": "shipments", "shippment": "shipment", "lorrys": "lorries",
    "quatation": "quotation", "quotaion": "quotation", "qoute": "quote", "qoutes": "quotes", "oders": "orders",
    "odrs": "orders", "stok": "stock", "stoks": "stock", "purchse": "purchase", "purches": "purchases",
    "buyed": "bought", "boght": "bought", "kgs": "kg", "kilos": "kg", "kilo": "kg", "kilogram": "kg", "kilograms": "kg",
    "shud": "should", "shd": "should", "cn": "can", "tmrw": "tomorrow", "wk": "week", "mnth": "month", "plz": "please", "pls": "please", "u": "you", "r": "are",
    "wat": "what", "wht": "what", "hw": "how", "hellow": "hello", "helo": "hello", "hallo": "hello",
    "ebijanjalo": "ebijanjaalo", "bijanjaalo": "ebijanjaalo", "bijanjalo": "ebijanjaalo", "kasoli": "kasooli",
    "emwanyi": "emmwanyi", "mwanyi": "emmwanyi", "mmwanyi": "emmwanyi", "nyaanya": "ennyaanya", "nnyaanya": "ennyaanya",
    "tetubasasudde": "tetubasasula", "sasudde": "sasula", "nauza": "nauza", "niuze": "niuze", "maharagwe": "maharage",
}

# Words that tell the language apart. Mixed messages count for each.
LANG_MARKS = {
    "lg": {"nze", "ffe", "nnyinza", "otya", "wa", "ddi", "ki", "tutya", "ntya", "ebbeeyi", "abalimi", "omulimi",
           "ssente", "webale", "gyebale", "nkola", "kasooli", "ebijanjaalo", "emmwanyi", "byange", "wange", "ku",
           "ne", "era", "naye", "tetubasasula", "twagula", "kiki", "bwe", "nga", "mu"},
    "nyn": {"ningurisa", "nkahi", "ryari", "omuhendo", "abahingi", "omuhingi", "agandi", "webare", "ota", "nta",
            "ninkora", "okwezi", "ebihimba", "ebicooli", "omwani", "nimwo", "ninyenda", "nkaba", "tukagura", "turi"},
    "sw": {"niuze", "wapi", "lini", "bei", "wakulima", "mkulima", "habari", "asante", "nini", "gani", "kwa", "ya",
           "na", "ni", "maharage", "mahindi", "kahawa", "hatujawalipa", "tunaendeleaje", "je", "nataka", "ninaweza"},
}

DAYS = [
    (1, r"\b(?:today|leero|lero|leo|erizooba)\b"),
    (2, r"\b(?:yesterday|jjo|eggulo|jana|nyekiro)\b"),
    (7, r"\b(?:this week|last week|past week|7 days|seven days|wiiki|wiki|sabbiiti|sabiiti|esabiiti)\b"),
    (30, r"\b(?:this month|last month|past month|30 days|mwezi huu|mwezi uliopita|omwezi guno|omwezi oguwedde|okwezi oku)\b"),
    (365, r"\b(?:this year|last year|mwaka huu|omwaka guno)\b"),
]


@dataclass
class Reading:
    text: str
    normal: str
    lang: str = "en"
    intent: str | None = None
    tool: str | None = None
    args: dict = field(default_factory=dict)
    score: float = 0.0
    runner_up: str | None = None
    crop: str | None = None
    region: str | None = None
    numbers: list = field(default_factory=list)

    @property
    def confident(self):
        return self.intent is not None and self.score >= 1

    def hint(self):
        """One line for Claude: what the code read in the last message. Empty when it read nothing."""
        bits = []
        if self.normal != " ".join(self.text.lower().split()):
            bits.append(f"normalised: \"{self.normal}\"")
        if self.crop:
            bits.append(f"crop: {self.crop}")
        if self.region:
            bits.append(f"region: {REGION_LABELS.get(self.region, self.region)}")
        if self.numbers:
            bits.append("numbers: " + ", ".join(str(n) for n in self.numbers[:5]))
        if self.intent and self.tool:
            bits.append(f"likely request: {self.tool}")
        return "; ".join(bits)


# ── normalising ────────────────────────────────────────────────────────────

def _plain(text):
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    return s


def _vocabulary():
    words = set(MISSPELT.values()) | set(LOCAL_CROPS) | {w.lower() for w in CROP_NAMES} | set(REGION_WORDS)
    for _, _, phrases in INTENTS:
        for p in phrases:
            words.update(p.split())
    for _, phrases in PAGE_WORDS:
        for p in phrases:
            words.update(p.split())
    return {w for w in words if w.isalpha() and len(w) >= 4}


VOCAB = sorted(_vocabulary())
_VOCAB_SET = set(VOCAB)


def _fix(word):
    if word in MISSPELT:
        return MISSPELT[word]
    if len(word) < 5 or word in _VOCAB_SET or not word.isalpha():
        return word
    close = difflib.get_close_matches(word, VOCAB, n=1, cutoff=0.84)
    if not close or close[0][:-1] == word[:-1]:
        return word  # in Luganda and Runyankore the last vowel changes the meaning: abalimi, abalima
    return close[0]


def normalise(text):
    s = _plain(text)
    s = re.sub(r"([a-z])\1{2,}", r"\1\1", s)          # pleeeease -> pleease
    s = re.sub(r"(\d),(?=\d{3}\b)", r"\1", s)            # 100,000 -> 100000
    s = re.sub(r"(\d)\s*(kgs?|kilos?|kilograms?)\b", r"\1 kg", s)                  # 50kg -> 50 kg
    s = re.sub(r"\b(?:kgs?|kilos?|kilograms?|kilo)\s+(\d+)\b", r"\1 kg", s)          # kilo 40 -> 40 kg
    s = re.sub(r"\b([a-z]{1,3})'(?=[a-z])", r"\1 ", s)                               # b'emmwanyi -> b emmwanyi
    s = re.sub(r"[^\w'\- ]+", " ", s)
    return " ".join(_fix(w) for w in s.split())


# ── finding things ─────────────────────────────────────────────────────────

def _has(s, phrase):
    return re.search(rf"(?<![\w']){re.escape(phrase)}(?![\w'])", s) is not None


def find_crop(s):
    padded = f" {s} "
    for word, crop in sorted(LOCAL_CROPS.items(), key=lambda kv: -len(kv[0])):
        if f" {word} " in padded:
            return crop
    for word, crop in record_parser.PRODUCTS.items():
        if f" {word} " in padded and canonical_crop(crop):
            return canonical_crop(crop)
    for w in s.split():
        crop = canonical_crop(w)
        if crop:
            return crop
    return None


def find_region(s):
    for word, region in REGION_WORDS.items():
        if _has(s, word):
            return region
    for w in s.split():
        if len(w) >= 4 and w not in _VOCAB_SET:
            r = region_of(w)
            if r:
                return r
    return None


def find_days(s):
    for days, pattern in DAYS:
        if re.search(pattern, s):
            return days
    m = re.search(r"\b(?:last|past)\s+(\d{1,3})\s+days?\b", s)
    return int(m.group(1)) if m else None


def find_numbers(text):
    try:
        return [n for n, *_ in record_parser.numbers(record_parser.normalize(text))]
    except Exception:  # a sentence the number reader cannot follow still has a meaning
        return [int(n) for n in re.findall(r"\d+", text)]


def find_page(s):
    for page, words in PAGE_WORDS:
        if any(_has(s, w) for w in words):
            return page
    return None


def find_batch(text):
    m = re.search(r"\b(TG-?[A-Z0-9]{3,})\b", text or "", re.I)
    return m.group(1).upper() if m else None


def guess_lang(s):
    words = set(s.split())
    counts = {lang: len(words & marks) for lang, marks in LANG_MARKS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] >= 1 and counts[best] >= len(words) * 0.15 else "en"


# ── learned synonyms (approved by a person in the admin) ───────────────────

def learned():
    """{intent: (phrase, ...)} from ViciSynonym rows a person approved. Cached for a minute."""
    rows = cache.get("vici:synonyms")
    if rows is None:
        try:
            from .models import ViciSynonym

            rows = list(ViciSynonym.objects.filter(status=ViciSynonym.Status.APPROVED).values_list("intent", "phrase"))
        except Exception:  # no database (eval files, a migration not yet run): keywords alone still work
            rows = []
        cache.set("vici:synonyms", rows, 60)
    out = {}
    for intent, phrase in rows:
        out.setdefault(intent, []).append(phrase.lower())
    return out


# ── reading ────────────────────────────────────────────────────────────────

def _scores(s, extra):
    scores = {}
    for name, _, phrases in INTENTS:
        total = 0.0
        for p in list(phrases) + extra.get(name, []):
            if _has(s, p):
                total = max(total, 0) + len(p.split())
        if total:
            scores[name] = total
    return scores


def read(text, allowed=None):
    """What the message asks for. `allowed` limits the tools (the person's role)."""
    s = normalise(text)
    r = Reading(text=text or "", normal=s, lang=guess_lang(s))
    r.crop, r.region, r.numbers = find_crop(s), find_region(s), find_numbers(s)
    scores = _scores(s, learned())

    # Context the words alone miss.
    words = s.split()
    for name, pairs in PAIRS.items():
        if any(any(a == w or (len(a) > 3 and w.startswith(a)) for w in words) and any(b in w for w in words)
               for a, b in pairs):
            scores[name] = scores.get(name, 0) + 2
    if "workspace_overview" in scores and len(scores) > 1:
        scores["workspace_overview"] -= 1  # "how are our projects doing" is about projects, not everything
    if r.crop and scores:
        for name in CROP_INTENTS & scores.keys():
            scores[name] += 0.5
    if find_batch(text):
        scores["get_batch"] = scores.get("get_batch", 0) + 3
    has_weight = any(_has(s, u) for u in ("kg", "bags", "bag", "ensawo", "gunia"))
    if "prepare_purchase" in scores and not (r.numbers and has_weight) and not _has(s, "record"):
        scores["prepare_purchase"] -= 1.5  # "we bought" without a weight is a question about purchases
    if "open_page" in scores and not find_page(s):
        scores.pop("open_page")
    if "open_page" in scores:
        scores["open_page"] += 1  # "open payouts" is a page, not a question about payouts
    if "greeting" in scores and len(scores) > 1:
        scores["greeting"] -= 1.5  # "hello, where should I sell" is a question
    if "help" in scores and len(scores) > 1:
        scores["help"] -= 0.5
        if not r.numbers:  # "how do I record a purchase?" asks how, it does not give one
            for name in ("prepare_purchase", "prepare_farmer"):
                if name in scores:
                    scores[name] -= 3

    if allowed is not None:
        scores = {n: v for n, v in scores.items() if TOOL_OF[n] is None or TOOL_OF[n] in allowed}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] <= 0:
        return r
    order = [n for n, *_ in INTENTS]
    best = max((n for n, v in ranked if v == ranked[0][1]), key=lambda n: -order.index(n) if n in order else 0)
    r.intent, r.score, r.tool = best, ranked[0][1], TOOL_OF[best]
    r.runner_up = next((n for n, _ in ranked if n != best), None)
    r.args = _args(r, s, text)
    return r


def _args(r, s, text):
    args = {}
    name = r.intent
    if name in CROP_INTENTS and r.crop:
        args["crop"] = r.crop
    if name in ("price_pattern", "price_trends", "price_forecast") and r.region:
        args["region"] = r.region
    if name == "list_purchases":
        days = find_days(s)
        if days:
            args["days"] = days
        if any(_has(s, w) for w in ("unpaid", "not paid", "tetubasasula", "hatujawalipa")):
            args["payout_status"] = "pending"
    if name == "get_batch":
        code = find_batch(text)
        if code:
            args["batch_code"] = code
    if name == "open_page":
        args["page"] = find_page(s)
    if name == "find_farmers":
        args.pop("crop", None)
        if r.crop and re.search(r"grow|\w*lim[ae]\b|\w*hing[ae]\b|wanaolima", s):
            args["crop"] = r.crop
    if name == "prepare_purchase":
        args.update(_purchase(s, r.numbers))
    return args


def _purchase(s, numbers):
    """Weight and price from "35 kg ... at 4200" and the farmer after "from". Only what was said."""
    out = {}
    m = re.search(r"\b(\d+)\s*kg\b", s)
    if m:
        out["weight_kg"] = int(m.group(1))
    m = re.search(r"\b(?:at|@|ku|kwa|for|price)\s+(\d+)\b", s)
    if m and int(m.group(1)) != out.get("weight_kg"):
        out["price_per_kg"] = int(m.group(1))
    m = re.search(r"\b(?:from|okuva ewa|ewa|kwa|kutoka kwa|kutoka)\s+([a-z][a-z'-]+(?:\s+[a-z][a-z'-]+)?)", s)
    if m:
        name = [w for w in m.group(1).split() if w not in ("at", "for", "ku", "kwa", "na", "and", "the")]
        if name and not canonical_crop(name[0]):
            out["farmer"] = " ".join(name).title()
    return out


def route(text, allowed):
    """(tool, args) the code can run without a model, or None. Greetings and help give ("none", {})."""
    r = read(text, allowed)
    if not r.confident:
        return None, r
    if r.tool is None:
        return ("none", {}), r
    if r.tool == "get_batch" and "batch_code" not in r.args:
        return None, r
    if r.tool.startswith("prepare_"):
        return None, r  # names and numbers are for the model to read, then checked against what was said
    return (r.tool, r.args), r
