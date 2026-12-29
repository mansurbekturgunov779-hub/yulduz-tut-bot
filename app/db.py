from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import aiosqlite

from app.catalog import DEFAULT_CHANNELS

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    profile_id TEXT UNIQUE NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT 'O‘yinchi',
    lives INTEGER NOT NULL DEFAULT 5,
    balance INTEGER NOT NULL DEFAULT 0,
    weekly_score INTEGER NOT NULL DEFAULT 0,
    best_catcher INTEGER NOT NULL DEFAULT 0,
    best_reflex INTEGER NOT NULL DEFAULT 0,
    best_combo INTEGER NOT NULL DEFAULT 1,
    games_played INTEGER NOT NULL DEFAULT 0,
    total_stars INTEGER NOT NULL DEFAULT 0,
    total_diamonds INTEGER NOT NULL DEFAULT 0,
    vip_until INTEGER NOT NULL DEFAULT 0,
    ads_today INTEGER NOT NULL DEFAULT 0,
    ads_date TEXT NOT NULL DEFAULT '',
    last_daily TEXT NOT NULL DEFAULT '',
    sound_on INTEGER NOT NULL DEFAULT 1,
    referred_by INTEGER NULL,
    referral_count INTEGER NOT NULL DEFAULT 0,
    referral_bonus INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY (referred_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY,
    handle TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    title TEXT NOT NULL,
    sub TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    lives_reward INTEGER NOT NULL DEFAULT 1,
    points_reward INTEGER NOT NULL DEFAULT 10,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS channel_claims (
    user_id INTEGER NOT NULL,
    channel_id TEXT NOT NULL,
    claimed_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, channel_id),
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (channel_id) REFERENCES channels(id)
);

CREATE TABLE IF NOT EXISTS game_sessions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    started_at REAL NOT NULL,
    finished_at REAL NULL,
    duration_sec INTEGER NOT NULL,
    raw_score INTEGER NOT NULL DEFAULT 0,
    vip_bonus INTEGER NOT NULL DEFAULT 0,
    total_score INTEGER NOT NULL DEFAULT 0,
    stars_caught INTEGER NOT NULL DEFAULT 0,
    diamonds_caught INTEGER NOT NULL DEFAULT 0,
    bombs_hit INTEGER NOT NULL DEFAULT 0,
    max_combo INTEGER NOT NULL DEFAULT 1,
    mistakes INTEGER NOT NULL DEFAULT 0,
    hearts_caught INTEGER NOT NULL DEFAULT 0,
    doubled INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_game_sessions_user ON game_sessions(user_id, status);

CREATE TABLE IF NOT EXISTS withdrawals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    reward_id TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    cost INTEGER NOT NULL,
    dest TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    admin_id INTEGER NULL,
    admin_note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    resolved_at INTEGER NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_withdrawals_user ON withdrawals(user_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_withdrawals_status ON withdrawals(status, id ASC);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    title TEXT NOT NULL,
    days INTEGER NOT NULL DEFAULT 0,
    stars_total INTEGER NOT NULL DEFAULT 0,
    amount_uzs INTEGER NOT NULL,
    amount_tg_stars INTEGER NOT NULL,
    method TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    payload TEXT UNIQUE NOT NULL,
    tg_charge_id TEXT UNIQUE NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    admin_id INTEGER NULL,
    created_at INTEGER NOT NULL,
    resolved_at INTEGER NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status, id ASC);

CREATE TABLE IF NOT EXISTS ad_events (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    purpose TEXT NOT NULL,
    session_id TEXT NULL,
    provider TEXT NOT NULL DEFAULT 'adsgram',
    used INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_ad_events_user_unused ON ad_events(user_id, purpose, used);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(str(self.path))
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.execute("PRAGMA busy_timeout=5000;")
        await conn.executescript(SCHEMA_SQL)
        await self._seed_channels(conn)
        await conn.commit()
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected.")
        return self._conn

    async def _seed_channels(self, conn: aiosqlite.Connection) -> None:
        cur = await conn.execute("SELECT COUNT(*) AS cnt FROM channels")
        row = await cur.fetchone()
        if row and row["cnt"] > 0:
            return
        for ch in DEFAULT_CHANNELS:
            await conn.execute(
                """
                INSERT INTO channels (id, handle, chat_id, title, sub, url, lives_reward, points_reward, is_active, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    ch["id"],
                    ch["handle"],
                    ch["chat_id"],
                    ch["title"],
                    ch["sub"],
                    ch["url"],
                    ch["lives_reward"],
                    ch["points_reward"],
                    ch["sort_order"],
                ),
            )

    async def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        cur = await self.conn.execute(sql, params)
        row = await cur.fetchone()
        return dict(row) if row is not None else None

    async def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = await self.conn.execute(sql, params)
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def execute(self, sql: str, params: tuple[Any, ...] = ()) -> aiosqlite.Cursor:
        return await self.conn.execute(sql, params)

    async def commit(self) -> None:
        await self.conn.commit()

    async def get_meta(self, key: str, default: str = "") -> str:
        row = await self.fetchone("SELECT value FROM meta WHERE key = ?", (key,))
        return str(row["value"]) if row else default

    async def set_meta(self, key: str, value: str) -> None:
        await self.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.commit()


def format_profile_id(user_id: int) -> str:
    return f"YT-{user_id}"


def now_sec() -> int:
    return int(time.time())
