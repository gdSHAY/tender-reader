import json
import sqlite3
import psutil
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "tenders.sqlite3"
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            conn.execute("""CREATE TABLE IF NOT EXISTS document_parse_jobs (
                document_id TEXT PRIMARY KEY, pid INTEGER NOT NULL, started REAL NOT NULL)""")

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db, timeout=30)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def put(self, doc, *, parsing=False):
        with self.connect() as conn:
            conn.execute("INSERT INTO documents VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                         (doc["id"], json.dumps(doc, ensure_ascii=False)))

            if parsing:
                worker = psutil.Process()
                conn.execute("INSERT OR REPLACE INTO document_parse_jobs VALUES (?, ?, ?)",
                             (doc["id"], worker.pid, worker.create_time()))
            else:
                conn.execute("DELETE FROM document_parse_jobs WHERE document_id=?", (doc["id"],))

    def put_if_version(self, doc, version):
        with self.connect() as conn:
            result = conn.execute("UPDATE documents SET body=? WHERE id=? AND json_extract(body,'$.version')=?",
                                  (json.dumps(doc, ensure_ascii=False), doc["id"], version))
            return result.rowcount == 1

    def get(self, doc_id):
        with self.connect() as conn:
            row = conn.execute("SELECT body FROM documents WHERE id=?", (doc_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def summaries(self, edition):
        columns = ("name", "created", "state", "page_count", "error")
        fields = ", ".join(f"json_extract(body,'$.{key}') AS {key}" for key in columns)
        query = f"SELECT id, {fields} FROM documents"
        if edition:
            query += " WHERE coalesce(json_extract(body,'$.edition'),'engineering')=?"
        with self.connect() as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(query + " ORDER BY rowid DESC", (edition,) if edition else ())]

    def recover(self):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            pending = conn.execute("""SELECT d.id, j.pid, j.started FROM documents d
                LEFT JOIN document_parse_jobs j ON d.id=j.document_id
                WHERE json_extract(d.body,'$.state') IN ('queued','processing')""").fetchall()
            for doc_id, pid, started in pending:
                if pid is not None:
                    try:
                        if psutil.Process(pid).create_time() == started:
                            continue
                    except psutil.NoSuchProcess:
                        pass
                    except psutil.AccessDenied:
                        continue
                conn.execute("""UPDATE documents SET body=json_set(body,'$.state','error','$.error',?)
                                WHERE id=?""", ("上次解析被中断，请重新上传原 PDF。", doc_id))
                conn.execute("DELETE FROM document_parse_jobs WHERE document_id=?", (doc_id,))
