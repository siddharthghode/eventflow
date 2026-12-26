from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

DEBUG = True
if not SECRET_KEY:  # noqa: F405
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in backend/.env before starting the development server.")

if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
