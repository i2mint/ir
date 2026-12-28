"""Named-corpus registry — persistent, reusable corpus definitions.

A registry entry records *how* to (re)build a corpus — its ``kind`` (a source
preset), parameters, and embedder spec — so a corpus becomes a stable name you
can build once and query across sessions. The registry is a single JSON file
under the config dir (``~/.config/ir/corpora.json``).

Presets map to :class:`~ir.sources.CorpusSource` constructors:

- ``skills``   → :meth:`CorpusSource.from_skills`
- ``packages`` → :meth:`CorpusSource.from_packages`
- ``reports``  → :meth:`CorpusSource.from_md_reports`
- ``sessions`` → :meth:`CorpusSource.from_claude_sessions`
- ``files``    → :meth:`CorpusSource.from_files` (needs ``root``; optional
  ``pattern`` / ``metadata_keys`` / ``id_key`` / ``exclude_nested_repos``)
- ``records``  → :meth:`CorpusSource.from_records` (needs ``fetcher``, a
  ``"module:attr"`` reference; optional ``metadata_keys`` / ``id_key`` /
  ``text_key``) — the seam for a corpus whose records another package owns
- ``issues``   → :meth:`CorpusSource.from_github_issues` (needs ``repos``; ``allow_private`` when one of them is private)

Unregistered preset names (``skills``/``packages``/``reports``/``sessions``) are
auto-registered with defaults on first use, so ``ir build skills`` just works.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import stat
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .config import corpus_path, registry_path
from .sources import CorpusSource
from .visibility import DFLT_VISIBILITY, validate_audience

PRESETS = ("skills", "packages", "reports", "sessions")

#: Kinds that need parameters, so they are never auto-registered from a bare name.
PARAMETRIC_KINDS = ("files", "records", "issues")


def _load() -> dict[str, Any]:
    path = registry_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _save(entries: dict[str, Any]) -> None:
    from .store import _write_atomically

    path = Path(os.path.realpath(registry_path()))  # a symbolic link stays one
    mode = path.stat().st_mode if path.exists() else None
    _write_atomically(path, json.dumps(entries, indent=2).encode("utf-8"))
    if mode is not None:
        path.chmod(stat.S_IMODE(mode))


def register(
    name: str,
    kind: str,
    *,
    embedder: str = "default",
    strategy: Any = None,
    maintenance: Mapping[str, Any] | None = None,
    storage: Mapping[str, Any] | None = None,
    search_defaults: Mapping[str, Any] | None = None,
    visibility: str | None = None,
    **params,
) -> dict:
    """Register (or overwrite) a named corpus definition.

    Beyond the v1 ``kind`` / ``embedder`` / ``params``, an entry may now carry
    (all optional, with smart per-kind defaults applied at resolution time — see
    :mod:`ir.policy`):

    - ``strategy`` — an :class:`~ir.strategy.IndexingStrategy` (or a
      ``{"name", "params"}`` spec) persisted so the corpus's *segmentation* is
      stable across rebuilds. ``None`` keeps the preset's default strategy.
    - ``maintenance`` — the background-work policy dict (``reindex`` / ``synopsis``;
      validated here, see :class:`ir.policy.MaintenancePolicy`).
    - ``storage`` — the persistence backend (default ``{"backend": "local"}``).
    - ``search_defaults`` — this user's preferred ``search`` keywords for the corpus
      (``fusion``, ``surface_weights``), used when a caller passes none; unknown keys
      are rejected here (see :mod:`ir.search_defaults`).
    - ``visibility`` — the widest audience the corpus is for (``owner``, ``relay`` or
      ``public``; see :mod:`ir.visibility`). Registering a corpus again without it keeps
      the label if what is read stays the same (``kind``, ``params``, ``strategy``, ``storage``); a labelled corpus
      that is redefined becomes its owner's until it is labelled again. A corpus that has an index already is opened
      by :func:`set_visibility` only: build, then label.

    Entries written by older ``ir`` (none of these keys) keep working unchanged.
    """
    if kind not in PRESETS and kind not in PARAMETRIC_KINDS:
        raise ValueError(
            f"Unknown corpus kind {kind!r}; use one of {PRESETS + PARAMETRIC_KINDS}."
        )
    from .policy import MaintenancePolicy, resolve_storage
    from .strategy import IndexingStrategy, strategy_to_spec

    entry: dict[str, Any] = {"kind": kind, "embedder": embedder, "params": params}
    if strategy is not None:
        if isinstance(strategy, Mapping):
            entry["strategy"] = dict(strategy)
        elif isinstance(strategy, IndexingStrategy):
            entry["strategy"] = strategy_to_spec(strategy)
        else:
            raise TypeError(
                f"strategy must be an IndexingStrategy or a spec dict, got "
                f"{type(strategy).__name__}"
            )
    if maintenance is not None:
        # Validate (raises on a bad trigger) and store the normalized form.
        entry["maintenance"] = MaintenancePolicy.from_dict(dict(maintenance)).to_dict()
    if storage is not None:
        resolve_storage({"storage": dict(storage)})  # validate backend
        entry["storage"] = dict(storage)

    if search_defaults:
        from .search_defaults import validate_search_defaults

        entry["search_defaults"] = validate_search_defaults(search_defaults)

    entry["params"] = _located(params)
    if visibility is not None:
        validate_audience(visibility, what="visibility")
    as_saved = json.loads(json.dumps(entry))  # (a tuple is read back as a list)

    entries = _load()
    saved = entries.get(name)
    before = dict(saved) if isinstance(saved, Mapping) else {}
    label = before.pop("visibility", None)
    # (As written: a relative folder in an older entry may have been another one.)
    same = bool(before) and _what_is_read(before) == _what_is_read(as_saved)
    if visibility is not None:
        opens = visibility != DFLT_VISIBILITY and not (same and label == visibility)
        if opens and _may_hold_records(name):
            raise ValueError(
                f"{name!r} has an index already, or a build of it has begun, which may "
                f"hold what another definition read: register it without a visibility, "
                f"build it, then label it "
                f"(ir visibility {name} {visibility})"
            )
        entry["visibility"] = visibility
    elif label is not None:
        entry["visibility"] = label if same else DFLT_VISIBILITY
    entries[name] = entry
    _save(entries)
    return entries[name]


def set_visibility(name: str, visibility: str) -> None:
    """Label the corpus ``name`` with the widest audience it is for.

    A preset that was built and never registered is registered, as one that is only built
    by hand: a label must not start background work. Any other unregistered name is a
    ``KeyError``. The label holds for the index as it is: after a change of definition,
    build before labelling.
    """
    validate_audience(visibility, what="visibility")
    if get(name) is None:
        if name not in PRESETS or name not in built_presets():
            raise KeyError(f"no corpus is registered or built as {name!r}")
        register(name, name, maintenance={"reindex": {"on": "manual"}})
    entries = _load()
    if not isinstance(entries[name], dict):
        raise ValueError(
            f"the registry entry of {name!r} is damaged: register it again"
        )
    if visibility != DFLT_VISIBILITY and awaits_build(name, entries[name]):
        raise ValueError(
            f"the index of {name!r} may hold what another definition read (or it was built by "
            f"an older ir, or from Python): build it (ir build {name}), then label it"
        )
    entries[name]["visibility"] = visibility
    _save(entries)


def built_presets() -> list[str]:
    """The presets with a built corpus on this machine, registered or not."""
    return [name for name in PRESETS if is_built(name)]


def is_built(name: str) -> bool:
    """Whether a build of ``name`` has left an index here (:func:`ir.store.holds_an_index`)."""
    from .store import holds_an_index

    return holds_an_index(corpus_path(name))


#: The parameters that name one file or folder.
_LOCATIONS = ("root", "projects_root", "manifest")


def _located(params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` with absolute paths: a scheduled build runs from another folder.

    A leading ``~`` is kept as written, as is a variable in ``extra_roots``.

    >>> _located({"root": "~/notes", "pattern": "a.md"})
    {'root': '~/notes', 'pattern': 'a.md'}
    """

    def locate(path: Any, *, as_written: tuple[str, ...] = ("~",)) -> Any:
        if not path or not isinstance(path, (str, os.PathLike)):
            return path
        path = os.fspath(path)
        if path.startswith(as_written) or Path(path).anchor:
            return path
        return str(
            Path(path).absolute()
        )  # (abspath would take ``link/..`` for nothing)

    def locate_extra(root: Any) -> Any:
        as_written = ("~", "$", "%")
        if isinstance(root, Mapping) and "path" in root:
            return {**root, "path": locate(root["path"], as_written=as_written)}
        return locate(root, as_written=as_written)

    out = {k: locate(v) if k in _LOCATIONS else v for k, v in params.items()}
    if isinstance(out.get("extra_roots"), (list, tuple)):
        out["extra_roots"] = [locate_extra(root) for root in out["extra_roots"]]
    return out


