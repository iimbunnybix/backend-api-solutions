"""Profile edits from an older app version silently erased fields it did not know about.

``PUT /profile`` replaces the whole profile. Version 2 of the API added
``delivery_notes``, but customers still on app version 1 load the profile into
a model that has no such field and send back only the fields they know. The
original handler treated every missing field as "set to empty", so every
profile edit from an old app wiped the customer's delivery notes.

This module records which API version introduced each field and, on PUT,
keeps the stored value of every field newer than the client's version. Fields
the client does know must still be sent, so PUT keeps its "replace" meaning.
"""
from __future__ import annotations

from dataclasses import dataclass

# The version an app sends in the "Api-Version" header when it sends none.
OLDEST_API_VERSION = 1


@dataclass(frozen=True)
class FieldSpec:
    name: str
    added_in_version: int
    default: str = ""


# Every field of a profile and the API version that introduced it.
PROFILE_FIELDS = (
    FieldSpec("name", 1),
    FieldSpec("email", 1),
    FieldSpec("delivery_notes", 2),
)
LATEST_API_VERSION = max(spec.added_in_version for spec in PROFILE_FIELDS)


class BadRequestError(ValueError):
    """The request is invalid; maps to HTTP 400."""


def naive_put_profile(stored: dict[str, str], body: dict[str, str]) -> dict[str, str]:
    """Original handler: any field missing from the body is reset to its default."""
    updated = {}
    for spec in PROFILE_FIELDS:
        updated[spec.name] = body.get(spec.name, spec.default)
    return updated


def parse_api_version(header_value: str | None) -> int:
    """Read the Api-Version header; absent means the oldest app."""
    if header_value is None or header_value == "":
        return OLDEST_API_VERSION
    if not (header_value.isascii() and header_value.isdigit()):
        raise BadRequestError(f"invalid Api-Version {header_value!r}")
    version = int(header_value)
    if version < OLDEST_API_VERSION or version > LATEST_API_VERSION:
        raise BadRequestError(f"unsupported Api-Version {version}")
    return version


def fields_known_to(client_version: int) -> list[FieldSpec]:
    """The fields that existed in the API version this client was built against."""
    known = []
    for spec in PROFILE_FIELDS:
        if spec.added_in_version <= client_version:
            known.append(spec)
    return known


def check_body(body: dict[str, str], client_version: int) -> None:
    """Reject unknown fields and missing known fields.

    A missing known field is a client bug, not "clear it": a client that
    wants to clear a field sends it as "". Refusing keeps PUT a full replace
    for everything the client can see.
    """
    known_names = {spec.name for spec in fields_known_to(client_version)}
    for name in body:
        if name not in known_names:
            raise BadRequestError(f"field {name!r} does not exist in API version {client_version}")
    for name in known_names:
        if name not in body:
            raise BadRequestError(f"PUT must include field {name!r}")


def put_profile(stored: dict[str, str], body: dict[str, str], api_version_header: str | None) -> dict[str, str]:
    """Fixed handler: replace what the client knows, keep what it cannot know about."""
    client_version = parse_api_version(api_version_header)
    check_body(body, client_version)
    updated = {}
    for spec in PROFILE_FIELDS:
        if spec.added_in_version <= client_version:
            updated[spec.name] = body[spec.name]
        else:
            # The client was built before this field existed, so its silence
            # says nothing about the value: keep what is stored.
            updated[spec.name] = stored.get(spec.name, spec.default)
    return updated


def get_profile(stored: dict[str, str], api_version_header: str | None) -> dict[str, str]:
    """Return only the fields the client's version knows, so old apps see a stable shape."""
    client_version = parse_api_version(api_version_header)
    visible = {}
    for spec in fields_known_to(client_version):
        visible[spec.name] = stored.get(spec.name, spec.default)
    return visible
