"""Accounts, roles, API keys, failed sign-ins and the audit log in the database.

Every function runs single statements on a connection the caller holds; a caller that needs
several to hold together (creating an account with its roles) runs them in its transaction.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.core.auth import Principal
from app.core.ids import new_id
from app.core.tokens import new_token, token_hash

SWEEP_BATCH = 1000
_ADMIN_LOCK = 0x6B6B_6161  # "kkaa"


class AccountExists(Exception):
    """An account of this name exists already (names compare without case)."""


async def create_account(connection: psycopg.AsyncConnection, name: str, roles: Iterable[str]) -> UUID:
    account_id = new_id()
    async with connection.transaction():
        try:
            await connection.execute("INSERT INTO account (id, name) VALUES (%s, %s)", (account_id, name))
        except psycopg.errors.UniqueViolation:
            raise AccountExists(name) from None
        for role in sorted(set(roles)):
            await connection.execute(
                "INSERT INTO role_grant (account_id, role) VALUES (%s, %s)", (account_id, role)
            )
    return account_id


async def issue_key(
    connection: psycopg.AsyncConnection, account_id: UUID, label: str, pepper: str
) -> tuple[UUID, str]:
    """A new key for the account: its id and the token, which exists only in this answer."""
    key_id, token = new_id(), new_token()
    await connection.execute(
        "INSERT INTO api_key (id, account_id, key_hash, label) VALUES (%s, %s, %s, %s)",
        (key_id, account_id, token_hash(token, pepper), label),
    )
    return key_id, token


async def revoke_key(connection: psycopg.AsyncConnection, key_id: UUID) -> bool:
    cursor = await connection.execute(
        "UPDATE api_key SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL RETURNING id", (key_id,)
    )
    return await cursor.fetchone() is not None


async def set_disabled(connection: psycopg.AsyncConnection, account_id: UUID, disabled: bool) -> bool:
    cursor = await connection.execute(
        "UPDATE account SET disabled_at = CASE WHEN %s THEN coalesce(disabled_at, now()) END"
        " WHERE id = %s RETURNING id",
        (disabled, account_id),
    )
    return await cursor.fetchone() is not None


async def principal_for(connection: psycopg.AsyncConnection, key_hash: bytes) -> Principal | None:
    """The active account a key hash belongs to; its use is noted at most once a minute."""
    cursor = await connection.execute(
        """
        WITH found AS (
            SELECT api_key.id AS key_id, account.id, account.name
            FROM api_key JOIN account ON account.id = api_key.account_id
            WHERE api_key.key_hash = %s AND api_key.revoked_at IS NULL AND account.disabled_at IS NULL
        ), touched AS (
            UPDATE api_key SET last_used_at = now()
            WHERE id IN (SELECT key_id FROM found)
              AND (last_used_at IS NULL OR last_used_at < now() - interval '1 minute')
        )
        SELECT found.id, found.name, array_remove(array_agg(role_grant.role), NULL)
        FROM found LEFT JOIN role_grant ON role_grant.account_id = found.id
        GROUP BY found.id, found.name
        """,
        (key_hash,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return Principal(account_id=row[0], name=row[1], roles=frozenset(row[2]))


async def principal_of(connection: psycopg.AsyncConnection, account_id: UUID) -> Principal | None:
    """The active account as it is now, without a key of it: for work begun in its name with no request
    (app/batches/beat.py). None where it is disabled."""
    account = await get_account(connection, account_id)
    if account is None or account.disabled:
        return None
    return Principal(account_id=account.id, name=account.name, roles=frozenset(account.roles))


async def admin_exists(connection: psycopg.AsyncConnection) -> bool:
    """Whether an admin can sign in: an active account with the role and a key not revoked."""
    return await active_admin_keys(connection) > 0


async def active_admin_keys(connection: psycopg.AsyncConnection) -> int:
    cursor = await connection.execute(
        """
        SELECT count(*) FROM api_key
        JOIN account ON account.id = api_key.account_id
        JOIN role_grant ON role_grant.account_id = account.id AND role_grant.role = 'admin'
        WHERE api_key.revoked_at IS NULL AND account.disabled_at IS NULL
        """
    )
    row = await cursor.fetchone()
    return int(row[0]) if row else 0


async def lock_admins(connection: psycopg.AsyncConnection) -> None:
    """Serialise changes that could leave no admin, for the caller's transaction."""
    await connection.execute("SELECT pg_advisory_xact_lock(%s)", (_ADMIN_LOCK,))


