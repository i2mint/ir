"""Retrieval — hard metadata filtering + dense / lexical / hybrid ranking.

:func:`search` embeds the query, applies a hard metadata filter to narrow the
candidate set (the ``vd`` Mongo-style filter language — ownership, name, tags),
then ranks the survivors. Three ranking modes share that one filtered candidate
set:

- ``"dense"`` (default) — exact brute-force cosine over the embedding matrix.
- ``"lexical"`` — Okapi BM25 over the candidates' text (``vd.bm25_lexical_search``).
- ``"hybrid"`` — dense and lexical fused, either by Reciprocal Rank Fusion
  (``fusion="rrf"``, the default ``vd.reciprocal_rank_fusion`` rank-based fuse
  that sidesteps the cosine/BM25 score-scale mismatch) or by a
  magnitude-preserving convex blend (``fusion="blend"``) that keeps the dense
  cosine's absolute scale for better abstention separability (see ir_08).

Hybrid matters for short, identifier-heavy capability text (skill / package /
tool names), the regime where dense-only retrieval fails silently on exact
identifiers and rare terms. An optional ``rerank`` hook (any
:class:`ef.Reranker`) re-scores the top fused candidates with a cross-encoder;
it defaults to ``None`` so retrieval stays offline and API-free out of the box.

All ranking is exact brute force — correct and instant at ``ir``'s corpus
sizes — and surface-hits collapse to the best surface per artifact. Lexical and
fusion reuse ``vd``; if ``vd`` is unavailable, hybrid degrades to dense and
lexical returns no results (both with a warning), so a missing optional dep
never hard-fails a search.

Beyond the within-corpus channel fusion above, :func:`fuse_hits` merges ranked
hit lists from **different sources** (corpora / embedders / modes) by weighted
Reciprocal Rank Fusion — raw scores never cross a source boundary, only ranks
do. It is the shared cross-source merge primitive consumed by federated
:func:`ir.discover` and by an orchestration layer's fan-in reranker (ir_09 §3).
Every search hit carries its corpus name as :attr:`~ir.base.SearchHit.source`
and its surface's plan position as :attr:`~ir.base.SearchHit.surface_index`.

Two optional ranking signals act inside :func:`search`: ``surface_weights``
multiplies the first-stage score per surface kind, and ``dep_boost`` adds a
structural score per candidate after the reranker (the shipped
:func:`dependency_evidence_boost` rewards dependencies on a caller-supplied
library set). Both default to off.

:func:`records_for_artifact` is the hit-operation beneath retrieval-time
context expansion: given a hit's ``artifact_id``, it returns *all* of that
artifact's stored records (its sibling surfaces), ordered — resolved through
the ledger, never by re-deriving record ids. The expansion operator itself
(:func:`ir.expand.expand` — retrieve → expand → rerank) builds on it.
"""

from __future__ import annotations

import hashlib
import json
import math
import numbers
import threading
import warnings
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from functools import reduce
from itertools import groupby
from operator import add, itemgetter
from types import SimpleNamespace
from typing import Any, Callable, Literal, get_args

import numpy as np

from .base import Record, SearchHit, best_per_artifact, ledger_key, tag_source
from .embed import EmbedderMismatch
from .formulate import Formulator
from .rerank import DFLT_RERANK_MAX_CHARS, passage_texts, resolve_reranker

#: Ranking modes accepted by :func:`search`.
MODES = ("dense", "lexical", "hybrid", "grep")

#: Hybrid fusion methods accepted by :func:`search` (``mode="hybrid"``).
#: ``"rrf"`` is the rank-based default; ``"blend"`` preserves score magnitude
#: (see :func:`_blend_fuse` and ir_08) for better abstention separability.
FUSIONS = ("rrf", "blend")

#: RRF rank constant — the ``k`` of ``1 / (k + rank)`` (standard default 60).
DFLT_RRF_K = 60

#: Dense weight in the ``"blend"`` fusion convex combination (``1-alpha`` on the
#: bounded lexical term). ``0.5`` weighs the two equally.
DFLT_BLEND_ALPHA = 0.5

#: BM25 saturation constant for ``"blend"`` fusion: ``bm25 -> bm25/(bm25+k)``, a
#: bounded squash to ``[0, 1)`` that needs no *per-query* normalization (which
#: would erase the absolute-magnitude signal abstention calibration depends on).
DFLT_BM25_SAT_K = 8.0


def _matches(metadata: Mapping[str, Any], filter: Mapping[str, Any]) -> bool:
    """Mongo-style metadata match via ``vd``; an unsupported operator raises.

    (An invalid filter used to be swallowed into "no matches", which an agent
    cannot tell from a real empty result.)
    """
    from vd.filters import matches_filter

    return matches_filter(dict(metadata), dict(filter))


def _embed_query(embedder, query: str) -> np.ndarray:
    from .index import _embed

    vec = _embed(embedder, [query], "query")[0]
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm else vec


def _filter_candidates(
    metas: list[dict],
    surfaces: Iterable[str] | None,
    filter: Mapping[str, Any] | None,
    doc_filter: Callable[[Mapping[str, Any]], bool] | None = None,
) -> list[int]:
    """Row indices surviving the surface restriction, the hard metadata filter and ``doc_filter``."""
    surface_set = set(surfaces) if surfaces is not None else None
    candidates = []
    for j, m in enumerate(metas):
        if surface_set is not None and m["surface_kind"] not in surface_set:
            continue
        if filter is not None and not _matches(m.get("metadata", {}), filter):
            continue
        if doc_filter is not None and not doc_filter(m.get("metadata", {})):
            continue
        candidates.append(j)
    return candidates


def _dense_ranked(
    corpus,
    mat: np.ndarray,
    ids: list[str],
    candidates: list[int],
    query: str,
    fetch: int,
) -> list[tuple[str, float]]:
    """Top-*fetch* ``(record_id, cosine)`` pairs by exact brute-force cosine."""
    qv = _embed_query(corpus.embedder, query)
    if qv.shape[0] != mat.shape[1]:
        name = getattr(corpus, "name", "<name>")
        built_with = getattr(corpus, "embedder_id", "") or "unknown"
        raise EmbedderMismatch(
            f"Query embedding dim {qv.shape[0]} != index dim {mat.shape[1]}: "
            f"corpus {name!r} was built with embedder {built_with!r} but is "
            f"being queried with a different embedder. Rebuild it with the embedder "
            f"you query with (registered corpora: `ir build {name}`; corpora built "
            f"from Python: `ir.build(...)` again); or query without embeddings: "
            f"`ir search {name} <query> --mode lexical`."
        )
    sub = mat[candidates]
    scores = sub @ qv
    order = np.argsort(-scores)[:fetch]
    return [(ids[candidates[o]], float(scores[o])) for o in order]


#: How many per-candidate-set BM25 indexes a corpus keeps (least recently used
#: evicted first). Each is a full tokenized copy of its slice, so this bounds memory.
BM25_CACHE_MAXSIZE = 8
_BM25_CACHE_LOCK = threading.Lock()

#: Which ``vd.BM25Index`` engine scores lexical queries. ``"auto"`` uses vd's
#: ``"bm25s"`` engine when the ``bm25s`` package imports (same ranking as the
#: pure-Python engine, scores equal to float32 rounding, queries several times
#: faster, more on larger corpora; it comes with ir's ``bm25s`` extra) and the pure-Python engine
#: otherwise. Set ``"python"`` for bit-identical scores across machines, or name
#: any engine in ``vd.search.BM25_ENGINES``.
BM25_ENGINE = "auto"


