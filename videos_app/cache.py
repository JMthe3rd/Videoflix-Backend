"""Cache catalog metadata without bypassing request authentication."""

from uuid import uuid4

from django.core.cache import cache

CATALOG_VERSION_KEY = "video-catalog-version"


def invalidate_catalog():
    """Rotate keys so concurrent reads cannot restore an older catalog."""
    cache.set(CATALOG_VERSION_KEY, uuid4().hex, timeout=None)


def catalog_cache_key():
    """Return a versioned cache key shared by both Gunicorn workers."""
    version = cache.get_or_set(CATALOG_VERSION_KEY, uuid4().hex, timeout=None)
    return f"video-catalog:{version}"
