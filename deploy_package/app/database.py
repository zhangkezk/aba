"""SQLite database initialization and CRUD helpers."""

import aiosqlite
from fastapi import HTTPException

from app.config import config

DB_PATH = config.DB_PATH


async def init_db():
    """Create tables if they don't exist."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS servers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                ip TEXT NOT NULL,
                username TEXT NOT NULL,
                password TEXT NOT NULL,
                log_path TEXT NOT NULL,
                file_filter TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
        """)
        await db.commit()


async def get_db() -> aiosqlite.Connection:
    """Get a database connection (context manager)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        yield db


# ── Server CRUD ─────────────────────────────────────────────────────────

async def list_servers(db: aiosqlite.Connection) -> list[dict]:
    cursor = await db.execute("SELECT * FROM servers ORDER BY id")
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def get_server(db: aiosqlite.Connection, server_id: int) -> dict:
    cursor = await db.execute("SELECT * FROM servers WHERE id = ?", (server_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Server not found")
    return dict(row)


async def create_server(db: aiosqlite.Connection, data: dict) -> dict:
    try:
        cursor = await db.execute(
            """INSERT INTO servers (name, ip, username, password, log_path, file_filter)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (data["name"], data["ip"], data["username"], data["password"],
             data["log_path"], data.get("file_filter", "")),
        )
        await db.commit()
        return await get_server(db, cursor.lastrowid)
    except aiosqlite.IntegrityError:
        raise HTTPException(status_code=409, detail=f"Server name '{data['name']}' already exists")


async def update_server(db: aiosqlite.Connection, server_id: int, data: dict) -> dict:
    # First verify the server exists
    await get_server(db, server_id)

    # Build SET clause from non-None values
    updates = {k: v for k, v in data.items() if v is not None}
    if not updates:
        return await get_server(db, server_id)

    updates["updated_at"] = None  # will be set by SQL

    set_clause = ", ".join(
        f"{k} = ?" if k != "updated_at" else "updated_at = datetime('now', 'localtime')"
        for k in updates
    )
    values = [v for k, v in updates.items() if k != "updated_at"]

    try:
        await db.execute(
            f"UPDATE servers SET {set_clause} WHERE id = ?",
            (*values, server_id),
        )
        await db.commit()
        return await get_server(db, server_id)
    except aiosqlite.IntegrityError:
        raise HTTPException(status_code=409, detail=f"Server name '{data.get('name')}' already exists")


async def delete_server(db: aiosqlite.Connection, server_id: int) -> None:
    await get_server(db, server_id)  # verify exists
    await db.execute("DELETE FROM servers WHERE id = ?", (server_id,))
    await db.commit()