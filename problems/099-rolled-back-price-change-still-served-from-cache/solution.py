"""A price change that rolled back kept being served from the cache.

The pricing API wrote the new price into the cache *inside* the database
transaction, before COMMIT. When a later step in the same transaction failed
and the transaction rolled back, the database kept the old price, but the
cache kept the new one, so checkout charged a price that never existed in the
database until the cache entry expired.

The fix registers cache work as an after-commit hook: the transaction runs it
only once COMMIT has succeeded, and throws it away on rollback. The hook
deletes the key instead of writing the value, so the next read refills the
cache from committed data.
"""
from __future__ import annotations

from typing import Callable

# A price drop larger than this is refused, so a typo cannot sell at 1%.
MAX_DISCOUNT_PERCENT = 90


class PriceRejected(ValueError):
    """A step inside the price-change transaction refused the new price."""


class FakeCache:
    """A dict-backed stand-in for Redis that counts what it serves."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def get(self, key: str) -> int | None:
        """Return the cached value, or None on a miss."""
        return self.values.get(key)

    def set(self, key: str, value: int) -> None:
        """Store a value."""
        self.values[key] = value

    def delete(self, key: str) -> None:
        """Remove a key; deleting a missing key is fine."""
        self.values.pop(key, None)


class Transaction:
    """Buffered writes plus hooks that must only run after COMMIT."""

    def __init__(self, database: "FakeDatabase") -> None:
        self.database = database
        self.pending_writes: dict[str, int] = {}
        self.after_commit_hooks: list[tuple[Callable[[str], None], str]] = []

    def write_price(self, sku: str, price_cents: int) -> None:
        """Stage a price; other readers do not see it until commit."""
        self.pending_writes[sku] = price_cents

    def on_commit(self, hook: Callable[[str], None], key: str) -> None:
        """Run ``hook(key)`` only if this transaction commits."""
        self.after_commit_hooks.append((hook, key))

    def commit(self) -> None:
        """Make the writes visible, then run the after-commit hooks."""
        self.database.committed_prices.update(self.pending_writes)
        self.pending_writes = {}
        # Hooks run strictly after the data is durable and visible, so a
        # reader that refills the cache can only see the new price.
        hooks = self.after_commit_hooks
        self.after_commit_hooks = []
        for hook, key in hooks:
            hook(key)

    def rollback(self) -> None:
        """Discard writes and hooks: nothing outside may learn about them."""
        self.pending_writes = {}
        self.after_commit_hooks = []


class FakeDatabase:
    """Committed prices in integer cents, plus transactions over them."""

    def __init__(self, prices: dict[str, int]) -> None:
        self.committed_prices = dict(prices)
        self.reads = 0

    def begin(self) -> Transaction:
        """Start a transaction."""
        return Transaction(self)

    def read_price(self, sku: str) -> int:
        """Read the committed price (what any other connection would see)."""
        self.reads += 1
        return self.committed_prices[sku]


def check_discount_guard(old_cents: int, new_cents: int) -> None:
    """The later step that can fail: refuse drops bigger than the guard."""
    # Integer arithmetic: no float rounding right at the boundary.
    if new_cents * 100 < old_cents * (100 - MAX_DISCOUNT_PERCENT):
        raise PriceRejected(
            f"new price {new_cents} is more than "
            f"{MAX_DISCOUNT_PERCENT}% below {old_cents}")


def get_price(database: FakeDatabase, cache: FakeCache, sku: str) -> int:
    """Cache-aside read used by product pages and checkout."""
    cached = cache.get(sku)
    if cached is not None:
        return cached
    price = database.read_price(sku)
    cache.set(sku, price)
    return price


def original_update_price(database: FakeDatabase, cache: FakeCache,
                          sku: str, new_cents: int) -> None:
    """Original handler: writes the cache before the transaction commits."""
    transaction = database.begin()
    try:
        old_cents = database.read_price(sku)
        transaction.write_price(sku, new_cents)
        # BUG: the cache now shows a value the database has not committed.
        cache.set(sku, new_cents)
        check_discount_guard(old_cents, new_cents)
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise


def update_price(database: FakeDatabase, cache: FakeCache,
                 sku: str, new_cents: int) -> None:
    """Fixed handler: cache invalidation is deferred until after COMMIT."""
    transaction = database.begin()
    try:
        old_cents = database.read_price(sku)
        transaction.write_price(sku, new_cents)
        # Delete rather than set: the next reader loads the committed value,
        # so two racing updates cannot leave the older one in the cache.
        transaction.on_commit(cache.delete, sku)
        check_discount_guard(old_cents, new_cents)
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise
