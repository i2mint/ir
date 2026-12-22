"""Who may see a corpus, and which corpora an audience may search (issue #215).

Three audiences, each seeing less than the one before it:

- ``owner``: the person whose machine this is, and tools that answer only to them;
- ``relay``: an assistant that may pass on to other people what it finds;
- ``public``: anyone.

A corpus is labelled with the widest audience it is for: ``public`` is open to all three,
``owner`` to its owner alone. The label is set on the corpus (``ir visibility NAME relay``,
or ``ir.registry.register(..., visibility=)``) or on a scope that names it (``visibility``
in ``scopes.toml``). Where several apply the strictest holds, and a corpus that nobody
labelled is the owner's.

Who is asking is for the caller to say: ``ir.find.find(query, audience="relay")`` leaves
out every corpus not open to that audience, before opening it. Without ``audience``
nothing is left out, whatever the labels. A label is per corpus: it does not tell the
private items of a mixed corpus from the others, and only ``find`` reads it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: The audiences, from the one that sees most to the one that sees least.
AUDIENCES = ("owner", "relay", "public")

#: What a corpus nobody labelled is.
DFLT_VISIBILITY = "owner"


def validate_audience(value: str, *, what: str = "audience") -> str:
    """``value`` if it is one of :data:`AUDIENCES`, else a ``ValueError`` naming them."""
    if value not in AUDIENCES:
        raise ValueError(f"{what} must be one of {', '.join(AUDIENCES)}; got {value!r}")
    return value


def is_open_to(visibility: str, audience: str) -> bool:
    """Whether a corpus labelled ``visibility`` may be shown to ``audience``.

    A label this version does not know is read as the owner's.

    >>> [is_open_to("relay", audience) for audience in AUDIENCES]
    [True, True, False]
    >>> is_open_to("everybody?", "relay")
    False
    """
    known = visibility if visibility in AUDIENCES else DFLT_VISIBILITY
    return AUDIENCES.index(known) >= AUDIENCES.index(validate_audience(audience))


def visibility_of(
    corpus: str,
    *,
    scopes: Mapping[str, Any] | None = None,
    registered: Mapping[str, Any] | None = None,
) -> str:
    """The label of ``corpus``: the strictest of its own and of the scopes naming it.

    ``scopes`` (default: the configured ones) and ``registered`` (default: the registry)
    are what is read.

    >>> from ir.scopes import Scope
    >>> scopes = {"s": Scope("s", ("notes", "blog"), visibility="public")}
    >>> visibility_of("blog", scopes=scopes, registered={})
    'public'
    >>> visibility_of("notes", scopes=scopes, registered={"notes": {"visibility": "relay"}})
    'relay'
    >>> visibility_of("other", scopes=scopes, registered={})
    'owner'
    """
    if scopes is None:
        from .scopes import load_scopes

        scopes = load_scopes()
    if registered is None:
        from .registry import registered as read_registry

        registered = read_registry()
    labels = [(registered.get(corpus) or {}).get("visibility")]
    labels += [
        getattr(s, "visibility", None) for s in scopes.values() if corpus in s.corpora
    ]
    labels = [label for label in labels if label is not None]
    if not labels or not set(labels) <= set(AUDIENCES):
        return DFLT_VISIBILITY
    return min(labels, key=AUDIENCES.index)
