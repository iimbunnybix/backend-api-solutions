import hashlib
import unittest

from solution import (ORPHAN_GRACE_SECONDS, PENDING, PENDING_TTL_SECONDS, PUBLISHED, FakeClock,
                      FakeObjectStore, ImageCatalog, UploadMismatch, UploadNotFound,
                      broken_images, sample_image, simulate_fixed, simulate_naive)

IMAGE = sample_image()
DIGEST = hashlib.sha256(IMAGE).hexdigest()


def new_catalog() -> ImageCatalog:
    """An empty catalog and bucket sharing one fake clock."""
    clock = FakeClock()
    return ImageCatalog(FakeObjectStore(clock), clock)


def start(catalog: ImageCatalog):
    """Begin a fixed-flow upload of IMAGE for sku-1."""
    return catalog.start_upload("sku-1", len(IMAGE), DIGEST)


class ReproduceProblem(unittest.TestCase):
    def test_image_is_visible_before_any_byte_is_uploaded(self):
        catalog = new_catalog()
        catalog.naive_start_upload("sku-1")
        self.assertEqual(broken_images(catalog, IMAGE, "sku-1"), 1)

    def test_truncated_upload_is_shown_as_a_published_image(self):
        catalog = new_catalog()
        row = catalog.naive_start_upload("sku-1")
        catalog.store.put(row.key, IMAGE[:100])
        self.assertEqual(broken_images(catalog, IMAGE, "sku-1"), 1)

    def test_flaky_network_leaves_108_broken_images_out_of_1000(self):
        self.assertEqual(simulate_naive(1000), 108)


class FixConfirmBeforePublish(unittest.TestCase):
    def test_new_upload_is_hidden_until_confirmed(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE)
        self.assertEqual(catalog.visible_keys("sku-1"), [])
        catalog.confirm_upload(row.image_id)
        self.assertEqual(catalog.visible_keys("sku-1"), [row.key])

    def test_confirm_without_a_file_fails_and_keeps_the_row_pending(self):
        catalog = new_catalog()
        row = start(catalog)
        with self.assertRaises(UploadNotFound):
            catalog.confirm_upload(row.image_id)
        self.assertEqual(row.status, PENDING)

    def test_confirm_rejects_a_truncated_file(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE[:100])
        with self.assertRaises(UploadMismatch):
            catalog.confirm_upload(row.image_id)

    def test_confirm_rejects_a_same_size_file_with_different_content(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, bytes(len(IMAGE)))
        with self.assertRaises(UploadMismatch):
            catalog.confirm_upload(row.image_id)

    def test_retrying_upload_then_confirm_publishes(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE[:100])
        with self.assertRaises(UploadMismatch):
            catalog.confirm_upload(row.image_id)
        catalog.store.put(row.key, IMAGE)
        self.assertEqual(catalog.confirm_upload(row.image_id).status, PUBLISHED)

    def test_confirming_twice_is_harmless(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE)
        catalog.confirm_upload(row.image_id)
        self.assertEqual(catalog.confirm_upload(row.image_id).status, PUBLISHED)

    def test_flaky_network_shows_no_broken_images(self):
        broken, published, rows_swept = simulate_fixed(1000)
        self.assertEqual((broken, published, rows_swept), (0, 892, 108))


class FixSweeper(unittest.TestCase):
    def test_abandoned_pending_row_and_its_partial_file_are_removed_after_the_ttl(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE[:100])
        catalog.clock.now += PENDING_TTL_SECONDS + 1
        self.assertEqual(catalog.sweep(), (1, 0))
        self.assertEqual(catalog.rows, {})
        self.assertEqual(catalog.store.objects, {})

    def test_recent_pending_row_is_kept(self):
        catalog = new_catalog()
        start(catalog)
        catalog.clock.now += PENDING_TTL_SECONDS - 1
        self.assertEqual(catalog.sweep(), (0, 0))

    def test_published_rows_are_never_swept(self):
        catalog = new_catalog()
        row = start(catalog)
        catalog.store.put(row.key, IMAGE)
        catalog.confirm_upload(row.image_id)
        catalog.clock.now += PENDING_TTL_SECONDS * 10
        self.assertEqual(catalog.sweep(), (0, 0))
        self.assertIn(row.key, catalog.store.objects)

    def test_old_file_with_no_row_is_deleted(self):
        catalog = new_catalog()
        catalog.store.put("products/sku-1/999.jpg", IMAGE)
        catalog.clock.now += ORPHAN_GRACE_SECONDS + 1
        self.assertEqual(catalog.sweep(), (0, 1))

    def test_young_file_with_no_row_is_kept(self):
        catalog = new_catalog()
        catalog.store.put("products/sku-1/999.jpg", IMAGE)
        catalog.clock.now += ORPHAN_GRACE_SECONDS - 1
        self.assertEqual(catalog.sweep(), (0, 0))


if __name__ == "__main__":
    unittest.main()
