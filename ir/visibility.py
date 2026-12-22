"""Who may see a corpus, and which corpora an audience may search (issue #215).

Three audiences, each seeing less than the one before it:

- ``owner``: the person whose machine this is, and tools that answer only to them;
- ``relay``: an assistant that may pass on to other people what it finds;
- ``public``: anyone.

A corpus is labelled with the widest audience it is for: ``public`` is open to all three,
``owner`` to its owner alone. The label is set on the corpus (``ir visibility NAME relay``,
or ``ir.registry.register(..., visibility=)``) or on a scope that names it (``visibility``
in ``scopes.toml``). Where several apply the strictest holds. What nobody labelled is the owner's, and so are a
corpus missing from the registry and a label that cannot be read.

A label speaks of what is in the index. A corpus with a label of its own that is then
defined otherwise goes back to its owner: build it again before labelling it, since until
then the index holds what the old definition read.

Who is asking is for the caller to say: ``ir.find.find(query, audience="relay")`` leaves
out every corpus not open to that audience, before opening it. Without ``audience``
nothing is left out, whatever the labels. A label is per corpus: it does not tell the
private items of a mixed corpus from the others, and only ``find`` reads it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .config import safe_name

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
    scopes: Iterable[Any] | None = None,
    registered: Mapping[str, Any] | None = None,
) -> str:
    """The label of ``corpus``: the strictest of its own and of the scopes naming it.

    ``scopes`` (default: the configured ones) and ``registered`` (default: the registry)
    are what is read. Two names that are kept in one folder are one corpus here,
    which needs a label under each.

    >>> from ir.scopes import Scope
    >>> scopes = [Scope("s", ("notes", "blog", "gone"), visibility="public")]
    >>> entries = {"notes": {"visibility": "relay"}, "blog": {}}
    >>> [visibility_of(c, scopes=scopes, registered=entries) for c in ("notes", "blog", "gone")]
    ['relay', 'public', 'owner']
    """
    if scopes is None:
        from .scopes import load_scopes

        scopes = load_scopes().values()
    if registered is None:
        from .registry import registered as read_registry

        registered = read_registry()
    if not isinstance(registered, Mapping) or corpus not in registered:
        return DFLT_VISIBILITY

    def folder_of(name: str) -> str:
        return safe_name(name).casefold()  # some disks ignore case

    folder = folder_of(corpus)
    entries = [e for name, e in registered.items() if folder_of(name) == folder]
    if not all(isinstance(entry, Mapping) for entry in entries):
        return DFLT_VISIBILITY
    labels = [entry["visibility"] for entry in entries if "visibility" in entry]
    if len(entries) > 1 and len(labels) < len(entries):
        return DFLT_VISIBILITY
    for scope in scopes:
        if scope.visibility is not None and folder in map(folder_of, scope.corpora):
            labels.append(scope.visibility)
    if not labels or any(label not in AUDIENCES for label in labels):
        return DFLT_VISIBILITY
    return min(labels, key=AUDIENCES.index)
