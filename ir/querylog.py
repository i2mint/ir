"""The query log: one record per search, the explicit feedback on it, and the miss report.

A search that fails says nothing unless someone writes it down. ``ir find`` (and, opt-in,
``ir discover --log``) appends one JSON record per query; ``ir feedback`` appends the
explicit signal that a search missed; ``ir misses`` reads both back as the input to an
improvement loop (synonym-ledger entries, eval cases, index gaps). ``ir`` only records
and reports: deciding what to change belongs to the loop that consumes the report.

Record kinds, one JSON object per line:

- ``find``: ``query_id, ts, caller, session, query, scopes, corpora, k, mode, hits
  [{source, id, score}], outcome (hits | abstained | zero | timeout | error), skipped_scopes,
  skipped_corpora, latency_ms`` (and ``error`` when the outcome is one; ``verb`` when the
  search was a step of another verb, as ``related``; ``audience`` when it was asked for
  someone else than the owner, and ``withheld_corpora``, those not open to them);
- ``feedback``: ``query_id, ts, caller, wanted, wrong, found_elsewhere``.

The log is a seam (``log=``): anything with ``append(record)`` and iteration over
records. The default, :class:`JsonlLog`, appends to ``<data dir>/querylog.jsonl``
(``$IR_QUERY_LOG`` overrides the path); a ``dol`` store or a database drops in.

>>> log = MemoryLog()
>>> rec = log_find(log, query="x", caller="t", hits=[], outcome="zero", now=0.0)
>>> rec["outcome"], len(list(log))
('zero', 1)
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

#: How close (seconds) two finds by the same caller must be to count as one chain of
#: reformulations: the person or assistant asked again because the first missed.
DFLT_CHAIN_WINDOW_S = 300

#: Outcomes that count as a miss by themselves (no feedback needed).
MISS_OUTCOMES = ("zero", "abstained", "timeout", "error")


def _is_miss(record: Mapping[str, Any]) -> bool:
    """Whether a search missed by itself.

    One whose corpora were all withheld from its audience did not: nothing was searched.
    """
    others = ("corpora", "skipped_corpora", "broken_corpora")
    if record.get("withheld_corpora") and not any(record.get(key) for key in others):
        return record.get("outcome") == "error"
    return record.get("outcome") in MISS_OUTCOMES


class QueryLog(Protocol):
    """What ``ir`` needs from a log: append a record, iterate records oldest first."""

    def append(self, record: Mapping[str, Any]) -> None: ...

    def __iter__(self) -> Iterator[dict]: ...


class MemoryLog:
    """An in-memory log (tests, and callers that only want the records back)."""

    def __init__(self, records: Iterable[Mapping[str, Any]] = ()):
        self.records = [dict(r) for r in records]

    def append(self, record: Mapping[str, Any]) -> None:
        self.records.append(dict(record))

    def __iter__(self) -> Iterator[dict]:
        return iter(list(self.records))


class JsonlLog:
    """Append-only JSON-lines file; each record is one ``write`` of one line."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, record: Mapping[str, Any]) -> None:
        # The log holds people's queries: private folder, private file.
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        data = (
            json.dumps(dict(record), ensure_ascii=False, default=str) + "\n"
        ).encode()
        if self._ends_torn():
            data = b"\n" + data  # a killed writer's half line must not swallow this one
        # One O_APPEND write per record, so concurrent writers interleave whole lines.
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            while data:
                data = data[os.write(fd, data) :]
        finally:
            os.close(fd)

    def _ends_torn(self) -> bool:
        try:
            with self.path.open("rb") as f:
                f.seek(-1, os.SEEK_END)
                return f.read(1) != b"\n"
        except OSError:  # missing or empty
            return False

    def __iter__(self) -> Iterator[dict]:
        if not self.path.is_file():
            return
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue  # a torn line from a killed writer is skipped, not fatal


def query_log_path() -> Path:
    """The default log file: ``$IR_QUERY_LOG`` or ``<data dir>/querylog.jsonl``."""
    env = os.environ.get("IR_QUERY_LOG")
    if env:
        return Path(env).expanduser()
    from .config import data_dir

    return data_dir() / "querylog.jsonl"


def default_log() -> JsonlLog:
    """The install's query log."""
    return JsonlLog(query_log_path())


def new_query_id() -> str:
    """A short, unique, copyable id (``q-`` + 10 hex digits)."""
    return "q-" + uuid.uuid4().hex[:10]


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def default_caller() -> str:
    """Who is asking, when the caller does not say: ``$IR_CALLER``, else ``cli``."""
    return os.environ.get("IR_CALLER") or "cli"


def default_session() -> str | None:
    """The session asking, when known: ``$IR_SESSION``, else Claude Code's session id."""
    return os.environ.get("IR_SESSION") or os.environ.get("CLAUDE_CODE_SESSION_ID")


def log_find(
    log: QueryLog,
    *,
    query: str,
    hits: Sequence[Mapping[str, Any]],
    outcome: str,
    caller: str | None = None,
    session: str | None = None,
    scopes: Sequence[str] = (),
    corpora: Sequence[str] = (),
    k: int | None = None,
    mode: str | None = None,
    skipped_scopes: Sequence[str] = (),
    skipped_corpora: Sequence[str] = (),
    latency_ms: float | None = None,
    query_id: str | None = None,
    now: float | None = None,
    kind: str = "find",
    **extra: Any,
) -> dict:
    """Append one search record to ``log`` and return it.

    ``hits`` are ``{source, id, score}`` mappings, best first.
    """
    now = time.time() if now is None else now
    record = {
        "kind": kind,
        "query_id": query_id or new_query_id(),
        "ts": _iso(now),
        "caller": caller or default_caller(),
        "session": session if session is not None else default_session(),
        "query": query,
        "scopes": list(scopes),
        "corpora": list(corpora),
        "k": k,
        "mode": mode,
        "hits": [
            {
                "source": h.get("source"),
                "id": h.get("id"),
                "score": h.get("score"),
                **{key: h[key] for key in ("ids", "kind") if h.get(key)},
            }
            for h in hits
        ],
        "outcome": outcome,
        "skipped_scopes": list(skipped_scopes),
        "skipped_corpora": list(skipped_corpora),
        "latency_ms": None if latency_ms is None else round(float(latency_ms), 1),
        **extra,
    }
    log.append(record)
    return record


def find_record(log: QueryLog, query_id: str) -> dict | None:
    """The search record with ``query_id`` (``None`` if absent)."""
    for rec in log:
        if rec.get("query_id") == query_id and rec.get("kind") != "feedback":
            return rec
    return None


def log_feedback(
    log: QueryLog,
    query_id: str,
    *,
    wanted: Sequence[str] = (),
    wrong: Sequence[str] = (),
    found_elsewhere: str | None = None,
    caller: str | None = None,
    now: float | None = None,
    require_known: bool = True,
) -> dict:
    """Append the explicit signal that search ``query_id`` missed; return the record.

    ``wanted``: ids that should have come back; ``wrong``: ids that came back and are
    not it; ``found_elsewhere``: where the thing was finally found (free text). Raises
    ``LookupError`` for an unknown ``query_id`` unless ``require_known=False``.
    """
    if not (wanted or wrong or found_elsewhere):
        raise ValueError(
            "feedback needs at least one of wanted, wrong, found_elsewhere"
        )
    if require_known and find_record(log, query_id) is None:
        raise LookupError(
            f"no search with query id {query_id!r} in the query log; "
            f"ids are printed by `ir find` (last line)."
        )
    now = time.time() if now is None else now
    record = {
        "kind": "feedback",
        "query_id": query_id,
        "ts": _iso(now),
        "caller": caller or default_caller(),
        "wanted": list(wanted),
        "wrong": list(wrong),
        "found_elsewhere": found_elsewhere,
    }
    log.append(record)
    return record


# --------------------------------------------------------------------------- #
# The miss report
# --------------------------------------------------------------------------- #

_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smhdw]?)\s*$")
_UNIT_S = {"": 86400, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 7 * 86400}


