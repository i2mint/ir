# ir.retrieve

Retrieval — hard metadata filtering + dense / lexical / hybrid ranking.

[`search()`](#ir.retrieve.search) embeds the query, applies a hard metadata filter to narrow the
candidate set (the `vd` Mongo-style filter language — ownership, name, tags),
then ranks the survivors. Three ranking modes share that one filtered candidate
set:

- `"dense"` (default) — exact brute-force cosine over the embedding matrix.
- `"lexical"` — Okapi BM25 over the candidates’ text (`vd.bm25_lexical_search`).
- `"hybrid"` — dense and lexical fused, either by Reciprocal Rank Fusion
  (`fusion="rrf"`, the default `vd.reciprocal_rank_fusion` rank-based fuse
  that sidesteps the cosine/BM25 score-scale mismatch) or by a
  magnitude-preserving convex blend (`fusion="blend"`) that keeps the dense
  cosine’s absolute scale for better abstention separability (see ir_08).

Hybrid matters for short, identifier-heavy capability text (skill / package /
tool names), the regime where dense-only retrieval fails silently on exact
identifiers and rare terms. An optional `rerank` hook (any
`ef.Reranker`) re-scores the top fused candidates with a cross-encoder;
it defaults to `None` so retrieval stays offline and API-free out of the box.

All ranking is exact brute force — correct and instant at `ir`’s corpus
sizes — and surface-hits collapse to the best surface per artifact. Lexical and
fusion reuse `vd`; if `vd` is unavailable, hybrid degrades to dense and
lexical returns no results (both with a warning), so a missing optional dep
never hard-fails a search.

Beyond the within-corpus channel fusion above, [`fuse_hits()`](#ir.retrieve.fuse_hits) merges ranked
hit lists from **different sources** (corpora / embedders / modes) by weighted
Reciprocal Rank Fusion — raw scores never cross a source boundary, only ranks
do. It is the shared cross-source merge primitive consumed by federated
[`ir.discover()`](ir.html.md#ir.discover) and by an orchestration layer’s fan-in reranker (ir_09 §3).
Every search hit carries its corpus name as `source`
and its surface’s plan position as `surface_index`.

Two optional ranking signals act inside [`search()`](#ir.retrieve.search): `surface_weights`
multiplies the first-stage score per surface kind, and `dep_boost` adds a
structural score per candidate after the reranker (the shipped
[`dependency_evidence_boost()`](#ir.retrieve.dependency_evidence_boost) rewards dependencies on a caller-supplied
library set). Both default to off.

[`records_for_artifact()`](#ir.retrieve.records_for_artifact) is the hit-operation beneath retrieval-time
context expansion: given a hit’s `artifact_id`, it returns *all* of that
artifact’s stored records (its sibling surfaces), ordered — resolved through
the ledger, never by re-deriving record ids. The expansion operator itself
(`ir.expand.expand()` — retrieve → expand → rerank) builds on it.

### Module Attributes

| [`MODES`](#ir.retrieve.MODES)              | Ranking modes accepted by [`search()`](#ir.retrieve.search).                                                                                                                                                                                                                                                                                                         |
|---------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`FUSIONS`](#ir.retrieve.FUSIONS)            | Hybrid fusion methods accepted by [`search()`](#ir.retrieve.search) (`mode="hybrid"`).                                                                                                                                                                                                                                                                               |
| [`DFLT_RRF_K`](#ir.retrieve.DFLT_RRF_K)         | RRF rank constant — the `k` of `1 / (k + rank)` (standard default 60).                                                                                                                                                                                                                                                                                                                       |
| [`DFLT_BLEND_ALPHA`](#ir.retrieve.DFLT_BLEND_ALPHA)   | Dense weight in the `"blend"` fusion convex combination (`1-alpha` on the bounded lexical term).                                                                                                                                                                                                                                                                                             |
| [`DFLT_BM25_SAT_K`](#ir.retrieve.DFLT_BM25_SAT_K)    | `bm25 -> bm25/(bm25+k)`, a bounded squash to `[0, 1)` that needs no *per-query* normalization (which would erase the absolute-magnitude signal abstention calibration depends on).                                                                                                                                                                                                           |
| [`BM25_CACHE_MAXSIZE`](#ir.retrieve.BM25_CACHE_MAXSIZE) | How many per-candidate-set BM25 indexes a corpus keeps (least recently used evicted first).                                                                                                                                                                                                                                                                                                  |
| [`BM25_ENGINE`](#ir.retrieve.BM25_ENGINE)        | Which `vd.BM25Index` engine scores lexical queries.                                                                                                                                                                                                                                                                                                                                          |
| [`LexicalBackend`](#ir.retrieve.LexicalBackend)     | ranks the candidates against a query and returns the top `fetch` `(record_id, score)` pairs, best first.                                                                                                                                                                                                                                                                                     |
| [`LEXICAL_BACKENDS`](#ir.retrieve.LEXICAL_BACKENDS)   | The backends `search(lexical=...)` accepts by name.                                                                                                                                                                                                                                                                                                                                          |
| [`ScoreBoost`](#ir.retrieve.ScoreBoost)         | `hit -> float`, added to each candidate's score after fusion and the reranker, before the per-artifact collapse.                                                                                                                                                                                                                                                                             |
| [`Identity`](#ir.retrieve.Identity)           | `None` (default — hits from different sources never merge; same id, different corpus = different artifact), the string `"pointer"` (merge hits whose [`pointer`](ir.base.html.md#ir.base.SearchHit.pointer) match — opt-in, for corpora that genuinely index the same files), or any `hit -> hashable` callable (a falsy key falls back to per-source identity). |
| [`Ties`](#ir.retrieve.Ties)               | How [`fuse_hits()`](#ir.retrieve.fuse_hits) ranks one source's equal raw scores (the names are `scipy.stats.rankdata`'s): `"ordinal"` numbers them 1, 2, 3 in list order; `"min"` gives them the best rank they share, 1, 1, 3 (competition ranking).                                                                                                                   |
| [`Retriever`](#ir.retrieve.Retriever)          | `(query, **overrides) -> list[SearchHit]` — ir_09's Retriever leaf (one query, one corpus) as a swappable callable.                                                                                                                                                                                                                                                                          |

### Functions

| [`as_retriever`](#ir.retrieve.as_retriever)(corpus_or_name, \*\*search_defaults)   | Bind ONE corpus to the uniform [`Retriever`](#ir.retrieve.Retriever) contract.                  |
|------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| [`dependency_evidence_boost`](#ir.retrieve.dependency_evidence_boost)(relevant_libs, \*, ...)   | A `dep_boost` for [`search()`](#ir.retrieve.search): reward dependencies on *relevant_libs*. |
| [`fuse_hits`](#ir.retrieve.fuse_hits)(hits_by_source, \*[, rrf_k, ...])         | Merge per-source ranked hit lists into one ranking — by rank, not score.                                             |
| [`records_for_artifact`](#ir.retrieve.records_for_artifact)(store_or_corpus, ...[, ...])   | All stored records of *artifact_id*, ordered by `surface_index`.                                                     |
| [`search`](#ir.retrieve.search)(corpus, query, \*[, k, filter, ...])         | Return the top-*k* [`SearchHit`](ir.base.html.md#ir.base.SearchHit) for *query*.         |

### Exceptions

| [`NoLedgerEntry`](#ir.retrieve.NoLedgerEntry)   | The corpus has no ledger entry for the requested artifact.   |
|------------------------------------------------------------------|--------------------------------------------------------------|

### ir.retrieve.BM25_CACHE_MAXSIZE *= 8*

How many per-candidate-set BM25 indexes a corpus keeps (least recently used
evicted first). Each is a full tokenized copy of its slice, so this bounds memory.

### ir.retrieve.BM25_ENGINE *= 'auto'*

Which `vd.BM25Index` engine scores lexical queries. `"auto"` uses vd’s
`"bm25s"` engine when the `bm25s` package imports (same ranking as the
pure-Python engine, scores equal to float32 rounding, queries several times
faster, more on larger corpora; it comes with ir’s `bm25s` extra) and the pure-Python engine
otherwise. Set `"python"` for bit-identical scores across machines, or name
any engine in `vd.search.BM25_ENGINES`.

### ir.retrieve.DFLT_BLEND_ALPHA *= 0.5*

Dense weight in the `"blend"` fusion convex combination (`1-alpha` on the
bounded lexical term). `0.5` weighs the two equally.

### ir.retrieve.DFLT_BM25_SAT_K *= 8.0*

`bm25 -> bm25/(bm25+k)`, a
bounded squash to `[0, 1)` that needs no *per-query* normalization (which
would erase the absolute-magnitude signal abstention calibration depends on).

* **Type:**
  BM25 saturation constant for `"blend"` fusion

### ir.retrieve.DFLT_RRF_K *= 60*

RRF rank constant — the `k` of `1 / (k + rank)` (standard default 60).

### ir.retrieve.FUSIONS *= ('rrf', 'blend')*

Hybrid fusion methods accepted by [`search()`](#ir.retrieve.search) (`mode="hybrid"`).
`"rrf"` is the rank-based default; `"blend"` preserves score magnitude
(see `_blend_fuse()` and ir_08) for better abstention separability.

### ir.retrieve.Identity

`None`
(default — hits from different sources never merge; same id, different
corpus = different artifact), the string `"pointer"` (merge hits whose
[`pointer`](ir.base.html.md#ir.base.SearchHit.pointer) match — opt-in, for corpora that
genuinely index the same files), or any `hit -> hashable` callable (a
falsy key falls back to per-source identity).

* **Type:**
  How cross-source duplicates are detected in [`fuse_hits()`](#ir.retrieve.fuse_hits)

alias of `Callable`[[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.retrieve.LEXICAL_BACKENDS *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/typing.html#typing.Callable)[..., [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [float](https://docs.python.org/3/builtins/functions.html#float)]]]]* *= {'bm25': <function \_bm25_backend>, 'fts5': <function \_fts5_backend>}*

The backends `search(lexical=...)` accepts by name. Register another with
`LEXICAL_BACKENDS["name"] = backend`; a callable passed as `lexical=` is used as is.

### ir.retrieve.LexicalBackend

ranks the candidates against a query and returns the top
`fetch` `(record_id, score)` pairs, best first. `cache_key` identifies the
candidate set (`_candidate_key()`; `None` = do not cache), `options` is
the backend’s own parameters (for `"bm25"`, the `bm25=` Okapi parameters).

* **Type:**
  A lexical backend

alias of `Callable`[[…], `list[tuple[str, float]]`]

### ir.retrieve.MODES *= ('dense', 'lexical', 'hybrid', 'grep')*

Ranking modes accepted by [`search()`](#ir.retrieve.search).

### *exception* ir.retrieve.NoLedgerEntry

Bases: [`KeyError`](https://docs.python.org/3/builtins/exceptions.html#KeyError)

The corpus has no ledger entry for the requested artifact.

The *benign* miss (unknown artifact, or a corpus built without ledger
bookkeeping) — distinct from a stale/torn ledger, which raises a plain
`KeyError` describing the corruption. A `KeyError` subclass so
existing `except KeyError` callers keep working; the disclosure seam
catches this one specifically and tolerates it per hit.

### ir.retrieve.Retriever

`(query, **overrides) -> list[SearchHit]` — ir_09’s Retriever
leaf (one query, one corpus) as a swappable callable. [`as_retriever()`](#ir.retrieve.as_retriever)
binds one corpus to this contract so an orchestration layer (e.g. `raglab`)
can register an ir corpus as one source key without importing ir internals.

* **Type:**
  A retriever

alias of `Callable`[[…], `list[SearchHit]`]

### ir.retrieve.ScoreBoost

`hit -> float`, added to each candidate’s score
after fusion and the reranker, before the per-artifact collapse. See
[`dependency_evidence_boost()`](#ir.retrieve.dependency_evidence_boost).

* **Type:**
  A ranking-time score boost

alias of `Callable`[[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.retrieve.Ties

How [`fuse_hits()`](#ir.retrieve.fuse_hits) ranks one source’s equal raw scores (the names are
`scipy.stats.rankdata`’s): `"ordinal"` numbers them 1, 2, 3 in list order;
`"min"` gives them the best rank they share, 1, 1, 3 (competition ranking).

alias of [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[‘ordinal’, ‘min’]

### ir.retrieve.as_retriever(corpus_or_name, \*\*search_defaults)

Bind ONE corpus to the uniform [`Retriever`](#ir.retrieve.Retriever) contract.

Returns `retrieve(query, **overrides) -> list[SearchHit]` that calls
[`search()`](#ir.retrieve.search) with `search_defaults` (a per-call kwarg overrides a bound
default). A corpus *name* is resolved once via [`ir.open_corpus()`](ir.html.md#ir.open_corpus); pass
an open [`Corpus`](ir.index.html.md#ir.index.Corpus) to skip that. The returned callable carries
the bound corpus on `.corpus` for introspection.

```pycon
>>> retr = as_retriever(corpus, mode="hybrid", k=20)
>>> hits = retr("how do I deploy the app")
>>> hits = retr("deploy", filter={"owner": "me"})
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)]]

### ir.retrieve.dependency_evidence_boost(relevant_libs, `*`, weight, saturate=1, deps_field='deps')

A `dep_boost` for [`search()`](#ir.retrieve.search): reward dependencies on *relevant_libs*.

Reads the candidate’s `deps` filter field (as [`Package`](ir.strategy.html.md#ir.strategy.Package)
stores it), reduces each spec to its bare, PEP 503-normalized name, and
returns `weight * min(n, saturate) / saturate` where `n` counts the
dependencies found in *relevant_libs*. With the default `saturate=1` a
single relevant dependency earns the full `weight`. A structural signal,
cheap and model-free, that a prose reranker cannot be fooled out of: an
async-task package whose README says “DAG” does not depend on graph
libraries.

*relevant_libs* is the **caller’s** call: which libraries matter for a goal is
a planning decision that belongs to the agent layer, never to `ir`.
`weight` is added to the score on the search’s scale (an RRF fused score is
near `0.03`, a cosine near `0.5`, a sigmoid reranker in `(0, 1)`), so
tune it per configuration.

```pycon
>>> from ir.base import SearchHit
>>> boost = dependency_evidence_boost({"networkx"}, weight=0.1)
>>> boost(SearchHit("unbox", "description", 0.4, "", {"deps": ["networkx>=3"]}))
0.1
>>> boost(SearchHit("au", "description", 0.5, "", {"deps": ["anyio"]}))
0.0
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.retrieve.fuse_hits(hits_by_source, `*`, rrf_k=60, weights=None, identity=None, ties='ordinal', k=None)

Merge per-source ranked hit lists into one ranking — by rank, not score.

The cross-source counterpart of the within-corpus hybrid fusion: scores
from different (corpus, mode, embedder) tuples live on incommensurable
scales (ir_07: “a different model re-scales everything”), so **raw scores
never cross the source boundary** — within each source they order and
dedup that source’s hits (one scale, sound), and across sources only ranks
interact, via weighted Reciprocal Rank Fusion: each hit contributes
`weights[source] / (rrf_k + rank)`.

* **Parameters:**
  * **hits_by_source** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)]]) – `{source_name: ranked hits}`. Hits without a
    `source` are stamped with their mapping key (existing tags win,
    so one corpus bound under two keys still counts as one source).
    A `None` key is the *untagged pseudo-source*: its hits fuse as
    one rank group and stay unattributed (`source=None`). Within
    each list, duplicate artifacts — and, when `identity` is given,
    identity-duplicates — collapse to their best raw score before
    ranking, so a multi-query / multi-round pool can never
    double-count one artifact’s RRF mass.
  * **rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – the RRF rank constant (standard default 60).
  * **weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional per-source trust dial (default 1.0 each) — a
    source’s contribution scales linearly, no score comparability
    needed. Keys naming sources absent from `hits_by_source` are
    ignored (a per-round pool may legitimately lack a configured
    source); callers with a closed source set should validate keys
    upfront, as federated [`ir.discover()`](ir.html.md#ir.discover) does.
  * **identity** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – how cross-source duplicates merge — see [`Identity`](#ir.retrieve.Identity).
    Default `None`: never; each `(source, artifact_id)` stays a
    distinct result.
  * **ties** ([`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'ordinal'`, `'min'`]) – how a source’s equal raw scores rank. `"ordinal"` (default):
    1, 2, 3 in list order, which keeps sources that share no item
    interleaved one by one, but lets the input order (often time or id)
    decide who leads once `identity` merges the sources. `"min"`:
    equal scores share their best rank (1, 1, 3), so a source that
    cannot tell its items apart has no say between them, nor has the
    order in which tied artifacts are listed. Use it with an
    `identity`, when sources score the same items and one ties often
    (a word-overlap score that is 0.0 for most). Between sources that
    share few items it lets a mostly tied one fill the top `k` with
    its tied hits.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – truncate the fused ranking to this many hits.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)]
* **Returns:**
  the fused hits, best-first. Each carries the fused score in `score`
  and keeps its pre-fusion magnitude as `metadata["source_score"]` (+
  `"source_rank"`), so downstream consumers (abstention gates, LLM
  judges) never lose the per-source signal. When an `identity` merge
  combined several sources’ hits, `metadata["fused_sources"]` lists
  them and the representative hit is the one with the best rank (for
  `ties="min"`, see the end of this section).
  **Single-source input passes through with raw scores** (RRF of one
  list is that list’s order — same convention as the hybrid fusion’s
  single-channel fallback), so the fused-score rescaling only happens
  when there is genuinely something to fuse. The post-fusion `score`
  is ordinal: valid for ordering and relative cuts, meaningless against
  absolute floors — apply calibrated `min_score` floors per source,
  *before* fusing (see ir_07/ir_08 and `ir.discover`’s federated form).

  Equal fused scores are ordered by best per-source rank, then the order
  of `hits_by_source`, then `artifact_id`. Under `ties="min"` a tied
  hit counts here as the last of its group (of two such, the one in the
  smaller group is better), for the representative of an `identity` merge
  too: a source that ranked the item stands for it before one that did not.

```pycon
>>> def hits(*scores):
...     return [SearchHit(i, "text", s, "") for i, s in zip("abc", scores)]
>>> sources = {"overlap": hits(0.0, 0.0, 0.0), "dense": hits(0.7, 0.8, 0.9)}
>>> same_id = lambda h: h.artifact_id
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id)]  # list order wins
['a', 'c', 'b']
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id, ties="min")]
['c', 'b', 'a']
```

### ir.retrieve.records_for_artifact(store_or_corpus, artifact_id, `*`, surface_kind=None)

All stored records of *artifact_id*, ordered by `surface_index`.

The sibling-addressing primitive beneath retrieval-time context expansion:
a [`SearchHit`](ir.base.html.md#ir.base.SearchHit) names its artifact (and, via
`surface_index`, which surface of it matched);
this returns every surface of that artifact, in plan order, so an expansion
policy can stitch neighbors / parents around the hit.

Resolution is **ledger-backed only**: the artifact’s ledger entry lists its
`record_ids`. Record ids are never re-derived from a per-kind index like
`metadata["chunk_index"]` — on multi-kind strategies that index differs
from the plan-global `surface_index` baked into the id (see
[`ir.base.Record.make_id()`](ir.base.html.md#ir.base.Record.make_id)), so derivation would fetch wrong or missing
siblings.

* **Parameters:**
  * **store_or_corpus** – a [`CorpusStore`](ir.store.html.md#ir.store.CorpusStore), anything carrying
    one as `.store` (e.g. a [`Corpus`](ir.index.html.md#ir.index.Corpus)), or a corpus
    *name* — resolved straight to its local store: sibling lookup
    never embeds, so unlike [`ir.open_corpus()`](ir.html.md#ir.open_corpus) no embedder is
    loaded.
  * **artifact_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the artifact whose surfaces to fetch.
  * **surface_kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict to one surface kind (e.g. `"readme_chunk"`);
    a known artifact with no surfaces of that kind yields `[]`.
* **Raises:**
  * [**NoLedgerEntry**](#ir.retrieve.NoLedgerEntry) – the ledger has no entry for *artifact_id* (an unknown
        artifact, or a corpus built without [`ir.index.build()`](ir.index.html.md#ir.index.build)’s
        ledger bookkeeping), or a build has not written any of its records
        yet. A `KeyError` subclass. While a build is writing them, or after it
        was stopped, those written so far are returned.
  * [**KeyError**](https://docs.python.org/3/builtins/exceptions.html#KeyError) – an entry exists but lists a record missing from the store
        (a stale ledger: interrupted build or out-of-band
        `delete_record`) — data corruption, named in the message.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Record`](ir.base.html.md#ir.base.Record)]

### ir.retrieve.search(corpus, query, `*`, k=10, filter=None, surfaces=None, per_artifact=True, mode='dense', fusion=None, rrf_k=60, alpha=0.5, bm25_sat_k=8.0, fetch_k=None, rerank=None, rerank_text='surface', rerank_max_chars=2000, bm25=None, formulate=None, surface_weights=None, dep_boost=None, variant_weight=1.0, grep=None, doc_filter=None, lexical=None, lexical_options=None)

Return the top-*k* [`SearchHit`](ir.base.html.md#ir.base.SearchHit) for *query*.

* **Parameters:**
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **filter** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **per_artifact** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool))
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – (dense + BM25 fused). Hybrid is the strongest default for short,
    identifier-heavy text; `"dense"` is the historical behavior and is
    kept as the default for backward compatibility. `"grep"` treats *query*
    as a regex and reads the files the corpus indexed, live (no index, so it
    finds exact names and strings the index may miss or hold stale), under the
    corpus’s artifact ids, one hit per file: see [`ir.grep.grep_hits()`](ir.grep.html.md#ir.grep.grep_hits).
    Only `k`, `filter` and `grep` apply to it; it needs a file-backed
    corpus (`from_files`, `from_md_reports`).
  * **fusion** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `search_defaults`, else `"rrf"`) — `"rrf"` (the global default,
    rank-based Reciprocal Rank Fusion) or `"blend"` (magnitude-preserving
    convex blend; better abstention separability — see ir_08). Ignored for
    non-hybrid modes.
  * **rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **alpha** ([`float`](https://docs.python.org/3/builtins/functions.html#float))
  * **bm25_sat_k** ([`float`](https://docs.python.org/3/builtins/functions.html#float))
  * **fetch_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (default `max(k*5, 50)` when collapsing per artifact or reranking, else `k`);
    with `formulate`, that of each query.
  * **rerank** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – that re-scores the ranked candidates after fusion – the precision stage.
    The reranker sees the full candidate list (up to `fetch_k` items) and may
    reorder it; reranked hits carry the *reranker’s* score, which is on its own
    scale (see [`ir.rerank`](ir.rerank.html.md#module-ir.rerank), and [`ir.rerank.calibration_key()`](ir.rerank.html.md#ir.rerank.calibration_key) for
    abstention floors). Pass `"cross-encoder"` (or `"cross-encoder:<model>"`)
    for ef’s sentence-transformers cross-encoder, imported lazily; when that
    extra (`ir[rerank]`) is missing the search warns once and keeps the
    first-stage ranking. Default `None` keeps retrieval offline (no model
    download / API call).
  * **rerank_text** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – (default; the matched surface’s text), `"artifact"` (the artifact’s
    sibling surfaces joined in plan order, so a thin description is judged
    against its full README), or a callable `(corpus, meta) -> str`.
  * **rerank_max_chars** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **bm25** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (e.g. `{"k1": 1.5, "b": 0.75}`).
  * **lexical** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]], [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – a key of [`LEXICAL_BACKENDS`](#ir.retrieve.LEXICAL_BACKENDS) or a [`LexicalBackend`](#ir.retrieve.LexicalBackend) callable
    `"bm25"` is the in-memory `vd` BM25; `"fts5"` is the
    persisted, incremental SQLite FTS5 index ([`ir.lexical_fts5`](ir.lexical_fts5.html.md#module-ir.lexical_fts5)). Left out, it is
    `"bm25"`, except in a corpus that keeps its word index
    ([`ir.keep_word_index()`](ir.html.md#ir.keep_word_index)): `mode="lexical"` then asks that file and loads no
    other record, unless the search is restricted (`filter`, `surfaces`,
    `doc_filter`) or given `lexical_options` or `bm25`.
  * **lexical_options** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `match`). For `"bm25"` they default to `bm25`.
  * **formulate** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]]) – [str, …]\`\`) applied *before* retrieval — rewrite / expand / HyDE
    (ir_09 §3). Identity by default (embed the query verbatim). When it
    returns several queries, ir runs each and fuses the results (best surface
    per artifact). See [`ir.make_llm_formulator()`](ir.html.md#ir.make_llm_formulator).
  * **surface_weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `{"deps": 2.0}` to let a high-precision `deps` surface outrank prose
    chunks. Each surface-hit’s first-stage score (the fused score in hybrid
    mode) is multiplied by its kind’s weight (default 1.0). Each channel
    still retrieves its own top `fetch_k`; the weights reorder those
    candidates (in hybrid mode, the whole fused union) before the cut to
    `fetch_k`, the reranker and the per-artifact collapse. Setting them
    makes the search over-fetch like `rerank` does, and formulated
    sub-searches inherit them. Kinds the corpus lacks are ignored; weights
    must be finite and non-negative. Meant for the non-negative scores of
    hybrid fusion and BM25 (a negative dense cosine moves *down* when
    multiplied by a weight above 1). Weighted scores are on a different scale
    from unweighted ones, so they have a calibrated floor of their own:
    calibrate with the same `surface_weights` (`discover(min_score="auto")`
    warns and does not abstain by score until you have). Default `None`
    weighs every surface equally, as before.
  * **variant_weight** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – *variants* (every produced query other than `query`, compared trimmed
    and case-folded) before the cross-query merge takes the best score per
    surface. `1.0` (default) keeps today’s merge; below `1.0` the original
    outranks its formulations unless a variant matches clearly better, which
    guards against query drift (cf. RM3’s interpolation, query2doc’s repeated
    query). Negative scores (a dense cosine) move down, not up. It only helps
    when the formulator returns the original among its queries (a formulator
    that returns only variants, or one rewritten query, is scaled uniformly or
    not at all), and a `rerank` stage replaces the scores it weighted.
    Weighted scores are on a different scale from unweighted ones, so
    `discover(min_score="auto")` warns and skips the calibrated floor.
    No effect without `formulate`.
  * **dep_boost** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – added to each fetched candidate’s score after fusion and the reranker,
    before the per-artifact collapse – a structural signal next to the
    reranker’s textual one. [`dependency_evidence_boost()`](#ir.retrieve.dependency_evidence_boost) builds one from
    a caller-supplied library set. It reorders the fetched candidates (raise
    `fetch_k` to show it more); boosted scores need their own abstention
    floor (`discover(min_score="auto")` warns and skips it). Like
    `rerank` and `surface_weights`, it makes the search
    over-fetch (`max(k*5, 50)`) even with `per_artifact=False`, so pin
    `fetch_k` when comparing runs with and without it. Default `None`:
    no boost.
  * **grep** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (e.g. `{"fixed": True, "score_line": ir.grep.markdown_heading_score()}`).
  * **doc_filter** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]]) – anything is ranked, which records the caller may see. It runs ahead of the BM25
    index build, so a record it rejects takes no part in any score, term statistic,
    rank or count: results are identical to searching a corpus that never held it.
    This is ir’s one seam for access control; the vocabulary of who may see what
    (users, roles, ACLs) stays with the caller, who turns it into this predicate.
    A search with a `doc_filter` builds its BM25 index fresh each time (the
    cached index is keyed by data, and a predicate’s answers can change);
    `lexical="fts5"` keeps its index and takes its statistics over the records
    left, in about 1 ms per 1000 records of the corpus (up to 15 ms when every
    word is a very common one); scores are then the same to 12 digits. Not
    available with `mode="grep"`, which reads files live.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](ir.base.html.md#ir.base.SearchHit)]
