"""Product images that are only published after the file really exists.

The catalog API saved an image row (and showed it on the product page) as
soon as the app asked for an upload URL. The app then uploaded the file
straight to object storage, and on flaky mobile networks that upload often
never finished or was cut short, leaving rows that point at missing or
truncated files: broken images. The fix stores new rows as PENDING, publishes
them only after a confirm step has checked the stored object's size and
SHA-256, and runs a sweeper that removes abandoned rows and orphan files.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

PENDING = "pending"
PUBLISHED = "published"

# How long an app has to finish uploading before the row is swept.
PENDING_TTL_SECONDS = 24 * 3600
# Files younger than this may belong to an upload still in progress.
ORPHAN_GRACE_SECONDS = 24 * 3600

# Flaky-network behaviour used by the simulation.
ABANDONED_UPLOAD_RATE = 0.08
TRUNCATED_UPLOAD_RATE = 0.02
SIMULATION_SEED = 7


class FakeClock:
    """Manually advanced clock in seconds."""

    def __init__(self, now: float = 0.0):
        self.now = now


@dataclass
class StoredObject:
    data: bytes
    uploaded_at: float


class FakeObjectStore:
    """Object storage bucket: key -> bytes, written directly by the app."""

    def __init__(self, clock: FakeClock):
        self.clock = clock
        self.objects: dict[str, StoredObject] = {}

    def put(self, key: str, data: bytes) -> None:
        """Store an object, as a presigned PUT from the app would."""
        self.objects[key] = StoredObject(data, self.clock.now)

    def delete(self, key: str) -> None:
        """Remove an object if it exists."""
        self.objects.pop(key, None)


@dataclass
class ImageRow:
    image_id: int
    product_id: str
    key: str
    status: str
    created_at: float
    expected_size: int = 0
    expected_sha256: str = ""


class UploadNotFound(Exception):
    """Confirm was called but no object exists yet (the app should retry)."""


class UploadMismatch(Exception):
    """The stored object is not the file the app said it would upload."""


class ImageCatalog:
    """The images table plus the API operations around it."""

    def __init__(self, store: FakeObjectStore, clock: FakeClock):
        self.store = store
        self.clock = clock
        self.rows: dict[int, ImageRow] = {}
        self.next_id = 1

    def _insert(self, product_id: str, status: str, size: int = 0, sha256: str = "") -> ImageRow:
        """Insert a row with a fresh object key derived from the row id."""
        image_id = self.next_id
        self.next_id += 1
        key = f"products/{product_id}/{image_id}.jpg"
        row = ImageRow(image_id, product_id, key, status, self.clock.now, size, sha256)
        self.rows[image_id] = row
        return row

    def naive_start_upload(self, product_id: str) -> ImageRow:
        """Original API: the row is live before a single byte was uploaded."""
        return self._insert(product_id, PUBLISHED)

    def start_upload(self, product_id: str, size: int, sha256: str) -> ImageRow:
        """Fixed API: remember what the app promised to upload, keep it hidden."""
        return self._insert(product_id, PENDING, size, sha256)

    def confirm_upload(self, image_id: int) -> ImageRow:
        """Publish only if the stored object matches the promised size and hash."""
        row = self.rows[image_id]
        if row.status == PUBLISHED:
            return row  # confirm is retried by apps; repeating it is harmless
        stored = self.store.objects.get(row.key)
        if stored is None:
            raise UploadNotFound(row.key)
        # Size is the cheap check that catches truncated uploads; the hash also
        # catches a different or corrupted file of the same size.
        if len(stored.data) != row.expected_size:
            raise UploadMismatch(f"{row.key}: {len(stored.data)} bytes, expected {row.expected_size}")
        if hashlib.sha256(stored.data).hexdigest() != row.expected_sha256:
            raise UploadMismatch(f"{row.key}: checksum differs")
        row.status = PUBLISHED
        return row

    def visible_keys(self, product_id: str) -> list[str]:
        """Object keys the product page renders as <img> tags."""
        keys = []
        for row in self.rows.values():
            if row.product_id == product_id and row.status == PUBLISHED:
                keys.append(row.key)
        return keys

    def sweep(self) -> tuple[int, int]:
        """Delete abandoned pending rows and files no row points at.

        Returns (rows_removed, orphan_files_removed).
        """
        rows_removed = 0
        for image_id in list(self.rows):
            row = self.rows[image_id]
            if row.status == PENDING and self.clock.now - row.created_at > PENDING_TTL_SECONDS:
                # The file may exist (a truncated upload); delete it with the row.
                self.store.delete(row.key)
                del self.rows[image_id]
                rows_removed += 1
        known_keys = {row.key for row in self.rows.values()}
        files_removed = 0
        for key in list(self.store.objects):
            age = self.clock.now - self.store.objects[key].uploaded_at
            if key not in known_keys and age > ORPHAN_GRACE_SECONDS:
                self.store.delete(key)
                files_removed += 1
        return rows_removed, files_removed


def broken_images(catalog: ImageCatalog, image: bytes, product_id: str) -> int:
    """Visible images whose file is missing or not the full original file."""
    broken = 0
    for key in catalog.visible_keys(product_id):
        stored = catalog.store.objects.get(key)
        if stored is None or stored.data != image:
            broken += 1
    return broken


def app_upload(store: FakeObjectStore, key: str, image: bytes, rng: random.Random) -> None:
    """A phone on a flaky network: some never upload, some upload half the file."""
    roll = rng.random()
    if roll < ABANDONED_UPLOAD_RATE:
        return
    if roll < ABANDONED_UPLOAD_RATE + TRUNCATED_UPLOAD_RATE:
        store.put(key, image[: len(image) // 2])
        return
    store.put(key, image)


def sample_image() -> bytes:
    """Deterministic stand-in for a JPEG file."""
    return bytes(range(256)) * 40


def simulate_naive(uploads: int, seed: int = SIMULATION_SEED) -> int:
    """Run the original flow; return how many visible images are broken."""
    clock = FakeClock()
    catalog = ImageCatalog(FakeObjectStore(clock), clock)
    rng = random.Random(seed)
    image = sample_image()
    for _ in range(uploads):
        row = catalog.naive_start_upload("sku-1")
        app_upload(catalog.store, row.key, image, rng)
    return broken_images(catalog, image, "sku-1")


def simulate_fixed(uploads: int, seed: int = SIMULATION_SEED) -> tuple[int, int, int]:
    """Run the fixed flow; return (broken visible, published, rows swept a day later)."""
    clock = FakeClock()
    catalog = ImageCatalog(FakeObjectStore(clock), clock)
    rng = random.Random(seed)
    image = sample_image()
    digest = hashlib.sha256(image).hexdigest()
    for _ in range(uploads):
        row = catalog.start_upload("sku-1", len(image), digest)
        app_upload(catalog.store, row.key, image, rng)
        try:
            catalog.confirm_upload(row.image_id)
        except (UploadNotFound, UploadMismatch):
            pass  # the row stays pending and hidden
    published = len(catalog.visible_keys("sku-1"))
    clock.now += PENDING_TTL_SECONDS + 1
    rows_swept, _ = catalog.sweep()
    return broken_images(catalog, image, "sku-1"), published, rows_swept


if __name__ == "__main__":
    print("naive broken:", simulate_naive(1000))
    print("fixed (broken, published, swept):", simulate_fixed(1000))