def parse_duration(text: str | float | int, *, unit: str = "d") -> float:
    """Seconds in ``"90s"``, ``"5m"``, ``"2h"``, ``"7d"``, ``"1w"``; a bare number is in ``unit``.

    >>> parse_duration("7d"), parse_duration("5m"), parse_duration(2)
    (604800.0, 300.0, 172800.0)
    >>> parse_duration("300", unit="s")
    300.0
    """
    if isinstance(text, (int, float)):
        return float(text) * _UNIT_S[unit]
    m = _DURATION.match(str(text))
    if not m:
        raise ValueError(f"not a duration: {text!r} (examples: 90s, 5m, 2h, 7d, 1w)")
    return float(m.group(1)) * _UNIT_S[m.group(2) or unit]


def _epoch(ts: str) -> float:
    try:
        return datetime.fromisoformat(ts).timestamp()
    except (TypeError, ValueError):
        return 0.0


@dataclass(frozen=True)
class MissReport:
    """What went wrong in the window: each list holds query-log records.

    - ``failed``: searches whose outcome is a miss by itself (zero, abstained, error);
    - ``chains``: reformulation chains, each a list of 2+ searches by one caller (and
      session) within ``window_s`` of each other, oldest first, where each search after
      the first follows a miss or shares a word with the one before: the person asked
      again;
    - ``feedback``: each explicit feedback record, with its search under ``"search"``;
    - ``cut_short``: ``{scope: searches}`` in which that scope was asked and did not
      answer within its time budget. Such a search often has hits from its other scopes,
      so it is not in ``failed``, though what was wanted may be in the silent one.
    """

    since_s: float
    window_s: float
    n_searches: int
    failed: list[dict] = field(default_factory=list)
    chains: list[list[dict]] = field(default_factory=list)
    feedback: list[dict] = field(default_factory=list)
    cut_short: dict[str, int] = field(default_factory=dict)

    @property
    def n_misses(self) -> int:
        """Distinct searches implicated by any signal."""
        ids = {r["query_id"] for r in self.failed}
        ids |= {r["query_id"] for chain in self.chains for r in chain}
        ids |= {f["query_id"] for f in self.feedback}
        return len(ids)

    def to_dict(self) -> dict:
        return {
            "since_s": self.since_s,
            "window_s": self.window_s,
            "n_searches": self.n_searches,
            "n_misses": self.n_misses,
            "failed": self.failed,
            "chains": self.chains,
            "feedback": self.feedback,
            "cut_short": self.cut_short,
        }

    def __str__(self) -> str:
        lines = [
            f"{self.n_searches} searches, {self.n_misses} implicated in a miss "
            f"(last {_human(self.since_s)})"
        ]
        if self.cut_short:
            scopes = sorted(self.cut_short.items())
            lines.append(
                "not answered in time: "
                + ", ".join(f"{scope} in {n} searches" for scope, n in scopes)
            )
        if self.failed:
            lines.append(f"\nfailed ({len(self.failed)}):")
            for r in self.failed:
                skipped = (
                    f"  skipped: {', '.join(r['skipped_scopes'])}"
                    if r.get("skipped_scopes")
                    else ""
                )
                lines.append(
                    f"  {r['query_id']}  {r.get('outcome'):9}  {r.get('caller')}  "
                    f"{r.get('query')!r}  scopes={','.join(r.get('scopes') or []) or '-'}"
                    f"{skipped}"
                )
        if self.chains:
            lines.append(f"\nreformulation chains ({len(self.chains)}):")
            for chain in self.chains:
                lines.append(f"  {chain[0].get('caller')}:")
                for r in chain:
                    top = (r.get("hits") or [{}])[0].get("id") or "-"
                    lines.append(f"    {r['query_id']}  {r.get('query')!r}  -> {top}")
        if self.feedback:
            lines.append(f"\nfeedback ({len(self.feedback)}):")
            for f in self.feedback:
                said = "; ".join(
                    s
                    for s in (
                        f"wanted {', '.join(f['wanted'])}" if f.get("wanted") else "",
                        f"wrong {', '.join(f['wrong'])}" if f.get("wrong") else "",
                        f"found elsewhere: {f['found_elsewhere']}"
                        if f.get("found_elsewhere")
                        else "",
                    )
                    if s
                )
                query = (f.get("search") or {}).get("query")
                lines.append(f"  {f['query_id']}  {query!r}  {said}")
        if not (self.failed or self.chains or self.feedback):
            lines.append("no misses recorded")
        return "\n".join(lines)


