import unittest

from solution import (DocumentService, FakeObjectStore, NotFound,
                      ObjectAlreadyExists, build_storage_key)

ACME_PDF = b"%PDF acme invoice"
GLOBEX_PDF = b"%PDF globex invoice"


class SequentialIds:
    """Deterministic id generator: id-1, id-2, ..."""

    def __init__(self) -> None:
        self.counter = 0

    def __call__(self) -> str:
        self.counter += 1
        return f"id-{self.counter}"


def make_service() -> DocumentService:
    return DocumentService(FakeObjectStore(), make_random_id=SequentialIds())


class ReproduceProblem(unittest.TestCase):
    def test_second_upload_with_same_name_replaces_the_first_customers_file(self):
        service = make_service()
        acme_doc = service.naive_upload("acme", "invoice.pdf", ACME_PDF)
        service.naive_upload("globex", "invoice.pdf", GLOBEX_PDF)
        # Acme passes the ownership check but receives Globex's invoice.
        _, data = service.download(acme_doc, "acme")
        self.assertEqual(data, GLOBEX_PDF)


class FixUpload(unittest.TestCase):
    def test_same_file_name_from_two_customers_keeps_both_files(self):
        service = make_service()
        acme_doc = service.upload("acme", "invoice.pdf", ACME_PDF)
        globex_doc = service.upload("globex", "invoice.pdf", GLOBEX_PDF)
        self.assertEqual(service.download(acme_doc, "acme"), ("invoice.pdf", ACME_PDF))
        self.assertEqual(service.download(globex_doc, "globex"), ("invoice.pdf", GLOBEX_PDF))

    def test_same_customer_uploading_same_name_twice_keeps_both_versions(self):
        service = make_service()
        first = service.upload("acme", "invoice.pdf", b"v1")
        second = service.upload("acme", "invoice.pdf", b"v2")
        self.assertEqual(service.download(first, "acme")[1], b"v1")
        self.assertEqual(service.download(second, "acme")[1], b"v2")

    def test_file_name_never_appears_in_the_storage_key(self):
        service = make_service()
        document_id = service.upload("acme", "../../etc/passwd", b"x")
        key = service.documents[document_id].storage_key
        self.assertNotIn("passwd", key)
        self.assertTrue(key.startswith("tenants/acme/"))

    def test_colliding_key_raises_instead_of_overwriting(self):
        store = FakeObjectStore()
        always_same_id = DocumentService(store, make_random_id=lambda: "same")
        always_same_id.upload("acme", "a.pdf", ACME_PDF)
        with self.assertRaises(ObjectAlreadyExists):
            always_same_id.upload("acme", "b.pdf", GLOBEX_PDF)
        self.assertEqual(store.get(build_storage_key("acme", "same")), ACME_PDF)

    def test_other_customer_cannot_download_the_document(self):
        service = make_service()
        acme_doc = service.upload("acme", "invoice.pdf", ACME_PDF)
        with self.assertRaises(NotFound):
            service.download(acme_doc, "globex")

    def test_default_ids_are_long_and_distinct(self):
        service = DocumentService(FakeObjectStore())
        first = service.upload("acme", "a.pdf", b"1")
        second = service.upload("acme", "a.pdf", b"2")
        self.assertNotEqual(first, second)
        self.assertEqual(len(first), 32)


if __name__ == "__main__":
    unittest.main()