def _resolve_bm25_engine(engine: str) -> str:
    """The concrete ``vd`` BM25 engine name for *engine* (resolving ``"auto"``)."""
    if engine != "auto":
        return engine
    try:
        from vd.search import BM25_ENGINES

        import bm25s  # noqa: F401
    except Exception:  # no bm25s, or a vd that predates its engine seam
        return "python"
    return "bm25s" if "bm25s" in BM25_ENGINES else "python"


def _candidate_key(
    surfaces: tuple[str, ...] | None,
    filter: Mapping[str, Any] | None,
    doc_filter: Callable | None = None,
) -> tuple | None:
    """A hashable key identifying a candidate set (surface restriction + filter).

    For a fixed :class:`~ir.index.Corpus` instance the candidate set is fully
    determined by the surface restriction and the hard metadata filter, so two
    searches sharing both can share one BM25 index. The filter is canonicalized
    with sorted keys so logically-equal filters land on the same cache entry.
    A ``doc_filter`` makes the key ``None``: a predicate cannot be digested, and its
    answers may change, so the index is built fresh and never cached.
    """
    if doc_filter is not None:
        return None
    if filter is None:
        return (surfaces, None)
    # A digest, not the JSON text: an ``$in`` filter over many ids is megabytes
    # of string, which would be held as the dict key for as long as it is cached.
    text = json.dumps(filter, sort_keys=True, default=str)
    return (surfaces, hashlib.sha1(text.encode()).hexdigest())


def _bm25_index_for(corpus, ids, metas, candidates, cache_key):
    """A ``vd.BM25Index`` over the candidate texts, cached on the corpus instance.

    BM25's term statistics (document frequencies, lengths) are
    *query-independent*, so the index is built once per candidate set and reused
    across queries. Rebuilding it on every query — re-tokenizing every document
    each time — is the lexical/hybrid bottleneck for batch evaluation and the
    reason large corpora did not scale. The cache lives on the corpus instance,
    which is immutable during its lifetime and freshly created whenever the
    corpus is (re)built or reopened, so the cache never goes stale.

    The candidate texts are exposed to ``vd`` as a zero-copy mapping view
    (``record_id -> obj`` with ``.text`` / ``.metadata``) so no vectors are
    duplicated and BM25 covers only the already-filtered candidates. Returns
    ``None`` (with a warning) if ``vd`` is unavailable, letting lexical mode
    return nothing and hybrid degrade to dense.

    At most ``BM25_CACHE_MAXSIZE`` indexes are kept (LRU, the unfiltered one
    included); a workload rotating through more filters rebuilds on each miss.
    """
    try:
        from vd import BM25Index
    except Exception:
        warnings.warn(
            "vd.BM25Index unavailable; BM25 lexical ranking is skipped. Hybrid "
            "falls back to dense; lexical mode returns no results. Install `vd` "
            "for lexical/hybrid retrieval.",
            stacklevel=3,
        )
        return None

    engine = _resolve_bm25_engine(BM25_ENGINE)
    uncached = cache_key is None  # a doc_filter: never cached (see _candidate_key)
    cache_key = (cache_key, engine)  # switching engines must not serve a stale index
    cache = None if uncached else getattr(corpus, "_bm25_index_cache", None)
    if cache is None and not uncached:
        cache = OrderedDict()
        try:
            corpus._bm25_index_cache = cache
        except Exception:
            pass  # corpus doesn't admit attribute caching → build fresh each call
    if cache is not None:
        with _BM25_CACHE_LOCK:  # searches may run in a server threadpool
            index = cache.get(cache_key)
            if index is not None:
                cache.move_to_end(cache_key)
                return index

    collection = {
        ids[j]: SimpleNamespace(
            text=metas[j]["text"], metadata=metas[j].get("metadata", {})
        )
        for j in candidates
    }
    # The default engine is passed implicitly, so a vd without the seam still works.
    index = (
        BM25Index(collection)
        if engine == "python"
        else BM25Index(collection, engine=engine)
    )
    if cache is not None:
        with _BM25_CACHE_LOCK:
            cache[cache_key] = index
            while len(cache) > BM25_CACHE_MAXSIZE:  # LRU: varied filters stay bounded
                cache.popitem(last=False)
    return index


def _lexical_ranked(
    index,
    query: str,
    fetch: int,
    bm25: Mapping[str, Any] | None,
) -> list[tuple[str, float]]:
    """Top-*fetch* ``(record_id, bm25_score)`` pairs from a prebuilt BM25 index.

    ``index`` is a ``vd.BM25Index`` (see :func:`_bm25_index_for`) or ``None``
    when ``vd`` is unavailable, in which case lexical ranking is empty.
    """
    if index is None:
        return []
    results = index.search(query, limit=fetch, **(bm25 or {}))
    return [(r["id"], float(r["score"])) for r in results]


#: A lexical backend: ranks the candidates against a query and returns the top
#: ``fetch`` ``(record_id, score)`` pairs, best first. ``cache_key`` identifies the
#: candidate set (:func:`_candidate_key`; ``None`` = do not cache), ``options`` is
#: the backend's own parameters (for ``"bm25"``, the ``bm25=`` Okapi parameters).
LexicalBackend = Callable[..., "list[tuple[str, float]]"]


def _bm25_backend(
    corpus, ids, metas, candidates, query, *, fetch, cache_key, options=None
) -> list[tuple[str, float]]:
    """The default :data:`LexicalBackend`: in-memory Okapi BM25 through ``vd``."""
    index = _bm25_index_for(corpus, ids, metas, candidates, cache_key)
    return _lexical_ranked(index, query, fetch, options)


#: The backends ``search(lexical=...)`` accepts by name. Register another with
#: ``LEXICAL_BACKENDS["name"] = backend``; a callable passed as ``lexical=`` is used as is.
LEXICAL_BACKENDS: dict[str, LexicalBackend] = {"bm25": _bm25_backend}


def _fts5_backend(*args, **kwargs):
    """The ``"fts5"`` backend, imported on first use (``sqlite3`` FTS5 is stdlib)."""
    from .lexical_fts5 import fts5_backend

    return fts5_backend(*args, **kwargs)


LEXICAL_BACKENDS["fts5"] = _fts5_backend


def _from_word_index(store, query, *, fetch):
    """``(ranked, metas by record id)`` from the word index a corpus keeps on disk.

    ``(None, {})`` when there is none that can answer (:mod:`ir.word_index`), and the
    records have to be loaded. Reads the records it returns and no other. One deleted
    since the index was written is left out, and the next ones are asked for in its place.
    """
    from .index import keeps_word_index
    from .store import _TORN_RECORD_ERRORS
    from .word_index import ranked as ranked_by_word_index

    if not keeps_word_index(store):
        return None, {}
    metas: dict = {}
    asked = fetch
    while True:
        ranked = ranked_by_word_index(store.index_dir, query, fetch=asked)
        if ranked is None:
            return None, {}
        for rid, _score in ranked:
            if rid not in metas:
                try:
                    metas[rid] = store.meta[rid]
                except _TORN_RECORD_ERRORS:
                    metas[rid] = None
        there = [(rid, score) for rid, score in ranked if metas[rid] is not None]
        if len(there) >= fetch or len(ranked) < asked:
            return there[:fetch], {rid: metas[rid] for rid, _ in there[:fetch]}
        asked *= 4


