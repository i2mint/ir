"""A persisted, incremental lexical backend on SQLite FTS5 (``search(lexical="fts5")``).

The default lexical leg (:func:`ir.retrieve._bm25_backend`) tokenizes every
candidate document in memory the first time a process queries a corpus and matches
whole tokens. This backend keeps the index in one SQLite file next to the corpus
(standard library only), brings it up to date incrementally, and matches
Porter-stemmed words, optionally with the last word as a prefix (search-as-you-type).

How it stays current: a query *syncs* the index whenever the corpus's records are not
the ones it last synced from (the first query on an open corpus, or after the store was
rebuilt into). Each record's stamp is the SHA-1 of its text; records whose stamp differs
from the file's are rewritten, records gone from the corpus are deleted, the rest are not
touched. The diff and the writes are one ``BEGIN IMMEDIATE`` transaction, so processes
sharing the file take turns and a killed sync leaves the previous index intact. Results are
always cut to the current candidates. A store with no directory (an in-memory corpus) gets
an in-memory index with the same behaviour. A file written with another schema or
tokenizer is rebuilt.

Scores are SQLite's ``bm25()`` negated (higher is better); they are on a different
scale from the ``vd`` Okapi scores, so a floor calibrated for ``lexical="bm25"`` does
not apply to ``lexical="fts5"``.

Options (``search(..., lexical_options={...})``): ``prefix`` (bool, default False: the
last query word also matches longer words), ``match`` (``"any"``, default, or
``"all"``: whether a document needs one or every query word).
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

#: The index file's name inside a corpus directory.
INDEX_FILENAME = "lexical_fts5.sqlite"

#: The FTS5 tokenizer: Unicode word characters, folded, stemmed.
TOKENIZER = "porter unicode61 remove_diacritics 2"

_WORD = re.compile(r"\w+", re.UNICODE)
_SYNC_LOCK = threading.Lock()
_MATCH_MODES = {"any": " OR ", "all": " AND "}


def _stamp(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


def match_expression(
    query: str, *, prefix: bool = False, match: str = "any"
) -> str | None:
    """The FTS5 ``MATCH`` text for *query*, or ``None`` when it has no words.

    Every word is double-quoted, so user text can never be read as FTS5 syntax
    (operators, column filters, ``NEAR``). With ``prefix`` the last word gets ``*``.
    """
    if match not in _MATCH_MODES:
        raise ValueError(f"match must be one of {sorted(_MATCH_MODES)}, got {match!r}")
    words = _WORD.findall(query)
    if not words:
        return None
    terms = [f'"{w}"' for w in words]
    if prefix:
        terms[-1] += "*"
    return _MATCH_MODES[match].join(terms)


#: Bumped when the table layout changes; a file with another version is rebuilt.
SCHEMA_VERSION = 1


def drop_index(index_dir: str | Path | None) -> None:
    """Delete the index file (and its journal files) in ``index_dir``; it is derived.

    Used when records were rewritten, so that text the corpus no longer holds (a
    secret redacted by a later build) does not stay in the file's pages.
    """
    if index_dir is None:
        return
    path = str(Path(index_dir) / INDEX_FILENAME)
    try:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(path + suffix).unlink(missing_ok=True)
    except OSError:  # Windows will not delete a file another connection holds open
        try:
            db = sqlite3.connect(path, timeout=5, isolation_level=None)
            try:
                db.execute("PRAGMA secure_delete=ON")
                for table in ("fts", "rec", "meta"):
                    db.execute(f"DROP TABLE IF EXISTS {table}")
                db.execute("VACUUM")
            finally:
                db.close()
        except sqlite3.Error:
            pass  # best effort: the next fts5 search syncs and scrubs what is left


def _write_rows(
    db: sqlite3.Connection, *, drop: Sequence[int], put: Mapping[str, str]
) -> None:
    """Delete the rows ``drop`` (rowids), then add ``put`` (``{record id: text}``).

    FTS5 only marks a deleted row: its words stay in the file until the index's segments
    are merged, which ``optimize`` does at once (0.7 s for a 90 MB file).
    """
    rowids = [(rowid,) for rowid in drop]
    db.executemany("DELETE FROM fts WHERE rowid=?", rowids)
    db.executemany("DELETE FROM rec WHERE rowid=?", rowids)
    for rid, text in put.items():
        cur = db.execute(
            "INSERT INTO rec(record_id, stamp) VALUES (?, ?)", (rid, _stamp(text))
        )
        db.execute("INSERT INTO fts(rowid, text) VALUES (?, ?)", (cur.lastrowid, text))
    if rowids:
        db.execute("INSERT INTO fts(fts) VALUES('optimize')")


def apply_changes(
    index_dir: str | Path | None,
    record_ids: Collection[str],
    *,
    text_of: Callable[[str], str],
) -> None:
    """Bring the index file in ``index_dir``, if there is one, up to a build's changes.

    ``record_ids`` were removed or rewritten; ``text_of(record_id)`` is the text one has
    now (a ``KeyError`` when it is gone). Only records the file holds are touched: the
    words of a pruned or edited document leave it now and not at the next
    ``lexical="fts5"`` search, which adds the new records. A record whose text is the same
    is left alone, so a corpus already open keeps finding it. A file that another process
    holds locked is left to that next search; one that cannot be read is dropped, since it
    is derived.
    """
    if index_dir is None or not record_ids:
        return
    path = Path(index_dir) / INDEX_FILENAME
    if not path.exists():
        return
    try:
        db = _connect(str(path))
        try:
            db.execute("BEGIN IMMEDIATE")
            drop, put = [], {}
            rows = db.execute("SELECT rowid, record_id, stamp FROM rec").fetchall()
            for rowid, rid, stamp in rows:
                if rid not in record_ids:
                    continue
                try:
                    text = text_of(rid)
                except KeyError:
                    drop.append(rowid)
                    continue
                if _stamp(text) != stamp:
                    drop.append(rowid)
                    put[rid] = text
            _write_rows(db, drop=drop, put=put)
            db.execute("COMMIT")
        finally:
            db.close()  # an open transaction is rolled back
    except (sqlite3.Error, RuntimeError) as error:
        if "locked" not in str(error):
            drop_index(index_dir)


def _connect(path: str) -> sqlite3.Connection:
    """Open (or create) the index file; rebuild it if its schema or tokenizer differ.

    ``isolation_level=None``: transactions are explicit (:func:`sync` takes the write
    lock with ``BEGIN IMMEDIATE`` before it reads anything).
    """
    db = sqlite3.connect(
        path, check_same_thread=False, timeout=30, isolation_level=None
    )
    # Deleted text is overwritten with zeros, not left in free pages.
    db.execute("PRAGMA secure_delete=ON")
    layout = f"{SCHEMA_VERSION}:{TOKENIZER}"
    try:
        db.execute("CREATE TABLE IF NOT EXISTS meta(layout TEXT)")
        row = db.execute("SELECT layout FROM meta").fetchone()
        if row is not None and row[0] != layout:  # an older schema or tokenizer
            for table in ("fts", "rec", "meta"):
                db.execute(f"DROP TABLE IF EXISTS {table}")
            db.execute("CREATE TABLE meta(layout TEXT)")
            row = None
        if row is None:
            db.execute("INSERT INTO meta VALUES (?)", (layout,))
        db.execute(
            "CREATE TABLE IF NOT EXISTS rec (rowid INTEGER PRIMARY KEY, "
            "record_id TEXT UNIQUE NOT NULL, stamp TEXT NOT NULL)"
        )
        db.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5("
            f"text, tokenize='{TOKENIZER}', prefix='2 3')"
        )
    except sqlite3.OperationalError as e:
        db.close()
        raise RuntimeError(
            f"lexical='fts5' needs a Python whose SQLite has FTS5 (and SQLite >= 3.27 "
            f"for the tokenizer {TOKENIZER!r}); this one is {sqlite3.sqlite_version}: {e}. "
            "Use lexical='bm25' (the default)."
        ) from e
    except sqlite3.Error:  # not a database: Windows cannot delete it while it is open
        db.close()
        raise
    return db


def sync(db: sqlite3.Connection, ids: Sequence[str], metas: Sequence[Mapping]) -> dict:
    """Make the index equal to ``(ids, metas)``; returns ``{added, changed, removed, kept}``.

    The whole diff runs inside one ``BEGIN IMMEDIATE`` transaction, read included, so
    two processes syncing the same file take turns (the second finds nothing to do)
    and a killed sync leaves the previous index intact.
    """
    wanted = {rid: m["text"] for rid, m in zip(ids, metas, strict=True)}
    db.execute("BEGIN IMMEDIATE")
    try:
        have = {rid: (rowid, st) for rowid, rid, st in db.execute("SELECT * FROM rec")}
        gone = [rid for rid in have if rid not in wanted]
        changed = [
            rid
            for rid, (_, st) in have.items()
            if rid in wanted and st != _stamp(wanted[rid])
        ]
        new = [rid for rid in wanted if rid not in have]
        _write_rows(
            db,
            drop=[have[rid][0] for rid in gone + changed],
            put={rid: wanted[rid] for rid in new + changed},
        )
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return {
        "added": len(new),
        "changed": len(changed),
        "removed": len(gone),
        "kept": len(wanted) - len(new) - len(changed),
    }


def _index_for(corpus, ids, metas) -> tuple[sqlite3.Connection, threading.Lock]:
    """The index connection for *corpus*, synced to its *current* records.

    The connection is cached on the corpus instance together with the ``metas`` list
    it was synced from. The store hands out a new list whenever its records change
    (a rebuild into the same store, a refresh), so a different list means the index is
    stale and is synced again, under the lock that queries take.
    """
    cached = getattr(corpus, "_fts5_index", None)
    if cached is not None and cached[2] is metas:
        return cached[0], cached[1]
    with _SYNC_LOCK:  # single-flight per process; across processes see sync()
        cached = getattr(corpus, "_fts5_index", None)
        if cached is None:
            index_dir = getattr(corpus.store, "index_dir", None)
            if index_dir is None:
                path = ":memory:"
            else:
                Path(index_dir).mkdir(parents=True, exist_ok=True)
                path = str(Path(index_dir) / INDEX_FILENAME)
            db, lock = _connect(path), threading.Lock()
        else:
            db, lock = cached[0], cached[1]
        with lock:
            sync(db, ids, metas)
        cached = (db, lock, metas)
        try:
            corpus._fts5_index = cached
        except Exception:
            pass
    return db, lock


def fts5_backend(
    corpus,
    ids: Sequence[str],
    metas: Sequence[Mapping],
    candidates: Sequence[int],
    query: str,
    *,
    fetch: int,
    cache_key: Any = None,
    options: Mapping[str, Any] | None = None,
) -> list[tuple[str, float]]:
    """A :data:`ir.retrieve.LexicalBackend` over the persisted FTS5 index."""
    opts = dict(options or {})
    unknown = set(opts) - {"prefix", "match"}
    if unknown:
        raise ValueError(f"unknown fts5 options {sorted(unknown)}; use prefix, match")
    expr = match_expression(
        query, prefix=bool(opts.get("prefix", False)), match=opts.get("match", "any")
    )
    if expr is None:
        return []
    db, lock = _index_for(corpus, ids, metas)
    everything = len(candidates) == len(ids)
    with lock:
        if everything:
            rows = db.execute(
                "SELECT rec.record_id, bm25(fts) AS s FROM fts JOIN rec ON rec.rowid=fts.rowid "
                "WHERE fts MATCH ? ORDER BY s LIMIT ?",
                (expr, fetch),
            ).fetchall()
        else:
            db.execute(
                "CREATE TEMP TABLE IF NOT EXISTS cand(record_id TEXT PRIMARY KEY)"
            )
            db.execute("DELETE FROM cand")
            db.executemany(
                "INSERT INTO cand VALUES (?)", [(ids[j],) for j in candidates]
            )
            rows = db.execute(
                "SELECT rec.record_id, bm25(fts) AS s FROM fts JOIN rec ON rec.rowid=fts.rowid "
                "WHERE fts MATCH ? AND rec.record_id IN (SELECT record_id FROM cand) "
                "ORDER BY s LIMIT ?",
                (expr, fetch),
            ).fetchall()
    current = set(ids[j] for j in candidates)  # never trust the file to equal `ids`
    return [(rid, -float(s)) for rid, s in rows if rid in current]
