"""
Django settings for TundaGula backend.

Architecture: Django REST Framework API consumed by the React 18 / Vite frontend.
Database: PostgreSQL (Docker) or SQLite (local dev fallback).

All sensitive values are read from environment variables.
See .env.example for the full list.
"""

import os
import sys
from pathlib import Path
from corsheaders.defaults import default_headers

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Security — all from environment
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get(
    "SECRET_KEY",
    "django-insecure-dev-only-change-in-production-abc123xyz",
)

DEBUG = os.environ.get("DEBUG", "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
        "ALLOWED_HOSTS",
        "localhost,127.0.0.1,backend,tundagula.com,www.tundagula.com",
    ).split(",")
    if h.strip()
]
USE_X_FORWARDED_HOST = True
USE_X_FORWARDED_PORT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# ---------------------------------------------------------------------------
# Installed apps
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    # Django core
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "storages",

    # TundaGula apps
    "accounts",
    "listings",
    "orders",
    "payments",
    "disputes",
    "market_data",
    "organizations",
    "billing",
    "vici",
    "trade",
    "public_site",
    "inventory",
    "regions",
    "activity",
    "scheduler",
    "recs",
    "control",
]


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",          # CORS — must be before CommonMiddleware
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.idempotency.IdempotencyMiddleware",       # the same POST/PATCH is done once
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://localhost:3002,http://localhost:5173,https://tundagula.com,https://www.tundagula.com,http://tundagula.com,http://www.tundagula.com",
    ).split(",")
    if origin.strip()
]

CORS_ALLOW_CREDENTIALS = True
CORS_EXPOSE_HEADERS = ["Retry-After"]
# x-visitor-id: the random id of a visitor who is not signed in; idempotency-key: one per user action
CORS_ALLOW_HEADERS = (*default_headers, "x-visitor-id", "idempotency-key")

# CSRF Trusted Origins (required for POST/auth requests on custom domains)
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost:3000,http://localhost:8000,https://tundagula.com,https://www.tundagula.com,http://tundagula.com,http://www.tundagula.com",
    ).split(",")
    if origin.strip()
]


# ---------------------------------------------------------------------------
# URL & WSGI / ASGI
# ---------------------------------------------------------------------------
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ---------------------------------------------------------------------------
# Database — PostgreSQL (Docker/Production) with SQLite fallback
# ---------------------------------------------------------------------------
DB_ENGINE = os.environ.get("DB_ENGINE", "postgresql").lower()
DATABASE_URL = os.environ.get("DATABASE_URL")

if DATABASE_URL:
    import urllib.parse
    urllib.parse.uses_netloc.append("postgres")
    urllib.parse.uses_netloc.append("postgresql")
    url = urllib.parse.urlparse(DATABASE_URL)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": url.path[1:],
            "USER": url.username,
            "PASSWORD": url.password,
            "HOST": url.hostname,
            "PORT": url.port or 5432,
            "CONN_MAX_AGE": 600,
        }
    }
elif DB_ENGINE in ("postgresql", "postgres"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME") or os.environ.get("POSTGRES_DB", "tundagula"),
            "USER": os.environ.get("DB_USER") or os.environ.get("POSTGRES_USER", "tundagula"),
            "PASSWORD": os.environ.get("DB_PASSWORD") or os.environ.get("POSTGRES_PASSWORD", "tundagula_secret_password"),
            "HOST": os.environ.get("DB_HOST", "db"),
            "PORT": int(os.environ.get("DB_PORT", 5432)),
            "CONN_MAX_AGE": 600,  # 10 minutes connection pooling
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# ---------------------------------------------------------------------------
# Custom user model & authentication backends
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "accounts.authentication.EmailOrPhoneBackend",
    "django.contrib.auth.backends.ModelBackend",
]


# ---------------------------------------------------------------------------
# Password validation
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.ExpiringTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": ["config.throttles.Visitors", "config.throttles.Members"],
    # How many of our own proxies a request passes before it gets here. Addresses further back in
    # X-Forwarded-For were written by the caller. Set 2 when a CDN or load balancer sits before nginx.
    "NUM_PROXIES": int(os.environ.get("TRUSTED_PROXIES", "1")),
}

# ---------------------------------------------------------------------------
# Request limits (config/throttles.py). Change one with RATE_LIMITS="login=20/15m,visitor=900/1m".
# An address can stand for many people here: mobile networks share one between their customers.
# ---------------------------------------------------------------------------
TESTING = "test" in sys.argv[1:2]
RATE_LIMITS = {
    "visitor": "600/1m",
    "member": "300/1m",
    "login": "10/15m",
    "login-account": "60/1h",
    "login-address": "150/15m",
    "register": "40/1h",
    "google": "100/1h",
    "admin-login": "10/15m",
    "code-phone-hour": "5/1h",
    "code-phone-day": "10/1d",
    "code-address": "30/1h",
    "code-total": "3000/1d",
    "code-check": "15/15m",
    "code-check-address": "150/15m",
    "vici-chat": "20/1m",
    "vici": "60/1m",
    "vici-page": "60/1m",
    "trade": "120/1h",
    "public-form": "10/1h",
    "trace": "60/1m",
    "activity": "60/1m",
    "recs": "120/1m",
}
for _pair in filter(None, os.environ.get("RATE_LIMITS", "").split(",")):
    _name, _rate = _pair.split("=")
    RATE_LIMITS[_name.strip()] = _rate.strip()