#: The keys of an entry that say what a build reads.
_WHAT_IS_READ = ("kind", "params", "strategy", "storage")


def _what_is_read(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {key: entry[key] for key in _WHAT_IS_READ if entry.get(key)}


def definition_id(entry: Mapping[str, Any]) -> str:
    """What ``entry`` says a build is to read, as a digest that a full build leaves in its index.

    A relative folder in an entry from an older ir is another one in every working folder,
    and so is the digest.

    >>> notes = {"kind": "files", "params": {"root": "notes"}}
    >>> definition_id(notes) == definition_id({**notes, "visibility": "relay"})
    True
    >>> definition_id(notes) == definition_id({**notes, "params": {"root": "blog"}})
    False
    """
    read = _what_is_read(entry)
    if isinstance(read.get("params"), Mapping):
        read["params"] = _located(read["params"])
    # An older ir also left its digest in an index with text stored as it is: this one differs.
    read["holds"] = "redacted"
    return hashlib.sha256(
        json.dumps(read, sort_keys=True, default=repr).encode("utf-8")
    ).hexdigest()[:16]


def _may_hold_records(name: str) -> bool:
    """Whether there is an index of ``name``, or a first build that may be writing one."""
    from .index import has_begun

    return is_built(name) or has_begun(name)


def awaits_build(name: str, entry: Mapping[str, Any]) -> bool:
    """Whether the index of ``name`` is not known to hold only what ``entry`` defines.

    It is known when the last full build that ended read this very definition, as
    :func:`source_for` gives it. So an index of an earlier definition, one that Python code
    built from a source of its own, and one that cannot be read all await a build.
    """
    if not _may_hold_records(name):
        return False
    from .store import CorpusStore

    try:
        config = CorpusStore.local(name).get_config()
        return config.get("definition") != definition_id(entry)
    except Exception:  # whatever is wrong with it, it is not known
        return True


def closed_by(name: str, entry: Mapping[str, Any]) -> list[str]:
    """The files that keep ``name`` awaiting a build (the first, and how many more).

    They could not be read by the last build of this definition, which kept what an
    earlier one had indexed of them: building again opens nothing until each can be read
    or is gone. Empty when a build is what it takes.
    """
    from .store import CorpusStore

    try:
        said = CorpusStore.local(name).get_config().get("closed_by") or {}
        if said["definition"] != definition_id(entry):
            return []
        n_more = said["n_files"] - len(said["files"])
        return [*said["files"], *([f"{n_more} more"] if n_more else [])]
    except Exception:  # as in ``awaits_build``
        return []


def registered() -> dict[str, Any]:
    """All registered corpus definitions, keyed by name."""
    return _load()


def get(name: str) -> dict | None:
    """The registry entry for *name*, or ``None``."""
    return _load().get(name)


def unregister(name: str) -> None:
    """Remove *name* from the registry (does not delete built data)."""
    entries = _load()
    entries.pop(name, None)
    _save(entries)


def source_from_entry(name: str, entry: dict) -> CorpusSource:
    """Reconstruct a :class:`CorpusSource` from a registry entry.

    A persisted ``strategy`` spec (registry v2) is reconstructed and passed to
    the preset constructor, so a corpus's segmentation survives across rebuilds.
    A v1 entry (no ``strategy``) passes ``strategy=None`` and keeps the preset's
    default — unchanged behavior.
    """
    from .strategy import strategy_from_spec

    kind = entry["kind"]
    params = dict(entry.get("params", {}))
    embedder = entry.get("embedder", "default")
    strategy = strategy_from_spec(entry.get("strategy"))
    if kind == "skills":
        return CorpusSource.from_skills(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "packages":
        return CorpusSource.from_packages(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "reports":
        return CorpusSource.from_md_reports(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "sessions":
        return CorpusSource.from_claude_sessions(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "records":
        return CorpusSource.from_records(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "issues":
        return CorpusSource.from_github_issues(
            name=name, embedder=embedder, strategy=strategy, **params
        )
    if kind == "files":
        root = params.pop("root")
        return CorpusSource.from_files(
            root, name=name, embedder=embedder, strategy=strategy, **params
        )
    raise ValueError(f"Unknown corpus kind {kind!r}.")


def policy_for(name: str):
    """The effective :class:`ir.policy.MaintenancePolicy` for corpus *name*.

    Resolves the registered entry's ``maintenance`` over its kind's smart default
    over the global default (see :func:`ir.policy.resolve_policy`). An unregistered
    name resolves to the global default policy.
    """
    from .policy import resolve_policy

    return resolve_policy(get(name))


def source_for(
    name: str, *, withdraw: Callable[[str], None] | None = None
) -> CorpusSource:
    """Resolve *name* to a source, auto-registering a preset if needed.

    When the corpus may no longer hold what it reads (:class:`ir.issues.Withheld`: a
    repository that has turned private), the index made of it stays, and is its owner's
    until a full build of it succeeds, whatever its label. ``withdraw`` is what says so
    of the index (default: :func:`ir.index.withdraw`, which waits for a build that runs).

    Its strategy writes the synopses that the corpus's policy asks for (with an LLM, when
    the source is built). To build it, :func:`ir.index.build_registered` reads it at the
    right time.
    """
    entry = get(name)
    if entry is None:
        if name in PRESETS:
            entry = register(name, name)
        else:
            raise KeyError(
                f"Corpus {name!r} is not registered. Register it with "
                f"`ir register`, or use a preset name: {PRESETS}."
            )
    try:
        source = source_from_entry(name, entry)
    except (
        PermissionError
    ) as error:  # not one of a file, which says nothing of who may see it
        from . import index
        from .issues import Withheld

        # (by its folder: a first build may be running, that has stored nothing yet)
        if isinstance(error, Withheld) and corpus_path(name).is_dir():
            (withdraw or index.withdraw)(name)
        raise
    from .policy import with_policy_synopsis

    return dataclasses.replace(
        source,
        definition=definition_id(entry),
        indexing_strategy=with_policy_synopsis(source.indexing_strategy, entry),
    )


# --------------------------------------------------------------------------- #
# Query-time projection — name -> Retriever (ir_09 §8 / epic #38)
# --------------------------------------------------------------------------- #


def retriever_for(name: str, **search_defaults: Any):
    """A :data:`~ir.retrieve.Retriever` bound to the registered corpus *name*.

    Opens the corpus (it must have been built) and wraps it with
    :func:`ir.as_retriever`; ``search_defaults`` (e.g. ``mode="hybrid"``) bind to
    every call.
    """
    from .index import open_corpus
    from .retrieve import as_retriever

    return as_retriever(open_corpus(name), **search_defaults)


class _RetrieversView(Mapping):
    """A lazy read-projection of the registry into ``name -> Retriever``.

    A strict view over the SSOT (:func:`registered`), **not** a second registry:
    keys are the registered names; ``view[name]`` lazily opens that corpus and
    returns its retriever. So "what can be built" and "what can be queried" can
    never drift, and a corpus is opened only when its key is accessed.
    """

    def __init__(self, **search_defaults: Any):
        self._defaults = search_defaults

    def __getitem__(self, name: str):
        if name not in registered():
            raise KeyError(name)
        return retriever_for(name, **self._defaults)

    def __iter__(self):
        return iter(registered())

    def __len__(self) -> int:
        return len(registered())


def retrievers(**search_defaults: Any) -> Mapping[str, Any]:
    """A lazy ``Mapping[name, Retriever]`` view over the registry (ir_09 §8).

    The query-time projection of the build-recipe registry: each value is a
    ready-to-call :data:`~ir.retrieve.Retriever`. This is the source-registry
    facade an orchestration layer (``raglab``) consumes — it never opens a corpus
    until the key is accessed, and always reflects the current :func:`registered`
    set. ``search_defaults`` apply to every source.
    """
    return _RetrieversView(**search_defaults)
