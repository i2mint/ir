"""The indexing pipeline and incremental maintenance.

:func:`build` turns a :class:`~ir.sources.CorpusSource` into a queryable
:class:`Corpus`, persisting records through a
:class:`~ir.store.CorpusStore`. It is **incremental and idempotent**: each
artifact's change signal is compared to the ledger, and only new, changed, or
re-modeled artifacts are decomposed and embedded. Artifacts that vanished from
the source are pruned (full-refresh). Re-running ``build`` on an unchanged
source is a near-no-op.

This is the light maintenance path — content-hash CRUD over a flat store, which
is the right tool for the small corpora ``ir`` targets. The heavier
content-addressed artifact-graph (``ef.artifact_graph``) is the documented
upgrade for corpora large enough that recomputing surfaces is the bottleneck.
"""

from __future__ import annotations

import inspect
import contextlib
import json
import os
import sqlite3
import threading
import time
import warnings
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import word_index
from .base import Record, ledger_key
from .config import corpus_path
from .embed import make_embedder, make_embedder_for_id
from .lexical_fts5 import apply_changes as apply_lexical_changes
from .lexical_fts5 import drop_index as drop_lexical_index
from .secret_scan import (
    DEFAULT_REDACT_ID,
    LOCATION_REDACTORS,
    REDACTED_MARK,
    redact_secrets,
    redact_values,
)
from .sources import CorpusSource
from .store import _TORN_RECORD_ERRORS, CorpusStore
from .strategy import is_simple_param, normalizing_strategy
from .synopsis import WRITTEN_OF, without_synopsis
from .text_files import MAX_NAMED


def _strategy_id(strategy) -> str:
    """Stable id for a strategy: class name + its simple parameters.

    Changing the strategy (or its parameters) changes this id, so an unchanged
    corpus rebuilt under a different strategy is correctly re-decomposed rather
    than skipped.

    Scalar parameters are taken verbatim; a parameter that is *itself* a
    strategy (an attribute with a ``decompose`` method — e.g. the inner
    strategy a :func:`ir.with_synopsis` wrapper holds) folds in its own
    ``_strategy_id`` recursively. So a wrapper's identity tracks both the inner
    strategy's parameters and the wrapper's own scalar stamps (e.g. a
    synthesizer id), and a change to either re-decomposes through the normal
    incremental path. Non-scalar, non-strategy attributes (callables,
    embedders) are deliberately excluded — identity for those rides on an
    explicit scalar stamp the wrapper exposes, not on a volatile ``repr``.
    """
    params: dict[str, Any] = {}
    for k, v in vars(strategy).items():
        if is_simple_param(v):
            params[k] = list(v) if isinstance(v, tuple) else v
        elif hasattr(v, "decompose"):  # a nested strategy (wrapper)
            params[k] = _strategy_id(v)
    return f"{type(strategy).__name__}:{json.dumps(params, sort_keys=True)}"


#: A surface that could not be had (a synopsis that an LLM failed to write) is asked for by
#: each build until it was tried this often, and then once in this many seconds at most: each
#: try may cost a call, and a build may be scheduled every few minutes.
_TRIES_IN_A_ROW = 3
_SECONDS_BETWEEN_TRIES = 24 * 3600


def _is_due(tried: Mapping[str, float]) -> bool:
    """Whether what is missing since ``tried`` (``{"tries", "at"}``) is to be tried again."""
    age = time.time() - tried["at"]
    # (a clock that was set back does not put it off)
    return tried["tries"] < _TRIES_IN_A_ROW or not 0 <= age < _SECONDS_BETWEEN_TRIES


def _same_but_for_gate(strategy_id: str | None, other: str) -> bool:
    """Whether two ids (:func:`_strategy_id`) are of one synopsis strategy, gate apart."""

    def without_gate(strategy_id: str) -> tuple[str, dict] | None:
        kind, _, params = strategy_id.partition(":")
        params = json.loads(params or "{}")
        is_synopsis = "synthesizer_id" in params and "strategy" in params
        return (kind, {**params, "when_id": None}) if is_synopsis else None

    try:
        one = without_gate(strategy_id or "")
        return one is not None and one == without_gate(other)
    except ValueError:  # the id of a strategy that is not one of these
        return False


