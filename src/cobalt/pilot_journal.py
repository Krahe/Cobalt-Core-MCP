"""Private, bounded pilot notes. The host selects the directory and supplies game pixels.

One SQLite database per pilot. Only inserts are exposed. IDs are random, ordering
is by commit, and readers see a consistent page even during another host's write.
The host checks the directory's ancestors. This is local storage under the same
OS account, with no protection against a malicious process acting as that user.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import struct
import unicodedata
import zlib


KINDS = ("highlight", "plan", "tactic", "strategy", "meta")
MAX_ENTRIES = 2000
MAX_PHOTO = 4 * 1024 * 1024
MAX_PHOTOS = 64 * 1024 * 1024
MAX_DATABASE = 96 * 1024 * 1024
_NAME = "journal.sqlite3"
_SCHEMA = """CREATE TABLE entries (
    seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, date TEXT NOT NULL,
    kind TEXT NOT NULL, body TEXT NOT NULL, result TEXT UNIQUE,
    png BLOB, photo_hash TEXT, checksum TEXT NOT NULL
) STRICT"""
_INVALID = "Journal storage is unavailable or damaged."
_FULL = "Journal storage is full. Existing entries have been retained."
_NO_PHOTO = "No journal picture is available for that entry."
_FIELDS = {"won", "time", "combat_turns", "hull_damage", "seed", "ship", "difficulty", "crew"}
_PRIVATE = re.compile(
    r"[a-z]:[\\/]|\\\\|(?:^|[\s\"'=(])/[^\s]|file://"
    r"|\b(?:frame[ _-]?token|frame_sequence|receipt_session|receipt_format|session_id|"
    r"state_seq|png_sha256|used_receipt|expires_after_seconds|advance-v1)\b"
    r"|\b(?:password|passwd|api[ _-]?key|access[ _-]?token|private[ _-]?key)\b"
    r"""|\b(?:secret|authorization|token)["']?\s*(?:[:=]|\bis\b)|\bbearer\s+\S+"""
    r"|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{6,}|\b[0-9a-f]{32,}\b",
    re.I)


class JournalError(Exception):
    """Only fixed, public messages may cross the tool boundary."""


def _check_id(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{32}", value):
        raise JournalError("Invalid journal entry ID.")


def _plain(text, maximum):
    if (type(text) is not str or not 1 <= len(text) <= maximum or not text.strip(" \u200c\u200d").strip()
            or any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp", "Cf")
                   and c not in "\u200c\u200d" for c in text)):
        raise JournalError(f"Use one line of 1 to {maximum} visible characters.")
    if _PRIVATE.search(unicodedata.normalize("NFKC", text)):
        raise JournalError("Leave out credentials, file paths and game receipts.")
    return text


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _flight(data):
    # Match the validated RunSummary projection. Never store the containing scene.
    if (type(data) is not dict or set(data) != _FIELDS or type(data["won"]) is not bool
            or type(data["time"]) is not str
            or not re.fullmatch(r"[0-9]{1,8}(?::[0-5][0-9]){1,2}", data["time"])
            or any(type(data[k]) is not int or not 0 <= data[k] <= 0xffffffff
                   for k in ("combat_turns", "hull_damage", "seed"))
            or type(data["crew"]) is not list or not 1 <= len(data["crew"]) <= 3):
        raise JournalError("Invalid flight result.")
    for label in (data["ship"], data["difficulty"], *data["crew"]):
        _plain(label, 256)
    outcome = "Win" if data["won"] else "Loss"
    return (f"{outcome} · {data['ship']} · {data['difficulty']} · {', '.join(data['crew'])}"
            f" · {data['time']} · {data['combat_turns']} combat turns"
            f" · {data['hull_damage']} hull damage · seed {data['seed']}")


