"""Ordered tiers in front of the fused ranking of :func:`ir.find.find`.

Someone looking for a thing they know types one or two words, often its identifier or
the start of it, and expects it first. Fused ranks cannot promise that: scores from
different kinds of corpora are not comparable. So results are put in tiers:

1. a query word **is** the id, or its short form (``dol`` for ``i2mint/dol``);
2. a query word starts exactly one result's id (:data:`MIN_PREFIX_CHARS` or more
   characters);
3. every query word starts a word of the title;
4. everything else, in the fused order it came in.

Inside the first three tiers, open items come before closed ones, then newest first;
several items matching equally are all listed. A query longer than
:data:`MAX_LOOKUP_WORDS` is a description, not a lookup: only words shaped like an
identifier (``/ - _ . #`` or a digit) are matched against ids, so that "how to run the
tests" does not jump to a thing called ``run``.

The pass reorders the candidates the search retrieved; it fetches nothing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

#: Longest query (in words) treated as a lookup of a known thing.
MAX_LOOKUP_WORDS = 2

#: Shortest query word that can match as the start of an id.
MIN_PREFIX_CHARS = 4

EXACT, PREFIX, TITLE, REST = range(4)

_IDENTIFIER_SHAPE = re.compile(r"[/_.#\d-]")
_WORD_EDGE = "\"'`()[]{}<>,;:!?."
_CLOSED_STATES = frozenset({"closed", "done", "merged", "archived"})


def query_words(query: str) -> list[str]:
    """The lowercased words of ``query``, without surrounding punctuation.

    >>> query_words("Where is `py2mcp`?")
    ['where', 'is', 'py2mcp']
    """
    return [w for w in (t.strip(_WORD_EDGE) for t in query.lower().split()) if w]


def id_forms(id_: str) -> tuple[str, ...]:
    """An id and its short form: the last path segment, without ``.md``.

    >>> id_forms("i2mint/dol")
    ('i2mint/dol', 'dol')
    >>> id_forms("a/docs/Notes.md")
    ('a/docs/notes.md', 'notes')
    """
    full = str(id_).lower()
    short = full.rstrip("/").rsplit("/", 1)[-1].removesuffix(".md")
    return (full,) if short in ("", full) else (full, short)


def tier_of(query: str, hits: Sequence[Any]) -> list[int]:
    """The tier of each hit (anything with ``ids``/``id`` and ``title``) for ``query``."""
    words = query_words(query)
    is_lookup = 0 < len(words) <= MAX_LOOKUP_WORDS
    id_words = [w for w in words if is_lookup or _IDENTIFIER_SHAPE.search(w)]
    forms = [{f for i in (h.ids or (h.id,)) for f in id_forms(i)} for h in hits]
    tiers = [EXACT if f.intersection(id_words) else REST for f in forms]

    for word in id_words:
        if len(word) < MIN_PREFIX_CHARS or any(word in f for f in forms):
            continue
        starting = [
            n for n, f in enumerate(forms) if any(x.startswith(word) for x in f)
        ]
        if len(starting) == 1:  # several: listed where they are, never guessed
            tiers[starting[0]] = min(tiers[starting[0]], PREFIX)

    if is_lookup:
        for n, hit in enumerate(hits):
            title_words = [w for w in re.split(r"[\W_]+", str(hit.title).lower()) if w]
            if tiers[n] == REST and all(
                any(t.startswith(w) for t in title_words) for w in words
            ):
                tiers[n] = TITLE
    return tiers


def order_by_tiers(query: str, hits: Sequence[Any]) -> list[Any]:
    """``hits`` in tier order; the last tier keeps the order it came in.

    Reads ``state`` and ``time`` (ISO 8601 text) from hits that have them.

    >>> from ir.find import FindHit
    >>> hits = [FindHit(i, "packages", i) for i in ("lkj", "dolphin", "dol")]
    >>> [h.id for h in order_by_tiers("dol", hits)]
    ['dol', 'dolphin', 'lkj']
    """
    tiered = list(zip(tier_of(query, hits), hits, strict=True))
    head = [(t, h) for t, h in tiered if t != REST]
    # Stable sorts, least significant first: newest, then open, then tier.
    head.sort(key=lambda th: str(getattr(th[1], "time", None) or ""), reverse=True)
    head.sort(
        key=lambda th: (
            th[0],
            str(getattr(th[1], "state", None) or "").lower() in _CLOSED_STATES,
        )
    )
    return [h for _, h in head] + [h for t, h in tiered if t == REST]
