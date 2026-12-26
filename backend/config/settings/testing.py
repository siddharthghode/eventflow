from datetime import timedelta

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "eventflow-test-only-secret-key-not-for-use-outside-tests"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SIMPLE_JWT = {
    **SIMPLE_JWT,  # noqa: F405
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(minutes=30),
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "eventflow-tests",
    }
}
EMAIL_PROVIDER = "console"
SES_FROM_EMAIL = "no-reply@example.test"