def _check_png(png):
    """Only metadata-free, non-interlaced 8-bit RGB(A) captures from the host."""
    bad = "Use a valid game screenshot of at most 4 MiB."
    if (type(png) is not bytes or len(png) > MAX_PHOTO
            or not png.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or len(png) < 45):
        raise JournalError(bad)
    width, height, depth, color, compression, filtering, interlace = struct.unpack_from(">IIBBBBB", png, 16)
    if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 16_777_216
            or depth != 8 or color not in (2, 6) or compression or filtering or interlace):
        raise JournalError(bad)
    pos = 8
    compressed = bytearray()
    for _ in range(1024):
        if pos + 12 > len(png):
            raise JournalError(bad)
        size, tag = struct.unpack_from(">I4s", png, pos)
        end = pos + 8 + size
        if end + 4 > len(png) or zlib.crc32(png[pos+4:end]) != int.from_bytes(png[end:end+4]):
            raise JournalError(bad)
        if tag == b"IDAT":
            compressed.extend(png[pos+8:end])
        elif tag == b"IEND" and not size and end + 4 == len(png):
            break
        elif pos != 8:
            raise JournalError(bad)
        pos = end + 4
    else:
        raise JournalError(bad)
    stride = 1 + width * (3 if color == 2 else 4)
    decoder = zlib.decompressobj()
    try:
        pixels = decoder.decompress(compressed, height * stride + 1)
    except zlib.error:
        raise JournalError(bad) from None
    if (len(pixels) != height * stride or not decoder.eof or decoder.unused_data
            or any(f > 4 for f in pixels[::stride])):
        raise JournalError(bad)


