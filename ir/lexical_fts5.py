"""A persisted, incremental lexical backend on SQLite FTS5 (``search(lexical="fts5")``).

The default lexical leg (:func:`ir.retrieve._bm25_backend`) tokenizes every
candidate document in memory the first time a process queries a corpus and matches
whole tokens. This backend keeps the index in one SQLite file next to the corpus
(standard library only), brings it up to date incrementally, and matches
Porter-stemmed words, optionally with the last word as a prefix (search-as-you-type).

How it stays current: the first query on an open corpus *syncs* the index. Each
record's stamp is the SHA-1 of its text; records whose stamp differs from the file's
are rewritten, records gone from the corpus are deleted, and the rest are not
touched (one batched transaction, single-flight under a lock). A corpus instance is
immutable while open, so it syncs once per instance. A store with no directory (an
in-memory corpus) gets an in-memory index with the same behaviour, built once.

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
from collections.abc import Mapping, Sequence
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


def _connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, check_same_thread=False, timeout=30)
    db.execute(
        "CREATE TABLE IF NOT EXISTS rec ("
        "rowid INTEGER PRIMARY KEY, record_id TEXT UNIQUE NOT NULL, stamp TEXT NOT NULL)"
    )
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5("
        f"text, tokenize='{TOKENIZER}', prefix='2 3')"
    )
    return db


def sync(db: sqlite3.Connection, ids: Sequence[str], metas: Sequence[Mapping]) -> dict:
    """Make the index equal to ``(ids, metas)``; returns ``{added, changed, removed, kept}``."""
    wanted = {rid: m["text"] for rid, m in zip(ids, metas, strict=True)}
    have = {rid: (rowid, st) for rowid, rid, st in db.execute("SELECT * FROM rec")}
    gone = [rid for rid in have if rid not in wanted]
    changed = [
        rid
        for rid, (_, st) in have.items()
        if rid in wanted and st != _stamp(wanted[rid])
    ]
    new = [rid for rid in wanted if rid not in have]
    drop = [(have[rid][0],) for rid in gone + changed]
    with db:  # one transaction
        db.executemany("DELETE FROM fts WHERE rowid=?", drop)
        db.executemany("DELETE FROM rec WHERE rowid=?", drop)
        for rid in new + changed:
            cur = db.execute(
                "INSERT INTO rec(record_id, stamp) VALUES (?, ?)",
                (rid, _stamp(wanted[rid])),
            )
            db.execute(
                "INSERT INTO fts(rowid, text) VALUES (?, ?)",
                (cur.lastrowid, wanted[rid]),
            )
    return {
        "added": len(new),
        "changed": len(changed),
        "removed": len(gone),
        "kept": len(wanted) - len(new) - len(changed),
    }


def _index_for(corpus, ids, metas) -> tuple[sqlite3.Connection, threading.Lock]:
    """The synced index connection cached on *corpus* (built on first use)."""
    cached = getattr(corpus, "_fts5_index", None)
    if cached is not None:
        return cached
    with _SYNC_LOCK:  # single-flight: two threads never sync the same file
        cached = getattr(corpus, "_fts5_index", None)
        if cached is None:
            index_dir = getattr(corpus.store, "index_dir", None)
            if index_dir is None:
                path = ":memory:"
            else:
                Path(index_dir).mkdir(parents=True, exist_ok=True)
                path = str(Path(index_dir) / INDEX_FILENAME)
            db = _connect(path)
            sync(db, ids, metas)
            cached = (db, threading.Lock())
            try:
                corpus._fts5_index = cached
            except Exception:
                pass
    return cached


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
    return [(rid, -float(s)) for rid, s in rows]
