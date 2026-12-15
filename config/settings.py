"""
Django settings for AniLink – Cooperative Harvest-to-Market Tracker.

These settings are for running the project on a local computer
(classroom demo). Do not use them for a public server.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Development-only key. A real deployment must use a secret value
# loaded from an environment variable instead.
SECRET_KEY = "django-insecure-anilink-local-demo-only-change-me"

DEBUG = True

ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # AniLink subsystems
    "accounts",   # login, roles (RBAC), user management
    "core",       # dashboard, audit log, shared layout
    "members",    # Subsystem 1: Member Registry
    "harvests",   # Subsystem 2: Harvest Intake
    "hauling",    # Subsystem 3: Hauling and Delivery
    "market",     # Subsystem 4: Market and Income Reports
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.current_role",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

# ---------------------------------------------------------------
# AniLink files (file handling)
# ---------------------------------------------------------------
PRICE_FILE = BASE_DIR / "data" / "prices.json"          # buying price list
PRICE_BACKUP_FILE = BASE_DIR / "data" / "prices.backup.json"
AUDIT_LOG_FILE = BASE_DIR / "logs" / "audit.log"        # one line per action
EXPORT_DIR = BASE_DIR / "exports"                       # CSV exports
MAX_IMPORT_SIZE_BYTES = 1_000_000                       # 1 MB limit for CSV uploads

# Show the demo account hint on the login page (classroom demo only).
SHOW_DEMO_ACCOUNTS = DEBUG
