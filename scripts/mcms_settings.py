"""
Minimal Django settings for the store's scripts that use MCMS itself
(``check_packages.py`` and ``build_previews.py``). Never used to serve a site.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from mcms.installed_apps import MCMS_APPS

_WORK = Path(os.environ.get("MCMS_STORE_WORK") or tempfile.mkdtemp(prefix="mcms-theme-store-"))

SECRET_KEY = "mcms-theme-store-scripts-only"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    *MCMS_APPS,
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "mcms_urls"
SITE_ID = 1
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(_WORK / "db.sqlite3")}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
STATIC_URL = "/static/"
MCMS_FILES_STORAGE_ROOT = _WORK / "media"
MCMS_FILES_BASE_URL = "/media/mcms"
# build_previews.py gives each release its own plugin folder.
MCMS_PLUGINS_ROOT = _WORK / "plugins"
