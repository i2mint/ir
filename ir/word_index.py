"""A corpus's word index, kept on disk: a lexical search that loads no other record.

Every process that searches a corpus by words reads all its records first and indexes them
in memory. That is nothing for a few hundred and minutes for a few hundred thousand. A
corpus told to keep its word index (:func:`ir.keep_word_index`, ``ir word-index NAME``) has
it in a file of its own instead, SQLite's FTS5 like :mod:`ir.lexical_fts5`, and an
unrestricted ``search(mode="lexical")`` asks that file (:func:`ranked`).

One rule keeps it right: **only a build writes the file, and it is replaced whole**.
:func:`refresh` changes a copy and moves it into place, so a search never waits for a
lock, never sees half of a build and needs no right to write; a stopped build leaves the
file there was; and once the new one is in place, no words of a removed record are left on
disk. (The file of ``lexical="fts5"`` is another one: searches write that.)

The file is signed with the store's write stamp. The next build reads only its own changes
when the signature is the one it began with, and compares every record when it is not.
"""

import contextlib
import os
import shutil
import sqlite3
import time
import uuid
from collections.abc import Callable, Collection, Iterable
from itertools import islice
from pathlib import Path

from .lexical_fts5 import (
    SCHEMA_VERSION,
    TOKENIZER,
    _connect,
    _phrases,
    _ranked,
    _stamp,
    _write_rows,
)
from .store import _TORN_RECORD_ERRORS

INDEX_FILENAME = "word_index.sqlite"

#: Records read into memory at once while an index is written.
_BATCH = 5000

#: A draft this old (seconds) was left by a killed process, though others may be writing.
_STALE_DRAFT_S = 24 * 3600

#: How long (seconds) to wait for a file that Windows will not replace while a search has it open.
_REPLACE_WAIT_S = 10.0

#: English words that say how a question is put, not what it is about. In a corpus of
#: thousands of records they still score, and a long question is then answered by the
#: records that share its grammar. Measured on 98 known-answer questions: MRR 0.53 to 0.55
#: and 0.81 to 0.83, with the same answers found.
FUNCTION_WORDS = frozenset(
    """a an and are as at be been but by can could did do does for from had has have how i
    if in into is it its me my of on or our so than that the their them then there
    these they this to us was we were what when where which who why will with would you
    your""".split()
)


def index_path(index_dir: str | Path | None) -> Path | None:
    """The index file of a corpus stored in ``index_dir``; ``None`` when there is none."""
    path = index_dir and Path(index_dir) / INDEX_FILENAME
    return path if path and path.is_file() else None


@contextlib.contextmanager
def _reading(path: Path):
    """A connection that only reads. The file is never changed in place: hence ``immutable``,
    which takes no lock and works in a folder that cannot be written."""
    uri = f"{path.absolute().as_uri()}?mode=ro&immutable=1"
    db = sqlite3.connect(uri, uri=True)
    try:
        yield db
    finally:
        db.close()


def _is_of_this_version(db: sqlite3.Connection) -> bool:
    layout = db.execute("SELECT layout FROM meta").fetchone()
    return layout == (f"{SCHEMA_VERSION}:{TOKENIZER}",)


def signature(index_dir: str | Path) -> str | None:
    """The write stamp the index is known to agree with, or ``None``."""
    path = index_path(index_dir)
    if path is None:
        return None
    try:
        with _reading(path) as db:
            row = db.execute("SELECT write_stamp FROM signed").fetchone()
    except sqlite3.Error:
        return None
    return (row and row[0]) or None


def size(index_dir: str | Path) -> int | None:
    """How many records the index holds (``None``: there is none, or it cannot be read)."""
    path = index_path(index_dir)
    if path is None:
        return None
    try:
        with _reading(path) as db:
            return db.execute("SELECT count(*) FROM rec").fetchone()[0]
    except sqlite3.Error:
        return None


def query_expression(query: str) -> str | None:
    """The FTS5 ``MATCH`` text for *query*: any of its words, but for its function words.

    >>> query_expression("how do I feed my starter")
    '"feed" OR "starter"'
    >>> query_expression("to be or not to be")  # "not" is kept: it can be the point
    '"not"'
    >>> query_expression("who is it")  # nothing else to go by
    '"who" OR "is" OR "it"'
    """
    words = _phrases(query)
    telling = [w for w in words if w.strip('"').casefold() not in FUNCTION_WORDS]
    return " OR ".join(telling or words) or None


def ranked(
    index_dir: str | Path | None, query: str, *, fetch: int
) -> list[tuple[str, float]] | None:
    """The best ``fetch`` ``(record id, score)`` for *query*, best first.

    ``None`` when the index cannot answer (there is none, it is damaged, or another version
    wrote it), and the records have to be searched themselves.
    """
    path = index_path(index_dir)
    if path is None:
        return None
    try:
        with _reading(path) as db:
            if not _is_of_this_version(db):
                return None
            expr = query_expression(query)
            return _ranked(db, expr, fetch) if expr else []
    except sqlite3.Error:
        return None


def answers(index_dir: str | Path | None) -> bool:
    """Whether :func:`ranked` can answer from the index: there is one, and it can be read."""
    path = index_path(index_dir)
    if path is None:
        return False
    try:
        with _reading(path) as db:
            db.execute("SELECT rowid FROM fts WHERE fts MATCH 'a' LIMIT 1").fetchone()
            return _is_of_this_version(db)
    except sqlite3.Error:
        return False


