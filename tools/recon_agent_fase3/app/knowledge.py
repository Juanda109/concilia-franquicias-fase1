import sqlite3
from pathlib import Path
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, uri TEXT NOT NULL, version TEXT NOT NULL,
 status TEXT NOT NULL, sensitivity TEXT NOT NULL, allowed_roles TEXT NOT NULL,
 source_date TEXT NOT NULL, body TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(id UNINDEXED,title,body, tokenize='unicode61');
"""

class KnowledgeBase:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript(SCHEMA)

    def connect(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def upsert(self, *, doc_id: str, title: str, uri: str, version: str, status: str,
               sensitivity: str, allowed_roles: Iterable[str], source_date: str, body: str) -> None:
        roles = ",".join(sorted(set(allowed_roles)))
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?,?,?)",
                      (doc_id,title,uri,version,status,sensitivity,roles,source_date,body))
            c.execute("DELETE FROM documents_fts WHERE id=?", (doc_id,))
            c.execute("INSERT INTO documents_fts(id,title,body) VALUES (?,?,?)", (doc_id,title,body))

    def search(self, query: str, roles: Iterable[str], limit: int = 5) -> list[dict]:
        terms = [x for x in query.replace('"',' ').split() if x]
        if not terms:
            return []
        safe_query = " OR ".join('"'+t.replace('"','')+'"' for t in terms[:12])
        role_set = set(roles)
        with self.connect() as c:
            rows = c.execute("""SELECT d.*, bm25(documents_fts) score FROM documents_fts
                JOIN documents d ON d.id=documents_fts.id
                WHERE documents_fts MATCH ? ORDER BY score LIMIT ?""", (safe_query, max(1,min(limit*3,20)))).fetchall()
        out=[]
        for r in rows:
            permitted=set(filter(None,r['allowed_roles'].split(',')))
            if not permitted.intersection(role_set) and "*" not in permitted:
                continue
            out.append({"id":r['id'],"title":r['title'],"uri":r['uri'],"version":r['version'],"status":r['status'],"source_date":r['source_date'],"excerpt":r['body'][:1800]})
            if len(out)>=limit: break
        return out
