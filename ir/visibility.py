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

A label speaks of what is in the index. A corpus that is then defined otherwise goes back
to its owner, and cannot be labelled until a full build of its registered definition
(``ir build NAME``) has ended, since until then the index holds what the old one read. The
same goes for an index made by an ir from before this check, and for one that Python code
built from a source of its own. One that only a scope labels is its owner's meanwhile.
A corpus also closes, until its next full build that succeeds, when a build finds that its
source may no longer be read (a repository that has turned private), and when something in
it was stored without redaction (``build(..., redact=None)``).

Who is asking is for the caller to say, with ``audience="relay"`` or ``"public"``:

- ``find``, ``related`` and ``link_graph``, which search what there is, leave out every
  corpus not open to that audience, before opening it;
- ``search`` and ``discover``, which are told their corpora, refuse one that is not
  (:class:`NotOpen`), in the words they use for one that does not exist.

Only what was indexed is then read, not the files as they are now: one can hold more than
was indexed, or be a link to a file of another corpus. So ``mode="grep"`` is refused, and
``find`` searches a scope that has it in its own default mode. The links are those between things
in open corpora, or to what is not a file (an issue, a package): whether another file is
there is not told.

What the exclude file names (``~/.config/ir/exclude``) is not shown to them either, even
when it was indexed before it was excluded.

Without ``audience`` nothing is left out, whatever the labels. A label is per corpus: it
does not tell the private items of a mixed corpus from the others. ``ir info``, ``ir ls``,
``ir audit`` and the other commands that look after the corpora are for their owner and
read no label.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from .config import safe_name

#: The audiences, from the one that sees most to the one that sees least.
AUDIENCES = ("owner", "relay", "public")

#: What a corpus nobody labelled is.
DFLT_VISIBILITY = "owner"


class NotOpen(LookupError):
    """A corpus that was named is not open to the audience, or does not exist."""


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
    >>> scopes = [Scope("s", ("demo_a", "demo_b", "demo_c"), visibility="public")]
    >>> entries = {"demo_a": {"visibility": "relay"}, "demo_b": {}}
    >>> [visibility_of(c, scopes=scopes, registered=entries) for c in scopes[0].corpora]
    ['relay', 'public', 'owner']
    """
    if scopes is None:
        from .scopes import load_scopes

        scopes = load_scopes().values()
    from .registry import awaits_build
    from .registry import registered as read_registry

    if registered is None:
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
    label = min(labels, key=AUDIENCES.index)
    # Last, and only if it matters: a corpus that is closed anyway is not even looked into.
    if is_for_others(label) and any(awaits_build(corpus, entry) for entry in entries):
        return DFLT_VISIBILITY
    return label


def is_for_others(audience: str | None) -> bool:
    """Whether ``audience`` is someone else than the owner; ``ValueError`` if there is no such.

    >>> [is_for_others(audience) for audience in (None, *AUDIENCES)]
    [False, False, True, True]
    """
    return audience is not None and validate_audience(audience) != "owner"


def withheld_from(
    audience: str | None,
    corpora: Iterable[str],
    *,
    scopes: Iterable[Any] = (),
) -> list[str]:
    """Those of ``corpora`` that ``audience`` may not see; none for the owner or ``None``.

    ``scopes`` are read besides the configured ones, whose labels hold in any case.
    ``ValueError`` when the labels cannot be read, in words that quote nothing: the reason
    can name a scope or a path.
    """
    if not is_for_others(audience):
        return []
    from .registry import registered
    from .scopes import load_scopes, scopes_path

    try:
        config = scopes_path()
        if (config.is_symlink() or config.exists()) and not config.is_file():
            raise ValueError("the scopes config is not a file")
        labelled = [*scopes, *load_scopes().values()]
        entries = registered()
    except (ValueError, RuntimeError, OSError, TypeError, AttributeError):
        raise ValueError("who may see a corpus cannot be read here") from None
    return [
        name
        for name in corpora
        if not is_open_to(
            visibility_of(name, scopes=labelled, registered=entries), audience
        )
    ]


#: Ranking modes that read the files as they are now, and not what was indexed.
LIVE_MODES = ("grep",)


def check_mode(audience: str | None, mode: str | None) -> None:
    """``ValueError`` when ``mode`` reads files and ``audience`` is someone else than the owner.

    >>> check_mode("owner", "grep"), check_mode("relay", "lexical")
    (None, None)
    """
    if is_for_others(audience) and mode in LIVE_MODES:
        raise ValueError(
            f"mode={mode!r} reads the files as they are now, which may hold more than was "
            "indexed: it is for the owner only"
        )


def opened_to(audience: str | None, corpora: Any, *, mode: str | None = None) -> Any:
    """``corpora`` as ``audience`` may search them, or :class:`NotOpen` if one is not open to it.

    ``corpora`` is a corpus or several, each by its name or opened. For someone else than
    the owner an opened one is given back by its name, to be opened again: it goes by the
    label of its name, and it may still hold what was read before that label was given. So
    one that was never registered is its owner's. ``mode`` is checked too
    (:func:`check_mode`).
    """
    check_mode(audience, mode)
    if not is_for_others(audience):
        return corpora
    is_one = not isinstance(corpora, (list, tuple))
    names = [
        c if isinstance(c, str) else str(getattr(c, "name", ""))
        for c in ([corpora] if is_one else corpora)
    ]
    try:
        withheld = withheld_from(audience, names)
    except ValueError as error:
        raise NotOpen(str(error)) from None
    if withheld:
        named = ", ".join(map(repr, withheld))
        raise NotOpen(f"no corpus open to this audience is named {named}")
    return names[0] if is_one else names


def shown_to(
    audience: str | None,
    doc_filter: Callable[[Mapping[str, Any]], bool] | None = None,
    *,
    patterns: Sequence[str] | None = None,
) -> Callable[[Mapping[str, Any]], bool] | None:
    """``doc_filter`` (of :func:`ir.retrieve.search`), and for others not what is excluded.

    A file that was indexed and then named in the exclude file is in the index until the
    next build. ``patterns``: instead of those of the exclude file.
    """
    if not is_for_others(audience):
        return doc_filter
    if patterns is None:
        from .config import excluded_patterns

        patterns = excluded_patterns()
    if not patterns:
        return doc_filter
    from .find import LOCAL_PATH_KEYS
    from .links import exclusion

    is_excluded = exclusion(patterns)

    def is_shown(metadata: Mapping[str, Any]) -> bool:
        paths = [str(metadata[key]) for key in LOCAL_PATH_KEYS if metadata.get(key)]
        if any(map(is_excluded, paths)):
            return False
        return doc_filter is None or doc_filter(metadata)

    return is_shown
