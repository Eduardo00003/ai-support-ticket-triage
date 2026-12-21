import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connection() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS tickets (
                id TEXT PRIMARY KEY, subject TEXT NOT NULL, description TEXT NOT NULL,
                status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                result TEXT, error TEXT, provider TEXT, created_at REAL NOT NULL,
                lease_until REAL NOT NULL DEFAULT 0, lease_token TEXT)''')

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def decode(row):
        if row is None:
            return None
        result = dict(row)
        result.pop("lease_token", None)
        result["result"] = json.loads(result["result"]) if result["result"] else None
        return result

    def submit(self, ticket):
        ticket_id = str(uuid.uuid4())
        with self.connection() as conn:
            conn.execute("INSERT INTO tickets(id, subject, description, status, created_at) VALUES(?,?,?,'queued',?)",
                         (ticket_id, ticket.subject, ticket.description, time.time()))
        return self.get(ticket_id)

    def get(self, ticket_id):
        with self.connection() as conn:
            return self.decode(conn.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone())

    def list(self, limit=100, offset=0):
        with self.connection() as conn:
            return [self.decode(row) for row in conn.execute(
                "SELECT * FROM tickets ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset))]

    def claim(self, ticket_id, provider):
        token = str(uuid.uuid4())
        now = time.time()
        with self.connection() as conn:
            count = conn.execute("""UPDATE tickets SET status='processing', lease_until=?, lease_token=?,
                error=NULL, provider=? WHERE id=? AND (status IN ('queued','failed') OR
                (status='processing' AND lease_until < ?))""",
                (now + 180, token, provider, ticket_id, now)).rowcount
        return token if count else None

    def attempt(self, ticket_id, token):
        with self.connection() as conn:
            conn.execute("UPDATE tickets SET attempts=attempts+1 WHERE id=? AND lease_token=?", (ticket_id, token))

    def finish(self, ticket_id, token, result=None, error=None):
        with self.connection() as conn:
            conn.execute("""UPDATE tickets SET status=?, result=?, error=?, lease_until=0, lease_token=NULL
                WHERE id=? AND lease_token=?""", ("completed" if result else "failed",
                json.dumps(result) if result else None, error, ticket_id, token))