async def record_failure(connection: psycopg.AsyncConnection, source: str) -> None:
    """Note a failed sign-in from ``source``, and sweep up to SWEEP_BATCH rows older than a day."""
    await connection.execute("INSERT INTO auth_failure (source) VALUES (%s)", (source,))
    # at most a batch per failure, over the index on at: an attack costs no full-table scan
    await connection.execute(
        "DELETE FROM auth_failure WHERE ctid IN (SELECT ctid FROM auth_failure"
        " WHERE at < now() - interval '1 day' LIMIT %s)",
        (SWEEP_BATCH,),
    )


async def recent_failures(connection: psycopg.AsyncConnection, source: str, window_s: float) -> int:
    cursor = await connection.execute(
        "SELECT count(*) FROM auth_failure WHERE source = %s AND at > now() - make_interval(secs => %s)",
        (source, window_s),
    )
    row = await cursor.fetchone()
    return int(row[0]) if row else 0


async def record_audit(
    connection: psycopg.AsyncConnection,
    actor_id: UUID | None,
    actor_name: str,
    action: str,
    subject: str,
    details: dict[str, Any],
    request_id: str,
) -> None:
    await connection.execute(
        "INSERT INTO audit_log (actor_id, actor_name, action, subject, details, request_id)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (actor_id, actor_name, action, subject, Jsonb(details), request_id),
    )


@dataclass(frozen=True)
class AccountRecord:
    id: UUID
    name: str
    roles: list[str]
    disabled: bool
    created_at: datetime


@dataclass(frozen=True)
class KeyRecord:
    """A key as an admin may read it: never its hash, and the token exists nowhere."""

    id: UUID
    label: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


_ACCOUNTS = (
    "SELECT account.id, account.name,"
    " array_remove(array_agg(role_grant.role ORDER BY role_grant.role), NULL),"
    " account.disabled_at IS NOT NULL, account.created_at"
    " FROM account LEFT JOIN role_grant ON role_grant.account_id = account.id"
)


def _account(row: tuple[Any, ...]) -> AccountRecord:
    return AccountRecord(row[0], row[1], list(row[2]), row[3], row[4])


async def get_account(connection: psycopg.AsyncConnection, account_id: UUID) -> AccountRecord | None:
    cursor = await connection.execute(_ACCOUNTS + " WHERE account.id = %s GROUP BY account.id", (account_id,))
    row = await cursor.fetchone()
    return _account(row) if row else None


async def list_accounts(
    connection: psycopg.AsyncConnection, *, limit: int, offset: int
) -> tuple[list[AccountRecord], int]:
    """A page of the accounts by name, whatever its case (as names are unique), and how many there are."""
    cursor = await connection.execute(
        _ACCOUNTS + " GROUP BY account.id ORDER BY lower(account.name), account.id LIMIT %s OFFSET %s",
        (limit, offset),
    )
    rows = await cursor.fetchall()
    # counted apart: a page past the end holds no row to carry a windowed count
    counted = await (await connection.execute("SELECT count(*) FROM account")).fetchone()
    return [_account(row) for row in rows], int(counted[0]) if counted else 0


async def keys_of(connection: psycopg.AsyncConnection, account_id: UUID) -> list[KeyRecord]:
    """The account's keys, revoked ones too, oldest first."""
    cursor = await connection.execute(
        "SELECT id, label, created_at, last_used_at, revoked_at FROM api_key"
        " WHERE account_id = %s ORDER BY created_at, id",
        (account_id,),
    )
    return [KeyRecord(*row) for row in await cursor.fetchall()]
