"""
The languages TundaGula speaks: app code → names and the ISO 639-3 code Sunbird AI uses.

Sunbird translates every one of these and understands speech in all but Runyoro.
To offer another language from Sunbird's list, add a row here and run makemigrations.
"""

LANGUAGES = {
    "en": {"name": "English", "native": "English", "iso3": "eng", "hears": True},
    "lg": {"name": "Luganda", "native": "Luganda", "iso3": "lug", "hears": True},
    "nyn": {"name": "Runyankole", "native": "Runyankore", "iso3": "nyn", "hears": True},
    "cgg": {"name": "Rukiga", "native": "Rukiga", "iso3": "cgg", "hears": True},
    "ttj": {"name": "Rutooro", "native": "Rutooro", "iso3": "ttj", "hears": True},
    "nyo": {"name": "Runyoro", "native": "Runyoro", "iso3": "nyo", "hears": False},
    "xog": {"name": "Lusoga", "native": "Lusoga", "iso3": "xog", "hears": True},
    "myx": {"name": "Lumasaba", "native": "Lumasaaba", "iso3": "myx", "hears": True},
    "ach": {"name": "Acholi", "native": "Acholi", "iso3": "ach", "hears": True},
    "teo": {"name": "Ateso", "native": "Ateso", "iso3": "teo", "hears": True},
    "lgg": {"name": "Lugbara", "native": "Lugbarati", "iso3": "lgg", "hears": True},
    "koo": {"name": "Rukonjo", "native": "Lhukonzo", "iso3": "koo", "hears": True},
    "rw": {"name": "Kinyarwanda", "native": "Ikinyarwanda", "iso3": "kin", "hears": True},
    "sw": {"name": "Swahili", "native": "Kiswahili", "iso3": "swa", "hears": True},
}

CODES = list(LANGUAGES)
NAMES = {code: row["name"] for code, row in LANGUAGES.items()}
ISO3 = {code: row["iso3"] for code, row in LANGUAGES.items()}

# Shipped with the app and written by Claude directly; every other language goes through Sunbird.
BUILT_IN = ("en", "lg", "sw")