if TESTING:
    RATE_LIMITS = {}  # the tests of the limits switch them on

# The most the whole platform may send to the AI services in a day, staff included. Protects the bill.
PLATFORM_DAILY = {
    "ai_questions": int(os.environ.get("AI_DAILY_QUESTIONS", "2000")),
    "voice": int(os.environ.get("AI_DAILY_VOICE", "10000")),
    "translate": int(os.environ.get("AI_DAILY_TRANSLATED_CHARACTERS", "3000000")),
}

# Session token lifetime — tokens older than this are rejected (default: 7 days)
from datetime import timedelta  # noqa: E402
SESSION_TOKEN_LIFETIME = timedelta(days=7)


# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Kampala"
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Static & media files
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"


# ---------------------------------------------------------------------------
# Default primary key type
# ---------------------------------------------------------------------------
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Mobile Money API keys (read from environment)
# ---------------------------------------------------------------------------
MTN_MOMO_API_KEY = os.environ.get("MTN_MOMO_API_KEY", "")
MTN_MOMO_API_SECRET = os.environ.get("MTN_MOMO_API_SECRET", "")

# Google OAuth (strictly for customer / buyer accounts)
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")

# Payment webhook secret
PAYMENT_WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SECRET", "")
AIRTEL_MONEY_API_KEY = os.environ.get("AIRTEL_MONEY_API_KEY", "")
AIRTEL_MONEY_API_SECRET = os.environ.get("AIRTEL_MONEY_API_SECRET", "")

# ---------------------------------------------------------------------------
# SMS Gateway (Africa's Talking & Twilio Programmable Messaging)
# ---------------------------------------------------------------------------
# AT_API_KEY = os.environ.get("AT_API_KEY", "")  # Disabled — using Twilio
# AT_USERNAME = os.environ.get("AT_USERNAME", "sandbox")  # Disabled — using Twilio

# ── Vici assistant ──
# Sunbird AI translates pages, hears and speaks local languages; Claude holds the
# conversation, or Sunbird does when only its key is set. Each part switches off cleanly when its key is unset.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
VICI_MODEL = os.environ.get("VICI_MODEL", "claude-opus-5-5")
# Our own translation model, on any server that speaks the OpenAI chat format.
VICI_LOCAL_URL = os.environ.get("VICI_LOCAL_URL", "")
VICI_LOCAL_MODEL = os.environ.get("VICI_LOCAL_MODEL", "")
SUNBIRD_API_KEY = os.environ.get("SUNBIRD_API_KEY", "")
SUNBIRD_API_URL = os.environ.get("SUNBIRD_API_URL", "https://api.sunbird.ai")

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER = os.environ.get("TWILIO_PHONE_NUMBER", "")

# ---------------------------------------------------------------------------
# Switches for features that are built but not offered yet (off unless set)
# ---------------------------------------------------------------------------
# Financing stays hidden until a real lender is behind it.
FINANCING_ENABLED = os.environ.get("FINANCING_ENABLED", "false").lower() in ("true", "1", "yes")
# USSD menu for basic phones (Africa's Talking callback). See docs/USSD_SETUP.md.
USSD_ENABLED = os.environ.get("USSD_ENABLED", "false").lower() in ("true", "1", "yes")
# Optional: when set, the callback URL must end in ?key=<this value>.
USSD_CALLBACK_KEY = os.environ.get("USSD_CALLBACK_KEY", "")


# ---------------------------------------------------------------------------
# Media / File Storage — Azure Blob Storage (production) or local (dev)
# ---------------------------------------------------------------------------
AZURE_ACCOUNT_NAME = os.environ.get("AZURE_ACCOUNT_NAME", "")
AZURE_ACCOUNT_KEY = os.environ.get("AZURE_ACCOUNT_KEY", "")
AZURE_CONTAINER = os.environ.get("AZURE_CONTAINER", "tundagula-media")

if AZURE_ACCOUNT_NAME and AZURE_ACCOUNT_KEY:
    # Production: store all media files in Azure Blob Storage (Django 5.1+ STORAGES)
    AZURE_CUSTOM_DOMAIN = f"{AZURE_ACCOUNT_NAME}.blob.core.windows.net"
    MEDIA_URL = f"https://{AZURE_CUSTOM_DOMAIN}/{AZURE_CONTAINER}/"
    STORAGES = {
        "default": {"BACKEND": "storages.backends.azure_storage.AzureStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024   # 10 MB
    FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024   # 10 MB
else:
    MEDIA_URL = "media/"
    MEDIA_ROOT = BASE_DIR / "media"
    DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
    FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# ---------------------------------------------------------------------------
# Caching (Redis)
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/1"),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,  # the site works without its cache, only slower
            "SOCKET_CONNECT_TIMEOUT": 1,
            "SOCKET_TIMEOUT": 2,
        }
    }
}
DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS = True
if TESTING:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# ---------------------------------------------------------------------------
# Security Headers
# ---------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
REFERRER_POLICY = "strict-origin-when-cross-origin"
if not DEBUG:
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True