def _lexical_options(lexical, lexical_options, bm25):
    """The options a lexical backend gets: ``lexical_options``, else ``bm25`` for ``"bm25"``."""
    if lexical_options is not None:
        return lexical_options
    return bm25 if lexical == "bm25" else None


def _resolve_lexical(lexical: str | LexicalBackend) -> LexicalBackend:
    """The :data:`LexicalBackend` for a ``lexical=`` value (a name or a callable)."""
    if callable(lexical):
        return lexical
    try:
        return LEXICAL_BACKENDS[lexical]
    except KeyError:
        raise ValueError(
            f"unknown lexical backend {lexical!r}; expected one of "
            f"{sorted(LEXICAL_BACKENDS)} or a callable"
        ) from None


def _grep_search(corpus, pattern, *, k, filter, options) -> list[SearchHit]:
    """``mode="grep"``: grep the files *corpus* indexed, under its artifact ids."""
    from .grep import corpus_paths, grep_hits

    paths = corpus_paths(corpus)
    if not paths:
        raise ValueError(
            f"mode='grep' needs a file-backed corpus; {getattr(corpus, 'name', corpus)!r} "
            "stored no file paths (only from_files / from_md_reports corpora do)"
        )
    opts = dict(options or {})
    for taken in ("roots", "paths", "id_of", "metadata_of", "filter", "k"):
        if taken in opts:
            raise ValueError(f"grep={{{taken!r}: ...}} is set by mode='grep' itself")
    if filter:  # filter on the metadata the corpus stored, as the other modes do
        from vd.filters import matches_filter

        by_id: dict[str, dict] = {}
        _ids, metas = corpus.store.metas()
        for meta in metas:
            by_id.setdefault(meta.get("artifact_id"), meta.get("metadata") or {})
        wanted = dict(filter)
        paths = {
            aid: p
            for aid, p in paths.items()
            if matches_filter(by_id.get(aid, {}), wanted)
        }
    return grep_hits(
        pattern,
        paths=paths,
        k=k,
        source=getattr(corpus, "name", None),
        **opts,
    )


def _rrf_fuse(
    dense: list[tuple[str, float]],
    lexical: list[tuple[str, float]],
    rrf_k: int,
    fetch: int | None,
) -> list[tuple[str, float]]:
    """Fuse dense + lexical rankings via ``vd.reciprocal_rank_fusion``.

    Falls back to the dense ranking if ``vd`` is unavailable or lexical is
    empty (RRF of a single non-empty list is just that list's order). A
    ``fetch`` of ``None`` keeps the whole fused union.
    """
    if not lexical:
        return dense[:fetch]
    try:
        from vd import reciprocal_rank_fusion
    except Exception:
        warnings.warn(
            "vd.reciprocal_rank_fusion unavailable; falling back to dense "
            "ranking for hybrid search.",
            stacklevel=3,
        )
        return dense[:fetch]

    fused = reciprocal_rank_fusion(
        [
            [{"id": rid, "score": s} for rid, s in dense],
            [{"id": rid, "score": s} for rid, s in lexical],
        ],
        k=rrf_k,
    )
    return [(item["id"], float(item["rrf_score"])) for item in fused[:fetch]]


def _blend_fuse(
    dense: list[tuple[str, float]],
    lexical: list[tuple[str, float]],
    alpha: float,
    bm25_sat_k: float,
    fetch: int | None,
) -> list[tuple[str, float]]:
    """Fuse dense + lexical by a magnitude-preserving convex blend.

    ``fused = alpha * cosine + (1 - alpha) * bm25 / (bm25 + bm25_sat_k)``.

    Unlike :func:`_rrf_fuse` (rank-only — every query's top hit collapses to ~the
    same fused score, which destroys the score-distribution separability that
    abstention calibration relies on; see ir_07/ir_08), this keeps the dense
    cosine's **absolute** magnitude. The dense term carries the in-scope /
    out-of-scope signal (it is low across the board for an irrelevant query),
    while the BM25 term is squashed into a bounded ``[0, 1)`` range with a *fixed*
    constant — deliberately **not** per-query min-max normalized, which would
    rescale every query's best hit to 1.0 and wash that signal out. Cosine is
    already on a fixed ``[-1, 1]`` scale, so the two terms are commensurable.

    Falls back to the single non-empty ranking (dense, when ``vd`` is missing) so
    it degrades exactly like :func:`_rrf_fuse`.
    """
    if not lexical:
        return dense[:fetch]
    if not dense:
        return lexical[:fetch]
    dense_score = dict(dense)
    lex_score = dict(lexical)
    # Preserve first-seen order for deterministic tie-breaking (dense first).
    ids = list(dict.fromkeys([rid for rid, _ in dense] + [rid for rid, _ in lexical]))
    fused = []
    for rid in ids:
        d = dense_score.get(rid, 0.0)
        b = lex_score.get(rid, 0.0)
        b_sat = b / (b + bm25_sat_k) if b > 0 else 0.0
        fused.append((rid, alpha * d + (1.0 - alpha) * b_sat))
    fused.sort(key=lambda kv: -kv[1])
    return fused[:fetch]


def _check_surface_weights(
    surface_weights: Mapping[str, float] | None,
) -> dict[str, float]:
    """Validate ``surface_weights``: finite, non-negative numbers keyed by kind."""
    if not surface_weights:
        return {}
    checked = {}
    for kind, weight in surface_weights.items():
        if (
            isinstance(weight, bool)
            or not isinstance(weight, numbers.Real)
            or not math.isfinite(weight)
            or weight < 0
        ):
            raise ValueError(
                f"surface_weights[{kind!r}] = {weight!r}; a surface weight must be a "
                f"finite, non-negative number (use surfaces= to exclude a kind)."
            )
        checked[str(kind)] = float(weight)
    return checked


def _weight_surfaces(
    ranked: list[tuple[str, float]],
    meta_by_id: Mapping[str, dict],
    weights: Mapping[str, float],
) -> list[tuple[str, float]]:
    """Multiply each score by its surface kind's weight (default 1), best first.

    The sort is stable, so equally scored candidates keep their first-stage order.
    """
    weighted = [
        (rid, score * weights.get(meta_by_id[rid]["surface_kind"], 1.0))
        for rid, score in ranked
    ]
    weighted.sort(key=lambda kv: -kv[1])
    return weighted


#: A ranking-time score boost: ``hit -> float``, added to each candidate's score
#: after fusion and the reranker, before the per-artifact collapse. See
#: :func:`dependency_evidence_boost`.
ScoreBoost = Callable[[SearchHit], float]


def _boosted(hits: list[SearchHit], boost: ScoreBoost) -> list[SearchHit]:
    """``hits`` with ``boost(hit)`` added to each score, best first (stable)."""
    out = []
    for hit in hits:
        extra = boost(hit)
        if (
            isinstance(extra, bool)
            or not isinstance(extra, numbers.Real)
            or not math.isfinite(extra)
        ):
            raise ValueError(
                f"dep_boost returned {extra!r} for {hit.artifact_id!r}; "
                f"expected a finite number."
            )
        out.append(replace(hit, score=hit.score + float(extra)) if extra else hit)
    return sorted(out, key=lambda h: h.score, reverse=True)


def _norm_dist_name(name: str) -> str:
    """A bare distribution name, lower-cased and PEP 503-normalized."""
    from .graph import normalize_dist_name

    return normalize_dist_name(name)


