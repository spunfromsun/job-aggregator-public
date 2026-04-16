"""
SQLite-backed deduplication store.

Jobs are keyed by their URL. Any URL seen within the last DEDUP_WINDOW_DAYS
days is considered a duplicate and will be filtered out before returning
results to the caller.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import aiosqlite

DB_PATH = Path(__file__).parent / "dedup.db"
DEDUP_WINDOW_DAYS = 7


async def _init_db(db: aiosqlite.Connection) -> None:
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_jobs (
            url       TEXT PRIMARY KEY,
            first_seen DATE NOT NULL
        )
        """
    )
    await db.commit()


async def filter_new(urls: list[str]) -> list[str]:
    """Return only URLs that have NOT been seen within the dedup window."""
    if not urls:
        return []
    cutoff = (date.today() - timedelta(days=DEDUP_WINDOW_DAYS)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await _init_db(db)
        placeholders = ",".join("?" * len(urls))
        async with db.execute(
            f"SELECT url FROM seen_jobs WHERE url IN ({placeholders}) AND first_seen >= ?",
            (*urls, cutoff),
        ) as cursor:
            already_seen = {row[0] async for row in cursor}
    return [u for u in urls if u not in already_seen]


async def mark_seen(urls: list[str]) -> None:
    """Record URLs as seen today."""
    if not urls:
        return
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await _init_db(db)
        await db.executemany(
            "INSERT OR IGNORE INTO seen_jobs (url, first_seen) VALUES (?, ?)",
            [(u, today) for u in urls],
        )
        await db.commit()


async def purge_expired() -> int:
    """Delete records older than DEDUP_WINDOW_DAYS. Returns number of rows deleted."""
    cutoff = (date.today() - timedelta(days=DEDUP_WINDOW_DAYS)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await _init_db(db)
        cursor = await db.execute(
            "DELETE FROM seen_jobs WHERE first_seen < ?", (cutoff,)
        )
        await db.commit()
        return cursor.rowcount
