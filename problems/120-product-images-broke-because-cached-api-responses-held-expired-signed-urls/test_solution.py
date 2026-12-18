import unittest

from solution import (HTTP_FORBIDDEN, HTTP_OK, RESPONSE_CACHE_SECONDS,
                      SIGNED_URL_LIFETIME_SECONDS, FakeClock, ObjectStorage, ProductDatabase,
                      TtlCache, client_cache_seconds, get_product, naive_get_product)

PRODUCT_ID = "lamp-42"
MINUTE = 60


class Shop:
    """Clock, bucket, database and response cache wired together for one test."""

    def __init__(self) -> None:
        self.clock = FakeClock()
        self.storage = ObjectStorage(self.clock)
        self.database = ProductDatabase({PRODUCT_ID: ["lamp/front.jpg", "lamp/side.jpg"]})
        self.cache = TtlCache(self.clock, RESPONSE_CACHE_SECONDS)

    def image_statuses(self, response: dict) -> list[int]:
        return [self.storage.download_status(url) for url in response["images"]]


class ReproduceProblem(unittest.TestCase):
    def test_cached_response_serves_expired_urls_after_fifteen_minutes(self):
        shop = Shop()
        naive_get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
        shop.clock.advance(20 * MINUTE)
        response = naive_get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
        self.assertEqual(shop.image_statuses(response), [HTTP_FORBIDDEN, HTTP_FORBIDDEN])

    def test_images_are_broken_for_three_quarters_of_each_cache_period(self):
        shop = Shop()
        broken_minutes = 0
        for _minute in range(60):
            response = naive_get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
            if HTTP_FORBIDDEN in shop.image_statuses(response):
                broken_minutes += 1
            shop.clock.advance(MINUTE)
        self.assertEqual(broken_minutes, 45)


class FixSignOnEveryResponse(unittest.TestCase):
    def test_images_load_at_every_minute_of_the_cache_period(self):
        shop = Shop()
        for _minute in range(2 * 60):
            response = get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
            self.assertEqual(shop.image_statuses(response), [HTTP_OK, HTTP_OK])
            shop.clock.advance(MINUTE)

    def test_database_is_still_read_only_once_per_cache_period(self):
        shop = Shop()
        for _minute in range(60):
            get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
            shop.clock.advance(MINUTE)
        self.assertEqual(shop.database.reads, 1)

    def test_client_is_never_told_to_cache_longer_than_urls_work(self):
        self.assertLess(client_cache_seconds(), SIGNED_URL_LIFETIME_SECONDS)
        shop = Shop()
        response = get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
        self.assertEqual(response["cache_control"], f"private, max-age={client_cache_seconds()}")

    def test_url_from_a_response_still_works_at_the_end_of_its_client_cache_time(self):
        shop = Shop()
        response = get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)
        shop.clock.advance(client_cache_seconds())
        self.assertEqual(shop.image_statuses(response), [HTTP_OK, HTTP_OK])

    def test_tampered_signature_is_rejected(self):
        shop = Shop()
        url = get_product(PRODUCT_ID, shop.database, shop.storage, shop.cache)["images"][0]
        tampered = url.replace("front.jpg", "back.jpg")
        self.assertEqual(shop.storage.download_status(tampered), HTTP_FORBIDDEN)


if __name__ == "__main__":
    unittest.main()