def dependency_evidence_boost(
    relevant_libs: Iterable[str],
    *,
    weight: float,
    saturate: int = 1,
    deps_field: str = "deps",
) -> ScoreBoost:
    """A ``dep_boost`` for :func:`search`: reward dependencies on *relevant_libs*.

    Reads the candidate's ``deps`` filter field (as :class:`~ir.strategy.Package`
    stores it), reduces each spec to its bare, PEP 503-normalized name, and
    returns ``weight * min(n, saturate) / saturate`` where ``n`` counts the
    dependencies found in *relevant_libs*. With the default ``saturate=1`` a
    single relevant dependency earns the full ``weight``. A structural signal,
    cheap and model-free, that a prose reranker cannot be fooled out of: an
    async-task package whose README says "DAG" does not depend on graph
    libraries.

    *relevant_libs* is the **caller's** call: which libraries matter for a goal is
    a planning decision that belongs to the agent layer, never to ``ir``.
    ``weight`` is added to the score on the search's scale (an RRF fused score is
    near ``0.03``, a cosine near ``0.5``, a sigmoid reranker in ``(0, 1)``), so
    tune it per configuration.

    >>> from ir.base import SearchHit
    >>> boost = dependency_evidence_boost({"networkx"}, weight=0.1)
    >>> boost(SearchHit("unbox", "description", 0.4, "", {"deps": ["networkx>=3"]}))
    0.1
    >>> boost(SearchHit("au", "description", 0.5, "", {"deps": ["anyio"]}))
    0.0
    """
    if not math.isfinite(weight):
        raise ValueError(f"weight must be a finite number, got {weight!r}")
    if not isinstance(saturate, int) or saturate < 1:
        raise ValueError(f"saturate must be a positive int, got {saturate!r}")
    if isinstance(relevant_libs, str):
        raise TypeError(
            f"relevant_libs must be a collection of names, not the string "
            f"{relevant_libs!r} (write {{{relevant_libs!r}}})."
        )
    libs = frozenset(_norm_dist_name(lib) for lib in relevant_libs)

    def boost(hit: SearchHit) -> float:
        deps = hit.metadata.get(deps_field) or ()
        if isinstance(deps, str):
            deps = [deps]
        names = {_norm_dist_name(d) for d in deps}
        n = len(names & libs)
        return weight * min(n, saturate) / saturate if n else 0.0

    return boost


def _apply_rerank(
    corpus,
    query: str,
    ranked: list[tuple[str, float]],
    meta_by_id: Mapping[str, dict],
    rerank: Callable,
    limit: int,
    *,
    rerank_text: Any = "surface",
    max_chars: int = DFLT_RERANK_MAX_CHARS,
) -> list[tuple[str, float]]:
    """Re-score the ranked candidates with an :class:`ef.Reranker` via ``ef.rerank``.

    The reranker reads :func:`ir.rerank.passage_texts` of each candidate (the matched
    surface by default) and may reorder freely; the top ``limit`` are kept and its score
    replaces the candidate score. Candidates that share a passage (every surface of one
    artifact under ``rerank_text="artifact"``) are scored once and share the score, in
    their first-stage order, so a cross-encoder is never run twice on the same text.
    """
    from ef import rerank as ef_rerank

    texts = passage_texts(
        corpus, [meta_by_id[rid] for rid, _ in ranked], rerank_text, max_chars=max_chars
    )
    groups: dict[str, list[str]] = {}
    for text, (rid, _) in zip(texts, ranked, strict=True):
        groups.setdefault(text, []).append(rid)
    segments = [{"text": text, "_group": text} for text in groups]
    reordered = ef_rerank(query, segments, rerank)
    out: list[tuple[str, float]] = []
    for segment in reordered:
        score = float(segment.get("metadata", {}).get("rerank_score", 0.0))
        out.extend((rid, score) for rid in groups[segment["_group"]])
    return out[:limit]


def _distinct_surfaces(hits: list[SearchHit]) -> list[SearchHit]:
    """``hits`` with each ``(artifact, surface)`` once, at its best score, best first."""
    best: dict[tuple, SearchHit] = {}
    for hit in hits:
        key = (hit.artifact_id, hit.surface_kind, hit.surface_index)
        if key not in best or hit.score > best[key].score:
            best[key] = hit
    return sorted(best.values(), key=lambda h: h.score, reverse=True)


def _rerank_hits(
    corpus,
    query: str,
    hits: list[SearchHit],
    rerank: Callable,
    *,
    rerank_text: Any,
    max_chars: int,
) -> list[SearchHit]:
    """Rerank already-built hits (the multi-query merge) against ``query``.

    Hits are keyed by position; the reranker sees the same passages
    :func:`_apply_rerank` would give it, and each hit keeps its surface but takes the
    reranker's score.
    """
    metas = {
        str(i): {
            "artifact_id": h.artifact_id,
            "surface_kind": h.surface_kind,
            "surface_index": h.surface_index,
            "text": h.text,
            "metadata": h.metadata,
        }
        for i, h in enumerate(hits)
    }
    ranked = _apply_rerank(
        corpus,
        query,
        [(rid, h.score) for rid, h in zip(metas, hits, strict=True)],
        metas,
        rerank,
        len(hits),
        rerank_text=rerank_text,
        max_chars=max_chars,
    )
    return [replace(hits[int(rid)], score=score) for rid, score in ranked]


def _norm_query(query: str) -> str:
    """A query's identity for "is this the original?": trimmed and case-folded."""
    return " ".join(query.split()).casefold()


def _demote(score: float, weight: float) -> float:
    """``score * weight`` for ``score >= 0``; a negative score moves further *down*.

    (Plain multiplication by a weight below 1 would promote a negative cosine.)
    """
    return score - (1.0 - weight) * abs(score)


