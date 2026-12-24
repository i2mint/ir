"""Per-corpus search defaults: what ``search`` / ``discover`` use when the caller says nothing.

Some defaults are right for one corpus and wrong for another (``fusion="blend"`` for a
text-rich corpus, ``surface_weights={"deps": 2.0}`` for ``packages``). A corpus can carry
them, in two homes with one precedence:

    explicit argument  >  registry entry  >  corpus store config  >  global default

- the **store config** (``CorpusStore.set_search_defaults``) travels with the data: use it
  for settings tied to how the corpus was *built* (``surface_weights`` for a ``deps``
  surface exists only if it was built with ``embed_deps=True``);
- the **registry entry** (``register(..., search_defaults=...)``) is per machine: use it
  for a user's preference.

Nothing ships populated: a corpus with no defaults, an unregistered one and an
in-memory one behave exactly as before. Unknown keys are rejected where they are set,
so a typo fails at registration rather than being silently ignored at search time.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from typing import Any

#: The ``search`` keywords a corpus may default. Kept short on purpose: add a key here
#: (the SSOT) when a measured result wants one.
SEARCH_DEFAULT_KEYS = ("fusion", "surface_weights", "lexical", "lexical_options")


def validate_search_defaults(defaults: Mapping[str, Any] | None) -> dict[str, Any]:
    """The normalized ``defaults`` dict; raises ``ValueError`` on an unknown key or value."""
    if not defaults:
        return {}
    unknown = sorted(set(defaults) - set(SEARCH_DEFAULT_KEYS))
    if unknown:
        raise ValueError(
            f"unknown search_defaults key(s) {unknown}; expected a subset of "
            f"{SEARCH_DEFAULT_KEYS}"
        )
    from .retrieve import FUSIONS, LEXICAL_BACKENDS, _check_surface_weights

    out = dict(defaults)
    if "fusion" in out and out["fusion"] not in FUSIONS:
        raise ValueError(f"unknown fusion {out['fusion']!r}; expected one of {FUSIONS}")
    if "surface_weights" in out:
        out["surface_weights"] = dict(
            _check_surface_weights(out["surface_weights"]) or {}
        )
    if out.get("lexical") is not None and out["lexical"] not in LEXICAL_BACKENDS:
        raise ValueError(
            f"unknown lexical backend {out['lexical']!r}; expected one of "
            f"{sorted(LEXICAL_BACKENDS)}"
        )
    if "lexical_options" in out:
        if out.get("lexical") is None:
            raise ValueError("lexical_options needs the lexical backend they are for")
        out["lexical_options"] = dict(out["lexical_options"] or {})
    return out


def corpus_search_defaults(corpus) -> dict[str, Any]:
    """The defaults of ``corpus``: its registry entry over its store config; ``{}`` if none.

    Never raises for a corpus that has neither (an in-memory corpus, an unregistered name,
    a store without the accessor).
    """
    found: dict[str, Any] = {}
    get = getattr(getattr(corpus, "store", None), "get_search_defaults", None)
    if callable(get):
        found.update(get())
    name = getattr(corpus, "name", None)
    if isinstance(name, str):
        from . import registry

        try:
            entry = registry.get(name)
        except (OSError, ValueError):  # an unreadable registry must not break search
            entry = None
        if entry:
            found.update(entry.get("search_defaults") or {})
    return found


def apply_search_defaults(
    corpus, given: MutableMapping[str, Any], *, mode: str | None = None
) -> MutableMapping[str, Any]:
    """Fill, in place, each key of ``corpus``'s defaults that ``given`` leaves out.

    "Left out" means absent or ``None``; an explicit value (even a falsy one such as
    ``{}``) always wins. ``lexical_options`` belong to a backend, so the corpus's are
    filled only along with its ``lexical``. ``mode="grep"`` takes none of these keywords, so nothing is
    filled for it. Returns ``given``.
    """
    if mode == "grep" or all(given.get(k) is not None for k in SEARCH_DEFAULT_KEYS):
        return given  # nothing to fill: skip the registry read
    own_backend = given.get("lexical") is None
    for key, value in corpus_search_defaults(corpus).items():
        if key == "lexical_options" and not own_backend:
            continue
        if given.get(key) is None:
            given[key] = value
    return given
