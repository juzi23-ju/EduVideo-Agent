"""Per-asset catalog overrides; keep media intact for historical storyboards."""
import json
import sqlite3
from contextlib import closing

def overrides(root):
    path=root/"asset-overrides.sqlite3"
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path,timeout=15)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='overrides'").fetchone():
            return {}
        rows=db.execute("select id, data from overrides").fetchall()
    return {key:json.loads(data) for key,data in rows}

def update(root,key,values):
    with closing(sqlite3.connect(root/"asset-overrides.sqlite3",timeout=15)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS overrides(id TEXT PRIMARY KEY,data TEXT NOT NULL)")
        row=db.execute("SELECT data FROM overrides WHERE id=?",(key,)).fetchone()
        data=json.loads(row[0]) if row else {}
        data.update(values)
        db.execute("INSERT OR REPLACE INTO overrides VALUES (?,?)",(key,json.dumps(data,ensure_ascii=False)))