def search(
    corpus,
    query: str,
    *,
    k: int = 10,
    filter: Mapping[str, Any] | None = None,
    surfaces: Iterable[str] | None = None,
    per_artifact: bool = True,
    mode: str = "dense",
    fusion: str | None = None,
    rrf_k: int = DFLT_RRF_K,
    alpha: float = DFLT_BLEND_ALPHA,
    bm25_sat_k: float = DFLT_BM25_SAT_K,
    fetch_k: int | None = None,
    rerank: Callable | str | None = None,
    rerank_text: str | Callable = "surface",
    rerank_max_chars: int = DFLT_RERANK_MAX_CHARS,
    bm25: Mapping[str, Any] | None = None,
    formulate: Formulator | None = None,
    surface_weights: Mapping[str, float] | None = None,
    dep_boost: ScoreBoost | None = None,
    variant_weight: float = 1.0,
    grep: Mapping[str, Any] | None = None,
    doc_filter: Callable[[Mapping[str, Any]], bool] | None = None,
    lexical: str | LexicalBackend | None = None,
    lexical_options: Mapping[str, Any] | None = None,
) -> list[SearchHit]:
    """Return the top-*k* :class:`~ir.base.SearchHit` for *query*.

    Parameters
    ----------
    k : number of results.
    filter : a ``vd`` Mongo-style filter over record metadata (hard filter).
    surfaces : restrict to these surface kinds (e.g. ``{"description"}``).
    per_artifact : collapse to the best surface per artifact (default True).
    mode : ``"dense"`` (default, cosine), ``"lexical"`` (BM25), or ``"hybrid"``
        (dense + BM25 fused). Hybrid is the strongest default for short,
        identifier-heavy text; ``"dense"`` is the historical behavior and is
        kept as the default for backward compatibility. ``"grep"`` treats *query*
        as a regex and reads the files the corpus indexed, live (no index, so it
        finds exact names and strings the index may miss or hold stale), under the
        corpus's artifact ids, one hit per file: see :func:`ir.grep.grep_hits`.
        Only ``k``, ``filter`` and ``grep`` apply to it; it needs a file-backed
        corpus (``from_files``, ``from_md_reports``).
    fusion : how ``"hybrid"`` fuses dense + lexical (``None``: the corpus's
        ``search_defaults``, else ``"rrf"``) — ``"rrf"`` (the global default,
        rank-based Reciprocal Rank Fusion) or ``"blend"`` (magnitude-preserving
        convex blend; better abstention separability — see ir_08). Ignored for
        non-hybrid modes.
    rrf_k : the RRF rank constant for ``fusion="rrf"`` (standard default 60).
    alpha : dense weight for ``fusion="blend"`` (``1-alpha`` on lexical).
    bm25_sat_k : BM25 saturation constant for ``fusion="blend"``.
    fetch_k : candidate depth before fusion / reranking / dedupe
        (default ``max(k*5, 50)`` when collapsing per artifact or reranking, else ``k``).
    rerank : an optional :class:`ef.Reranker` (``(query, segments) -> scores``)
        that re-scores the ranked candidates after fusion -- the precision stage.
        The reranker sees the full candidate list (up to ``fetch_k`` items) and may
        reorder it; reranked hits carry the *reranker's* score, which is on its own
        scale (see :mod:`ir.rerank`, and :func:`ir.rerank.calibration_key` for
        abstention floors). Pass ``"cross-encoder"`` (or ``"cross-encoder:<model>"``)
        for ef's sentence-transformers cross-encoder, imported lazily; when that
        extra (``ir[rerank]``) is missing the search warns once and keeps the
        first-stage ranking. Default ``None`` keeps retrieval offline (no model
        download / API call).
    rerank_text : what the reranker reads for each candidate -- ``"surface"``
        (default; the matched surface's text), ``"artifact"`` (the artifact's
        sibling surfaces joined in plan order, so a thin description is judged
        against its full README), or a callable ``(corpus, meta) -> str``.
    rerank_max_chars : cap on one ``"artifact"`` passage's length.
    bm25 : optional Okapi params forwarded to ``vd.bm25_lexical_search``
        (e.g. ``{"k1": 1.5, "b": 0.75}``).
    lexical : which backend ranks the lexical leg of ``mode="lexical"`` / ``"hybrid"``:
        a key of :data:`LEXICAL_BACKENDS` or a :data:`LexicalBackend` callable
        ``"bm25"`` is the in-memory ``vd`` BM25; ``"fts5"`` is the
        persisted, incremental SQLite FTS5 index (:mod:`ir.lexical_fts5`). Left out, it is
        ``"bm25"``, except in a corpus that keeps its word index
        (:func:`ir.keep_word_index`): ``mode="lexical"`` then asks that file and loads no
        other record, unless the search is restricted (``filter``, ``surfaces``,
        ``doc_filter``) or given ``lexical_options`` or ``bm25``.
    lexical_options : the chosen backend's own options (``fts5``: ``prefix``,
        ``match``). For ``"bm25"`` they default to ``bm25``.
    formulate : an optional :data:`~ir.formulate.Formulator` (``query -> str |
        [str, ...]``) applied *before* retrieval — rewrite / expand / HyDE
        (ir_09 §3). Identity by default (embed the query verbatim). When it
        returns several queries, ir runs each and fuses the results (best surface
        per artifact). See :func:`ir.make_llm_formulator`.
    surface_weights : optional ``{surface_kind: weight}`` multipliers, e.g.
        ``{"deps": 2.0}`` to let a high-precision ``deps`` surface outrank prose
        chunks. Each surface-hit's first-stage score (the fused score in hybrid
        mode) is multiplied by its kind's weight (default 1.0). Each channel
        still retrieves its own top ``fetch_k``; the weights reorder those
        candidates (in hybrid mode, the whole fused union) before the cut to
        ``fetch_k``, the reranker and the per-artifact collapse. Setting them
        makes the search over-fetch like ``rerank`` does, and formulated
        sub-searches inherit them. Kinds the corpus lacks are ignored; weights
        must be finite and non-negative. Meant for the non-negative scores of
        hybrid fusion and BM25 (a negative dense cosine moves *down* when
        multiplied by a weight above 1). Weighted scores are on a different scale
        from unweighted ones, so they have a calibrated floor of their own:
        calibrate with the same ``surface_weights`` (``discover(min_score="auto")``
        warns and does not abstain by score until you have). Default ``None``
        weighs every surface equally, as before.
    variant_weight : in ``[0, 1]``: demotes the scores of the formulator's
        *variants* (every produced query other than ``query``, compared trimmed
        and case-folded) before the cross-query merge takes the best score per
        surface. ``1.0`` (default) keeps today's merge; below ``1.0`` the original
        outranks its formulations unless a variant matches clearly better, which
        guards against query drift (cf. RM3's interpolation, query2doc's repeated
        query). Negative scores (a dense cosine) move down, not up. It only helps
        when the formulator returns the original among its queries (a formulator
        that returns only variants, or one rewritten query, is scaled uniformly or
        not at all), and a ``rerank`` stage replaces the scores it weighted.
        Weighted scores are on a different scale from unweighted ones, so
        ``discover(min_score="auto")`` warns and skips the calibrated floor.
        No effect without ``formulate``.
    dep_boost : an optional :data:`ScoreBoost` (``hit -> float``) whose value is
        added to each fetched candidate's score after fusion and the reranker,
        before the per-artifact collapse -- a structural signal next to the
        reranker's textual one. :func:`dependency_evidence_boost` builds one from
        a caller-supplied library set. It reorders the fetched candidates (raise
        ``fetch_k`` to show it more); boosted scores need their own abstention
        floor (``discover(min_score="auto")`` warns and skips it). Like
        ``rerank`` and ``surface_weights``, it makes the search
        over-fetch (``max(k*5, 50)``) even with ``per_artifact=False``, so pin
        ``fetch_k`` when comparing runs with and without it. Default ``None``:
        no boost.
    grep : options for ``mode="grep"``, forwarded to :func:`ir.grep.grep_hits`
        (e.g. ``{"fixed": True, "score_line": ir.grep.markdown_heading_score()}``).
    doc_filter : an optional predicate ``record metadata -> bool`` that decides, before
        anything is ranked, which records the caller may see. It runs ahead of the BM25
        index build, so a record it rejects takes no part in any score, term statistic,
        rank or count: results are identical to searching a corpus that never held it.
        This is ir's one seam for access control; the vocabulary of who may see what
        (users, roles, ACLs) stays with the caller, who turns it into this predicate.
        A search with a ``doc_filter`` builds its BM25 index fresh each time (the
        cached index is keyed by data, and a predicate's answers can change);
        ``lexical="fts5"`` keeps its index and takes its statistics over the records
        left, in about 1 ms per 1000 records of the corpus (up to 15 ms when every
        word is a very common one); scores are then the same to 12 digits. Not
        available with ``mode="grep"``, which reads files live.
    """
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")
    rerank = resolve_reranker(rerank)  # str -> callable | None (graceful fallback)
    asked = query  # the reranker judges against what the caller asked, not a rewrite
    # Corpus defaults fill what the caller left out (None); none are set by default.
    effective = {"fusion": fusion, "surface_weights": surface_weights}
    from .search_defaults import apply_search_defaults

    apply_search_defaults(corpus, effective, mode=mode)
    fusion, surface_weights = effective["fusion"] or "rrf", effective["surface_weights"]
    if fusion not in FUSIONS:
        raise ValueError(f"unknown fusion {fusion!r}; expected one of {FUSIONS}")
    weights = _check_surface_weights(surface_weights)
    if mode == "grep":
        given = {
            "surfaces": surfaces is not None,
            "rerank": rerank is not None,
            "formulate": formulate is not None,
            "surface_weights": bool(weights),
            "dep_boost": dep_boost is not None,
            "bm25": bm25 is not None,
            "doc_filter": doc_filter is not None,
        }
        if any(given.values()):
            unused = ", ".join(name for name, on in given.items() if on)
            raise ValueError(
                f"mode='grep' takes only k, filter and grep=; got {unused}"
            )
        return _grep_search(corpus, query, k=k, filter=filter, options=grep)
    if grep is not None:
        raise ValueError("grep= applies to mode='grep' only")
    if not (math.isfinite(variant_weight) and 0 <= variant_weight <= 1):
        raise ValueError(f"variant_weight must be in [0, 1], got {variant_weight!r}")

    # Materialize once: surfaces may be a one-shot iterable, and it is both the
    # filter input and part of the BM25 cache key.
    surfaces = tuple(surfaces) if surfaces is not None else None

    # Query formulation (ir_09 §3): expand/rewrite before retrieval. A single
    # query continues the normal path; multiple queries fan out and fuse. The
    # sub-searches pass formulate=None (no re-formulation) and per_artifact=False
    # so the cross-query merge collapses to the best surface per artifact once.
    if formulate is not None:
        produced = formulate(query)
        queries = (
            [produced]
            if isinstance(produced, str)
            else [q for q in produced if isinstance(q, str) and q.strip()]
        )
        if not queries:
            queries = [query]
        if len(queries) > 1:
            # A reranker needs its candidate pool to over-fetch, and must judge the
            # merged pool against the original query: the sub-searches run without it.
            depth = (
                (fetch_k if fetch_k is not None else max(k * 5, 50))
                if rerank is not None or weights or dep_boost is not None
                else k
            )
            merged: list[SearchHit] = []
            for q in queries:
                found = search(
                    corpus,
                    q,
                    k=depth,
                    filter=filter,
                    surfaces=surfaces,
                    per_artifact=False,
                    mode=mode,
                    fusion=fusion,
                    rrf_k=rrf_k,
                    alpha=alpha,
                    bm25_sat_k=bm25_sat_k,
                    fetch_k=fetch_k,
                    bm25=bm25,
                    surface_weights=weights,
                    doc_filter=doc_filter,
                    lexical=lexical,
                    lexical_options=lexical_options,
                )
                if variant_weight != 1.0 and _norm_query(q) != _norm_query(asked):
                    found = [
                        replace(h, score=_demote(h.score, variant_weight))
                        for h in found
                    ]
                merged.extend(found)
            if rerank is not None and merged:
                merged = _rerank_hits(
                    corpus,
                    asked,
                    _distinct_surfaces(merged),
                    rerank,
                    rerank_text=rerank_text,
                    max_chars=rerank_max_chars,
                )
            if dep_boost is not None:
                merged = _boosted(merged, dep_boost)
            merged = (
                best_per_artifact(merged)
                if per_artifact
                else sorted(merged, key=lambda h: h.score, reverse=True)
            )
            return merged[:k]
        query = queries[0]

    # Fold the query the way the corpus folded its indexed text (Fields(normalize=
    # ...)), or an unfolded query never matches folded text. Each formulated
    # variant arrives here through its own sub-search, so it is folded too.
    query_normalize = getattr(corpus, "query_normalize", None)
    if query_normalize is not None:
        query = query_normalize(query)

    # A reranker, surface weights and a boost can only promote what they are
    # shown, so each over-fetches even when surfaces are not collapsed per artifact.
    over_fetch = (
        per_artifact or rerank is not None or bool(weights) or dep_boost is not None
    )
    fetch = fetch_k if fetch_k is not None else (max(k * 5, 50) if over_fetch else k)
    # With surface weights, fusion keeps its whole union so the weights act
    # before the fetch cut: a boosted surface fused just below it still counts.
    cut = None if weights else fetch

    ranked = None
    if mode == "lexical" and all(
        given is None
        for given in (lexical, lexical_options, bm25, filter, surfaces, doc_filter)
    ):
        ranked, meta_by_id = _from_word_index(corpus.store, query, fetch=fetch)
    lexical = lexical or "bm25"

    if ranked is None:
        # Lexical ranking scores on text alone, so it must not pay the embedding
        # matrix's I/O; dense/hybrid need the matrix. (Both reuse the same cache.)
        if mode == "lexical":
            ids, metas = corpus.store.metas()
            mat = None
        else:
            ids, mat, metas = corpus.store.matrix()
        if not ids:
            return []

        candidates = _filter_candidates(metas, surfaces, filter, doc_filter)
        if not candidates:
            return []

        if mode in ("lexical", "hybrid"):
            rank_lexical = _resolve_lexical(lexical)
            lexical_key = _candidate_key(surfaces, filter, doc_filter)

        if mode == "lexical":
            ranked = rank_lexical(
                corpus,
                ids,
                metas,
                candidates,
                query,
                fetch=fetch,
                cache_key=lexical_key,
                options=_lexical_options(lexical, lexical_options, bm25),
            )
        else:
            dense = _dense_ranked(corpus, mat, ids, candidates, query, fetch)
            if mode == "dense":
                ranked = dense
            else:  # hybrid
                lexical_ranked = rank_lexical(
                    corpus,
                    ids,
                    metas,
                    candidates,
                    query,
                    fetch=fetch,
                    cache_key=lexical_key,
                    options=_lexical_options(lexical, lexical_options, bm25),
                )
                if fusion == "blend":
                    ranked = _blend_fuse(dense, lexical_ranked, alpha, bm25_sat_k, cut)
                else:
                    ranked = _rrf_fuse(dense, lexical_ranked, rrf_k, cut)
        meta_by_id = {ids[j]: metas[j] for j in candidates}

    if weights:
        ranked = _weight_surfaces(ranked, meta_by_id, weights)[:fetch]

    if rerank is not None and ranked:
        ranked = _apply_rerank(
            corpus,
            asked,
            ranked,
            meta_by_id,
            rerank,
            fetch,
            rerank_text=rerank_text,
            max_chars=rerank_max_chars,
        )

    source = getattr(corpus, "name", None)
    hits = [
        SearchHit(
            artifact_id=meta_by_id[rid]["artifact_id"],
            surface_kind=meta_by_id[rid]["surface_kind"],
            score=score,
            text=meta_by_id[rid]["text"],
            metadata=dict(
                meta_by_id[rid].get("metadata", {})
            ),  # (the store keeps its own)
            source=source,
            surface_index=meta_by_id[rid].get("surface_index"),
        )
        for rid, score in ranked
    ]
    if dep_boost is not None:
        hits = _boosted(hits, dep_boost)
    if per_artifact:
        hits = best_per_artifact(hits)
    return hits[:k]


