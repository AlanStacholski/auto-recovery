"""Histórico persistente (SQLite): incidentes de caos e eventos do motor.

Base para os gráficos do painel e para os relatórios PDF/Excel.
"""
import sqlite3
import statistics
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    target       TEXT NOT NULL,
    type         TEXT NOT NULL,
    origin       TEXT NOT NULL,            -- caos | manual
    started_at   REAL NOT NULL,
    recovered_at REAL,
    duration     REAL,
    outcome      TEXT NOT NULL DEFAULT 'pending'  -- pending | recovered | failed
);
CREATE INDEX IF NOT EXISTS ix_inc_started ON incidents(started_at);
CREATE TABLE IF NOT EXISTS events (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     REAL NOT NULL,
    target TEXT NOT NULL,
    level  TEXT NOT NULL,
    msg    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ev_ts ON events(ts);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def percentile(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


class Storage:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('created_at', ?)", (str(time.time()),))
            # incidentes que ficaram abertos num encerramento anterior
            self.db.execute("UPDATE incidents SET outcome='failed' WHERE outcome='pending'")
            self.db.commit()
        self.created_at = float(self.db.execute("SELECT value FROM meta WHERE key='created_at'").fetchone()[0])

    # ---- escrita --------------------------------------------------------
    def open_incident(self, target, type_, origin, started_at) -> int:
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO incidents(target,type,origin,started_at) VALUES (?,?,?,?)",
                (target, type_, origin, started_at))
            self.db.commit()
            return cur.lastrowid

    def close_incident(self, inc_id, outcome, recovered_at=None, duration=None):
        with self.lock:
            self.db.execute("UPDATE incidents SET outcome=?, recovered_at=?, duration=? WHERE id=?",
                            (outcome, recovered_at, duration, inc_id))
            self.db.commit()

    def add_event(self, ts, target, level, msg):
        with self.lock:
            self.db.execute("INSERT INTO events(ts,target,level,msg) VALUES (?,?,?,?)", (ts, target, level, msg))
            self.db.commit()

    # ---- leitura ----------------------------------------------------------
    def incidents(self, since, until=None):
        until = until or time.time()
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM incidents WHERE started_at BETWEEN ? AND ? ORDER BY started_at", (since, until)
            ).fetchall()
        return [dict(r) for r in rows]

    def events(self, since, until=None, limit=5000):
        until = until or time.time()
        with self.lock:
            rows = self.db.execute(
                "SELECT ts,target,level,msg FROM events WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT ?",
                (since, until, limit)).fetchall()
        return [dict(r) for r in rows]

    def summary(self, targets: list[dict], since, until=None):
        """Estatísticas por alvo na janela: falhas, MTTR, p95, disponibilidade."""
        until = until or time.time()
        start = max(since, self.created_at)   # não conta tempo antes do histórico existir
        window = max(until - start, 1)
        incs = self.incidents(since, until)
        out = []
        for t in targets:
            mine = [i for i in incs if i["target"] == t["name"]]
            durs = [i["duration"] for i in mine if i["outcome"] == "recovered"]
            down = 0.0
            for i in mine:
                end = i["recovered_at"] or until
                down += max(0.0, min(end, until) - max(i["started_at"], start))
            out.append(dict(
                target=t["name"], type=t["type"],
                injections=len(mine),
                recovered=len(durs),
                failed=sum(1 for i in mine if i["outcome"] == "failed"),
                mttr=round(statistics.fmean(durs), 2) if durs else None,
                p95=round(percentile(durs, 0.95), 2) if durs else None,
                min=round(min(durs), 2) if durs else None,
                max=round(max(durs), 2) if durs else None,
                downtime=round(down, 1),
                availability=round(100 * (1 - down / window), 3),
            ))
        return out
