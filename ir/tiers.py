"""Ordered tiers in front of the fused ranking of :func:`ir.find.find`.

Someone looking for a thing they know types one or two words, often its identifier or
the start of it, and expects it first. Fused ranks cannot promise that: scores from
different kinds of corpora are not comparable. So results are put in tiers:

1. a query word **is** the id, or the name in ``owner/name`` (``dol`` for
   ``i2mint/dol``);
2. a query word starts exactly one result's id (:data:`MIN_PREFIX_CHARS` or more
   characters);
3. every query word is a word of the title, or (:data:`MIN_PREFIX_CHARS` or more
   characters) starts one;
4. everything else, in the fused order it came in.

Inside the first three tiers, open items come before closed ones, then newest first
when every one of them is dated; several items matching equally are all listed. A query longer than
:data:`MAX_LOOKUP_WORDS` is a description, not a lookup: only words shaped like an
identifier (``/ - _ . #`` or a digit) are matched against ids, so that "how to run the
tests" does not jump to a thing called ``run``.

The pass reorders the candidates it is given; :func:`ir.find.find_by_id` adds the
thing whose full id was typed when retrieval did not return it. Ids with
inner structure (``session:turn``, ``skill@parent``) are matched whole only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timezone
from itertools import groupby
from typing import Any

#: Longest query (in words) treated as a lookup of a known thing.
MAX_LOOKUP_WORDS = 2

#: Shortest query word that can match as the start of an id or title word.
MIN_PREFIX_CHARS = 4

EXACT, PREFIX, TITLE, REST = range(4)

_IDENTIFIER_SHAPE = re.compile(r"[/_.#\d-]")
_WORD_EDGE = "\"'`()[]{}<>,;:!?."
_CLOSED_STATES = frozenset(
    {"closed", "done", "merged", "archived", "completed", "resolved", "not_planned"}
)


def query_words(query: str, *, lower: bool = True) -> list[str]:
    """The words of ``query`` without surrounding punctuation, lowercased by default.

    >>> query_words("Where is `py2mcp`?"), query_words("`WidgetLib`?", lower=False)
    (['where', 'is', 'py2mcp'], ['WidgetLib'])
    """
    text = query.lower() if lower else query
    return [w for w in (t.strip(_WORD_EDGE) for t in text.split()) if w]


def id_forms(id_: str) -> tuple[str, ...]:
    """An id, and the name of an ``owner/name`` id.

    Deeper paths and URLs get no short form: every ``.../docs/roadmap.md`` or
    ``.../issues/12`` would answer to the same word.

    >>> id_forms("i2mint/dol")
    ('i2mint/dol', 'dol')
    >>> id_forms("a/docs/Notes.md")
    ('a/docs/notes.md',)
    """
    full = str(id_).lower()
    parts = full.split("/")
    if len(parts) == 2 and parts[1] and not parts[1].isdigit():
        return (full, parts[1].removesuffix(".md"))
    return (full,)


def is_identifier_shaped(word: str) -> bool:
    """Whether ``word`` looks like an identifier: ``/ - _ . #`` or a digit."""
    return bool(_IDENTIFIER_SHAPE.search(word))


def lookup_words(query: str) -> list[str]:
    """The words of ``query`` that may name a thing by its id.

    >>> lookup_words("py2mcp"), lookup_words("how to run the tests with py2mcp")
    (['py2mcp'], ['py2mcp'])
    """
    words = query_words(query)
    if len(words) <= MAX_LOOKUP_WORDS:
        return words
    return [w for w in words if _IDENTIFIER_SHAPE.search(w)]


def tier_of(query: str, hits: Sequence[Any]) -> list[int]:
    """The tier of each hit (anything with ``ids``/``id`` and ``title``) for ``query``."""
    words = query_words(query)
    is_lookup = 0 < len(words) <= MAX_LOOKUP_WORDS
    id_words = lookup_words(query)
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
            if tiers[n] == REST and all(_in_title(w, title_words) for w in words):
                tiers[n] = TITLE
    return tiers


def order_by_tiers(query: str, hits: Sequence[Any]) -> list[Any]:
    """``hits`` in tier order; the last tier keeps the order it came in.

    Reads ``state`` and ``time`` (ISO 8601 text) from hits that have them.

    >>> from ir.find import FindHit
    >>> hits = [FindHit(i, "packages", i) for i in ("lkj", "dolphin", "dol")]
    >>> [h.id for h in order_by_tiers("dol", hits)]
    ['dol', 'lkj', 'dolphin']
    """
    tiered = sorted(zip(tier_of(query, hits), hits, strict=True), key=lambda th: th[0])
    ordered: list[Any] = []
    for tier, group in groupby(tiered, key=lambda th: th[0]):
        found = [hit for _, hit in group]
        ordered += found if tier == REST else _open_then_newest(found)
    return ordered


def _in_title(word: str, title_words: Sequence[str]) -> bool:
    """Whether ``word`` is a title word, or is long enough to start one."""
    if len(word) < MIN_PREFIX_CHARS:
        return word in title_words
    return any(t.startswith(word) for t in title_words)


def _moment(hit: Any) -> datetime | None:
    """The hit's ``time`` as an aware datetime (``None`` if absent or unreadable)."""
    try:
        text = str(getattr(hit, "time", None) or "")
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _open_then_newest(hits: list[Any]) -> list[Any]:
    """Newest first when all are dated (else the order given), closed ones last."""
    if all(_moment(h) for h in hits):
        hits = sorted(hits, key=_moment, reverse=True)
    return sorted(
        hits,
        key=lambda h: str(getattr(h, "state", None) or "").lower() in _CLOSED_STATES,
    )
