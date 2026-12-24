# ir.querylog

The query log: one record per search, the explicit feedback on it, and the miss report.

A search that fails says nothing unless someone writes it down. `ir find` (and, opt-in,
`ir discover --log`) appends one JSON record per query; `ir feedback` appends the
explicit signal that a search missed; `ir misses` reads both back as the input to an
improvement loop (synonym-ledger entries, eval cases, index gaps). `ir` only records
and reports: deciding what to change belongs to the loop that consumes the report.

Record kinds, one JSON object per line:

- `find`: `query_id, ts, caller, session, query, scopes, corpora, k, mode, hits
  [{source, id, score}], outcome (hits | abstained | zero | timeout | error), skipped_scopes,
  skipped_corpora, latency_ms` (and `error` when the outcome is one; `verb` when the
  search was a step of another verb, as `related`; `audience` when it was asked for
  someone else than the owner, and `withheld_corpora`, those not open to them);
- `feedback`: `query_id, ts, caller, wanted, wrong, found_elsewhere`.

The log is a seam (`log=`): anything with `append(record)` and iteration over
records. The default, [`JsonlLog`](#ir.querylog.JsonlLog), appends to `<data dir>/querylog.jsonl`
(`$IR_QUERY_LOG` overrides the path); a `dol` store or a database drops in.

```pycon
>>> log = MemoryLog()
>>> rec = log_find(log, query="x", caller="t", hits=[], outcome="zero", now=0.0)
>>> rec["outcome"], len(list(log))
('zero', 1)
```

### Module Attributes

| [`DFLT_CHAIN_WINDOW_S`](#ir.querylog.DFLT_CHAIN_WINDOW_S)   | How close (seconds) two finds by the same caller must be to count as one chain of reformulations: the person or assistant asked again because the first missed.   |
|------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MISS_OUTCOMES`](#ir.querylog.MISS_OUTCOMES)         | Outcomes that count as a miss by themselves (no feedback needed).                                                                                                 |

### Functions

| [`default_caller`](#ir.querylog.default_caller)()                               | Who is asking, when the caller does not say: `$IR_CALLER`, else `cli`.          |
|-------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`default_log`](#ir.querylog.default_log)()                                  | The install's query log.                                                        |
| [`default_session`](#ir.querylog.default_session)()                              | The session asking, when known: `$IR_SESSION`, else Claude Code's session id.   |
| [`find_record`](#ir.querylog.find_record)(log, query_id)                     | The search record with `query_id` (`None` if absent).                           |
| [`log_feedback`](#ir.querylog.log_feedback)(log, query_id, \*[, wanted, ...]) | Append the explicit signal that search `query_id` missed; return the record.    |
| [`log_find`](#ir.querylog.log_find)(log, \*, query, hits, outcome[, ...]) | Append one search record to `log` and return it.                                |
| [`misses`](#ir.querylog.misses)([log, since, window, now])              | The searches that missed in the last `since`: failed, chained, or flagged.      |
| [`new_query_id`](#ir.querylog.new_query_id)()                                 | A short, unique, copyable id (`q-` + 10 hex digits).                            |
| [`parse_duration`](#ir.querylog.parse_duration)(text, \*[, unit])               | Seconds in `"90s"`, `"5m"`, `"2h"`, `"7d"`, `"1w"`; a bare number is in `unit`. |
| [`query_log_path`](#ir.querylog.query_log_path)()                               | The default log file: `$IR_QUERY_LOG` or `<data dir>/querylog.jsonl`.           |

### Classes

| [`JsonlLog`](#ir.querylog.JsonlLog)(path)                                   | Append-only JSON-lines file; each record is one `write` of one line.       |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| [`MemoryLog`](#ir.querylog.MemoryLog)([records])                             | An in-memory log (tests, and callers that only want the records back).     |
| [`MissReport`](#ir.querylog.MissReport)(since_s, window_s, n_searches[, ...]) | What went wrong in the window: each list holds query-log records.          |
| [`QueryLog`](#ir.querylog.QueryLog)(\*args, \*\*kwargs)                     | What `ir` needs from a log: append a record, iterate records oldest first. |

### ir.querylog.DFLT_CHAIN_WINDOW_S *= 300*

How close (seconds) two finds by the same caller must be to count as one chain of
reformulations: the person or assistant asked again because the first missed.

### *class* ir.querylog.JsonlLog(path)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Append-only JSON-lines file; each record is one `write` of one line.

### ir.querylog.MISS_OUTCOMES *= ('zero', 'abstained', 'timeout', 'error')*

Outcomes that count as a miss by themselves (no feedback needed).

### *class* ir.querylog.MemoryLog(records=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An in-memory log (tests, and callers that only want the records back).

### *class* ir.querylog.MissReport(since_s, window_s, n_searches, failed=list(), chains=list(), feedback=list(), cut_short=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What went wrong in the window: each list holds query-log records.

- `failed`: searches whose outcome is a miss by itself (zero, abstained, error);
- `chains`: reformulation chains, each a list of 2+ searches by one caller (and
  session) within `window_s` of each other, oldest first, where each search after
  the first follows a miss or shares a word with the one before: the person asked
  again;
- `feedback`: each explicit feedback record, with its search under `"search"`;
- `cut_short`: `{scope: searches}` in which that scope was asked and did not
  answer within its time budget. Such a search often has hits from its other scopes,
  so it is not in `failed`, though what was wanted may be in the silent one.

#### *property* n_misses *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Distinct searches implicated by any signal.

### *class* ir.querylog.QueryLog(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

What `ir` needs from a log: append a record, iterate records oldest first.

### ir.querylog.default_caller()

Who is asking, when the caller does not say: `$IR_CALLER`, else `cli`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.querylog.default_log()

The install’s query log.

* **Return type:**
  [`JsonlLog`](#ir.querylog.JsonlLog)

### ir.querylog.default_session()

The session asking, when known: `$IR_SESSION`, else Claude Code’s session id.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.querylog.find_record(log, query_id)

The search record with `query_id` (`None` if absent).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.querylog.log_feedback(log, query_id, `*`, wanted=(), wrong=(), found_elsewhere=None, caller=None, now=None, require_known=True)

Append the explicit signal that search `query_id` missed; return the record.

`wanted`: ids that should have come back; `wrong`: ids that came back and are
not it; `found_elsewhere`: where the thing was finally found (free text). Raises
`LookupError` for an unknown `query_id` unless `require_known=False`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.querylog.log_find(log, `*`, query, hits, outcome, caller=None, session=None, scopes=(), corpora=(), k=None, mode=None, skipped_scopes=(), skipped_corpora=(), latency_ms=None, query_id=None, now=None, kind='find', \*\*extra)

Append one search record to `log` and return it.

`hits` are `{source, id, score}` mappings, best first.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.querylog.misses(log=None, `*`, since='7d', window=300, now=None)

The searches that missed in the last `since`: failed, chained, or flagged.

`since`: a duration (a bare number is days). `window`: how close two searches by
one caller must be to form a reformulation chain (a bare number is seconds).

```pycon
>>> log = MemoryLog()
>>> a = log_find(log, query="acme", caller="x", hits=[], outcome="zero", now=100)
>>> b = log_find(log, query="acme corp", caller="x", hits=[{"id": "y"}],
...              outcome="hits", now=160)
>>> report = misses(log, since="1d", now=200)
>>> [r["query"] for r in report.failed], [len(c) for c in report.chains]
(['acme'], [2])
```

* **Return type:**
  [`MissReport`](#ir.querylog.MissReport)

### ir.querylog.new_query_id()

A short, unique, copyable id (`q-` + 10 hex digits).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.querylog.parse_duration(text, `*`, unit='d')

Seconds in `"90s"`, `"5m"`, `"2h"`, `"7d"`, `"1w"`; a bare number is in `unit`.

```pycon
>>> parse_duration("7d"), parse_duration("5m"), parse_duration(2)
(604800.0, 300.0, 172800.0)
>>> parse_duration("300", unit="s")
300.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### ir.querylog.query_log_path()

The default log file: `$IR_QUERY_LOG` or `<data dir>/querylog.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)
