"""Phone numbers stored as typed create duplicate accounts.

A delivery app uses the phone number as the login identity. The signup and
OTP-login endpoints compared the number exactly as the user typed it, so
"98765 43210", "+91 98765 43210", "098765-43210" and "0091 9876543210" were
four different accounts for one person. Customers who typed their number
differently on a new phone got a fresh, empty account and "lost" their orders.

The fix converts every number to one canonical form (E.164: "+" country code
and national number, digits only) before it is stored or looked up, and rejects
numbers that cannot be made canonical. A helper groups existing rows by
canonical number so the duplicates can be merged.
"""
from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_COUNTRY_CODE = "91"
INTERNATIONAL_PREFIX = "00"   # dialled instead of "+" from most countries
TRUNK_PREFIX = "0"            # dialled before national numbers inside India/UK
# Expected national-number length per country code we serve.
NATIONAL_LENGTHS = {"91": 10, "44": 10, "1": 10}
SEPARATORS = " -.()/"


class InvalidPhoneNumber(ValueError):
    """The input cannot be turned into a valid E.164 number."""


def strip_separators(raw: str) -> str:
    """Remove the formatting characters people type between digit groups."""
    kept = []
    for character in raw.strip():
        if character in SEPARATORS:
            continue
        kept.append(character)
    return "".join(kept)


def split_country_code(international_digits: str) -> tuple[str, str]:
    """Split '919876543210' into ('91', '9876543210') using known codes."""
    # Try longer codes first so '1' does not swallow a longer code.
    for code in sorted(NATIONAL_LENGTHS, key=len, reverse=True):
        if international_digits.startswith(code):
            return code, international_digits[len(code):]
    raise InvalidPhoneNumber(f"unsupported country code in +{international_digits}")


def to_international_digits(compact: str, default_country: str) -> str:
    """Turn any accepted spelling into country code + national digits."""
    if compact.startswith("+"):
        return compact[1:]
    if compact.startswith(INTERNATIONAL_PREFIX):
        return compact[len(INTERNATIONAL_PREFIX):]
    # National format: drop the trunk prefix, then add the default country.
    national = compact
    if national.startswith(TRUNK_PREFIX):
        national = national[len(TRUNK_PREFIX):]
    return default_country + national


def normalize_phone(raw: str, default_country: str = DEFAULT_COUNTRY_CODE) -> str:
    """Return the E.164 form of ``raw`` or raise InvalidPhoneNumber."""
    compact = strip_separators(raw)
    digits = to_international_digits(compact, default_country)
    if not digits.isdigit():
        raise InvalidPhoneNumber(f"unexpected characters in {raw!r}")
    country, national = split_country_code(digits)
    if len(national) != NATIONAL_LENGTHS[country]:
        raise InvalidPhoneNumber(f"{raw!r} has the wrong number of digits")
    return f"+{country}{national}"


@dataclass
class AccountStore:
    """Accounts keyed by phone, like a table with a unique index on phone."""

    by_phone: dict[str, int] = field(default_factory=dict)
    next_id: int = 1

    def _create(self, key: str) -> int:
        account_id = self.next_id
        self.next_id += 1
        self.by_phone[key] = account_id
        return account_id

    def naive_login_or_signup(self, typed_phone: str) -> int:
        """Original: the typed string itself is the identity."""
        existing = self.by_phone.get(typed_phone)
        if existing is not None:
            return existing
        return self._create(typed_phone)

    def login_or_signup(self, typed_phone: str) -> int:
        """Fixed: canonicalise first, so every spelling finds one account."""
        canonical = normalize_phone(typed_phone)
        existing = self.by_phone.get(canonical)
        if existing is not None:
            return existing
        return self._create(canonical)


def find_duplicate_accounts(stored_phones: dict[str, int]) -> dict[str, list[int]]:
    """Group legacy rows by canonical phone; return groups with 2+ accounts.

    Rows that cannot be normalised are skipped here; they need manual review.
    """
    groups: dict[str, list[int]] = {}
    for typed_phone, account_id in stored_phones.items():
        try:
            canonical = normalize_phone(typed_phone)
        except InvalidPhoneNumber:
            continue
        groups.setdefault(canonical, []).append(account_id)
    duplicates = {}
    for canonical, account_ids in groups.items():
        if len(account_ids) > 1:
            duplicates[canonical] = sorted(account_ids)
    return duplicates
