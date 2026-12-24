"""``ir`` — an information-retrieval substrate for agentic systems.

One uniform "find the relevant things in this corpus" contract that scales from
an ad-hoc search over an ephemeral list to a maintained search engine. Retrieval
is the core; selection/expansion/reranking/generation are layered on top.

Quick start::

    import ir

    # Define a corpus source (abstract strategy + parameters, smart defaults):
    source = ir.CorpusSource.from_md_reports()          # project docs/ reports
    corpus = ir.build(source)                            # index (incremental)
    hits = ir.search(corpus, "how do I deploy the app")  # ranked SearchHits

    # Light, dependency-free embedding for fast tests:
    corpus = ir.build(source, embedder="light")

A corpus source is defined by a ``scope`` (what is in the corpus), a
``change_signal`` (what counts as stale), an ``indexing_strategy`` (how a raw
item becomes filter fields + embeddable surfaces), and an ``embedder``. The
default embedder is a decent *local* model (``all-MiniLM-L6-v2``); ``"light"``
selects a numpy-only hashing embedder. Data persists under XDG dirs through a
``dol`` repository layer.

``ir`` is a retrieval **substrate, not a search agent** — it has no agent of its
own. :func:`ir.discover` is a deterministic single-shot ``retrieve → select →
disclose`` pipeline: the query is embedded verbatim (no LLM query rewriting) and
committed by a score rule (no LLM reviewing results), with no planner and no
*back-edge* (evaluate → reformulate → search again). The agent layer — planner,
LLM query formulator, and the evaluator→reformulate loop — lives in **raglab**
(https://github.com/thorwhalen/raglab), which is built *on top of* ``ir``:
``raglab`` imports ``ir``; ``ir`` never imports ``raglab``. To drive an agentic
search from Claude Code instead of a coded agent, see the ``ir-search`` skill and
the reviewing search subagent shipped under ``.claude/``.
"""

from __future__ import annotations

from . import _precheck  # noqa: F401  (names missing deps before any heavy import)
from . import embed as _embed  # noqa: F401  (sets USE_TF=0 before transformers)
from . import registry
from .base import Artifact, IndexPlan, Record, SearchHit, Surface, tag_source
from .expand import (
    NeighborhoodPolicy,
    Passage,
    expand,
    parent_policy,
    sentence_window_policy,
)
from .formulate import Formulator, make_keyword_formulator, make_llm_formulator
from .graph import (
    CorpusGraph,
    EdgeExtractor,
    GraphStore,
    canonical_node_id,
    default_edge_extractor,
)
from .index import (
    Corpus,
    build,
    build_registered,
    keep_word_index,
    open_corpus,
    open_corpus_reused,
)
from .maintenance import MaintenanceResult, maintain, maintain_corpus
from .policy import (
    MaintenancePolicy,
    ReindexPolicy,
    SynopsisPolicy,
    default_policy_for_kind,
    resolve_policy,
)
from .coverage import CoverageReport, reports_coverage
from .registry import policy_for, retriever_for, retrievers
from .rerank import calibration_key, resolve_reranker
from .retrieve import (
    Retriever,
    as_retriever,
    dependency_evidence_boost,
    fuse_hits,
    records_for_artifact,
)
from .retrieve import search as _search
from .select import (
    Disclosure,
    DiscoveryResult,
    Selection,
    disclose,
    package_body_loader,
    discover,
    select,
)
from .sources import CorpusSource
from .grep import (
    corpus_paths,
    grep_hits,
    json_field_score,
    make_grep_retriever,
    markdown_heading_score,
    recency_weight,
)
from .miss import lexical_miss
from .store import CorpusStore
from .strategy import (
    Chunked,
    ClaudeTurn,
    Fields,
    IndexingStrategy,
    Package,
    Skill,
    WholeText,
)
from .synopsis import (
    Synthesizer,
    make_llm_synthesizer,
    make_thin_description_predicate,
    thin_description_predicate,
    with_synopsis,
)
from .tools import make_search
from .tools import search as search_tool
from .visibility import opened_to, shown_to
from .traverse import (
    WalkPolicy,
    WalkState,
    collapsed_tree_policy,
    reverse_dependency_policy,
    traverse,
)

