"""SQLite database initialization and CRUD helpers."""

import aiosqlite
from fastapi import HTTPException

from app.config import config

DB_PATH = config.DB_PATH


async def init_db():
    """Create tables if they don't exist, and migrate if needed."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS servers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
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

        # Migration: remove UNIQUE constraint on name if it exists from older schema
        cursor = await db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='servers'"
        )
        row = await cursor.fetchone()
        if row and "UNIQUE" in (row[0] or ""):
            await db.execute("BEGIN TRANSACTION")
            await db.execute("""
                CREATE TABLE servers_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    ip TEXT NOT NULL,
                    username TEXT NOT NULL,
                    password TEXT NOT NULL,
                    log_path TEXT NOT NULL,
                    file_filter TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
            """)
            await db.execute("""
                INSERT INTO servers_migrated
                    (id, name, ip, username, password, log_path, file_filter, created_at, updated_at)
                SELECT id, name, ip, username, password, log_path, file_filter, created_at, updated_at
                FROM servers
            """)
            await db.execute("DROP TABLE servers")
            await db.execute("ALTER TABLE servers_migrated RENAME TO servers")
            await db.execute("COMMIT")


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


async def search_servers(
    db: aiosqlite.Connection,
    query: str = "",
    page: int = 1,
    per_page: int = 10,
) -> tuple[list[dict], int, int]:
    """Search servers with fuzzy matching and pagination.

    Returns (servers_list, total_count, total_pages).
    An empty query returns all servers (still paginated).
    Multi-term queries are ANDed: each term must match at least one field.

    Examples:
        "10.217.171.151" → IP matches
        "10.217.171.151 cvbsbp99" → IP contains first AND name contains second
    """
    q = query.strip()

    if q:
        terms = q.split()
        where_clauses = []
        params_list = []
        for term in terms:
            like = f"%{term}%"
            where_clauses.append(
                "(name LIKE ? OR ip LIKE ? OR username LIKE ? "
                "OR log_path LIKE ? OR file_filter LIKE ?)"
            )
            params_list.extend([like, like, like, like, like])
        where = " WHERE " + " AND ".join(where_clauses)
        params = tuple(params_list)
    else:
        where = ""
        params = ()

    # Total count
    cursor = await db.execute(
        f"SELECT COUNT(*) FROM servers{where}", params
    )
    row = await cursor.fetchone()
    total = row[0] if row else 0

    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page

    # Fetch page
    cursor = await db.execute(
        f"SELECT * FROM servers{where} ORDER BY id LIMIT ? OFFSET ?",
        (*params, per_page, offset),
    )
    rows = await cursor.fetchall()
    servers = [dict(row) for row in rows]

    return servers, total, total_pages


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


async def delete_servers_batch(db: aiosqlite.Connection, server_ids: list[int]) -> int:
    """Delete multiple servers by IDs. Returns the count of actually deleted rows."""
    if not server_ids:
        return 0
    placeholders = ",".join("?" for _ in server_ids)
    cursor = await db.execute(
        f"DELETE FROM servers WHERE id IN ({placeholders})",
        tuple(server_ids),
    )
    await db.commit()
    return cursor.rowcount