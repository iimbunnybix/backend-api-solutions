"""Stop uploads with the same file name from overwriting each other.

The document service stored every upload in object storage under
"uploads/<original file name>". When a second customer uploaded a file with
the same name (invoice.pdf is common), it silently replaced the first one.
The first customer's database record still pointed at that key, so their
download passed the ownership check and returned the other company's PDF.
The fix generates the storage key on the server, keeps the user's file name
only as metadata, and writes with create-only semantics so an existing
object can never be replaced.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Callable

KEY_RANDOM_BYTES = 16  # 128 random bits: collisions are not a practical concern


class ObjectAlreadyExists(Exception):
    """A create-only write found an object at that key (HTTP 412 from S3/GCS)."""


class NotFound(Exception):
    """No such document for this user."""


class FakeObjectStore:
    """In-memory stand-in for S3/GCS: last write wins unless create_only is set."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, create_only: bool = False) -> None:
        """Store bytes at key. create_only maps to `If-None-Match: *`."""
        if create_only and key in self.objects:
            raise ObjectAlreadyExists(key)
        self.objects[key] = data

    def get(self, key: str) -> bytes:
        return self.objects[key]


@dataclass(frozen=True)
class Document:
    """The database row for one upload."""
    document_id: str
    owner: str
    storage_key: str
    original_name: str


class DocumentService:
    """Upload and download documents; ids come from an injectable generator."""

    def __init__(self, store: FakeObjectStore,
                 make_random_id: Callable[[], str] | None = None) -> None:
        self.store = store
        self.documents: dict[str, Document] = {}
        self.make_random_id = make_random_id or default_random_id

    def download(self, document_id: str, user: str) -> tuple[str, bytes]:
        """Return (file name, bytes) if the user owns the document."""
        document = self.documents.get(document_id)
        # Same error for "missing" and "not yours" so ids cannot be probed.
        if document is None or document.owner != user:
            raise NotFound(document_id)
        return document.original_name, self.store.get(document.storage_key)

    def _record(self, owner: str, storage_key: str, original_name: str) -> str:
        """Save the database row and return the new document id."""
        document_id = self.make_random_id()
        self.documents[document_id] = Document(document_id, owner, storage_key, original_name)
        return document_id

    # ----------------------------------------------------------------------
    # ORIGINAL: storage key built from the user's file name
    # ----------------------------------------------------------------------
    def naive_upload(self, owner: str, filename: str, data: bytes) -> str:
        """Store at uploads/<filename>; a later upload with the same name replaces it."""
        storage_key = f"uploads/{filename}"
        self.store.put(storage_key, data)
        return self._record(owner, storage_key, filename)

    # ----------------------------------------------------------------------
    # FIX: server-generated key, create-only write
    # ----------------------------------------------------------------------
    def upload(self, owner: str, filename: str, data: bytes) -> str:
        """Store under a fresh random key that no other upload can share."""
        storage_key = build_storage_key(owner, self.make_random_id())
        # Create-only turns a key collision (a bug in id generation, or a
        # retried request reusing a key) into a loud error, not a silent
        # overwrite of someone else's file.
        self.store.put(storage_key, data, create_only=True)
        return self._record(owner, storage_key, filename)


def default_random_id() -> str:
    """Unguessable id from the OS random generator."""
    return secrets.token_hex(KEY_RANDOM_BYTES)


def build_storage_key(owner: str, random_id: str) -> str:
    """Key layout tenants/<owner>/<random id>.

    The user's file name is never part of the key, so it cannot collide with
    another upload or inject "../" or odd characters into the path. The owner
    prefix makes per-tenant deletion and access policies easy.
    """
    return f"tenants/{owner}/{random_id}"
