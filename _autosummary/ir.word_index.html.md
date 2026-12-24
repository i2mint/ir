# ir.word_index

A corpus’s word index, kept on disk: a lexical search that loads no other record.

Every process that searches a corpus by words reads all its records first and indexes them
in memory. That is nothing for a few hundred and minutes for a few hundred thousand. A
corpus told to keep its word index ([`ir.keep_word_index()`](ir.html.md#ir.keep_word_index), `ir word-index NAME`) has
it in a file of its own instead, SQLite’s FTS5 like [`ir.lexical_fts5`](ir.lexical_fts5.html.md#module-ir.lexical_fts5), and an
unrestricted `search(mode="lexical")` asks that file ([`ranked()`](#ir.word_index.ranked)).

One rule keeps it right: **only a build writes the file, and it is replaced whole**.
[`refresh()`](#ir.word_index.refresh) changes a copy and moves it into place, so a search never waits for a
lock, never sees half of a build and needs no right to write; a stopped build leaves the
file there was; and once the new one is in place, no words of a removed record are left on
disk. (The file of `lexical="fts5"` is another one: searches write that.)

The file is signed with the store’s write stamp. The next build reads only its own changes
when the signature is the one it began with, and compares every record when it is not.

### Module Attributes

| [`FUNCTION_WORDS`](#ir.word_index.FUNCTION_WORDS)   | English words that say how a question is put, not what it is about.   |
|-------------------------------------------------------------------|-----------------------------------------------------------------------|

### Functions

| [`answers`](#ir.word_index.answers)(index_dir)                               | Whether [`ranked()`](#ir.word_index.ranked) can answer from the index: there is one, and it can be read.   |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| [`drop`](#ir.word_index.drop)(index_dir, \*[, is_alone])                  | Delete the index file; it is derived from the records.                                                                           |
| [`index_path`](#ir.word_index.index_path)(index_dir)                            | The index file of a corpus stored in `index_dir`; `None` when there is none.                                                     |
| [`query_expression`](#ir.word_index.query_expression)(query)                          | The FTS5 `MATCH` text for *query*: any of its words, but for its function words.                                                 |
| [`ranked`](#ir.word_index.ranked)(index_dir, query, \*, fetch)              | The best `fetch` `(record id, score)` for *query*, best first.                                                                   |
| [`refresh`](#ir.word_index.refresh)(index_dir, \*, record_ids, text_of, ...) | Make the index agree with the store's records; `{added, changed, removed}`.                                                      |
| [`signature`](#ir.word_index.signature)(index_dir)                             | The write stamp the index is known to agree with, or `None`.                                                                     |
| [`size`](#ir.word_index.size)(index_dir)                                  | How many records the index holds (`None`: there is none, or it cannot be read).                                                  |

### ir.word_index.FUNCTION_WORDS *= frozenset({'a', 'an', 'and', 'are', 'as', 'at', 'be', 'been', 'but', 'by', 'can', 'could', 'did', 'do', 'does', 'for', 'from', 'had', 'has', 'have', 'how', 'i', 'if', 'in', 'into', 'is', 'it', 'its', 'me', 'my', 'of', 'on', 'or', 'our', 'so', 'than', 'that', 'the', 'their', 'them', 'then', 'there', 'these', 'they', 'this', 'to', 'us', 'was', 'we', 'were', 'what', 'when', 'where', 'which', 'who', 'why', 'will', 'with', 'would', 'you', 'your'})*

English words that say how a question is put, not what it is about. In a corpus of
thousands of records they still score, and a long question is then answered by the
records that share its grammar. Measured on 98 known-answer questions: MRR 0.53 to 0.55
and 0.81 to 0.83, with the same answers found.

### ir.word_index.answers(index_dir)

Whether [`ranked()`](#ir.word_index.ranked) can answer from the index: there is one, and it can be read.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.word_index.drop(index_dir, `*`, is_alone=False)

Delete the index file; it is derived from the records.

`is_alone`: no other process is writing one, so any draft was left by a killed one,
and goes too.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.index_path(index_dir)

The index file of a corpus stored in `index_dir`; `None` when there is none.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.query_expression(query)

The FTS5 `MATCH` text for *query*: any of its words, but for its function words.

```pycon
>>> query_expression("how do I feed my starter")
'"feed" OR "starter"'
>>> query_expression("to be or not to be")  # "not" is kept: it can be the point
'"not"'
>>> query_expression("who is it")  # nothing else to go by
'"who" OR "is" OR "it"'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.ranked(index_dir, query, `*`, fetch)

The best `fetch` `(record id, score)` for *query*, best first.

`None` when the index cannot answer (there is none, it is damaged, or another version
wrote it), and the records have to be searched themselves.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.refresh(index_dir, `*`, record_ids, text_of, write_stamp, changed=None, since=None, until=None, is_alone=False)

Make the index agree with the store’s records; `{added, changed, removed}`.

Writes the file if there is none. `changed` are the records a build removed or
rewrote between the write stamps `since` and `until`, when nothing else wrote: if
the index is signed with the first and the store still has the second, only those and
the ones it lacks are read. Without them every record is read and compared, and the file is
checked. A file that SQLite cannot read is written anew. `is_alone`: see [`drop()`](#ir.word_index.drop).

A record that cannot be read is left out. The index is then not signed, nor when a
record was written meanwhile, so that the next build compares it in full.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.word_index.signature(index_dir)

The write stamp the index is known to agree with, or `None`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.size(index_dir)

How many records the index holds (`None`: there is none, or it cannot be read).

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)
