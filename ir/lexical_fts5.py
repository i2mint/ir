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
not apply to ``lexical="fts5"``. A search restricted to some records (a ``filter``, a
``doc_filter``, ``surfaces``) scores them as an index of those records alone would:
``bm25()`` counts every row of the file, so its statistics are taken again over the
candidates (:func:`_ranked_among`).

Options (``search(..., lexical_options={...})``): ``prefix`` (bool, default False: the
last query word also matches longer words), ``match`` (``"any"``, default, or
``"all"``: whether a document needs one or every query word).
"""

from __future__ import annotations

import hashlib
import math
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


def _phrases(query: str, *, prefix: bool = False) -> list[str]:
    """The words of *query*, each as an FTS5 phrase; with ``prefix`` the last gets ``*``.

    Every word is double-quoted, so user text can never be read as FTS5 syntax
    (operators, column filters, ``NEAR``).
    """
    phrases = [f'"{w}"' for w in _WORD.findall(query)]
    if prefix and phrases:
        phrases[-1] += "*"
    return phrases


def match_expression(
    query: str, *, prefix: bool = False, match: str = "any"
) -> str | None:
    """The FTS5 ``MATCH`` text for *query* (:func:`_phrases`), or ``None`` when it has no words."""
    if match not in _MATCH_MODES:
        raise ValueError(f"match must be one of {sorted(_MATCH_MODES)}, got {match!r}")
    return _MATCH_MODES[match].join(_phrases(query, prefix=prefix)) or None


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


def _writes_of_others(db: sqlite3.Connection) -> int:
    """A number that changes when another connection has written to the file of ``db``."""
    return db.execute("PRAGMA data_version").fetchone()[0]


def _index_for(corpus, ids, metas) -> tuple[sqlite3.Connection, threading.Lock]:
    """The index connection for *corpus*, synced to its *current* records.

    The connection is cached on the corpus instance together with the ``metas`` list
    it was synced from. The store hands out a new list whenever its records change
    (a rebuild into the same store, a refresh), so a different list means the index is
    stale and is synced again, under the lock that queries take. So it is when another
    reader has written to the file: that one may have read the records before a change.
    """

    def is_current(cached) -> bool:
        if cached is None or cached[2] is not metas:
            return False
        with cached[1]:
            return cached[3] == _writes_of_others(cached[0])

    cached = getattr(corpus, "_fts5_index", None)
    if is_current(cached):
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
            seen = _writes_of_others(db)  # (before: a write meanwhile is not missed)
            sync(db, ids, metas)
        cached = (db, lock, metas, seen)
        try:
            corpus._fts5_index = cached
        except Exception:
            pass
    return db, lock


#: The constants of SQLite's ``bm25()``, which it documents as fixed.
_K1, _B = 1.2, 0.75

#: Scores are kept to 12 digits, so that rounding in the last ones cannot part two equal
#: records, and equal records are ranked in the order they were indexed, in every search.
_SCORE = "%.11e"


def _idf(rows: int, hits: int) -> float:
    """``bm25()``'s weight of a phrase that ``hits`` of ``rows`` rows hold."""
    return max(math.log((rows - hits + 0.5) / (hits + 0.5)), 0.0) or 1e-6


def _norm(length: int, rows: int, tokens: int) -> float:
    """``bm25()``'s length term for a row of ``length`` tokens in an index of that size."""
    return _K1 * (1 - _B + _B * length / (tokens / rows))


def _varints(blob: bytes) -> list[int]:
    """The integers of an FTS5 record (big-endian groups of 7 bits, high bit: more follow)."""
    values, value = [], 0
    for byte in blob:
        value = value << 7 | byte & 0x7F
        if byte < 0x80:
            values.append(value)
            value = 0
    return values


def _ranked_among(
    db: sqlite3.Connection, expr: str, phrases: Sequence[str], record_ids: Sequence[str]
) -> list[tuple[str, float]]:
    """The records among ``record_ids`` that match ``expr``, best first, scored as if alone.

    The scores are those ``bm25()`` gives in an index that never held the other rows, to the
    12 digits that are kept, and so is their order.
    Each phrase's ``bm25()`` in the whole index is undone, with the whole index's
    statistics, to the number of times the phrase is in the row; the formula is then
    applied again with the candidates' own statistics.
    """
    db.execute("BEGIN")  # one snapshot: another process may be syncing the file
    try:
        rowids = dict(db.execute("SELECT record_id, rowid FROM rec"))
        ids = {rowids[rid]: rid for rid in record_ids if rid in rowids}
        # FTS5's own tables: tokens per row, and [rows, tokens] of the whole index.
        lengths = {
            rowid: _varints(sz)[0]
            for rowid, sz in db.execute("SELECT id, sz FROM fts_docsize")
            if rowid in ids
        }
        (averages,) = db.execute("SELECT block FROM fts_data WHERE id=1").fetchone()
        all_rows, all_tokens = (*_varints(averages), 0, 0)[:2]
        matching = {
            row
            for (row,) in db.execute("SELECT rowid FROM fts WHERE fts MATCH ?", (expr,))
        }
        hits = {
            phrase: db.execute(
                "SELECT rowid, -bm25(fts) FROM fts WHERE fts MATCH ?", (phrase,)
            ).fetchall()
            for phrase in set(phrases)
        }
    finally:
        if db.in_transaction:  # not after an error that ended it
            db.execute("COMMIT")
    tokens = sum(lengths.values())
    scores = {row: 0.0 for row in ids if row in matching}
    for phrase in phrases:  # a word given twice counts twice, as in bm25()
        found = hits[phrase]
        idf_all = _idf(all_rows, len(found))
        idf = _idf(len(ids), sum(row in ids for row, _ in found))
        for row, score in found:
            if row not in scores:
                continue
            part = score / idf_all  # count * (K1 + 1) / (count + the norm there)
            there = _norm(lengths[row], all_rows, all_tokens)
            count = round(part * there / (_K1 + 1 - part))
            here = _norm(lengths[row], len(ids), tokens)
            scores[row] += idf * ((count * (_K1 + 1)) / (count + here))
    rounded = ((row, float(_SCORE % score)) for row, score in scores.items())
    ranked = sorted(rounded, key=lambda item: (-item[1], item[0]))
    return [(ids[row], score) for row, score in ranked]


def _ranked(db: sqlite3.Connection, expr: str, fetch: int) -> list[tuple[str, float]]:
    """The best ``fetch`` ``(record_id, score)`` of the whole index for ``expr``."""
    rows = db.execute(
        f"SELECT rec.record_id, CAST(printf('{_SCORE}', bm25(fts)) AS REAL) AS s "
        "FROM fts JOIN rec ON rec.rowid=fts.rowid "
        "WHERE fts MATCH ? ORDER BY s, fts.rowid LIMIT ?",
        (expr, fetch),
    ).fetchall()
    return [(rid, -float(s)) for rid, s in rows]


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
    prefix = bool(opts.get("prefix", False))
    expr = match_expression(query, prefix=prefix, match=opts.get("match", "any"))
    if expr is None:
        return []
    db, lock = _index_for(corpus, ids, metas)
    if len(candidates) < len(ids):
        with lock:
            among = [ids[j] for j in candidates]
            return _ranked_among(db, expr, _phrases(query, prefix=prefix), among)[
                :fetch
            ]
    with lock:
        ranked = _ranked(db, expr, fetch)
    current = set(ids)  # never trust the file to equal `ids`
    return [(rid, score) for rid, score in ranked if rid in current]
