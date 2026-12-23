# ir.lexical_fts5

A persisted, incremental lexical backend on SQLite FTS5 (`search(lexical="fts5")`).

The default lexical leg (`ir.retrieve._bm25_backend()`) tokenizes every
candidate document in memory the first time a process queries a corpus and matches
whole tokens. This backend keeps the index in one SQLite file next to the corpus
(standard library only), brings it up to date incrementally, and matches
Porter-stemmed words, optionally with the last word as a prefix (search-as-you-type).

How it stays current: a query *syncs* the index whenever the corpus’s records are not
the ones it last synced from (the first query on an open corpus, or after the store was
rebuilt into). Each record’s stamp is the SHA-1 of its text; records whose stamp differs
from the file’s are rewritten, records gone from the corpus are deleted, the rest are not
touched. The diff and the writes are one `BEGIN IMMEDIATE` transaction, so processes
sharing the file take turns and a killed sync leaves the previous index intact. Results are
always cut to the current candidates. A store with no directory (an in-memory corpus) gets
an in-memory index with the same behaviour. A file written with another schema or
tokenizer is rebuilt.

Scores are SQLite’s `bm25()` negated (higher is better); they are on a different
scale from the `vd` Okapi scores, so a floor calibrated for `lexical="bm25"` does
not apply to `lexical="fts5"`. A search restricted to some records (a `filter`, a
`doc_filter`, `surfaces`) scores them as an index of those records alone would:
`bm25()` counts every row of the file, so its statistics are taken again over the
candidates (`_ranked_among()`).

Options (`search(..., lexical_options={...})`): `prefix` (bool, default False: the
last query word also matches longer words), `match` (`"any"`, default, or
`"all"`: whether a document needs one or every query word).

### Module Attributes

| [`INDEX_FILENAME`](#ir.lexical_fts5.INDEX_FILENAME)   | The index file's name inside a corpus directory.                              |
|-------------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`TOKENIZER`](#ir.lexical_fts5.TOKENIZER)        | Unicode word characters, folded, stemmed.                                     |
| [`SCHEMA_VERSION`](#ir.lexical_fts5.SCHEMA_VERSION)   | Bumped when the table layout changes; a file with another version is rebuilt. |

### Functions

| [`apply_changes`](#ir.lexical_fts5.apply_changes)(index_dir, record_ids, \*, text_of)   | Bring the index file in `index_dir`, if there is one, up to a build's changes.                                                          |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| [`drop_index`](#ir.lexical_fts5.drop_index)(index_dir)                               | Delete the index file (and its journal files) in `index_dir`; it is derived.                                                            |
| [`fts5_backend`](#ir.lexical_fts5.fts5_backend)(corpus, ids, metas, candidates, ...)   | A [`ir.retrieve.LexicalBackend`](ir.retrieve.html.md#ir.retrieve.LexicalBackend) over the persisted FTS5 index. |
| [`match_expression`](#ir.lexical_fts5.match_expression)(query, \*[, prefix, match])        | The FTS5 `MATCH` text for *query* (`_phrases()`), or `None` when it has no words.                                                       |
| [`sync`](#ir.lexical_fts5.sync)(db, ids, metas)                                | Make the index equal to `(ids, metas)`; returns `{added, changed, removed, kept}`.                                                      |

### ir.lexical_fts5.INDEX_FILENAME *= 'lexical_fts5.sqlite'*

The index file’s name inside a corpus directory.

### ir.lexical_fts5.SCHEMA_VERSION *= 1*

Bumped when the table layout changes; a file with another version is rebuilt.

### ir.lexical_fts5.TOKENIZER *= 'porter unicode61 remove_diacritics 2'*

Unicode word characters, folded, stemmed.

* **Type:**
  The FTS5 tokenizer

### ir.lexical_fts5.apply_changes(index_dir, record_ids, `*`, text_of)

Bring the index file in `index_dir`, if there is one, up to a build’s changes.

`record_ids` were removed or rewritten; `text_of(record_id)` is the text one has
now (a `KeyError` when it is gone). Only records the file holds are touched: the
words of a pruned or edited document leave it now and not at the next
`lexical="fts5"` search, which adds the new records. A record whose text is the same
is left alone, so a corpus already open keeps finding it. A file that another process
holds locked is left to that next search; one that cannot be read is dropped, since it
is derived.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.drop_index(index_dir)

Delete the index file (and its journal files) in `index_dir`; it is derived.

Used when records were rewritten, so that text the corpus no longer holds (a
secret redacted by a later build) does not stay in the file’s pages.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.fts5_backend(corpus, ids, metas, candidates, query, `*`, fetch, cache_key=None, options=None)

A [`ir.retrieve.LexicalBackend`](ir.retrieve.html.md#ir.retrieve.LexicalBackend) over the persisted FTS5 index.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]

### ir.lexical_fts5.match_expression(query, `*`, prefix=False, match='any')

The FTS5 `MATCH` text for *query* (`_phrases()`), or `None` when it has no words.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.sync(db, ids, metas)

Make the index equal to `(ids, metas)`; returns `{added, changed, removed, kept}`.

The whole diff runs inside one `BEGIN IMMEDIATE` transaction, read included, so
two processes syncing the same file take turns (the second finds nothing to do)
and a killed sync leaves the previous index intact.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)
