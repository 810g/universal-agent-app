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
            CREATE TABLE IF NOT EXISTS reply_ratings (message INTEGER PRIMARY KEY, rating INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS fork_context (chat INTEGER PRIMARY KEY, through_id INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS quick_context (chat INTEGER PRIMARY KEY, first_id INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS schedules (id INTEGER PRIMARY KEY, chat INTEGER NOT NULL, body TEXT NOT NULL, due INTEGER NOT NULL, days INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS projects (folder TEXT PRIMARY KEY);
        """)
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(pending)")}
        with self.db:
            if "files" not in columns:
                self.db.execute("ALTER TABLE pending ADD COLUMN files TEXT NOT NULL DEFAULT '[]'")
            if "options" not in columns:
                self.db.execute("ALTER TABLE pending ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")
            if "position" not in columns:
                self.db.execute("ALTER TABLE pending ADD COLUMN position INTEGER")
                self.db.execute("UPDATE pending SET position=id")

    def chat(self, cid):
        row = self.db.execute("SELECT * FROM chats WHERE id=?", (cid,)).fetchone()
        return dict(row) if row else None

    def chats(self, search="", archived=False):
        return self.db.execute("""
            SELECT c.*, COALESCE(p.pinned,0) AS pinned, COALESCE(p.archived,0) AS archived FROM chats c
            LEFT JOIN chat_prefs p ON p.chat=c.id
            WHERE COALESCE(p.archived,0)=? AND (?='' OR instr(lower(c.title||' '||c.folder),lower(?))>0
            OR EXISTS (SELECT 1 FROM messages m WHERE m.chat=c.id AND instr(lower(m.body),lower(?))>0))
            ORDER BY pinned DESC,c.touched DESC,c.id DESC
        """, (archived, search, search, search)).fetchall()

    def messages(self, chat):
        return self.db.execute("""SELECT m.*, COALESCE(r.rating,0) AS rating FROM messages m
            LEFT JOIN reply_ratings r ON r.message=m.id WHERE m.chat=? ORDER BY m.id""", (chat,))

    def rate(self, message, rating):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO reply_ratings VALUES(?,?)", (message, rating))

    def remember_project(self, folder):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO projects VALUES(?)", (folder,))

    def projects(self):
        return [r[0] for r in self.db.execute("SELECT folder FROM projects UNION SELECT folder FROM chats ORDER BY folder")]

    def fork(self, chat, through_id):
        with self.db:
            source = self.db.execute("SELECT folder,title FROM chats WHERE id=?", (chat,)).fetchone()
            if not source or not self.db.execute("SELECT 1 FROM messages WHERE chat=? AND id=?", (chat, through_id)).fetchone():
                raise ValueError("这条消息不在当前对话中。")
            cid = self.db.execute("INSERT INTO chats(folder,title) VALUES(?,?)",
                                  (source["folder"], source["title"] + " · 分支")).lastrowid
            self.db.execute("""INSERT INTO messages(chat,role,body) SELECT ?,role,body FROM messages
                            WHERE chat=? AND id<=? ORDER BY id""", (cid, chat, through_id))
            end = self.db.execute("SELECT max(id) FROM messages WHERE chat=?", (cid,)).fetchone()[0]
            self.db.execute("INSERT INTO fork_context VALUES(?,?)", (cid, end))
        return cid

    def visible_messages(self, chat, start=0, end=None):
        rows = self.db.execute("""SELECT role,body FROM messages WHERE chat=? AND id>=?
            AND (? IS NULL OR id<=?) ORDER BY id""", (chat, start, end, end))
        answers = []
        for role, body in rows:
            if role == "user":
                yield from answers
                answers = []
                yield role, body
            elif role == "assistant":
                answers.append((role, body))
            elif role in ("tool", "activity", "tool_error"):
                answers.clear()
        yield from answers

    def last_turn_used_tools(self, chat):
        row = self.db.execute("""SELECT 1 FROM messages WHERE chat=? AND role='tool' AND id>(
            SELECT COALESCE(MAX(id),0) FROM messages WHERE chat=? AND role='user') LIMIT 1""", (chat, chat)).fetchone()
        return row is not None

    def quick_prompt(self, chat, prompt, start=0):
        # Read backwards only as far as the four most recent visible messages.
        recent = []
        before_tool = False
        rows = self.db.execute("SELECT role,substr(body,1,1200) FROM messages WHERE chat=? AND id>=? ORDER BY id DESC",
                               (chat, start))
        for role, body in rows:
            if role == "user":
                before_tool = False
            elif role in ("tool", "activity", "tool_error"):
                before_tool = True
            if role == "user" or (role == "assistant" and not before_tool):
                recent.append({"role":role, "text":body})
                if len(recent) == 4:
                    break
        return self.with_context(list(reversed(recent)), prompt)

    @staticmethod
    def with_context(recent, prompt):
        if not recent:
            return prompt
        prefix = {"type":"text", "text":"上文节选，供理解追问：\n" + json.dumps(recent, ensure_ascii=False)}
        return [prefix, *(prompt if isinstance(prompt, list) else [{"type":"text", "text":prompt}])]

    def fork_prompt(self, chat, prompt):
        fork = self.db.execute("SELECT through_id FROM fork_context WHERE chat=?", (chat,)).fetchone()
        quick = self.db.execute("SELECT first_id FROM quick_context WHERE chat=?", (chat,)).fetchone()
        if quick:
            prompt = self.quick_prompt(chat, prompt, quick[0])
        if fork:
            recent = [{"role": r, "text": b} for r, b in self.visible_messages(chat, end=fork[0])]
            prompt = self.with_context(recent, prompt)
        return prompt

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
            mid = self.db.execute("INSERT INTO messages(chat,role,body) VALUES(?,?,?)", (chat, role, body)).lastrowid
            self.db.execute("UPDATE chats SET touched=CURRENT_TIMESTAMP WHERE id=?", (chat,))
        return mid

    def enqueue(self, chat, body, files=(), options=None):
        with self.db:
            self.db.execute("""INSERT INTO pending(chat,body,files,options,position)
                SELECT ?,?,?,?,COALESCE(MAX(position),0)+1 FROM pending WHERE chat=?""",
                (chat, body, json.dumps(files), json.dumps(options or {}), chat))

    def pending(self, chat):
        return self.db.execute("SELECT * FROM pending WHERE chat=? ORDER BY position,id", (chat,))

    def edit_pending(self, chat, item, body):
        with self.db:
            self.db.execute("UPDATE pending SET body=? WHERE id=? AND chat=?", (body, item, chat))

    def move_pending(self, chat, item, step):
        with self.db:
            self.db.execute("UPDATE pending SET position=position WHERE id=? AND chat=?", (item, chat))
            rows = list(self.pending(chat))
            for i, row in enumerate(rows):
                if row["id"] == item and 0 <= i + step < len(rows):
                    other = rows[i + step]
                    self.db.executemany("UPDATE pending SET position=? WHERE id=?",
                                        [(row["position"], other["id"]), (other["position"], item)])
                    break

    def withdraw(self, chat, item):
        with self.db:
            self.db.execute("DELETE FROM pending WHERE chat=? AND id=?", (chat, item))

    def begin_next(self, chat, item, display, quick=False):
        with self.db:
            deleted = self.db.execute("""DELETE FROM pending WHERE id=? AND id=(
                SELECT id FROM pending WHERE chat=? ORDER BY position,id LIMIT 1)""", (item, chat))
            if not deleted.rowcount:
                return False
            mid = self.db.execute("INSERT INTO messages(chat,role,body) VALUES(?,'user',?)", (chat, display)).lastrowid
            if quick:
                self.db.execute("INSERT OR IGNORE INTO quick_context VALUES(?,?)", (chat, mid))
            self.db.execute("UPDATE chats SET touched=CURRENT_TIMESTAMP WHERE id=?", (chat,))
            return True

    def set_session(self, chat, session):
        with self.db:
            self.db.execute("UPDATE chats SET session=? WHERE id=?", (session, chat))
            self.db.execute("DELETE FROM quick_context WHERE chat=?", (chat,))
            self.db.execute("DELETE FROM fork_context WHERE chat=?", (chat,))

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
