"""Agent-callable tool surface over ``ir`` — plain functions returning JSON-ready
dicts, deliberately MCP/HTTP-agnostic.

``ir`` knows nothing about MCP, HTTP, or any agent host. This module is the SSOT
for "expose ir's retrieval as a single agent-callable tool": a wrapper
(``py2mcp``, ``qh``, a hand-written agent tool) references e.g. ``ir.tools:search``
and gets a clean JSON ``dict`` back. The corpus is a **parameter**, so one
function serves every corpus with no per-corpus code — and :func:`make_search`
returns a *corpus-bound* tool when a connector should expose exactly one corpus.

This pairs with ``ir.discover`` (which ``ir`` already calls "the single
agent-callable tool"); :func:`search` is just its JSON-returning, tool-shaped
front door.
"""

from __future__ import annotations

from typing import Any, Callable

from .select import discover
from .visibility import NotOpen

__all__ = ["search", "make_search"]


def _rerank_kw(rerank: Any, rerank_text: Any) -> dict:
    """Search kwargs for an optional rerank stage; empty when off."""
    return {} if rerank is None else {"rerank": rerank, "rerank_text": rerank_text}


def search(
    query: str,
    *,
    corpus: Any,
    k: int = 8,
    mode: str = "hybrid",
    filter: dict | None = None,
    rerank: Any = None,
    rerank_text: Any = "surface",
    audience: str | None = None,
) -> dict:
    """Search a named ``ir`` corpus and return a JSON-serializable result dict.

    Thin agent-callable wrapper over :func:`ir.discover` — returns its
    ``.to_dict()`` (committed results, scores, disclosures), fit to hand straight
    back from an MCP tool or HTTP endpoint. The *corpus* is a parameter, so this
    single function serves any corpus.

    Args:
        query: the natural-language query.
        corpus: a registered corpus **name** (str), a list of names (federated
            search), or a built :class:`ir.Corpus`.
        k: maximum number of results. Fewer come back when the others score much less
            than the best one. Where scores come from ranks (``"hybrid"`` mode,
            and several corpora in any mode), that leaves about seven of each corpus
            however well the rest match.
        mode: ``"dense"`` | ``"lexical"`` | ``"hybrid"``.
        filter: optional ``vd`` Mongo-style metadata filter (hard pre-filter).
        rerank: optional second-stage reranker (e.g. ``"cross-encoder"``); off by
            default. ``rerank_text`` picks the text it reads.
        audience: who will see the result, ``"relay"`` or ``"public"``: a corpus not open
            to them is refused (:mod:`ir.visibility`). The caller of a tool can leave it
            out: to hold a connector to one audience, bind it with :func:`make_search`.
    """
    return discover(
        corpus,
        query,
        k=k,
        max_k=k,
        mode=mode,
        filter=filter,
        audience=audience,
        **_rerank_kw(rerank, rerank_text),
    ).to_dict()


def _and_filters(*filters: dict | None) -> dict | None:
    """Conjunction of the non-empty filters (``None`` when none)."""
    parts = [f for f in filters if f]
    if len(parts) <= 1:
        return parts[0] if parts else None
    return {"$and": parts}


def make_search(
    corpus: Any,
    *,
    name: str | None = None,
    description: str | None = None,
    k: int = 8,
    mode: str = "hybrid",
    filter: dict | None = None,
    expose_filter: bool = False,
    rerank: Any = None,
    rerank_text: Any = "surface",
    audience: str | None = None,
) -> Callable[..., dict]:
    """Return a **corpus-bound** ``search(query, k=...) -> dict`` tool.

    The returned function exposes only ``query`` (and ``k``) — the corpus is fixed
    — so a connector built over it surfaces exactly one corpus and nothing else.
    Its ``__name__`` / ``__doc__`` are set so an MCP/agent host shows a clean tool
    name and description. Use this when wiring a single-corpus connector; use
    :func:`search` when the caller should choose the corpus.

    ``filter`` is a metadata filter bound into the tool (e.g. one project of a
    shared corpus). With ``expose_filter=True`` the tool also takes a per-call
    ``filter``, ANDed with the bound one.

    ``audience`` is bound into the tool too, and is not one of its parameters: each call is
    refused while the corpus is not open to it, in words that name the tool and not the corpus.
    """
    label = name or (corpus if isinstance(corpus, str) else "corpus")
    safe = "".join(c if c.isalnum() else "_" for c in str(label)).strip("_") or "corpus"

    def run(query, k, call_filter):
        try:
            found = discover(
                corpus,
                query,
                k=k,
                max_k=k,
                mode=mode,
                filter=_and_filters(filter, call_filter),
                audience=audience,
                **_rerank_kw(rerank, rerank_text),
            )
        except NotOpen:  # it names the corpus, which the caller of the tool did not
            raise NotOpen(f"{bound_search.__name__} is not open here") from None
        return found.to_dict()

    if expose_filter:

        def bound_search(query: str, k: int = k, filter: dict | None = None) -> dict:
            return run(query, k, filter)

    else:

        def bound_search(query: str, k: int = k) -> dict:
            return run(query, k, None)

    bound_search.__name__ = f"search_{safe}"
    bound_search.__doc__ = description or (
        f"Search the {label!r} knowledge base; returns ranked, JSON results."
    )
    return bound_search