def _redirected(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _check_store(directory):
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or _redirected(info):
        raise JournalError(_INVALID)
    present = False
    with os.scandir(directory) as files:
        for item in files:
            if item.name not in (_NAME, _NAME + "-journal"):
                raise JournalError(_INVALID)
            try:
                info = os.lstat(item.path)
            except FileNotFoundError:  # Another writer committed and removed the rollback journal.
                continue
            if (_redirected(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_size > MAX_DATABASE):
                raise JournalError(_INVALID)
            present |= item.name == _NAME
    return present


def _entry(row):
    ident, date, kind, body, result, size, photo_hash, checksum = row
    _check_id(ident)
    if (not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", date)
            or (size is None) != (photo_hash is None)
            or size is not None and (kind != "highlight" or not 0 < size <= MAX_PHOTO)
            or hashlib.sha256(_json(row[:-1]).encode()).hexdigest() != checksum):
        raise JournalError(_INVALID)
    entry = dict(id=ident, date=date, kind=kind, text=body, photo=size is not None)
    if kind == "flight":
        data = json.loads(result)
        if _flight(data) != body or _json(data) != result:
            raise JournalError(_INVALID)
        entry["run_result"] = data
    elif kind not in KINDS or result is not None:
        raise JournalError(_INVALID)
    else:
        _plain(body, 1000)
    return entry


_COLUMNS = "id,date,kind,body,result,length(png),photo_hash,checksum"


class Journal:
    def __init__(self, directory: Path):
        self._directory = directory
        try:
            _check_store(directory)
        except OSError:
            raise JournalError(_INVALID) from None

    @contextmanager
    def _db(self, write=False):
        try:
            if not _check_store(self._directory) and not write:
                yield None
                return
            with closing(sqlite3.connect(self._directory / _NAME, isolation_level=None)) as db:
                db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
                db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_PHOTO + 32768)
                db.execute("PRAGMA temp_store=MEMORY")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                schema = db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchmany(2)
                if not schema and write:
                    db.execute(_SCHEMA)
                elif schema and schema != [(_SCHEMA,)]:
                    raise JournalError(_INVALID)
                if write:
                    page_size = db.execute("PRAGMA page_size").fetchone()[0]
                    db.execute(f"PRAGMA max_page_count={MAX_DATABASE // page_size}")
                yield db if schema or write else None
                db.commit()
        except sqlite3.Error as exc:
            if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                raise JournalError(_FULL) from None
            raise JournalError(_INVALID) from None
        except (OSError, ValueError, TypeError, RecursionError):
            raise JournalError(_INVALID) from None

    def add(self, kind, text, *, png=None):
        if kind not in KINDS or (png is not None and kind != "highlight"):
            raise JournalError("Choose a note category. Only highlights can include a game picture.")
        _plain(text, 1000)
        if png is not None:
            _check_png(png)
        return self._insert(kind, text, None, png)

    def record_result(self, data, *, opening=False):
        return self._insert("flight", _flight(data), _json(data), None,
                            returning_loss=opening and not data["won"])

    def _insert(self, kind, body, result, png, *, returning_loss=False):
        with self._db(write=True) as db:
            if result is not None:
                row = db.execute(f"SELECT {_COLUMNS} FROM entries WHERE result=?", (result,)).fetchone()
                if row:
                    return dict(id=_entry(row)["id"], saved=False, kind=kind, photo=False)
                # On reopening a defeated crew, the game can replay the
                # summary with a later clock. Require the latest flight,
                # no observed gameplay yet, and every other field identical.
                if returning_loss:
                    previous = db.execute(
                        f"SELECT {_COLUMNS} FROM entries WHERE kind='flight' ORDER BY seq DESC LIMIT 1"
                    ).fetchone()
                    if previous:
                        prior = _entry(previous)
                        current = json.loads(result)
                        if dict(prior["run_result"], time=current["time"]) == current:
                            return dict(id=prior["id"], saved=False, kind=kind, photo=False,
                                        note="Reopened defeat. Only the clock changed. Kept the original time.")
            count, used = db.execute("SELECT count(*),coalesce(sum(length(png)),0) FROM entries").fetchone()
            if count >= MAX_ENTRIES:
                raise JournalError(_FULL)
            if png and used + len(png) > MAX_PHOTOS:
                raise JournalError("Journal picture storage is full. Save this highlight without a picture.")
            ident = secrets.token_hex(16)
            date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            digest = hashlib.sha256(png).hexdigest() if png else None
            fields = (ident, date, kind, body, result, len(png) if png else None, digest)
            checksum = hashlib.sha256(_json(fields).encode()).hexdigest()
            db.execute("INSERT INTO entries VALUES(NULL,?,?,?,?,?,?,?,?)",
                       (ident, date, kind, body, result, png, digest, checksum))
            return dict(id=ident, kind=kind, saved=True, photo=png is not None)

    def read(self, kind=None, query="", limit=5, before=None):
        if kind is not None and kind not in (*KINDS, "flight"):
            raise JournalError("Unknown journal category.")
        if type(limit) is not int or not 1 <= limit <= 10:
            raise JournalError("Choose a journal page size from 1 to 10.")
        if query != "":
            _plain(query, 128)
        if before is not None:
            _check_id(before)
        needle = query.casefold()
        entries = []
        with self._db() as db:
            cursor = MAX_ENTRIES + 1
            if before is not None:
                found = db and db.execute("SELECT seq FROM entries WHERE id=?", (before,)).fetchone()
                if not found:
                    raise JournalError("Unknown journal cursor.")
                cursor = found[0]
            if db:
                for row in db.execute(f"SELECT {_COLUMNS} FROM entries WHERE seq < ? "
                                      "AND (? IS NULL OR kind=?) ORDER BY seq DESC", (cursor, kind, kind)):
                    entry = _entry(row)
                    if needle in entry["text"].casefold():
                        if len(entries) == limit:
                            return dict(entries=entries, next_before=entries[-1]["id"])
                        entries.append(entry)
        return dict(entries=entries, next_before=None)

    def picture(self, entry_id):
        _check_id(entry_id)
        with self._db() as db:
            row = db and db.execute(f"SELECT {_COLUMNS},png FROM entries WHERE id=?", (entry_id,)).fetchone()
            if not row or not _entry(row[:-1])["photo"]:
                raise JournalError(_NO_PHOTO)
            png = row[-1]
            if hashlib.sha256(png).hexdigest() != row[6]:
                raise JournalError(_INVALID)
            _check_png(png)
            return png