def _human(seconds: float) -> str:
    for unit, size in (("w", 7 * 86400), ("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size and seconds % size == 0:
            return f"{int(seconds // size)}{unit}"
    return f"{int(seconds)}s"


_WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)


def _words(query: str | None) -> set[str]:
    return {w.casefold() for w in _WORD.findall(query or "")}


def _asks_again(prev: dict, r: dict, window_s: float, flagged: set[str]) -> bool:
    """``r`` reformulates ``prev``: soon after it, and after a miss or on a shared word."""
    if _epoch(r.get("ts")) - _epoch(prev.get("ts")) > window_s:
        return False
    missed = _is_miss(prev) or prev.get("query_id") in flagged
    return missed or bool(_words(prev.get("query")) & _words(r.get("query")))


def _chains(
    searches: Sequence[dict], window_s: float, flagged: set[str] = frozenset()
) -> list[list[dict]]:
    """Reformulation chains: per (caller, session), consecutive asks-again links; keep 2+.

    A search that was a step of another verb (``ir related``) is in none.
    """
    by_who: dict[tuple, list[dict]] = {}
    for r in searches:
        if r.get("verb"):
            continue
        by_who.setdefault((r.get("caller"), r.get("session")), []).append(r)
    chains = []
    for rs in by_who.values():
        current: list[dict] = []
        for r in sorted(rs, key=lambda r: _epoch(r.get("ts"))):
            if current and not _asks_again(current[-1], r, window_s, flagged):
                if len(current) > 1:
                    chains.append(current)
                current = []
            current.append(r)
        if len(current) > 1:
            chains.append(current)
    return sorted(chains, key=lambda c: _epoch(c[0].get("ts")))


def misses(
    log: QueryLog | Iterable[Mapping[str, Any]] | None = None,
    *,
    since: str | float = "7d",
    window: str | float = DFLT_CHAIN_WINDOW_S,
    now: float | None = None,
) -> MissReport:
    """The searches that missed in the last ``since``: failed, chained, or flagged.

    ``since``: a duration (a bare number is days). ``window``: how close two searches by
    one caller must be to form a reformulation chain (a bare number is seconds).

    >>> log = MemoryLog()
    >>> a = log_find(log, query="acme", caller="x", hits=[], outcome="zero", now=100)
    >>> b = log_find(log, query="acme corp", caller="x", hits=[{"id": "y"}],
    ...              outcome="hits", now=160)
    >>> report = misses(log, since="1d", now=200)
    >>> [r["query"] for r in report.failed], [len(c) for c in report.chains]
    (['acme'], [2])
    """
    log = default_log() if log is None else log
    now = time.time() if now is None else now
    since_s = parse_duration(since, unit="d")
    window_s = parse_duration(window, unit="s")
    cutoff = now - since_s
    everything = list(log)  # one pass: the log may be a one-shot iterator
    records = [r for r in everything if _epoch(r.get("ts")) >= cutoff]
    searches = [r for r in records if r.get("kind") != "feedback"]
    feedback_records = [r for r in records if r.get("kind") == "feedback"]
    # Feedback may arrive days after its search: look the search up in the whole log.
    by_id = {
        r["query_id"]: r
        for r in everything
        if r.get("kind") != "feedback" and r.get("query_id")
    }
    flagged = {f.get("query_id") for f in feedback_records}
    return MissReport(
        since_s=since_s,
        window_s=window_s,
        n_searches=len(searches),
        failed=[r for r in searches if _is_miss(r)],
        cut_short=dict(Counter(s for r in searches for s in r.get("timed_out") or ())),
        chains=_chains(searches, window_s, flagged),
        feedback=[
            {**f, "search": by_id.get(f.get("query_id"))} for f in feedback_records
        ],
    )