__all__ = [
    "resolve_reranker",
    "calibration_key",
    "search_tool",
    "make_search",
    "Artifact",
    "Surface",
    "Record",
    "SearchHit",
    "IndexPlan",
    "IndexingStrategy",
    "WholeText",
    "Chunked",
    "Fields",
    "Skill",
    "Package",
    "ClaudeTurn",
    "with_synopsis",
    "make_thin_description_predicate",
    "thin_description_predicate",
    "make_llm_synthesizer",
    "Synthesizer",
    "CorpusSource",
    "CorpusStore",
    "Corpus",
    "build",
    "keep_word_index",
    "open_corpus",
    "reports_coverage",
    "CoverageReport",
    "search",
    "as_retriever",
    "Retriever",
    "retrievers",
    "retriever_for",
    "fuse_hits",
    "dependency_evidence_boost",
    "records_for_artifact",
    "GraphStore",
    "CorpusGraph",
    "EdgeExtractor",
    "default_edge_extractor",
    "canonical_node_id",
    "traverse",
    "WalkPolicy",
    "WalkState",
    "collapsed_tree_policy",
    "reverse_dependency_policy",
    "expand",
    "Passage",
    "NeighborhoodPolicy",
    "sentence_window_policy",
    "parent_policy",
    "tag_source",
    "make_llm_formulator",
    "make_keyword_formulator",
    "lexical_miss",
    "grep_hits",
    "recency_weight",
    "make_grep_retriever",
    "markdown_heading_score",
    "json_field_score",
    "corpus_paths",
    "Formulator",
    "select",
    "disclose",
    "package_body_loader",
    "discover",
    "Selection",
    "Disclosure",
    "DiscoveryResult",
    "register",
    "corpora",
    "build_corpus",
    "maintain",
    "maintain_corpus",
    "MaintenanceResult",
    "MaintenancePolicy",
    "ReindexPolicy",
    "SynopsisPolicy",
    "resolve_policy",
    "default_policy_for_kind",
    "policy_for",
]

register = registry.register
corpora = registry.registered


def build_corpus(name, **kwargs):
    """Build (or update) a registered/preset corpus by *name*; returns a :class:`~ir.index.Corpus`.

    ``**kwargs`` are forwarded to :func:`ir.build` — notably ``store``,
    ``embedder`` (e.g. ``"light"`` for the numpy-only hashing embedder),
    ``full`` (prune artifacts no longer in the source), and ``batch_size``.
    """
    return build_registered(name, **kwargs)


def search(corpus, query, *, audience=None, **kwargs):
    """Search a :class:`~ir.index.Corpus` (or a corpus *name*, reopened lazily).

    Thin facade over :func:`ir.retrieve.search`; ``**kwargs`` are forwarded to
    it — the useful ones are ``k`` (how many hits), ``mode`` (``"dense"`` /
    ``"lexical"`` / ``"hybrid"``), ``filter`` (a ``vd`` Mongo-style metadata
    filter), ``surfaces`` (restrict to surface kinds), and ``per_artifact``
    (collapse to the best surface per artifact). See :func:`ir.retrieve.search`
    for the full signature and defaults.

    ``audience`` (``"relay"``, ``"public"``) says who will see the hits: a corpus not open
    to them is refused, with :class:`ir.visibility.NotOpen`.
    """
    corpus = opened_to(audience, corpus, mode=kwargs.get("mode"))
    if (doc_filter := shown_to(audience, kwargs.get("doc_filter"))) is not None:
        kwargs["doc_filter"] = doc_filter
    if isinstance(corpus, str):
        corpus = open_corpus_reused(corpus)
    return _search(corpus, query, **kwargs)


# The evaluation harness is reachable as ``ir.eval`` (its ``ef`` imports are
# lazy, so this does not weigh down ``import ir``). Kept out of ``__all__`` so a
# star-import does not shadow the ``eval`` builtin. ``ir.eval_gen`` is the
# build-time case generator (its ``aix`` import is lazy too).
from . import eval  # noqa: E402,F401  (submodule attribute: ir.eval)
from . import eval_gen  # noqa: E402,F401  (submodule attribute: ir.eval_gen)