# =========================================================================== #
# Cross-source fusion — merging ranked hit lists from heterogeneous sources
# =========================================================================== #

#: How cross-source duplicates are detected in :func:`fuse_hits`: ``None``
#: (default — hits from different sources never merge; same id, different
#: corpus = different artifact), the string ``"pointer"`` (merge hits whose
#: :attr:`~ir.base.SearchHit.pointer` match — opt-in, for corpora that
#: genuinely index the same files), or any ``hit -> hashable`` callable (a
#: falsy key falls back to per-source identity).
Identity = Callable[[SearchHit], Any] | str | None


def _resolve_identity(identity) -> Callable[[SearchHit], Any] | None:
    """Resolve an :data:`Identity` spec to a key function (or ``None``)."""
    if identity is None:
        return None
    if identity == "pointer":
        return lambda h: h.pointer
    if callable(identity):
        return identity
    raise ValueError(
        f"unknown identity {identity!r}; expected None, 'pointer', or a callable"
    )


#: How :func:`fuse_hits` ranks one source's equal raw scores (the names are
#: ``scipy.stats.rankdata``'s): ``"ordinal"`` numbers them 1, 2, 3 in list order;
#: ``"min"`` gives them the best rank they share, 1, 1, 3 (competition ranking).
Ties = Literal["ordinal", "min"]


