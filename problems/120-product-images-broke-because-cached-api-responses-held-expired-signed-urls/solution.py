"""Response caching that never serves signed URLs past their expiry.

Product images live in a private bucket and the API returns signed URLs that
are valid for 15 minutes. To cut database load, the whole product response was
put in a cache for one hour. For 45 minutes of every hour the cached response
contained URLs that had already expired, so the storage service answered 403
and the app showed broken images. This version caches only the product data and
signs the image URLs when each response is built, and it never tells clients to
cache the response for longer than its URLs stay valid.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

RESPONSE_CACHE_SECONDS = 3600
SIGNED_URL_LIFETIME_SECONDS = 900
# A client may hold a response a little before using a URL from it.
URL_SAFETY_MARGIN_SECONDS = 60
HTTP_OK = 200
HTTP_FORBIDDEN = 403


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ObjectStorage:
    """Stand-in for the bucket: issues signed URLs and checks them on download."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self._signing_key = secrets.token_bytes(32)

    def _signature(self, path: str, expires_at: int) -> str:
        message = f"{path}|{expires_at}".encode()
        return hmac.new(self._signing_key, message, hashlib.sha256).hexdigest()

    def sign(self, path: str, lifetime_seconds: int) -> str:
        """Return a URL for `path` that works until now + lifetime."""
        expires_at = int(self.clock.now) + lifetime_seconds
        return f"https://img.example/{path}?expires={expires_at}&sig={self._signature(path, expires_at)}"

    def download_status(self, url: str) -> int:
        """200 if the URL's signature is valid and it has not expired, else 403."""
        path_part, query = url.removeprefix("https://img.example/").split("?")
        params = dict(item.split("=") for item in query.split("&"))
        expires_at = int(params["expires"])
        expected = self._signature(path_part, expires_at)
        if not hmac.compare_digest(expected, params["sig"]):
            return HTTP_FORBIDDEN
        if self.clock.now >= expires_at:
            return HTTP_FORBIDDEN
        return HTTP_OK


@dataclass
class ProductDatabase:
    """Product rows with image paths (not URLs); counts reads to show cache hits."""
    image_paths: dict[str, list[str]]
    reads: int = 0

    def load(self, product_id: str) -> list[str]:
        self.reads += 1
        return list(self.image_paths[product_id])


@dataclass
class CacheEntry:
    value: object
    stored_at: float


@dataclass
class TtlCache:
    clock: FakeClock
    ttl_seconds: float
    entries: dict[str, CacheEntry] = field(default_factory=dict)

    def get(self, key: str) -> object | None:
        entry = self.entries.get(key)
        if entry is None or self.clock.now - entry.stored_at >= self.ttl_seconds:
            return None
        return entry.value

    def put(self, key: str, value: object) -> None:
        self.entries[key] = CacheEntry(value, self.clock.now)


def naive_get_product(product_id: str, database: ProductDatabase, storage: ObjectStorage,
                      cache: TtlCache) -> dict:
    """Original handler: caches the finished response, signed URLs included."""
    cached = cache.get(product_id)
    if cached is not None:
        return cached
    image_urls = [storage.sign(path, SIGNED_URL_LIFETIME_SECONDS) for path in database.load(product_id)]
    response = {"id": product_id, "images": image_urls}
    cache.put(product_id, response)
    return response


def client_cache_seconds() -> int:
    """Longest time a client may reuse a response: never longer than its URLs work."""
    url_usable_seconds = SIGNED_URL_LIFETIME_SECONDS - URL_SAFETY_MARGIN_SECONDS
    return min(RESPONSE_CACHE_SECONDS, url_usable_seconds)


def get_product(product_id: str, database: ProductDatabase, storage: ObjectStorage,
                cache: TtlCache) -> dict:
    """Fixed handler: caches the image paths and signs fresh URLs for every response."""
    image_paths = cache.get(product_id)
    if image_paths is None:
        image_paths = database.load(product_id)
        # Only data that cannot expire goes into the long-lived cache.
        cache.put(product_id, image_paths)
    image_urls = [storage.sign(path, SIGNED_URL_LIFETIME_SECONDS) for path in image_paths]
    return {
        "id": product_id,
        "images": image_urls,
        "cache_control": f"private, max-age={client_cache_seconds()}",
    }
