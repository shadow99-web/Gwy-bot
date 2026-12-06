import json
import time
from dataclasses import dataclass
from typing import Any, Optional

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id        INTEGER PRIMARY KEY,
    manager_role_id INTEGER,
    ping_role_id    INTEGER,
    dm_winners      INTEGER NOT NULL DEFAULT 1,
    ping_on_start   INTEGER NOT NULL DEFAULT 1,
    embed_color     INTEGER
);

CREATE TABLE IF NOT EXISTS giveaways (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    channel_id    INTEGER NOT NULL,
    message_id    INTEGER UNIQUE,
    host_id       INTEGER NOT NULL,
    prize         TEXT NOT NULL,
    note          TEXT,
    image         TEXT,
    winner_count  INTEGER NOT NULL,
    end_time      REAL NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active',
    requirements  TEXT NOT NULL DEFAULT '{}',
    winners       TEXT NOT NULL DEFAULT '[]',
    created_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gw_status_end ON giveaways(status, end_time);
CREATE INDEX IF NOT EXISTS idx_gw_guild ON giveaways(guild_id);

CREATE TABLE IF NOT EXISTS entries (
    giveaway_id INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    joined_at   REAL NOT NULL,
    PRIMARY KEY (giveaway_id, user_id),
    FOREIGN KEY (giveaway_id) REFERENCES giveaways(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bans (
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    reason    TEXT,
    banned_by INTEGER,
    banned_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
"""

SETTING_KEYS = {"manager_role_id", "ping_role_id", "dm_winners", "ping_on_start", "embed_color"}
GIVEAWAY_COLUMNS = {
    "message_id", "channel_id", "prize", "note", "image", "winner_count",
    "end_time", "status", "requirements", "winners",
}


@dataclass
class Giveaway:
    id: int
    guild_id: int
    channel_id: int
    message_id: Optional[int]
    host_id: int
    prize: str
    note: Optional[str]
    image: Optional[str]
    winner_count: int
    end_time: float
    status: str
    requirements: dict
    winners: list
    created_at: float

    @classmethod
    def from_row(cls, row) -> "Giveaway":
        return cls(
            id=row["id"], guild_id=row["guild_id"], channel_id=row["channel_id"],
            message_id=row["message_id"], host_id=row["host_id"], prize=row["prize"],
            note=row["note"], image=row["image"], winner_count=row["winner_count"],
            end_time=row["end_time"], status=row["status"],
            requirements=json.loads(row["requirements"] or "{}"),
            winners=json.loads(row["winners"] or "[]"),
            created_at=row["created_at"],
        )

    @property
    def jump_url(self) -> str:
        return f"https://discord.com/channels/{self.guild_id}/{self.channel_id}/{self.message_id}"


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: Optional[aiosqlite.Connection] = None

    async def connect(self):
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.executescript(SCHEMA)
        await self.conn.commit()

    async def close(self):
        if self.conn:
            await self.conn.close()

    # ── helpers ────────────────────────────────────────────────
    async def _one(self, sql: str, params=()):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def _all(self, sql: str, params=()):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchall()

    async def _exec(self, sql: str, params=()):
        cur = await self.conn.execute(sql, params)
        await self.conn.commit()
        rc, lid = cur.rowcount, cur.lastrowid
        await cur.close()
        return rc, lid

    # ── guild settings ─────────────────────────────────────────
    async def get_settings(self, guild_id: int) -> dict:
        row = await self._one("SELECT * FROM guild_settings WHERE guild_id=?", (guild_id,))
        if row is None:
            await self._exec("INSERT OR IGNORE INTO guild_settings(guild_id) VALUES(?)", (guild_id,))
            row = await self._one("SELECT * FROM guild_settings WHERE guild_id=?", (guild_id,))
        return dict(row)

    async def set_setting(self, guild_id: int, key: str, value: Any):
        if key not in SETTING_KEYS:
            raise ValueError(f"Unknown setting {key}")
        await self.get_settings(guild_id)
        await self._exec(f"UPDATE guild_settings SET {key}=? WHERE guild_id=?", (value, guild_id))

    # ── giveaways ──────────────────────────────────────────────
    async def create_giveaway(self, *, guild_id, channel_id, host_id, prize, note, image,
                              winner_count, end_time, requirements) -> int:
        _, lid = await self._exec(
            "INSERT INTO giveaways(guild_id, channel_id, host_id, prize, note, image, winner_count,"
            " end_time, requirements, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (guild_id, channel_id, host_id, prize, note, image, winner_count, end_time,
             json.dumps(requirements), time.time()),
        )
        return lid

    async def update_giveaway(self, gid: int, **fields):
        if not fields:
            return
        sets, params = [], []
        for k, v in fields.items():
            if k not in GIVEAWAY_COLUMNS:
                raise ValueError(f"Unknown column {k}")
            if k in ("requirements", "winners"):
                v = json.dumps(v)
            sets.append(f"{k}=?")
            params.append(v)
        params.append(gid)
        await self._exec(f"UPDATE giveaways SET {', '.join(sets)} WHERE id=?", params)

    async def delete_giveaway(self, gid: int):
        await self._exec("DELETE FROM giveaways WHERE id=?", (gid,))

    async def get_giveaway(self, gid: int) -> Optional[Giveaway]:
        row = await self._one("SELECT * FROM giveaways WHERE id=?", (gid,))
        return Giveaway.from_row(row) if row else None

    async def get_giveaway_by_message(self, message_id: int) -> Optional[Giveaway]:
        row = await self._one("SELECT * FROM giveaways WHERE message_id=?", (message_id,))
        return Giveaway.from_row(row) if row else None

    async def get_due(self, now: float) -> list[Giveaway]:
        rows = await self._all(
            "SELECT * FROM giveaways WHERE status='active' AND end_time<=? AND message_id IS NOT NULL",
            (now,),
        )
        return [Giveaway.from_row(r) for r in rows]

    async def latest_giveaway(self, guild_id: int, channel_id: Optional[int] = None,
                              status: Optional[str] = None) -> Optional[Giveaway]:
        sql = "SELECT * FROM giveaways WHERE guild_id=? AND message_id IS NOT NULL"
        params: list = [guild_id]
        if channel_id:
            sql += " AND channel_id=?"
            params.append(channel_id)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT 1"
        row = await self._one(sql, params)
        return Giveaway.from_row(row) if row else None

    async def list_giveaways(self, guild_id: int, limit: int = 25, active_only: bool = False) -> list[Giveaway]:
        sql = "SELECT * FROM giveaways WHERE guild_id=? AND message_id IS NOT NULL"
        if active_only:
            sql += " AND status='active'"
        sql += " ORDER BY (status='active') DESC, id DESC LIMIT ?"
        rows = await self._all(sql, (guild_id, limit))
        return [Giveaway.from_row(r) for r in rows]

    async def count_active(self, guild_id: int) -> int:
        row = await self._one("SELECT COUNT(*) c FROM giveaways WHERE guild_id=? AND status='active'", (guild_id,))
        return row["c"]

    # ── entries ────────────────────────────────────────────────
    async def add_entry(self, gid: int, user_id: int) -> bool:
        rc, _ = await self._exec(
            "INSERT OR IGNORE INTO entries(giveaway_id, user_id, joined_at) VALUES(?,?,?)",
            (gid, user_id, time.time()),
        )
        return rc == 1

    async def remove_entry(self, gid: int, user_id: int) -> bool:
        rc, _ = await self._exec("DELETE FROM entries WHERE giveaway_id=? AND user_id=?", (gid, user_id))
        return rc == 1

    async def has_entry(self, gid: int, user_id: int) -> bool:
        return await self._one("SELECT 1 FROM entries WHERE giveaway_id=? AND user_id=?", (gid, user_id)) is not None

    async def count_entries(self, gid: int) -> int:
        row = await self._one("SELECT COUNT(*) c FROM entries WHERE giveaway_id=?", (gid,))
        return row["c"]

    async def get_entries(self, gid: int) -> list[int]:
        rows = await self._all("SELECT user_id FROM entries WHERE giveaway_id=?", (gid,))
        return [r["user_id"] for r in rows]

    async def remove_user_active_entries(self, guild_id: int, user_id: int) -> list[int]:
        rows = await self._all(
            "SELECT e.giveaway_id g FROM entries e JOIN giveaways gw ON gw.id=e.giveaway_id "
            "WHERE gw.guild_id=? AND gw.status='active' AND e.user_id=?",
            (guild_id, user_id),
        )
        ids = [r["g"] for r in rows]
        if ids:
            marks = ",".join("?" * len(ids))
            await self._exec(f"DELETE FROM entries WHERE user_id=? AND giveaway_id IN ({marks})", [user_id, *ids])
        return ids

    # ── bans ───────────────────────────────────────────────────
    async def add_ban(self, guild_id: int, user_id: int, reason: Optional[str], by: int):
        await self._exec(
            "INSERT OR REPLACE INTO bans(guild_id, user_id, reason, banned_by, banned_at) VALUES(?,?,?,?,?)",
            (guild_id, user_id, reason, by, time.time()),
        )

    async def remove_ban(self, guild_id: int, user_id: int) -> bool:
        rc, _ = await self._exec("DELETE FROM bans WHERE guild_id=? AND user_id=?", (guild_id, user_id))
        return rc == 1

    async def is_banned(self, guild_id: int, user_id: int) -> bool:
        return await self._one("SELECT 1 FROM bans WHERE guild_id=? AND user_id=?", (guild_id, user_id)) is not None

    async def get_bans(self, guild_id: int) -> list[dict]:
        rows = await self._all("SELECT * FROM bans WHERE guild_id=? ORDER BY banned_at DESC", (guild_id,))
        return [dict(r) for r in rows]

    async def banned_ids(self, guild_id: int) -> set[int]:
        rows = await self._all("SELECT user_id FROM bans WHERE guild_id=?", (guild_id,))
        return {r["user_id"] for r in rows}

    async def count_bans(self, guild_id: int) -> int:
        row = await self._one("SELECT COUNT(*) c FROM bans WHERE guild_id=?", (guild_id,))
        return row["c"]

    async def clear_bans(self, guild_id: int) -> int:
        rc, _ = await self._exec("DELETE FROM bans WHERE guild_id=?", (guild_id,))
        return rc
