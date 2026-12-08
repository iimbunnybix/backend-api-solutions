import unittest

from solution import (FakeCache, FakeDatabase, PriceRejected, get_price,
                      original_update_price, update_price)

SKU = "headphones-pro"
OLD_PRICE_CENTS = 19_900
TYPO_PRICE_CENTS = 199       # meant 19_900 -> 17_900, typed 1.99
GOOD_PRICE_CENTS = 17_900
CHECKOUTS_AFTER_FAILED_UPDATE = 200


def make_store() -> tuple[FakeDatabase, FakeCache]:
    """A database with one product whose price is already cached."""
    database = FakeDatabase({SKU: OLD_PRICE_CENTS})
    cache = FakeCache()
    get_price(database, cache, SKU)
    return database, cache


def charged_total(database: FakeDatabase, cache: FakeCache, checkouts: int) -> int:
    """Total cents charged by ``checkouts`` orders that read the price."""
    total = 0
    for _ in range(checkouts):
        total += get_price(database, cache, SKU)
    return total


class ReproduceProblem(unittest.TestCase):
    def test_rejected_update_raises(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            original_update_price(database, cache, SKU, TYPO_PRICE_CENTS)

    def test_database_keeps_old_price_after_rollback(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            original_update_price(database, cache, SKU, TYPO_PRICE_CENTS)
        self.assertEqual(database.committed_prices[SKU], OLD_PRICE_CENTS)

    def test_cache_serves_the_rolled_back_price(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            original_update_price(database, cache, SKU, TYPO_PRICE_CENTS)
        self.assertEqual(get_price(database, cache, SKU), TYPO_PRICE_CENTS)

    def test_checkouts_are_undercharged_until_the_entry_expires(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            original_update_price(database, cache, SKU, TYPO_PRICE_CENTS)
        total = charged_total(database, cache, CHECKOUTS_AFTER_FAILED_UPDATE)
        self.assertEqual(total, 39_800)
        lost = CHECKOUTS_AFTER_FAILED_UPDATE * OLD_PRICE_CENTS - total
        self.assertEqual(lost, 3_940_200)


class FixWithAfterCommitInvalidation(unittest.TestCase):
    def test_rejected_update_leaves_cache_untouched(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            update_price(database, cache, SKU, TYPO_PRICE_CENTS)
        self.assertEqual(cache.get(SKU), OLD_PRICE_CENTS)

    def test_checkouts_after_rejected_update_pay_the_real_price(self):
        database, cache = make_store()
        with self.assertRaises(PriceRejected):
            update_price(database, cache, SKU, TYPO_PRICE_CENTS)
        total = charged_total(database, cache, CHECKOUTS_AFTER_FAILED_UPDATE)
        self.assertEqual(total, CHECKOUTS_AFTER_FAILED_UPDATE * OLD_PRICE_CENTS)

    def test_committed_update_is_visible_on_next_read(self):
        database, cache = make_store()
        update_price(database, cache, SKU, GOOD_PRICE_CENTS)
        self.assertEqual(get_price(database, cache, SKU), GOOD_PRICE_CENTS)

    def test_committed_update_refills_cache_from_database_once(self):
        database, cache = make_store()
        update_price(database, cache, SKU, GOOD_PRICE_CENTS)
        reads_before = database.reads
        charged_total(database, cache, 10)
        self.assertEqual(database.reads - reads_before, 1)

    def test_cache_is_not_touched_before_commit(self):
        database, cache = make_store()
        transaction = database.begin()
        transaction.write_price(SKU, GOOD_PRICE_CENTS)
        transaction.on_commit(cache.delete, SKU)
        self.assertEqual(cache.get(SKU), OLD_PRICE_CENTS)
        transaction.commit()
        self.assertIsNone(cache.get(SKU))

    def test_rollback_discards_hooks(self):
        database, cache = make_store()
        transaction = database.begin()
        transaction.on_commit(cache.delete, SKU)
        transaction.rollback()
        transaction.commit()
        self.assertEqual(cache.get(SKU), OLD_PRICE_CENTS)

    def test_discount_exactly_at_guard_is_allowed(self):
        database, cache = make_store()
        update_price(database, cache, SKU, 1_990)
        self.assertEqual(get_price(database, cache, SKU), 1_990)


if __name__ == "__main__":
    unittest.main()
