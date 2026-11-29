import json
import sqlite3
from pathlib import Path


class History:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.folder / "history.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY, folder TEXT NOT NULL, title TEXT NOT NULL,
                session TEXT, touched TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, role TEXT NOT NULL, body TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS message_chat ON messages(chat, id);
            CREATE TABLE IF NOT EXISTS pending (
                id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, body TEXT NOT NULL, files TEXT NOT NULL DEFAULT '[]');
            CREATE INDEX IF NOT EXISTS pending_chat ON pending(chat, id);
            CREATE TABLE IF NOT EXISTS chat_prefs (
                chat INTEGER PRIMARY KEY, pinned INTEGER DEFAULT 0, archived INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS drafts (key TEXT PRIMARY KEY, body TEXT NOT NULL, files TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chat_options (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(pending)")}
        with self.db:
            if "files" not in columns:
                self.db.execute("ALTER TABLE pending ADD COLUMN files TEXT NOT NULL DEFAULT '[]'")
            if "options" not in columns:
                self.db.execute("ALTER TABLE pending ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")

    def chats(self, search="", archived=False):
        return self.db.execute("""
            SELECT c.*, COALESCE(p.pinned,0) AS pinned, COALESCE(p.archived,0) AS archived FROM chats c
            LEFT JOIN chat_prefs p ON p.chat=c.id
            WHERE COALESCE(p.archived,0)=? AND (?='' OR instr(lower(c.title||' '||c.folder),lower(?))>0
            OR EXISTS (SELECT 1 FROM messages m WHERE m.chat=c.id AND instr(lower(m.body),lower(?))>0))
            ORDER BY pinned DESC,c.touched DESC,c.id DESC
        """, (archived, search, search, search)).fetchall()

    def messages(self, chat):
        return self.db.execute("SELECT role, body FROM messages WHERE chat=? ORDER BY id", (chat,))

    def create(self, folder, title):
        with self.db:
            return self.db.execute("INSERT INTO chats(folder,title) VALUES(?,?)", (folder, title)).lastrowid

    def rename(self, chat, title):
        with self.db:
            self.db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat))

    def preferences(self, chat, pinned, archived):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO chat_prefs(chat,pinned,archived) VALUES(?,?,?)",
                            (chat, pinned, archived))

    def add(self, chat, role, body):
        with self.db:
            self.db.execute("INSERT INTO messages(chat,role,body) VALUES(?,?,?)", (chat, role, body))
            self.db.execute("UPDATE chats SET touched=CURRENT_TIMESTAMP WHERE id=?", (chat,))

    def enqueue(self, chat, body, files=(), options=None):
        with self.db:
            self.db.execute("INSERT INTO pending(chat,body,files,options) VALUES(?,?,?,?)",
                            (chat, body, json.dumps(files), json.dumps(options or {})))

    def pending(self, chat):
        return self.db.execute("SELECT id,body,files,options FROM pending WHERE chat=? ORDER BY id", (chat,))

    def withdraw(self, chat, item):
        with self.db:
            self.db.execute("DELETE FROM pending WHERE chat=? AND id=?", (chat, item))

    def begin_next(self, chat, item, display):
        with self.db:
            deleted = self.db.execute("""DELETE FROM pending WHERE id=? AND id=(
                SELECT id FROM pending WHERE chat=? ORDER BY id LIMIT 1)""", (item, chat))
            if not deleted.rowcount:
                return False
            self.db.execute("INSERT INTO messages(chat,role,body) VALUES(?,'user',?)", (chat, display))
            self.db.execute("UPDATE chats SET touched=CURRENT_TIMESTAMP WHERE id=?", (chat,))
            return True

    def set_session(self, chat, session):
        with self.db:
            self.db.execute("UPDATE chats SET session=? WHERE id=?", (session, chat))

    def draft(self, key):
        row = self.db.execute("SELECT body,files FROM drafts WHERE key=?", (key,)).fetchone()
        return (row["body"], json.loads(row["files"])) if row else ("", [])

    def options(self, key):
        row = self.db.execute("SELECT value FROM chat_options WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else {}

    def save_options(self, key, options):
        if key.startswith("project:"):
            # New chats in a project share draft preferences, but each grants its own access.
            options = {k: v for k, v in options.items() if k != "access"}
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO chat_options VALUES(?,?)", (key, json.dumps(options)))

    def save_draft(self, key, text, files):
        with self.db:
            if text or files:
                self.db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?)", (key, text, json.dumps(files)))
            else:
                self.db.execute("DELETE FROM drafts WHERE key=?", (key,))
