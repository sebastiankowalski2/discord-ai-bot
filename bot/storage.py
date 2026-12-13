from pathlib import Path
import aiosqlite


class Storage:
    def __init__(self, path):
        self.path = path

    async def init(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.path) as db:
            await db.execute("""CREATE TABLE IF NOT EXISTS messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL, channel_id TEXT NOT NULL,
                role TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
            await db.execute("CREATE INDEX IF NOT EXISTS scope_idx ON messages(user_id,channel_id,id)")
            await db.execute("""CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
            await db.commit()

    async def add(self, uid, cid, role, content):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("INSERT INTO messages(user_id,channel_id,role,content) VALUES(?,?,?,?)",
                             (str(uid), str(cid), role, content))
            await db.commit()

    async def history(self, uid, cid, limit):
        if limit <= 0:
            return []
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("""SELECT role,content FROM
                (SELECT id,role,content FROM messages WHERE user_id=? AND channel_id=?
                 ORDER BY id DESC LIMIT ?) ORDER BY id ASC""", (str(uid), str(cid), limit))
            return [{"role": r, "content": c} for r, c in await cur.fetchall()]

    async def reset(self, uid, cid):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("DELETE FROM messages WHERE user_id=? AND channel_id=?",
                                   (str(uid), str(cid)))
            await db.commit()
            return cur.rowcount

    async def forget(self, uid):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("DELETE FROM messages WHERE user_id=?", (str(uid),))
            await db.commit()
            return cur.rowcount

    async def get_setting(self, key, default="0"):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
            row = await cur.fetchone()
            return row[0] if row else default

    async def set_setting(self, key, value):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                             "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             (key, str(value)))
            await db.commit()

    async def message_count(self):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("SELECT COUNT(*) FROM messages")
            return (await cur.fetchone())[0]