def _embed(emb: Callable, texts: list[str], input_type: str) -> np.ndarray:
    """Call an embedder, tolerating those that don't accept ``input_type``."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    try:
        out = emb(texts, input_type=input_type)
    except TypeError:
        out = emb(texts)
    return np.asarray(out, dtype=np.float32)


def _embed_batched(emb, texts, input_type, batch_size):
    out = []
    for i in range(0, len(texts), batch_size):
        out.append(_embed(emb, texts[i : i + batch_size], input_type))
    return np.vstack(out) if out else np.zeros((0, 0), dtype=np.float32)


def redaction_of(store: CorpusStore) -> str | None:
    """What the records of ``store`` went through: ``"default"``, ``"custom"`` or ``None``.

    A reader of the source files applies the same before showing a file's text. Read from
    the ledger, not from the last build: ``redact=None`` leaves what an earlier build
    redacted as it is.
    """
    used = {
        # one from before redactions were noted: the stricter of what it may have been
        _redaction_kind(entry.get("redact_id", DEFAULT_REDACT_ID))
        for _k, entry in store.ledger_items()
    }
    return next((kind for kind in ("custom", "default") if kind in used), None)


#: The key of the store config that says a corpus keeps its word index on disk. A key of
#: its own: an ``ir`` that does not know it goes on as before.
_WORD_INDEX_KEY = "word_index"


def keeps_word_index(store: CorpusStore) -> bool:
    """Whether the corpus of ``store`` keeps its word index on disk (:func:`keep_word_index`)."""
    config = getattr(store, "config", None)
    if config is None or getattr(store, "index_dir", None) is None:
        return False
    return bool(config.get(_WORD_INDEX_KEY, {}).get("keep"))


def _refresh_word_index(store: CorpusStore, *, is_alone: bool, **known) -> dict:
    return word_index.refresh(
        store.index_dir,
        is_alone=is_alone,
        record_ids=store.record_ids,
        text_of=lambda rid: store.meta[rid]["text"],
        write_stamp=store.write_stamp,
        **known,
    )


def _refresh_word_index_after_build(
    store: CorpusStore, *, is_alone: bool, changed: set, since: str | None
) -> None:
    """:func:`_refresh_word_index`; when that fails, no index rather than a failed build.

    The records are what a build is for. Without the file they are searched themselves,
    and the next build writes it again. What this build changed is all that changed only
    when nothing else wrote meanwhile; otherwise every record is compared.
    """
    known = {}
    until = store.write_stamp()  # (before asking: a later write changes the stamp)
    if is_alone and store.is_only_writer():
        known = {"changed": changed, "since": since, "until": until}
    try:
        _refresh_word_index(store, is_alone=is_alone, **known)
    except (sqlite3.Error, RuntimeError, OSError) as error:
        with contextlib.suppress(OSError):  # (Windows, while a search has it open)
            word_index.drop(store.index_dir, is_alone=is_alone)
        warnings.warn(
            f"the word index could not be written ({error}); lexical searches load all "
            "the records until a build writes it",
            stacklevel=2,
        )


def keep_word_index(name: str, *, keep: bool = True) -> dict:
    """Keep the word (lexical) index of corpus ``name`` on disk, up to date after each build.

    Without it, the first lexical search of every process reads all the corpus's records
    and indexes them in memory: about 0.4 s per 1000 records, so minutes for a few hundred
    thousand, and a search that waits 30 s for a scope never gets its answer. With it, a
    lexical search asks the file (:mod:`ir.word_index`) and reads only what it returns.
    Costs disk: about twice the text, and as much again while a build writes it.

    What changes in the results: words are stemmed ("metrics" finds "metric"), function
    words do not count, and scores are SQLite's ``bm25()``. Records written by other means
    than a build are found after the next one. Searches that are restricted (``filter``,
    ``surfaces``, ``doc_filter``), that name a ``lexical`` backend or its options, or that
    have a score floor go on loading the records.

    ``keep=False`` goes back to indexing in memory and deletes the file. Returns what was
    ``{added, changed, removed}``. The choice is stored with the corpus's data, so
    registering it again keeps it. Keeping an index there is already compares it with every
    record and checks the file.
    """
    from .registry import is_built

    if not is_built(name):
        raise ValueError(f"corpus {name!r} is not built here: `ir build {name}` first")
    store = CorpusStore.local(name)
    with _one_at_a_time(store) as is_alone:
        if not keep:
            store.config[_WORD_INDEX_KEY] = {"keep": False}
            word_index.drop(store.index_dir, is_alone=is_alone)
            return {"added": 0, "changed": 0, "removed": 0}
        done = _refresh_word_index(store, is_alone=is_alone)
        store.config[_WORD_INDEX_KEY] = {"keep": True}
        return done


def _by_kind(rows) -> dict[str, list]:
    """``(kind, index, text, metadata)`` rows as ``{kind: [(text, metadata)]}``, in their order."""
    out: dict[str, list] = {}
    for kind, _index, text, metadata in sorted(rows, key=lambda row: row[1]):
        out.setdefault(kind, []).append((text, metadata))
    return _as_stored(out)


def _redaction_kind(redact_id: str | None) -> str | None:
    """``"default"``, ``"custom"`` or ``None`` for the redaction called ``redact_id``."""
    if redact_id is None:
        return None
    return "default" if str(redact_id).startswith(DEFAULT_REDACT_ID) else "custom"


#: Texts that a build gives the embedder at once.
DFLT_BATCH_SIZE = 256

#: Embedding batches a build collects before it writes them. More than one, so that
#: artifacts of uneven size still fill most batches.
_BATCHES_PER_WRITE = 4


def _as_stored(value: Any) -> Any:
    """``value`` after a round trip through JSON, as a store gives it back."""
    return json.loads(json.dumps(value, default=str))


class _LazyEmbedder:
    """An embedder callable that resolves its model on first *call*, not first use.

    :func:`open_corpus` binds this as a :class:`Corpus`'s ``embedder`` so the
    (heavy, ~seconds) embedding-model load is paid only when a query is actually
    embedded — ``ls`` / ``info`` and lexical-only search, which never embed,
    never trigger it. The corpus's ``embedder_id`` is read from stored config, so
    it is known without resolving the model. Transparent: it forwards ``__call__``
    (including ``input_type=``) to the resolved embedder, so every existing call
    site (``_embed`` and its ``TypeError`` fallback) works unchanged.
    """

    def __init__(self, spec: Any, *, pinned_id: str = ""):
        self._spec = spec
        self._pinned_id = pinned_id
        self._resolved: Callable | None = None
        self._resolved_id: str | None = None

    def _resolve(self) -> Callable:
        if self._resolved is None:
            pinned = make_embedder_for_id(self._pinned_id) if self._pinned_id else None
            self._resolved, self._resolved_id = pinned or make_embedder(self._spec)
        return self._resolved

    def __call__(self, texts, **kwargs):
        return self._resolve()(texts, **kwargs)

    @property
    def embedder_id(self) -> str:
        self._resolve()
        return self._resolved_id or "custom"


@dataclass
class Corpus:
    """A built, queryable corpus: a store plus its embedder.

    ``query_normalize`` is the ``str -> str`` function the corpus's indexing
    strategy applied to the indexed text (e.g. ``Fields(normalize=fold_text)``),
    or ``None``. :func:`ir.retrieve.search` applies it to every query, so folded
    text is matched by a folded query.

    ``skipped`` is ``{name: reason}`` for the files that the build which made this object
    could not read (empty for a corpus that was opened, not built), and ``left_out`` names
    the nested git repositories it was told to leave out. ``incomplete`` is
    ``{artifact_id: reason}`` for those that lack a surface which could not be had this
    time (a synopsis that the LLM failed to write): a later build tries again.
    """

    name: str
    store: CorpusStore
    embedder: Callable
    embedder_id: str
    query_normalize: Callable[[str], str] | None = None
    skipped: Mapping[str, str] = field(default_factory=dict)
    left_out: tuple[str, ...] = ()
    incomplete: Mapping[str, str] = field(default_factory=dict)

    def search(self, query, **kwargs):
        """Search this corpus for *query*.

        ``**kwargs`` (``k`` / ``mode`` / ``filter`` / ``surfaces`` /
        ``per_artifact`` / ...) are forwarded to :func:`ir.retrieve.search`.
        """
        from .retrieve import search

        return search(self, query, **kwargs)

    def __len__(self) -> int:
        return len(self.store)


def build(
    source: CorpusSource,
    *,
    store: CorpusStore | None = None,
    embedder: Any = None,
    full: bool = True,
    batch_size: int = DFLT_BATCH_SIZE,
    edge_extractor: Callable | None = None,
    redact: Callable[[str], str] | None = redact_secrets,
) -> Corpus:
    """Build or incrementally update *source* into a :class:`Corpus`.

    Parameters
    ----------
    store : the persistence backend (default: file-backed under XDG data dir).
    embedder : override the source's embedder spec.
    full : when True (default), prune artifacts no longer in the source. What was indexed
        of a file or a folder that cannot be read now stays until it can be or is gone
        (unless the embedder changed); a missing source folder fails the build when
        anything is indexed. When the registered definition or the redaction changed too,
        the corpus is its owner's until then, whatever its label.
    batch_size : embedding batch size. Artifacts are embedded and written every few
        batches, so a build that is killed, or whose source raises, is continued by the
        next one (all at the end when the embedder or the normalizer changed, which
        keeps the old index searchable until then).
    redact : applied to the text and metadata strings of every new or changed
        artifact before they are embedded and stored (default: credential-shaped
        strings are replaced, see :mod:`ir.secret_scan`); ``None`` stores them as
        they are. An artifact indexed under other redaction is looked at once and
        redone only if what is stored would change, whether it was redacted too little
        or too much; with ``None``, what is indexed stays as it is, except an artifact
        that a stopped build left unfinished. While anything in the index is stored with
        ``None``, the corpus is its owner's, whatever its label. Artifact ids are never
        changed. The links of an artifact are redacted as its records are.
    edge_extractor : an optional :data:`~ir.graph.EdgeExtractor`
        (``(artifact_id, filter_fields) -> {edge_type: [target]}``) that
        populates the corpus's semantic ``links`` graph (see :mod:`ir.graph`;
        pass :func:`ir.default_edge_extractor` for the latent deps/parent
        edges). Ingest is **eager** — edges are (re)written for *every*
        in-scope artifact, a decompose-only pass with no embedding, so the
        graph never goes partially stale — while embedding stays fully
        incremental. Edges are derived state, **not** part of build identity.
        A rebuild *without* an extractor leaves existing edges untouched
        (they are only refreshed by re-running with one, redacted when the
        redaction changes, and only cleared per
        artifact by the ``full`` prune below) — so dropping ``edge_extractor``
        does not wipe a graph.

    One build of a corpus on disk runs at a time: a second one waits for the first, also
    from another process. Where the disk has no file locks they are not kept apart, and
    then the index is not taken to be that of the registered definition
    (:func:`ir.registry.awaits_build`).
    """
    store = CorpusStore.local(source.name) if store is None else store
    with _one_at_a_time(store) as is_alone:
        return _build(
            source,
            store=store,
            embedder=embedder,
            full=full,
            batch_size=batch_size,
            edge_extractor=edge_extractor,
            redact=redact,
            is_alone=is_alone,
        )


def build_registered(
    name: str,
    *,
    store: CorpusStore | None = None,
    prepare: Callable[[CorpusSource], CorpusSource] = lambda source: source,
    **options,
) -> Corpus:
    """:func:`build` the registered (or preset) corpus ``name``, from what it says now.

    What a source reads when it is made (the issues of a repository, say) is read once no
    other build of the corpus runs, so the last build to end is also the last that read:
    an older text, or a repository since closed, does not come back. (The source of a
    first build is read, and ``prepare`` called, once before that too.) ``prepare``
    changes the source before it is built; ``options`` are those of :func:`build`.
    """
    from . import registry

    in_its_folder = store is None or (
        store.index_dir is not None
        and store.index_dir.resolve() == corpus_path(name).resolve()
    )
    inspect.signature(_build).bind(None, store=store, is_alone=True, **options)
    if in_its_folder and not corpus_path(name).is_dir():
        # A first build: a source that cannot be read leaves no folder. It is read again
        # below, once whoever finds it closed sees the folder and waits.
        prepare(registry.source_for(name))
    store = CorpusStore.local(name) if store is None else store
    with _one_at_a_time(store) as is_alone:
        # (this one holds the lock that ``withdraw`` takes)
        taken_back = (lambda _name: _take_back(store)) if in_its_folder else withdraw
        source = prepare(registry.source_for(name, withdraw=taken_back))
        return _build(source, store=store, is_alone=is_alone, **options)


def withdraw(name: str) -> None:
    """Take back that the index of ``name`` is what its definition says, until it is built again.

    Its owner still searches it; whoever else its label opens it to does not
    (:func:`ir.registry.awaits_build`).
    """
    store = CorpusStore.local(name)
    with _one_at_a_time(store):
        _take_back(store)


def _take_back(store: CorpusStore) -> None:
    """:func:`withdraw`, for who holds the lock of ``store``."""
    config = store.get_config()
    if config.pop("definition", None) is not None:
        store.set_config(config)


#: What is locked in the folder of a corpus while it is built (``build.lock``, which stays).
_BUILD_LOCK = "build"


def has_begun(name: str) -> bool:
    """Whether a build of ``name`` has begun here, though it may have stored nothing yet."""
    from dol.atomic import DFLT_LOCK_SIDECAR

    return os.path.lexists(corpus_path(name) / (_BUILD_LOCK + DFLT_LOCK_SIDECAR))


def _one_at_a_time(store: CorpusStore):
    """A context in which no other build writes to ``store``; gives whether that is sure."""
    if store.index_dir is None:
        return contextlib.nullcontext(True)
    from dol import file_lock

    store.index_dir.mkdir(parents=True, exist_ok=True)
    return file_lock(store.index_dir / _BUILD_LOCK)


def _build(
    source: CorpusSource,
    *,
    store: CorpusStore,
    is_alone: bool,
    embedder: Any = None,
    full: bool = True,
    batch_size: int = DFLT_BATCH_SIZE,
    edge_extractor: Callable | None = None,
    redact: Callable[[str], str] | None = redact_secrets,
) -> Corpus:
    """:func:`build`, while no other one runs."""
    spec = embedder if embedder is not None else source.embedder
    emb, emb_id = make_embedder(spec)
    strat_id = _strategy_id(source.indexing_strategy)
    redact_id = (
        getattr(redact, "redact_id", getattr(redact, "__qualname__", "custom"))
        if redact
        else None
    )
    if redact and redact_id is None:  # ``None`` means no redaction
        redact_id = "custom"

    normalizer = normalizing_strategy(source.indexing_strategy)
    normalize = getattr(normalizer, "normalize", None)
    config = {
        "name": source.name,
        "embedder_spec": spec if isinstance(spec, str) else "custom",
        "embedder_id": emb_id,
    }
    if normalize is not None:
        # A reference reopens as itself; a callable can only be named, so a
        # reopened corpus can say why its queries are no longer folded.
        config["query_normalize"] = (
            normalize
            if isinstance(normalize, str)
            else {"id": getattr(normalizer, "normalize_id", None)}
        )

    held = store.get_config()
    # What a kept word index is signed with, if it is current.
    stamp_before = store.watch_writes()
    # A ledger entry whose records are gone (a reindex killed mid-way) is stale:
    # it must be re-embedded, not skipped because its version still matches.
    stored_ids = set(store.record_ids())
    is_marked = False
    is_redefined = (
        source.definition is not None and held.get("definition") != source.definition
    )
    # Whether, once a full build ends, the index holds what the definition says and no more.
    # From nothing, any build does that.
    was_empty = not stored_ids and not len(store.ledger)
    is_whole = is_alone and (full or not is_redefined or was_empty)

    def mark_unfinished() -> None:
        """Say in the stored config, before the first change, that a build is under way.

        A build that finds the mark follows one that was stopped, whose removed words
        may still be in the lexical index. A first build writes its whole config, so that
        what a stopped one leaves reopens with its embedder and its normalizer.
        """
        nonlocal is_marked
        if is_marked:
            return
        is_marked = True
        now = dict(held if stored_ids else config)
        used = {_redaction_kind(redact_id)}
        if stored_ids:
            used.add(held["redact"] if "redact" in held else redaction_of(store))
        # Until the end some records went through one and some through the other: a
        # reader of the source files must apply the stricter.
        now["redact"] = next((k for k in ("custom", "default") if k in used), None)
        if now.get("definition") != source.definition or redact is None:
            now.pop("definition", None)  # from here on it holds some of each
        store.set_config({**now, "unfinished": True})

    # Paths and links keep what only a key-shaped heuristic would redact (only the
    # default redaction knows which those are).
    by_key = LOCATION_REDACTORS if redact is redact_secrets else None

    def may_differ(entry, raw) -> bool:
        """Whether ``entry``, indexed under other redaction, could differ under ``redact``.

        False when it shows no trace of a redaction and nothing in it would be redacted,
        which spares most artifacts the comparison (and a synopsis strategy its LLM
        calls).
        """
        before = entry.get("redact_id")
        if _redaction_kind(before) == "custom":
            return True  # a custom redaction leaves no mark to look for
        # A token cut across a chunk edge matches no single stored chunk, so the whole
        # text is looked at too.
        if isinstance(raw, (str, Mapping)) and redact_values(
            raw, redact, by_key=by_key
        ) != redact_values(raw, str):
            return True
        stored = [
            (meta.get("text", ""), meta.get("metadata", {}))
            for meta in map(store.meta.__getitem__, entry.get("record_ids", []))
        ]
        # The mark itself may be cut in two by a chunk edge, so the texts are joined too.
        shown = json.dumps(stored, default=str) + "".join(text for text, _ in stored)
        return (before and REDACTED_MARK in shown.lower()) or redact_values(
            stored, redact, by_key=by_key
        ) != stored

    def says_the_same(entry, artifact_id, raw) -> bool:
        """Whether the records of ``entry`` hold what ``source`` gives now.

        The change signal does not tell: the same words under the same name can be of
        another file, have been indexed with metadata that the definition no longer keeps,
        or come with a field that is indexed and that the signal does not cover.
        """
        # (without the synopsis, which would be written again to be compared)
        strategy = getattr(
            source.indexing_strategy, "strategy", source.indexing_strategy
        )
        extra = source.metadata_of(artifact_id, raw) if source.metadata_of else {}
        if redact and isinstance(raw, (str, Mapping)):
            raw = redact_values(raw, redact, by_key=by_key)
        plan = strategy.decompose(artifact_id, raw, extra)
        fields = dict(plan.filter_fields)
        if redact:
            fields = redact_values(fields, redact, by_key=by_key)
        given = _by_kind(surfaces_to_store(plan, fields))
        metas = [store.meta[rid] for rid in entry.get("record_ids", [])]
        stored = _by_kind(
            (m["surface_kind"], m["surface_index"], m["text"], m["metadata"])
            for m in metas
        )
        synopses = [
            metadata
            for kind in stored.keys() - given.keys()
            for _text, metadata in stored[kind]
        ]
        return all(stored.get(kind) == given[kind] for kind in given) and all(
            {k: v for k, v in m.items() if k not in ("synthesizer_id", WRITTEN_OF)}
            == _as_stored(fields)
            for m in synopses
        )

    def synopsis_written(entry, version) -> Callable[[str], str]:
        """``{digest of a text: the synopsis of it that entry holds, or ""}``, as a function.

        For a registered corpus, whose policy may move its window: what was written then is
        neither paid for again nor dropped.
        """
        strategy, entry = source.indexing_strategy, entry or {}
        # One of an earlier ``ir`` does not say what it was written of: it is of the same
        # text when nothing was redefined since, but for the gate.
        is_same = (
            not is_redefined
            and entry.get("version") == version
            and entry.get("redact_id") == redact_id
            and _same_but_for_gate(entry.get("strategy_id"), strat_id)
        )

        def written(digest: str) -> str:
            for rid in entry.get("record_ids", []):
                try:
                    meta = store.meta[rid]
                    said, kind, text = (
                        meta["metadata"],
                        meta["surface_kind"],
                        meta["text"],
                    )
                except _TORN_RECORD_ERRORS:
                    continue
                by = said.get("synthesizer_id")
                if (kind, by) != (strategy.synopsis_kind, strategy.synthesizer_id):
                    continue
                if said.get(WRITTEN_OF, digest if is_same else None) == digest:
                    return text
            return ""

        return written

    def stored_paths(entry) -> list[str]:
        """The ``path`` in the metadata of each record of ``entry`` that has one."""
        paths = []
        for rid in entry.get("record_ids", []):
            try:
                path = store.meta[rid].get("metadata", {}).get("path")
            except _TORN_RECORD_ERRORS:
                continue
            if isinstance(path, str):
                paths.append(path)
        return paths

    def has_moved(entry, artifact_id, raw) -> bool:
        """Whether ``entry`` was stored with another path than its file has now.

        The change signal does not tell: a folder can be renamed. (A registered corpus is
        redefined by that, so :func:`says_the_same` sees it.)
        """
        if source.definition is not None or not hasattr(source.scope, "held_paths"):
            return False
        if source.metadata_of is None or entry.get("redact_id") != redact_id:
            return False
        path = source.metadata_of(artifact_id, raw).get("path")
        if not isinstance(path, str):
            return False
        now = redact_values({"path": path}, redact or str, by_key=by_key).values()
        first = {"record_ids": entry.get("record_ids", [])[:1]}  # (they share it)
        return any(stored not in now for stored in stored_paths(first))

    def surfaces_to_store(plan, fields) -> list[tuple[str, int, str, dict]]:
        """``(kind, index, text, metadata)`` of each surface, redacted, as stored."""
        out = []
        for i, surface in enumerate(plan.surfaces):
            text, extra = surface.text, dict(surface.metadata)
            if redact:
                text = redact(text)
                extra = redact_values(extra, redact, by_key=by_key)
            out.append((surface.kind, i, text, {**fields, **extra}))
        return out

    def is_stored(entry, surfaces) -> bool:
        """Whether the records of ``entry`` hold exactly ``surfaces``."""
        try:
            metas = [store.meta[rid] for rid in entry.get("record_ids", [])]
            stored = [
                (m["surface_kind"], m["surface_index"], m["text"], m["metadata"])
                for m in metas
            ]
        except _TORN_RECORD_ERRORS:  # (one that is damaged is written again)
            return False
        return _as_stored(stored) == _as_stored(surfaces)

    #: Why a surface is missing, and how often and when it was tried, by artifact id.
    incomplete: dict[str, str] = {}
    tried: dict[str, dict[str, float]] = {}

    def as_ledgered(entry, artifact_id) -> dict:
        """``entry`` with ``incomplete`` when the artifact is to be tried again."""
        entry = {k: v for k, v in entry.items() if k != "incomplete"}
        mark = tried.get(artifact_id)
        return {**entry, "incomplete": mark} if mark else entry

    rewritten: set[str] = set()  # ids of records that were there, now gone or replaced

    def write(changes: dict[str, tuple]) -> None:
        """Embed the surfaces of ``changes`` and replace each artifact's records.

        One artifact at a time: its new records, then the old ones that are not
        reused, then its ledger entry. Until then it is ledgered as unfinished, under
        every id it may hold, so a build killed in between redoes that artifact, loses
        no record, and continues after it.
        """
        texts = [text for *_, rows, _ in changes.values() for _k, _i, text, _m in rows]
        vectors = _embed_batched(emb, texts, "document", batch_size)
        if len(vectors) != len(texts):
            raise ValueError(
                f"the embedder gave {len(vectors)} vectors for {len(texts)} texts"
            )
        vectors = iter(vectors)
        if changes:
            mark_unfinished()
        for artifact_id, (key, version, prev, surfaces, edges) in changes.items():
            record_ids = [Record.make_id(artifact_id, k, i) for k, i, *_ in surfaces]
            before = (prev or {}).get("record_ids", [])
            store.set_ledger_entry(
                key,
                {
                    **(prev or {"artifact_id": artifact_id}),
                    "version": None,
                    "strategy_id": None,
                    # (``None`` while it may hold the vectors of two)
                    "embedder_id": emb_id
                    if (prev or {}).get("embedder_id", emb_id) == emb_id
                    else None,
                    # (what it was stored with, or is about to be: the less redacted)
                    "redact_id": redact_id and (prev or {}).get("redact_id", redact_id),
                    "record_ids": list(dict.fromkeys([*before, *record_ids])),
                },
            )
            if edges is not None:
                store.set_links(artifact_id, edges)
            for rid, (kind, i, text, metadata) in zip(
                record_ids, surfaces, strict=True
            ):
                store.put_record(
                    Record(
                        id=rid,
                        artifact_id=artifact_id,
                        surface_kind=kind,
                        surface_index=i,
                        text=text,
                        vector=next(vectors),
                        metadata=metadata,
                    )
                )
            for rid in set(before) - set(record_ids):
                store.delete_record(rid)
            rewritten.update(before)
            entry = {
                "artifact_id": artifact_id,
                "version": version,
                "embedder_id": emb_id,
                "strategy_id": strat_id,
                "record_ids": record_ids,
                "redact_id": redact_id,
            }
            store.set_ledger_entry(key, as_ledgered(entry, artifact_id))

    seen: set[str] = set()
    changed: dict[str, tuple] = {}  # read, not written yet
    scrub = False  # whether an artifact was indexed under other redaction
    # Changes are written as they come, so that a large source is not held in memory and
    # a killed build keeps what it did. Not when the embedder or the normalizer changes:
    # records of both kinds side by side would break searches until the build ends.
    as_they_come = not stored_ids or all(
        held.get(k) == config.get(k) for k in ("embedder_id", "query_normalize")
    )
    n_waiting = 0  # surfaces in ``changed``

    for artifact_id, raw in source.items():
        seen.add(artifact_id)
        version = source.change_signal(artifact_id, raw)
        key = ledger_key(artifact_id)
        prev = store.get_ledger_entry(key)
        unchanged = (
            prev
            and prev.get("version") == version
            and prev.get("embedder_id") == emb_id
            and prev.get("strategy_id") == strat_id
            and all(rid in stored_ids for rid in prev.get("record_ids", []))
        )
        if unchanged and is_redefined:
            if redact or prev.get("redact_id", DEFAULT_REDACT_ID) is None:
                unchanged = says_the_same(prev, artifact_id, raw)
            else:  # it stays redacted, so it cannot be compared
                is_whole = False
        elif unchanged:
            # (a strategy may store a path of its own, so what it gives now decides)
            unchanged = not has_moved(prev, artifact_id, raw) or says_the_same(
                prev, artifact_id, raw
            )
        # Indexed under other redaction (or none): look once, redo only if needed.
        # Whatever was indexed before may sit in a derived lexical index, so that is
        # dropped once, whether or not this artifact changed.
        if redact and prev and prev.get("redact_id") != redact_id:
            scrub = True
            mark_unfinished()
        if redact and (prev or {}).get("redact_id") != redact_id:
            # Without an extractor they are not written again. (A build of an older ir
            # that was stopped can have left some for an artifact it did not index.)
            links = store.get_links(artifact_id)
            cleaned = {kind: redact_values(to, redact) for kind, to in links.items()}
            if cleaned != links:
                store.set_links(artifact_id, cleaned)
        compare = False  # whether what is stored must be compared with a new plan
        if unchanged and redact and prev.get("redact_id") != redact_id:
            compare = may_differ(prev, raw)
            if not compare:
                store.set_ledger_entry(key, {**prev, "redact_id": redact_id})
        # A surface was missing: look whether it can be had now. (What stays redacted while
        # this build does not redact cannot be compared, so it waits.)
        last_try = prev.get("incomplete") if unchanged else None
        if last_try and not compare:
            if not redact and prev.get("redact_id") is not None:
                incomplete[artifact_id] = "waits for a build that redacts"
            elif _is_due(last_try):
                compare = True
            else:
                incomplete[artifact_id] = (
                    f"failed {last_try['tries']} times, the last one less than a day ago"
                )
        # Unchanged + no edges to refresh → nothing to do for this artifact.
        if unchanged and not compare and edge_extractor is None:
            continue
        meta_extra = source.metadata_of(artifact_id, raw) if source.metadata_of else {}
        # Redact the whole text first: cut into chunks, a key or a token would be
        # split and no chunk would hold enough of it to be recognised.
        # A source's raw is a string or a mapping of strings (text, readme, ...).
        if redact and isinstance(raw, (str, Mapping)):
            raw = redact_values(raw, redact, by_key=by_key)
        if unchanged and not compare:
            # For its fields only, which a synopsis has no part in.
            strategy, known = without_synopsis(source.indexing_strategy), {}
        else:
            strategy = source.indexing_strategy
            has_policy = source.definition is not None and strategy is not (
                without_synopsis(strategy)
            )
            known = {"written": synopsis_written(prev, version)} if has_policy else {}
        plan = strategy.decompose(artifact_id, raw, meta_extra, **known)
        if plan.incomplete:
            incomplete[artifact_id] = plan.incomplete
            tries = last_try["tries"] + 1 if last_try else 1
            tried[artifact_id] = {"tries": tries, "at": time.time()}
        # Once, before both the records and the edge extractor see them.
        fields = plan.filter_fields
        if redact:
            fields = redact_values(dict(fields), redact, by_key=by_key)
        surfaces = surfaces_to_store(plan, fields) if compare or not unchanged else []
        if compare:
            if is_stored(prev, surfaces):
                entry = as_ledgered({**prev, "redact_id": redact_id}, artifact_id)
                if entry != prev:
                    store.set_ledger_entry(key, entry)
            else:
                unchanged = False
        if not unchanged:
            edges = edge_extractor(artifact_id, fields) if edge_extractor else None
            changed[artifact_id] = (key, version, prev, surfaces, edges)
            n_waiting += len(surfaces)
        elif edge_extractor is not None:
            # With ``redact=None`` its records stay as they were redacted, and so must
            # what is linked. A custom redaction is not known here: those links stay.
            before = (
                None
                if redact
                else _redaction_kind(prev.get("redact_id", DEFAULT_REDACT_ID))
            )
            if before == "default":
                fields = redact_values(
                    dict(fields), redact_secrets, by_key=LOCATION_REDACTORS
                )
            if before != "custom":
                store.set_links(artifact_id, edge_extractor(artifact_id, fields))
        if as_they_come and n_waiting >= batch_size * _BATCHES_PER_WRITE:
            write(changed)
            changed, n_waiting = {}, 0

    unlisted_root = getattr(source.scope, "unlisted_root", None)
    if unlisted_root and full and stored_ids:
        raise RuntimeError(
            f"the folder cannot be read, so nothing is removed from the index: "
            f"{unlisted_root}"
        )

    write(changed)

    if scrub or held.get("unfinished"):
        # A persisted lexical index may still hold text from before the redaction, or
        # words that a stopped build removed. It is derived, and the next lexical="fts5"
        # search rebuilds it.
        drop_lexical_index(store.index_dir)
        word_index.drop(store.index_dir, is_alone=is_alone)

    # A scope may name what it could not read this time (a document that failed to
    # extract, a file that is not UTF-8), by artifact id or by path.
    held_ids = set(getattr(source.scope, "held", ()))
    held_paths = getattr(source.scope, "held_paths", None)
    lost_links = dict(getattr(source.scope, "lost_links", {}))
    root = getattr(source.scope, "root", None)
    root = Path(root) if isinstance(root, (str, os.PathLike)) else None
    skipped = dict(getattr(source.scope, "failures", {}))

    def held_as(entry) -> str | None:
        """The path (or id) of the file of ``entry``, which this build did not see, if it is
        one that could not be read; else ``None``.

        Its records stay until the file is read again or gone. Not those of another
        embedder: the vectors of two cannot be searched together.
        """
        if entry.get("embedder_id") != emb_id:
            return None
        if held_paths is None and not held_ids:
            return None
        artifact_id = entry.get("artifact_id")
        if held_paths is None:
            return artifact_id if artifact_id in held_ids else None
        if stored_ids.isdisjoint(entry.get("record_ids", [])):
            return None  # nothing of it was written
        paths = stored_paths(entry)
        if not paths and artifact_id in held_ids:
            return artifact_id
        for path in paths:
            if path in held_paths:
                return path
        # A path may be stored redacted (looked for as this build would store it), and then
        # two files can have the same: there the id, which is the name of the file unless
        # it is written in it, must be that of a skipped one.
        path = str(root / artifact_id) if root else None
        if path is None or path not in held_paths:
            return None
        if not paths:  # none was stored
            return path
        if not redact:
            return None
        as_stored = redact_values({"path": path}, redact, by_key=by_key).values()
        return path if any(p in as_stored for p in paths) else None

    if full:
        kept: set[Path] = set()  # what is held, and the folders it is in
        closed_by: set[str] = (
            set()
        )  # what keeps the index from being that of the definition
        for key, entry in store.ledger_items():
            if entry.get("artifact_id") in seen:
                continue
            path = held_as(entry)
            if path is not None:
                kept.update((Path(path), *Path(path).parents))
                # What was let in by an earlier definition, or by another redaction,
                # cannot be compared with the file.
                if is_redefined or (redact and entry.get("redact_id") != redact_id):
                    is_whole = False
                    shown = redact_values({"path": path}, redact or str, by_key=by_key)
                    closed_by.update(shown.values())
            else:
                mark_unfinished()
                for rid in entry.get("record_ids", []):
                    store.delete_record(rid)
                rewritten.update(entry.get("record_ids", []))
                store.delete_links(entry.get("artifact_id", ""))
                store.delete_ledger_entry(key)
        for name, reason in lost_links.items() if root else ():
            if root / name in kept:
                skipped[name] = reason
        if source.definition and closed_by:
            config["closed_by"] = {
                "definition": source.definition,
                "files": sorted(closed_by)[:MAX_NAMED],
                "n_files": len(closed_by),
            }
    if full and is_redefined:
        # Records that no ledger entry names: two builds of an older ir at once left them.
        named = {
            rid for _k, e in store.ledger_items() for rid in e.get("record_ids", [])
        }
        for rid in set(store.record_ids()) - named:
            mark_unfinished()
            store.delete_record(rid)
            rewritten.add(rid)
    apply_lexical_changes(
        store.index_dir, rewritten, text_of=lambda rid: store.meta[rid]["text"]
    )
    if keeps_word_index(store):
        _refresh_word_index_after_build(
            store, is_alone=is_alone, changed=rewritten, since=stamp_before
        )

    # What a reader of the source files must apply to show what the index may.
    config["redact"] = redaction_of(store) if len(store.ledger) else "default"
    # What the index holds, and nothing else (see registry.awaits_build).
    # Text stored as it is, on the word of whoever called this build, is not that: an
    # entry of the registry always reads as redacted.
    is_redacted = all(
        entry.get("redact_id") is not None for _k, entry in store.ledger_items()
    )
    if source.definition and is_whole and is_redacted:
        config["definition"] = source.definition
    store.set_config(config)
    query_normalize = _resolve_query_normalize(normalize, name=source.name)
    left_out = tuple(getattr(source.scope, "left_out", ()))
    return Corpus(
        source.name,
        store,
        emb,
        emb_id,
        query_normalize,
        skipped,
        left_out=left_out,
        incomplete=incomplete,
    )


def _resolve_query_normalize(normalize, *, name: str):
    """A ``str -> str`` from a stored or given normalizer, or ``None`` (with a warning).

    *normalize* is a callable, a ``"module:attr"`` reference, the
    ``{"id": ...}`` stub :func:`build` stores for a callable, or ``None``.
    """
    if normalize is None or callable(normalize):
        return normalize
    import warnings

    if isinstance(normalize, str):
        from .sources import resolve_fetcher

        try:
            return resolve_fetcher(normalize)
        except Exception as error:  # a renamed module must not make it unopenable
            warnings.warn(
                f"corpus {name!r}: its query normalizer {normalize!r} cannot be "
                f"imported ({error}), so its queries are not folded.",
                stacklevel=3,
            )
            return None
    warnings.warn(
        f"corpus {name!r} folded its indexed text with a callable normalizer "
        f"({(normalize or {}).get('id') or 'unnamed'}) that cannot be reopened, so "
        "its queries are not folded. Give the strategy normalize= as a "
        "'module:attr' reference, or pass query_normalize= to open_corpus.",
        stacklevel=3,
    )
    return None


def open_corpus(
    name: str, *, embedder: Any = None, query_normalize: Any = None
) -> Corpus:
    """Reopen a previously built corpus by name.

    The embedding model is **lazily** resolved (see :class:`_LazyEmbedder`): the
    returned corpus knows its ``embedder_id`` from stored config immediately, but
    only loads the model when a dense/hybrid query actually embeds. So ``ir ls``,
    ``ir info``, and lexical-only search open a corpus without the model-load
    cost. Pass ``embedder=`` to override the stored spec.

    Without an override the corpus is **pinned to the embedder it was built
    with** (its stored ``embedder_id``), not re-resolved from the spec: a spec
    like ``"default"`` means different models on machines with and without
    ``sentence-transformers``, which would make the query vectors incompatible
    with the index.

    The query normalizer the corpus was built with (see :class:`Corpus`) is
    reopened from its stored ``"module:attr"`` reference; pass
    ``query_normalize=`` (a callable or a reference) to override it.
    """
    store = CorpusStore.local(name)
    cfg = store.get_config()
    normalize = _resolve_query_normalize(
        query_normalize if query_normalize is not None else cfg.get("query_normalize"),
        name=name,
    )
    spec = embedder if embedder is not None else cfg.get("embedder_spec", "default")
    emb_id = cfg.get("embedder_id") or ""
    pinned_id = "" if embedder is not None else emb_id
    return Corpus(
        name, store, _LazyEmbedder(spec, pinned_id=pinned_id), emb_id, normalize
    )


#: Records :func:`open_corpus_reused` keeps open in total, least recently used
#: going first (the one just asked for always stays). A kept corpus holds its
#: texts, vectors and lexical indexes in memory; ``0`` disables reuse.
REUSE_MAX_RECORDS = 250_000

#: ``(directory, name) -> (token, corpus, number of records)``
_reused: "OrderedDict[tuple[str, str], tuple[tuple, Corpus, int]]" = OrderedDict()
_reused_lock = threading.Lock()


def _reuse_token(store: CorpusStore) -> tuple | None:
    """What changes when the stored corpus does (``None``: it could not be seen).

    The write stamp, the config, and the records directory's modification time for
    a writer that does not stamp (an older ``ir``).
    """
    stamp = store.write_stamp()
    if stamp is None:
        return None
    try:
        modified = (store.index_dir / "meta").stat().st_mtime_ns
    except OSError:
        return None
    config = json.dumps(store.get_config(), sort_keys=True, default=str)
    return stamp, modified, config


def _size_to_reuse(corpus: Corpus) -> int:
    """About how many records ``corpus`` holds: from its kept word index when it has one.

    Counting a few hundred thousand files takes seconds, in every process that searches.
    """
    known = None
    if keeps_word_index(corpus.store):
        known = word_index.size(corpus.store.index_dir)
    return len(corpus) if known is None else known


def open_corpus_reused(name: str) -> Corpus:
    """:func:`open_corpus`, but the same object while the stored corpus is unchanged.

    A :class:`Corpus` keeps its vectors and lexical index once a query has built
    them, so asking by name many times in one process pays for them once. The
    object is replaced when records are written (by any process) or the corpus
    config changes. For read-only use: ``discover``, ``search`` and ``find`` by
    name use it.
    """
    corpus = open_corpus(name)
    key = (str(corpus.store.index_dir), name)
    token = _reuse_token(corpus.store) if REUSE_MAX_RECORDS > 0 else None
    with _reused_lock:
        kept = _reused.get(key)
        if token is not None and kept is not None and kept[0] == token:
            _reused.move_to_end(key)
            return kept[1]
        _reused.pop(key, None)
    if token is None:
        return corpus
    # Opened again, after the token: a build finishing in between must not leave an
    # old config cached under the new token.
    corpus = open_corpus(name)
    size = _size_to_reuse(corpus)
    with _reused_lock:
        _reused[key] = (token, corpus, size)
        while len(_reused) > 1 and sum(e[2] for e in _reused.values()) > (
            REUSE_MAX_RECORDS
        ):
            _reused.popitem(last=False)
    return corpus