def drop(index_dir: str | Path | None, *, is_alone: bool = False) -> None:
    """Delete the index file; it is derived from the records.

    ``is_alone``: no other process is writing one, so any draft was left by a killed one,
    and goes too.
    """
    if index_dir is not None:
        _remove_drafts(Path(index_dir), is_alone=is_alone)
        _retrying(lambda: (Path(index_dir) / INDEX_FILENAME).unlink(missing_ok=True))


def refresh(
    index_dir: str | Path,
    *,
    record_ids: Callable[[], Iterable[str]],
    text_of: Callable[[str], str],
    write_stamp: Callable[[], str | None],
    changed: Collection[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    is_alone: bool = False,
) -> dict:
    """Make the index agree with the store's records; ``{added, changed, removed}``.

    Writes the file if there is none. ``changed`` are the records a build removed or
    rewrote between the write stamps ``since`` and ``until``, when nothing else wrote: if
    the index is signed with the first and the store still has the second, only those and
    the ones it lacks are read. Without them every record is read and compared, and the file is
    checked. A file that SQLite cannot read is written anew. ``is_alone``: see :func:`drop`.

    A record that cannot be read is left out. The index is then not signed, nor when a
    record was written meanwhile, so that the next build compares it in full.
    """
    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    _remove_drafts(index_dir, is_alone=is_alone)
    is_sound = answers(index_dir)
    stamp, signed = write_stamp(), signature(index_dir) if is_sound else None
    if stamp and signed == stamp and changed is not None and not changed:
        return {"added": 0, "changed": 0, "removed": 0}
    known = changed if signed and signed == since and stamp == until else None
    target = index_dir / INDEX_FILENAME
    draft = index_dir / f"{INDEX_FILENAME}.{uuid.uuid4().hex}.draft"

    def write() -> dict:
        done, is_whole = _update(
            draft, record_ids=record_ids(), text_of=text_of, changed=known
        )
        is_current = is_whole and stamp and write_stamp() == stamp
        _sign(draft, stamp if is_current else None)
        _to_disk(draft)  # before it takes the place of a whole one
        _retrying(lambda: os.replace(draft, target))
        return done

    try:
        if is_sound:
            shutil.copyfile(target, draft)
            try:
                return write()
            except sqlite3.DatabaseError:  # a damaged file
                draft.unlink(missing_ok=True)
        return write()
    finally:
        draft.unlink(missing_ok=True)


def _update(
    path: Path,
    *,
    record_ids: Iterable[str],
    text_of: Callable[[str], str],
    changed: Collection[str] | None,
) -> tuple[dict, bool]:
    """Bring the file at ``path`` up to the records; what was done, and whether all were read."""
    unread = 0

    def read(rid: str) -> str | None:
        nonlocal unread
        try:
            return text_of(rid)
        except _TORN_RECORD_ERRORS:
            unread += 1
            return None

    db = _connect(str(path))
    try:
        # Nobody else has this file, and it is thrown away if anything goes wrong.
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        if changed is None:  # (raises if the words and their index disagree)
            db.execute("INSERT INTO fts(fts) VALUES('integrity-check')")
        have = {rid: (rowid, st) for rowid, rid, st in db.execute("SELECT * FROM rec")}
        wanted = dict.fromkeys(record_ids)
        gone = [rowid for rid, (rowid, _) in have.items() if rid not in wanted]
        stale, texts = [], {}
        for rid in have if changed is None else changed:
            if rid not in have or rid not in wanted:
                continue
            rowid, held = have[rid]
            text = read(rid)
            if text is None:
                stale.append(rowid)
            elif _stamp(text) != held:
                stale.append(rowid)
                texts[rid] = text
        db.execute("BEGIN")
        _write_rows(db, drop=gone + stale, put=texts)
        db.execute("COMMIT")
        n_added = 0
        new = (rid for rid in wanted if rid not in have)
        while batch := list(islice(new, _BATCH)):
            put = {rid: text for rid in batch if (text := read(rid)) is not None}
            db.execute("BEGIN")
            _write_rows(db, drop=(), put=put)
            db.execute("COMMIT")
            n_added += len(put)
    finally:
        db.close()
    done = {"added": n_added, "changed": len(stale), "removed": len(gone)}
    return done, not unread


def _sign(path: Path, stamp: str | None) -> None:
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS signed(write_stamp TEXT)")
            db.execute("DELETE FROM signed")
            db.execute("INSERT INTO signed VALUES (?)", (stamp,))
    finally:
        db.close()


def _to_disk(path: Path) -> None:
    with open(path, "r+b") as file:
        os.fsync(file.fileno())


def _remove_drafts(index_dir: Path, *, is_alone: bool) -> None:
    """Delete what killed processes left: a copy of the index, with its text."""
    for draft in index_dir.glob(f"{INDEX_FILENAME}.*.draft*"):
        with contextlib.suppress(OSError):
            if is_alone or time.time() - draft.stat().st_mtime > _STALE_DRAFT_S:
                draft.unlink()


def _retrying(move: Callable[[], object]) -> None:
    """``move()``, again for a while if refused: Windows will not replace a file in use."""
    deadline = time.monotonic() + _REPLACE_WAIT_S
    while True:
        try:
            move()
            return
        except PermissionError:
            if os.name != "nt" or time.monotonic() > deadline:
                raise
            time.sleep(0.1)
