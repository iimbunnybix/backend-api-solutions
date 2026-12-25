"""Create a user and their profile in one transaction so a failed signup leaves nothing behind.

The signup endpoint inserted the account row (unique email) and committed it,
then inserted the profile row in a second step. When the second step failed (a
timeout, a validation error in the profile service), the request returned 500 but
the account row stayed. Every retry then failed with "email already registered",
and the customer could not sign up or log in (no profile, no password set). The
fix writes both rows in one transaction: either both exist or neither does.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


class EmailTaken(Exception):
    """Maps to HTTP 409."""


class ProfileError(Exception):
    """The profile step failed (bad data, or the profile store timed out)."""


@dataclass
class Database:
    """A tiny store with explicit transactions: writes become visible only on commit."""

    accounts: dict[str, dict] = field(default_factory=dict)
    profiles: dict[str, dict] = field(default_factory=dict)
    pending_accounts: dict[str, dict] = field(default_factory=dict)
    pending_profiles: dict[str, dict] = field(default_factory=dict)

    def insert_account(self, email: str, row: dict) -> None:
        # The unique index sees committed rows and rows in the current transaction.
        if email in self.accounts or email in self.pending_accounts:
            raise EmailTaken(email)
        self.pending_accounts[email] = row

    def insert_profile(self, email: str, row: dict) -> None:
        self.pending_profiles[email] = row

    def commit(self) -> None:
        self.accounts.update(self.pending_accounts)
        self.profiles.update(self.pending_profiles)
        self.rollback()

    def rollback(self) -> None:
        self.pending_accounts = {}
        self.pending_profiles = {}


ProfileBuilder = Callable[[str, str], dict]


def build_profile(email: str, display_name: str) -> dict:
    """The second step of signup; it fails for names the profile rules reject."""
    if not display_name.strip():
        raise ProfileError("display name is required")
    return {"display_name": display_name.strip()}


def naive_signup(database: Database, email: str, display_name: str,
                 profile_builder: ProfileBuilder = build_profile) -> None:
    """Original code: the account is committed before the profile step runs."""
    database.insert_account(email, {"email": email})
    database.commit()
    # The bug: if the next line raises, the committed account row stays behind
    # and blocks every retry with the same email.
    profile = profile_builder(email, display_name)
    database.insert_profile(email, profile)
    database.commit()


def signup(database: Database, email: str, display_name: str,
           profile_builder: ProfileBuilder = build_profile) -> None:
    """Create account and profile atomically; on any failure nothing is kept."""
    try:
        database.insert_account(email, {"email": email})
        profile = profile_builder(email, display_name)
        database.insert_profile(email, profile)
        database.commit()
    except Exception:
        # Undo the half-done work so the customer can simply try again.
        database.rollback()
        raise


def find_orphan_accounts(database: Database) -> list[str]:
    """Accounts without a profile: the rows earlier failed signups left behind.

    Run once after deploying the fix to clean up customers already stuck.
    """
    orphans = []
    for email in database.accounts:
        if email not in database.profiles:
            orphans.append(email)
    return sorted(orphans)
