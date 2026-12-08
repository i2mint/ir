"""Embedder resolution for ``ir`` — a decent local default, a light fallback.

``ir`` favors a *decent local* embedding so retrieval works offline and tests
need no API keys, while keeping a *light* (numpy-only) option for when semantic
power is not what's under test.

- ``"default"`` / ``"local"`` / ``"minilm"`` → ``all-MiniLM-L6-v2`` (384-dim)
  via :func:`ef.embedder_adapters.sentence_transformers_embedder`
  (``normalize=True``), wrapped in :class:`ef.CachedEmbedder` over a ``dol``
  cache under ``~/.cache/ir/embeddings/<model>``. If ``sentence-transformers``
  is unavailable, it degrades to the hashing embedder with a warning.
- ``"light"`` / ``"hashing"`` → :class:`ef.HashingEmbedder` (numpy only).
- any other string → treated as a sentence-transformers model name.
- a callable / existing ``Embedder`` → passed through ``ef.as_embedder``.

:func:`make_embedder` returns ``(embedder, embedder_id)``; the id pins the
model in the corpus ledger so a model change triggers a re-embed (the SSOT
discipline that keeps the index from silently drifting).

Importing this module sets ``USE_TF=0`` so ``sentence-transformers`` (via
``transformers``) does not import TensorFlow, which crashes on this stack's
numpy ABI. Import ``ir`` before anything that imports ``transformers``.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Callable
from functools import lru_cache
from typing import Any

# Force-disable TensorFlow in transformers (it crashes on this stack's numpy
# ABI). Assignment (not setdefault) so a stray ``USE_TF=1`` in the shell can't
# re-enable it. Must precede any transformers import; ``ir`` never uses TF.
os.environ["USE_TF"] = "0"

DEFAULT_MODEL = "all-MiniLM-L6-v2"

_LIGHT = {"light", "hashing", "hash"}
_LOCAL = {"default", "local", "minilm", "st", "sentence-transformers"}


class EmbedderError(ValueError):
    """A corpus cannot be queried with the embedder at hand.

    Subclasses :class:`ValueError` (the type earlier versions raised) so existing
    ``except ValueError`` callers keep working. The message is always actionable:
    it says what is wrong and the command that fixes it.
    """


class EmbedderMismatch(EmbedderError):
    """The query embedding's dimension differs from the index's."""


class EmbedderUnavailable(EmbedderError):
    """The embedder a corpus was built with cannot be loaded here."""


_HASHING_ID_PREFIX = "hashing__dim"
_ST_ID_PREFIX = "st__"
DFLT_HASHING_DIM = 512
#: Local models kept loaded in a process; loading one takes seconds.
MODEL_CACHE_MAXSIZE = 4


def _hashing(dim: int = DFLT_HASHING_DIM):
    import ef

    return ef.HashingEmbedder(dim=dim), f"{_HASHING_ID_PREFIX}{dim}"


@lru_cache(maxsize=MODEL_CACHE_MAXSIZE)
def _sentence_transformers(model_name: str):
    """Load a local model, once per process (a failed load is not remembered)."""
    from ef import embedder_adapters

    emb = embedder_adapters.sentence_transformers_embedder(model_name, normalize=True)
    return emb, f"st__{model_name}"


def _with_cache(emb, model_id: str):
    """Wrap *emb* in a disk-cached embedder keyed under this model's cache dir."""
    import ef

    from .config import embeddings_cache_dir
    from .store import _ndarray_store

    store = _ndarray_store(embeddings_cache_dir(model_id))
    return ef.CachedEmbedder(emb, store)


def make_embedder(
    spec: Any = "default", *, cache: bool = True, strict: bool = False
) -> tuple[Callable, str]:
    """Resolve *spec* to ``(embedder, embedder_id)``.

    ``embedder`` is a batch callable ``Iterable[str] -> ndarray(n, dim)`` that
    also accepts ``input_type=`` (``"query"`` / ``"document"``).

    With ``strict=True`` a local model that cannot be loaded raises
    :class:`EmbedderUnavailable` instead of degrading to the hashing embedder
    (used when reopening a corpus, whose vectors only match its own model).
    """
    import ef

    if callable(spec) and not isinstance(spec, str):
        return ef.as_embedder(spec), getattr(spec, "_ir_id", "custom")

    key = (spec or "default").strip().lower()

    if key in _LIGHT:
        return _hashing()

    if key in _LOCAL:
        model_name = DEFAULT_MODEL
    else:
        model_name = spec  # any other string is a model name

    try:
        emb, model_id = _sentence_transformers(model_name)
    except Exception as e:  # ImportError or model-load failure
        if strict:
            raise EmbedderUnavailable(
                f"Embedder {model_name!r} cannot be loaded ({e}). Install it "
                f"(`uv pip install sentence-transformers`), or re-embed the corpus "
                f"with an embedder available here (`ir build <corpus>`), or "
                f"query without embeddings (`--mode lexical`)."
            ) from e
        warnings.warn(
            f"Local embedder {model_name!r} unavailable ({e}); "
            f"falling back to the light hashing embedder. "
            f"Install with `pip install sentence-transformers` for semantic search.",
            stacklevel=2,
        )
        return _hashing()

    if cache:
        emb = _with_cache(emb, model_id)
    return emb, model_id


def make_embedder_for_id(embedder_id: str, *, cache: bool = True):
    """Re-create the embedder a corpus was built with, from its stored id.

    The ids :func:`make_embedder` emits are invertible: ``hashing__dim<N>`` and
    ``st__<model>``. Returns ``None`` for an id that is not one of those forms (e.g.
    ``"custom"``, or empty), so the caller falls back to the stored spec. Never
    degrades silently: an unavailable model raises :class:`EmbedderUnavailable`, and
    an id of one of those forms that does not parse raises :class:`EmbedderError`
    (falling back to the spec there is the drift this exists to prevent).
    This is what pins a corpus to its own embedder, so the *machine* querying it
    (with or without ``sentence-transformers``) cannot change the vector space.
    """
    if embedder_id.startswith(_HASHING_ID_PREFIX):
        dim = embedder_id[len(_HASHING_ID_PREFIX) :]
        if not dim.isdigit() or int(dim) <= 0:
            raise EmbedderError(
                f"Corpus embedder id {embedder_id!r} is malformed: expected "
                f"{_HASHING_ID_PREFIX}<positive int>. The index metadata may be corrupt."
            )
        return _hashing(int(dim))
    if embedder_id.startswith(_ST_ID_PREFIX):
        return make_embedder(
            embedder_id[len(_ST_ID_PREFIX) :], cache=cache, strict=True
        )
    return None