def _source_ranks(hits: Sequence[SearchHit], ties: Ties) -> list[tuple[int, int]]:
    """``(rank, last)`` of each hit of one source's best-first list, both 1-based.

    ``last`` is the last place of the hit's tie group: what its source can vouch for.

    >>> hits = [SearchHit(i, "text", s, "") for i, s in [("a", 2), ("b", 2), ("c", 1)]]
    >>> _source_ranks(hits, "ordinal"), _source_ranks(hits, "min")
    ([(1, 1), (2, 2), (3, 3)], [(1, 2), (1, 2), (3, 3)])
    """
    if ties == "ordinal":
        return [(place, place) for place in range(1, len(hits) + 1)]
    ranks: list[tuple[int, int]] = []
    for _, group in groupby(hits, key=lambda h: h.score):
        size = len(list(group))
        ranks += [(len(ranks) + 1, len(ranks) + size)] * size
    return ranks


def fuse_hits(
    hits_by_source: Mapping[str | None, Sequence[SearchHit]],
    *,
    rrf_k: int = DFLT_RRF_K,
    weights: Mapping[str, float] | None = None,
    identity: Identity = None,
    ties: Ties = "ordinal",
    k: int | None = None,
) -> list[SearchHit]:
    """Merge per-source ranked hit lists into one ranking — by rank, not score.

    The cross-source counterpart of the within-corpus hybrid fusion: scores
    from different (corpus, mode, embedder) tuples live on incommensurable
    scales (ir_07: "a different model re-scales everything"), so **raw scores
    never cross the source boundary** — within each source they order and
    dedup that source's hits (one scale, sound), and across sources only ranks
    interact, via weighted Reciprocal Rank Fusion: each hit contributes
    ``weights[source] / (rrf_k + rank)``.

    Args:
        hits_by_source: ``{source_name: ranked hits}``. Hits without a
            ``source`` are stamped with their mapping key (existing tags win,
            so one corpus bound under two keys still counts as one source).
            A ``None`` key is the *untagged pseudo-source*: its hits fuse as
            one rank group and stay unattributed (``source=None``). Within
            each list, duplicate artifacts — and, when ``identity`` is given,
            identity-duplicates — collapse to their best raw score before
            ranking, so a multi-query / multi-round pool can never
            double-count one artifact's RRF mass.
        rrf_k: the RRF rank constant (standard default 60).
        weights: optional per-source trust dial (default 1.0 each) — a
            source's contribution scales linearly, no score comparability
            needed. Keys naming sources absent from ``hits_by_source`` are
            ignored (a per-round pool may legitimately lack a configured
            source); callers with a closed source set should validate keys
            upfront, as federated :func:`ir.discover` does.
        identity: how cross-source duplicates merge — see :data:`Identity`.
            Default ``None``: never; each ``(source, artifact_id)`` stays a
            distinct result.
        ties: how a source's equal raw scores rank. ``"ordinal"`` (default):
            1, 2, 3 in list order, which keeps sources that share no item
            interleaved one by one, but lets the input order (often time or id)
            decide who leads once ``identity`` merges the sources. ``"min"``:
            equal scores share their best rank (1, 1, 3), so a source that
            cannot tell its items apart has no say between them, nor has the
            order in which tied artifacts are listed. Use it with an
            ``identity``, when sources score the same items and one ties often
            (a word-overlap score that is 0.0 for most). Between sources that
            share few items it lets a mostly tied one fill the top ``k`` with
            its tied hits.
        k: truncate the fused ranking to this many hits.

    Returns:
        the fused hits, best-first. Each carries the fused score in ``score``
        and keeps its pre-fusion magnitude as ``metadata["source_score"]`` (+
        ``"source_rank"``), so downstream consumers (abstention gates, LLM
        judges) never lose the per-source signal. When an ``identity`` merge
        combined several sources' hits, ``metadata["fused_sources"]`` lists
        them and the representative hit is the one with the best rank (for
        ``ties="min"``, see the end of this section).
        **Single-source input passes through with raw scores** (RRF of one
        list is that list's order — same convention as the hybrid fusion's
        single-channel fallback), so the fused-score rescaling only happens
        when there is genuinely something to fuse. The post-fusion ``score``
        is ordinal: valid for ordering and relative cuts, meaningless against
        absolute floors — apply calibrated ``min_score`` floors per source,
        *before* fusing (see ir_07/ir_08 and ``ir.discover``'s federated form).

        Equal fused scores are ordered by best per-source rank, then the order
        of ``hits_by_source``, then ``artifact_id``. Under ``ties="min"`` a tied
        hit counts here as the last of its group (of two such, the one in the
        smaller group is better), for the representative of an ``identity`` merge
        too: a source that ranked the item stands for it before one that did not.

    >>> def hits(*scores):
    ...     return [SearchHit(i, "text", s, "") for i, s in zip("abc", scores)]
    >>> sources = {"overlap": hits(0.0, 0.0, 0.0), "dense": hits(0.7, 0.8, 0.9)}
    >>> same_id = lambda h: h.artifact_id
    >>> [h.artifact_id for h in fuse_hits(sources, identity=same_id)]  # list order wins
    ['a', 'c', 'b']
    >>> [h.artifact_id for h in fuse_hits(sources, identity=same_id, ties="min")]
    ['c', 'b', 'a']
    """
    ident = _resolve_identity(identity)
    if ties not in get_args(Ties):
        raise ValueError(f"unknown ties {ties!r}; expected one of {get_args(Ties)}")

    # Per source: stamp provenance, collapse duplicates (keep-max raw score),
    # rank best-first by raw score — the only place raw scores are compared,
    # and only ever within one source.
    ranked_by_source: list[tuple[str | None, list[SearchHit]]] = []
    for name, hits in hits_by_source.items():
        deduped = best_per_artifact(tag_source(hits, name))
        if ties == "min":  # which of two tied identity-duplicates stays, too
            deduped.sort(key=lambda h: (-float(h.score), h.artifact_id))
        if ident is not None:
            # Identity-duplicates within ONE source must also collapse before
            # ranking — otherwise two same-identity artifacts in one list both
            # contribute mass to one fused key (intra-source double counting).
            # ``deduped`` is best-first, so first-wins keeps the best-scored
            # representative; ranks compact naturally.
            by_key: dict[Any, SearchHit] = {}
            for h in deduped:
                by_key.setdefault(ident(h) or (h.source, h.artifact_id), h)
            deduped = list(by_key.values())
        if deduped:
            ranked_by_source.append((name, deduped))

    if not ranked_by_source:
        return []
    if len(ranked_by_source) == 1:
        only = ranked_by_source[0][1]
        return only[:k] if k is not None else only

    w = dict(weights) if weights else {}
    parts: dict[Any, list[float]] = {}
    # key -> [((place, source position), rank, hit)]. A place is the last one of the hit's
    # tie group, then the smaller group.
    places: dict[Any, list[tuple[tuple, int, SearchHit]]] = {}
    members: dict[Any, list[str]] = {}
    for pos, (name, ranked) in enumerate(ranked_by_source):
        weight = float(w.get(name, 1.0))
        for (rank, last), h in zip(_source_ranks(ranked, ties), ranked, strict=True):
            key = ident(h) if ident is not None else None
            if not key:
                key = (h.source, h.artifact_id)
            parts.setdefault(key, []).append(weight / (rrf_k + rank))
            members.setdefault(key, []).append(name)
            places.setdefault(key, []).append((((last, -rank), pos), rank, h))

    scored = []
    for key, contributions in parts.items():
        # Exact under "min", so that ranks (1, 1, 2) and (2, 1, 1) sum to the same score;
        # left to right by default, which keeps those scores to the last bit.
        if ties == "min":
            score = math.fsum(contributions)
        else:
            score = reduce(add, contributions, 0.0)
        _, rank, h = min(places[key], key=itemgetter(0))
        standing = sorted(place for place, _, _ in places[key])
        meta = {
            **dict(h.metadata),
            "source_score": float(h.score),
            "source_rank": int(rank),
        }
        sources = list(dict.fromkeys(members[key]))
        if len(sources) > 1:
            meta["fused_sources"] = sources
        scored.append((float(score), standing, h, meta))
    # Deterministic order: fused score, then best pre-fusion rank, then the
    # caller's source order (documented as the priority order for rank ties —
    # raw scores never break cross-source ties), then artifact_id.
    scored.sort(key=lambda t: (-t[0], t[1], t[2].artifact_id))
    out = [replace(h, score=score, metadata=meta) for score, _, h, meta in scored]
    return out[:k] if k is not None else out


