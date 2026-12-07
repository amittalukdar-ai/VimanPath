"""The aircraft database: registration and type for each 24-bit address, and the
safety flags (military, special interest, privacy) that keep some aircraft hidden.

The data is the community database used by tar1090/readsb (maintained by
Mictronics, published at https://github.com/wiedehopf/tar1090-db). VimanPath does
not include it: the user downloads it once from inside the app (about 9 MB), and
it is stored as a small SQLite file in %APPDATA%\\VimanPath.

Each CSV line:  icao;registration;type;flags;description;year;owner;
flags is a string of 0/1: [0] military, [1] interesting, [2] PIA, [3] LADD.
Owner names are never stored: they can belong to private persons.
"""

from __future__ import annotations

import gzip
import io
import os
import sqlite3
import time
import urllib.request

from .config import data_dir

DB_URL = "https://github.com/wiedehopf/tar1090-db/raw/refs/heads/csv/aircraft.csv.gz"
USER_AGENT = "VimanPath/1.0 (educational aircraft tracker; https://github.com/amittalukdar-ai)"
MAX_AGE_DAYS = 30

FLAG_MILITARY, FLAG_INTERESTING, FLAG_PIA, FLAG_LADD = 1, 2, 4, 8


def flags_from_text(text: str) -> int:
    value = 0
    for i, bit in enumerate((FLAG_MILITARY, FLAG_INTERESTING, FLAG_PIA, FLAG_LADD)):
        if len(text) > i and text[i] == "1":
            value |= bit
    return value


class AircraftDB:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.path.join(data_dir(), "aircraft.sqlite")
        self.conn: sqlite3.Connection | None = None
        self.flagged: dict[int, int] = {}
        self.count = 0
        self.updated = 0.0
        self._cache: dict[int, tuple | None] = {}

    # ----------------------------------------------------------- state
    @property
    def ready(self) -> bool:
        return self.conn is not None and self.count > 0

    def age_days(self) -> float | None:
        return (time.time() - self.updated) / 86400.0 if self.updated else None

    def load(self) -> bool:
        self.close()
        if not os.path.exists(self.path):
            return False
        try:
            conn = sqlite3.connect(self.path)
            self.count = conn.execute("SELECT COUNT(*) FROM ac").fetchone()[0]
            self.flagged = dict(conn.execute("SELECT icao, flags FROM ac WHERE flags != 0"))
            row = conn.execute("SELECT value FROM meta WHERE key = 'updated'").fetchone()
            self.updated = float(row[0]) if row else os.path.getmtime(self.path)
            self.conn = conn
            self._cache.clear()
            return True
        except (sqlite3.Error, OSError, ValueError):
            self.close()
            return False

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except sqlite3.Error:
                pass
        self.conn = None
        self.count = 0
        self.flagged = {}
        self._cache.clear()

    # ---------------------------------------------------------- lookups
    def flags(self, icao: int) -> int:
        return self.flagged.get(icao, 0)

    def lookup(self, icao: int):
        """(registration, type code, description, flags) or None if unknown."""
        if icao in self._cache:
            return self._cache[icao]
        row = None
        if self.conn is not None:
            try:
                row = self.conn.execute("SELECT reg, type, descr, flags FROM ac WHERE icao = ?", (icao,)).fetchone()
            except sqlite3.Error:
                row = None
        if len(self._cache) > 20000:
            self._cache.clear()
        self._cache[icao] = row
        return row

    # --------------------------------------------------- download/import
    @staticmethod
    def download(progress=None, url: str = DB_URL) -> bytes:
        """Fetch the compressed CSV (runs in a background thread)."""
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            chunks, got = [], 0
            while True:
                block = resp.read(65536)
                if not block:
                    break
                chunks.append(block)
                got += len(block)
                if progress:
                    progress(got, total)
        return b"".join(chunks)

    def import_csv_gz(self, data: bytes) -> int:
        """Build the SQLite file from the compressed CSV. Returns the number of aircraft."""
        text = gzip.GzipFile(fileobj=io.BytesIO(data)).read().decode("utf-8", errors="replace")
        rows = []
        for line in text.splitlines():
            parts = line.split(";")
            if len(parts) < 4:
                continue
            try:
                icao = int(parts[0], 16)
            except ValueError:
                continue
            descr = parts[4] if len(parts) > 4 else ""
            rows.append((icao, parts[1].strip(), parts[2].strip(), flags_from_text(parts[3].strip()),
                         descr.strip()))
        if len(rows) < 1000:
            raise ValueError("database looks incomplete")
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        conn = sqlite3.connect(tmp)
        try:
            conn.execute("CREATE TABLE ac (icao INTEGER PRIMARY KEY, reg TEXT, type TEXT, flags INTEGER, descr TEXT)")
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.executemany("INSERT OR REPLACE INTO ac VALUES (?, ?, ?, ?, ?)", rows)
            conn.execute("INSERT INTO meta VALUES ('updated', ?)", (str(time.time()),))
            conn.execute("INSERT INTO meta VALUES ('source', ?)", (DB_URL,))
            conn.commit()
        finally:
            conn.close()
        self.close()
        os.replace(tmp, self.path)
        return len(rows)
