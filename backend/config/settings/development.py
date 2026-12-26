from django.core.exceptions import ImproperlyConfigured
from urllib.parse import urlsplit

from .base import *  # noqa: F403

DEBUG = os.getenv("DJANGO_DEBUG", "true").strip().lower() in {"1", "true", "yes"}  # noqa: F405
if not SECRET_KEY:  # noqa: F405
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in backend/.env before starting the development server.")

if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

if not REDIS_URL:  # noqa: F405
    raise ImproperlyConfigured("Set REDIS_URL in backend/.env before starting the development server.")

redis_url = urlsplit(REDIS_URL)  # noqa: F405
if redis_url.scheme not in {"redis", "rediss"} or not redis_url.hostname:
    raise ImproperlyConfigured("REDIS_URL must be a valid redis:// or rediss:// URL.")

if REDIS_SOCKET_CONNECT_TIMEOUT <= 0 or REDIS_SOCKET_TIMEOUT <= 0:  # noqa: F405
    raise ImproperlyConfigured("Redis socket timeouts must be greater than zero.")
if REDIS_MAX_CONNECTIONS < 1 or NOTIFICATION_SUMMARY_CACHE_TTL < 1:  # noqa: F405
    raise ImproperlyConfigured("Redis connection count and summary cache TTL must be positive.")
if NOTIFICATION_RATE_LIMIT < 1 or NOTIFICATION_RATE_WINDOW_SECONDS < 1:  # noqa: F405
    raise ImproperlyConfigured("Notification rate limit and window must be positive.")
