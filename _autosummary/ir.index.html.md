# ir.index

The indexing pipeline and incremental maintenance.

[`build()`](#ir.index.build) turns a [`CorpusSource`](ir.sources.html.md#ir.sources.CorpusSource) into a queryable
[`Corpus`](#ir.index.Corpus), persisting records through a
[`CorpusStore`](ir.store.html.md#ir.store.CorpusStore). It is **incremental and idempotent**: each
artifact’s change signal is compared to the ledger, and only new, changed, or
re-modeled artifacts are decomposed and embedded. Artifacts that vanished from
the source are pruned (full-refresh). Re-running `build` on an unchanged
source is a near-no-op.

This is the light maintenance path — content-hash CRUD over a flat store, which
is the right tool for the small corpora `ir` targets. The heavier
content-addressed artifact-graph (`ef.artifact_graph`) is the documented
upgrade for corpora large enough that recomputing surfaces is the bottleneck.

### Module Attributes

| [`DFLT_BATCH_SIZE`](#ir.index.DFLT_BATCH_SIZE)   | Texts that a build gives the embedder at once.                                                                                                                            |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`REUSE_MAX_RECORDS`](#ir.index.REUSE_MAX_RECORDS) | Records [`open_corpus_reused()`](#ir.index.open_corpus_reused) keeps open in total, least recently used going first (the one just asked for always stays). |

### Functions

| [`build`](#ir.index.build)(source, \*[, store, embedder, full, ...])    | Build or incrementally update *source* into a [`Corpus`](#ir.index.Corpus).                           |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| [`build_registered`](#ir.index.build_registered)(name, \*[, store, prepare])       | [`build()`](#ir.index.build) the registered (or preset) corpus `name`, from what it says now.        |
| [`has_begun`](#ir.index.has_begun)(name)                                    | Whether a build of `name` has begun here, though it may have stored nothing yet.                                                 |
| [`keep_word_index`](#ir.index.keep_word_index)(name, \*[, keep])                  | Keep the word (lexical) index of corpus `name` on disk, up to date after each build.                                             |
| [`keeps_word_index`](#ir.index.keeps_word_index)(store)                            | Whether the corpus of `store` keeps its word index on disk ([`keep_word_index()`](#ir.index.keep_word_index)). |
| [`open_corpus`](#ir.index.open_corpus)(name, \*[, embedder, query_normalize]) | Reopen a previously built corpus by name.                                                                                        |
| [`open_corpus_reused`](#ir.index.open_corpus_reused)(name)                           | [`open_corpus()`](#ir.index.open_corpus), but the same object while the stored corpus is unchanged.        |
| [`redaction_of`](#ir.index.redaction_of)(store)                                | What the records of `store` went through: `"default"`, `"custom"` or `None`.                                                     |
| [`withdraw`](#ir.index.withdraw)(name)                                     | Take back that the index of `name` is what its definition says, until it is built again.                                         |

### Classes

| [`Corpus`](#ir.index.Corpus)(name, store, embedder, embedder_id[, ...])   | A built, queryable corpus: a store plus its embedder.   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### *class* ir.index.Corpus(name, store, embedder, embedder_id, query_normalize=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A built, queryable corpus: a store plus its embedder.

`query_normalize` is the `str -> str` function the corpus’s indexing
strategy applied to the indexed text (e.g. `Fields(normalize=fold_text)`),
or `None`. [`ir.retrieve.search()`](ir.retrieve.html.md#ir.retrieve.search) applies it to every query, so folded
text is matched by a folded query.

`skipped` is `{name: reason}` for the files that the build which made this object
could not read (empty for a corpus that was opened, not built), and `left_out` names
the nested git repositories it was told to leave out. `incomplete` is
`{artifact_id: reason}` for those that lack a surface which could not be had this
time (a synopsis that the LLM failed to write): a later build tries again.

#### search(query, \*\*kwargs)

Search this corpus for *query*.

`**kwargs` (`k` / `mode` / `filter` / `surfaces` /
`per_artifact` / …) are forwarded to [`ir.retrieve.search()`](ir.retrieve.html.md#ir.retrieve.search).

### ir.index.DFLT_BATCH_SIZE *= 256*

Texts that a build gives the embedder at once.

### ir.index.REUSE_MAX_RECORDS *= 250000*

Records [`open_corpus_reused()`](#ir.index.open_corpus_reused) keeps open in total, least recently used
going first (the one just asked for always stays). A kept corpus holds its
texts, vectors and lexical indexes in memory; `0` disables reuse.

### ir.index.build(source, \*, store=None, embedder=None, full=True, batch_size=256, edge_extractor=None, redact=<function redact_secrets>)

Build or incrementally update *source* into a [`Corpus`](#ir.index.Corpus).

* **Parameters:**
  * **store** ([`CorpusStore`](ir.store.html.md#ir.store.CorpusStore) | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **embedder** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any))
  * **full** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – of a file or a folder that cannot be read now stays until it can be or is gone
    (unless the embedder changed); a missing source folder fails the build when
    anything is indexed. When the registered definition or the redaction changed too,
    the corpus is its owner’s until then, whatever its label.
  * **batch_size** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – batches, so a build that is killed, or whose source raises, is continued by the
    next one (all at the end when the embedder or the normalizer changed, which
    keeps the old index searchable until then).
  * **redact** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – artifact before they are embedded and stored (default: credential-shaped
    strings are replaced, see [`ir.secret_scan`](ir.secret_scan.html.md#module-ir.secret_scan)); `None` stores them as
    they are. An artifact indexed under other redaction is looked at once and
    redone only if what is stored would change, whether it was redacted too little
    or too much; with `None`, what is indexed stays as it is, except an artifact
    that a stopped build left unfinished. While anything in the index is stored with
    `None`, the corpus is its owner’s, whatever its label. Artifact ids are never
    changed. The links of an artifact are redacted as its records are.
  * **edge_extractor** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – (`(artifact_id, filter_fields) -> {edge_type: [target]}`) that
    populates the corpus’s semantic `links` graph (see [`ir.graph`](ir.graph.html.md#module-ir.graph);
    pass [`ir.default_edge_extractor()`](ir.html.md#ir.default_edge_extractor) for the latent deps/parent
    edges). Ingest is **eager** — edges are (re)written for *every*
    in-scope artifact, a decompose-only pass with no embedding, so the
    graph never goes partially stale — while embedding stays fully
    incremental. Edges are derived state, **not** part of build identity.
    A rebuild *without* an extractor leaves existing edges untouched
    (they are only refreshed by re-running with one, redacted when the
    redaction changes, and only cleared per
    artifact by the `full` prune below) — so dropping `edge_extractor`
    does not wipe a graph.
  * **time** (*One build* *of* *a corpus on disk runs at a*)
  * **apart** (*from another process. Where the disk has no file locks they are not kept*)
  * **and**
  * **definition** (*then the index is not taken to be that* *of* *the registered*)
* **Return type:**
  [`Corpus`](#ir.index.Corpus)

:param ([`ir.registry.awaits_build()`](ir.registry.html.md#ir.registry.awaits_build)).:

### ir.index.build_registered(name, \*, store=None, prepare=<function <lambda>>, \*\*options)

[`build()`](#ir.index.build) the registered (or preset) corpus `name`, from what it says now.

What a source reads when it is made (the issues of a repository, say) is read once no
other build of the corpus runs, so the last build to end is also the last that read:
an older text, or a repository since closed, does not come back. (The source of a
first build is read, and `prepare` called, once before that too.) `prepare`
changes the source before it is built; `options` are those of [`build()`](#ir.index.build).

* **Return type:**
  [`Corpus`](#ir.index.Corpus)

### ir.index.has_begun(name)

Whether a build of `name` has begun here, though it may have stored nothing yet.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.index.keep_word_index(name, `*`, keep=True)

Keep the word (lexical) index of corpus `name` on disk, up to date after each build.

Without it, the first lexical search of every process reads all the corpus’s records
and indexes them in memory: about 0.4 s per 1000 records, so minutes for a few hundred
thousand, and a search that waits 30 s for a scope never gets its answer. With it, a
lexical search asks the file ([`ir.word_index`](ir.word_index.html.md#module-ir.word_index)) and reads only what it returns.
Costs disk: about twice the text, and as much again while a build writes it.

What changes in the results: words are stemmed (“metrics” finds “metric”), function
words do not count, and scores are SQLite’s `bm25()`. Records written by other means
than a build are found after the next one. Searches that are restricted (`filter`,
`surfaces`, `doc_filter`), that name a `lexical` backend or its options, or that
have a score floor go on loading the records.

`keep=False` goes back to indexing in memory and deletes the file. Returns what was
`{added, changed, removed}`. The choice is stored with the corpus’s data, so
registering it again keeps it. Keeping an index there is already compares it with every
record and checks the file.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.index.keeps_word_index(store)

Whether the corpus of `store` keeps its word index on disk ([`keep_word_index()`](#ir.index.keep_word_index)).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.index.open_corpus(name, `*`, embedder=None, query_normalize=None)

Reopen a previously built corpus by name.

The embedding model is **lazily** resolved (see `_LazyEmbedder`): the
returned corpus knows its `embedder_id` from stored config immediately, but
only loads the model when a dense/hybrid query actually embeds. So `ir ls`,
`ir info`, and lexical-only search open a corpus without the model-load
cost. Pass `embedder=` to override the stored spec.

Without an override the corpus is **pinned to the embedder it was built
with** (its stored `embedder_id`), not re-resolved from the spec: a spec
like `"default"` means different models on machines with and without
`sentence-transformers`, which would make the query vectors incompatible
with the index.

The query normalizer the corpus was built with (see [`Corpus`](#ir.index.Corpus)) is
reopened from its stored `"module:attr"` reference; pass
`query_normalize=` (a callable or a reference) to override it.

* **Return type:**
  [`Corpus`](#ir.index.Corpus)

### ir.index.open_corpus_reused(name)

[`open_corpus()`](#ir.index.open_corpus), but the same object while the stored corpus is unchanged.

A [`Corpus`](#ir.index.Corpus) keeps its vectors and lexical index once a query has built
them, so asking by name many times in one process pays for them once. The
object is replaced when records are written (by any process) or the corpus
config changes. For read-only use: `discover`, `search` and `find` by
name use it.

* **Return type:**
  [`Corpus`](#ir.index.Corpus)

### ir.index.redaction_of(store)

What the records of `store` went through: `"default"`, `"custom"` or `None`.

A reader of the source files applies the same before showing a file’s text. Read from
the ledger, not from the last build: `redact=None` leaves what an earlier build
redacted as it is.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.index.withdraw(name)

Take back that the index of `name` is what its definition says, until it is built again.

Its owner still searches it; whoever else its label opens it to does not
([`ir.registry.awaits_build()`](ir.registry.html.md#ir.registry.awaits_build)).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)