# =========================================================================== #
# Sibling addressing — ledger-backed artifact -> ordered-records lookup
# =========================================================================== #


class NoLedgerEntry(KeyError):
    """The corpus has no ledger entry for the requested artifact.

    The *benign* miss (unknown artifact, or a corpus built without ledger
    bookkeeping) — distinct from a stale/torn ledger, which raises a plain
    ``KeyError`` describing the corruption. A ``KeyError`` subclass so
    existing ``except KeyError`` callers keep working; the disclosure seam
    catches this one specifically and tolerates it per hit.
    """


def records_for_artifact(
    store_or_corpus, artifact_id: str, *, surface_kind: str | None = None
) -> list[Record]:
    """All stored records of *artifact_id*, ordered by ``surface_index``.

    The sibling-addressing primitive beneath retrieval-time context expansion:
    a :class:`~ir.base.SearchHit` names its artifact (and, via
    :attr:`~ir.base.SearchHit.surface_index`, which surface of it matched);
    this returns every surface of that artifact, in plan order, so an expansion
    policy can stitch neighbors / parents around the hit.

    Resolution is **ledger-backed only**: the artifact's ledger entry lists its
    ``record_ids``. Record ids are never re-derived from a per-kind index like
    ``metadata["chunk_index"]`` — on multi-kind strategies that index differs
    from the plan-global ``surface_index`` baked into the id (see
    :meth:`ir.base.Record.make_id`), so derivation would fetch wrong or missing
    siblings.

    Args:
        store_or_corpus: a :class:`~ir.store.CorpusStore`, anything carrying
            one as ``.store`` (e.g. a :class:`~ir.index.Corpus`), or a corpus
            *name* — resolved straight to its local store: sibling lookup
            never embeds, so unlike :func:`ir.open_corpus` no embedder is
            loaded.
        artifact_id: the artifact whose surfaces to fetch.
        surface_kind: restrict to one surface kind (e.g. ``"readme_chunk"``);
            a known artifact with no surfaces of that kind yields ``[]``.

    Raises:
        NoLedgerEntry: the ledger has no entry for *artifact_id* (an unknown
            artifact, or a corpus built without :func:`ir.index.build`'s
            ledger bookkeeping), or a build has not written any of its records
            yet. A ``KeyError`` subclass. While a build is writing them, or after it
            was stopped, those written so far are returned.
        KeyError: an entry exists but lists a record missing from the store
            (a stale ledger: interrupted build or out-of-band
            ``delete_record``) — data corruption, named in the message.
    """
    if isinstance(store_or_corpus, str):
        from .store import CorpusStore

        store_or_corpus = CorpusStore.local(store_or_corpus)
    store = getattr(store_or_corpus, "store", store_or_corpus)
    entry = store.get_ledger_entry(ledger_key(artifact_id))
    if entry is None:
        raise NoLedgerEntry(
            f"no ledger entry for artifact {artifact_id!r}: unknown artifact, "
            f"or a corpus built without ledger bookkeeping"
        )
    # An artifact being written is ledgered without a version, under every id it may hold.
    is_unfinished = entry.get("version", "") is None and not entry.get("strategy_id")
    records = []
    for rid in entry.get("record_ids", []):
        try:
            records.append(store.get_record(rid))
        except KeyError:
            if is_unfinished:
                continue
            raise KeyError(
                f"ledger entry for artifact {artifact_id!r} lists record "
                f"{rid!r}, which is missing from the store (stale ledger — "
                f"interrupted build or out-of-band delete?); rebuild the corpus"
            ) from None
    if is_unfinished and not records:
        raise NoLedgerEntry(f"artifact {artifact_id!r} is not written yet: rebuild")
    if surface_kind is not None:
        records = [r for r in records if r.surface_kind == surface_kind]
    return sorted(records, key=lambda r: r.surface_index)


# =========================================================================== #
# Retriever adapter — ir's leaf in a Composable Search Agent (ir_09 §3)
# =========================================================================== #

#: A retriever: ``(query, **overrides) -> list[SearchHit]`` — ir_09's Retriever
#: leaf (one query, one corpus) as a swappable callable. :func:`as_retriever`
#: binds one corpus to this contract so an orchestration layer (e.g. ``raglab``)
#: can register an ir corpus as one source key without importing ir internals.
Retriever = Callable[..., "list[SearchHit]"]


def as_retriever(corpus_or_name, **search_defaults) -> Retriever:
    """Bind ONE corpus to the uniform :data:`Retriever` contract.

    Returns ``retrieve(query, **overrides) -> list[SearchHit]`` that calls
    :func:`search` with ``search_defaults`` (a per-call kwarg overrides a bound
    default). A corpus *name* is resolved once via :func:`ir.open_corpus`; pass
    an open :class:`~ir.index.Corpus` to skip that. The returned callable carries
    the bound corpus on ``.corpus`` for introspection.

    >>> retr = as_retriever(corpus, mode="hybrid", k=20)   # doctest: +SKIP
    >>> hits = retr("how do I deploy the app")             # doctest: +SKIP
    >>> hits = retr("deploy", filter={"owner": "me"})      # doctest: +SKIP
    """
    from .index import open_corpus

    corpus = (
        open_corpus(corpus_or_name)
        if isinstance(corpus_or_name, str)
        else corpus_or_name
    )

    def retrieve(query: str, **overrides) -> list[SearchHit]:
        return search(corpus, query, **{**search_defaults, **overrides})

    retrieve.corpus = corpus
    return retrieve
