"""Defining a corpus source — an abstract strategy plus parameters.

A :class:`CorpusSource` says *what* a corpus is and *how to keep it current*,
independent of how it is indexed or stored:

- ``scope``            — a ``Mapping[id -> raw]`` enumerating the corpus (a dict,
  a ``dol`` file store, or any mapping). This is the "what is in the corpus" slot.
- ``change_signal``    — ``(id, raw) -> version_str``; default is the content
  hash. This is the "what counts as stale" slot, driving incremental reindex.
- ``indexing_strategy``— how a raw item becomes filter fields + surfaces.
- ``embedder``         — embedder spec (default: the decent local model).
- ``metadata_of``      — optional ``(id, raw) -> dict`` of extra filter metadata.

Smart-default constructors cover the common ways to define a source:
:meth:`from_mapping`, :meth:`from_files`, :meth:`from_md_reports`,
:meth:`from_skills`, :meth:`from_packages`, :meth:`from_records`,
:meth:`from_mcp_tools`, :meth:`from_github_issues`.
"""

from __future__ import annotations

import configparser
import fnmatch
import hashlib
import json
import os
import re
import sys
import warnings
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import cache_dir, excluded_patterns
from .strategy import (
    DFLT_CHUNK_MAX_TOKENS,
    Chunked,
    ClaudeTurn,
    IndexingStrategy,
    Package,
    Skill,
    WholeText,
)

ALLCAPS_MD = re.compile(r"^[A-Z0-9_ ]+\.md$")

#: Directory names never descended into when walking a docs tree for reports.
#: Vendored / build / hidden noise — kept as an SSOT so ingestion and any
#: coverage diagnostic exclude exactly the same set (see :func:`_md_in`).
DFLT_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "site-packages",
        ".tox",
        "build",
        "dist",
        ".ipynb_checkpoints",
        ".obsidian",
    }
)

#: Default look-back window (days) for :meth:`CorpusSource.from_claude_sessions`.
DFLT_SESSIONS_SINCE_DAYS = 90


#: A skill re-scan finding less than this share of the cached index is incomplete.
MIN_SCAN_FRACTION = 0.5


def content_hash_signal(artifact_id: str, raw: Any) -> str:
    """Default change signal: a content hash of the raw payload."""
    import ef

    return ef.content_hash(raw)


def _priv_skill_records(filter: Any, *, refresh: bool) -> list:
    """Skill records from ``priv``: a fresh scan, unless it looks incomplete.

    The scan writes ``ir``'s own cache file, never ``priv``'s. A job with a thin
    environment (no projects folder) finds only part of the skills without raising,
    and a build prunes what is missing, so a scan that fails or finds under
    :data:`MIN_SCAN_FRACTION` of ``priv``'s cached index is not used.
    """
    from priv.skills_index import skills_index

    if not refresh:
        return skills_index(filter=filter, egress="raw")
    try:
        scanned = skills_index(
            filter=filter,
            egress="raw",
            refresh=True,
            cache_path=cache_dir() / "skills_scan.json",
        )
        problem = None
    except (OSError, ValueError) as error:
        scanned, problem = [], f"the scan failed ({error})"
    # Reading a priv cache that does not exist would build and write it from this
    # environment; after a good scan there is then nothing to compare with.
    priv_cache = getattr(
        sys.modules.get("priv.skills_index"), "DFLT_SKILLS_CACHE", None
    )
    if problem is None and priv_cache is not None and not Path(priv_cache).is_file():
        return scanned
    cached = skills_index(filter=filter, egress="raw")
    if problem is None:
        if len(scanned) >= MIN_SCAN_FRACTION * len(cached):
            return scanned
        problem = f"the scan found {len(scanned)} skills, the cache has {len(cached)}"
    warnings.warn(
        f"Using priv's cached skills index: {problem}. It may miss new skills and "
        "changed descriptions. If the skills really were removed, run "
        "`priv skills-index -r`.",
        stacklevel=3,
    )
    return cached


def _canonical(value: Any) -> Any:
    """``value`` with sets as sorted lists (recursively), so its hash is stable.

    A ``set`` stringifies in an order that varies with hash randomisation, so a record
    with set-valued metadata would look changed on every fresh-process build.
    """
    if isinstance(value, (set, frozenset)):
        return sorted((_canonical(v) for v in value), key=repr)
    if isinstance(value, Mapping):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def _json_default(value: Any) -> Any:
    """``json.dumps`` fallback: sets become sorted lists, anything else its ``str``.

    Called only for values JSON cannot serialise, so a record without sets hashes
    exactly as with ``default=str`` and nothing unhashed is ever walked.
    """
    if isinstance(value, (set, frozenset)):
        return _canonical(value)
    return str(value)


def records_change_signal(
    *,
    text_key: str = "text",
    metadata_keys: Iterable[str] = (),
    read_keys: Iterable[str] = (),
) -> Callable[[str, Any], str]:
    """Change signal for record dicts: covers the text **and** the stored metadata.

    ``ef.content_hash`` of a record with a ``text`` field hashes the text only, so a
    record whose filter metadata changed upstream (same text) would never be
    rebuilt and stay filterable under the old value. With the default
    ``text_key`` this adds ``metadata_keys`` through ``ef``'s ``content_keys`` (and
    is identical to the old signal when there are none). With another
    ``text_key`` the whole record is hashed, so no field a strategy may read goes
    stale. ``read_keys`` (a strategy's ``reads``, e.g. :class:`~ir.Fields`) join
    the hash as well.

    >>> sig = records_change_signal(metadata_keys=["pages"])
    >>> a = sig("x", {"text": "t", "pages": "p.1"})
    >>> a == sig("x", {"text": "t", "pages": "p.1", "other": 1})
    True
    >>> a == sig("x", {"text": "t", "pages": "p.2"})
    False
    >>> body = records_change_signal(text_key="body")
    >>> body("x", {"body": "t", "title": "a"}) == body("x", {"body": "t", "title": "b"})
    False
    """
    import ef

    keys = tuple(dict.fromkeys((*metadata_keys, *read_keys)))

    def signal(artifact_id: str, raw: Any) -> str:
        if not isinstance(raw, Mapping):
            return ef.content_hash(raw)
        if text_key == "text":
            if (
                keys
            ):  # canonicalise only what content_keys will read, not the whole record
                raw = {**raw, **{k: _canonical(raw[k]) for k in keys if k in raw}}
                if isinstance(raw.get("metadata"), Mapping):
                    raw["metadata"] = _canonical(raw["metadata"])
            return ef.content_hash(raw, content_keys=keys)
        return ef.content_hash(json.dumps(raw, sort_keys=True, default=_json_default))

    return signal


def resolve_fetcher(fetcher: Any) -> Callable[[], list]:
    """Resolve a fetcher spec to a zero-argument callable returning records.

    A callable passes through; a **string** is an import reference —
    ``"package.module:attribute"`` (preferred) or ``"package.module.attribute"``
    — imported and returned. The string form is what makes a fetcher-backed
    corpus *persistable*: a registry entry is JSON, so a corpus whose records
    come from another package (``ir.register("mine", "records",
    fetcher="mypkg.recall:turn_records")``) can only survive a rebuild if the
    seam accepts a name rather than an object.

    >>> resolve_fetcher(lambda: [])()
    []
    >>> resolve_fetcher("ir.sources:DFLT_EXCLUDE_DIRS") is DFLT_EXCLUDE_DIRS
    True
    """
    if callable(fetcher):
        return fetcher
    if not isinstance(fetcher, str) or not fetcher.strip():
        raise TypeError(
            f"fetcher must be a callable or a 'module:attr' string, got {fetcher!r}"
        )
    import importlib

    ref = fetcher.strip()
    module_name, _, attr = ref.partition(":")
    if not attr:  # dotted form: the last segment is the attribute
        module_name, _, attr = ref.rpartition(".")
    if not module_name or not attr:
        raise ValueError(
            f"fetcher reference {fetcher!r} is not of the form 'module:attr'."
        )
    try:
        module = importlib.import_module(module_name)
    except ImportError as e:
        raise ImportError(
            f"fetcher reference {fetcher!r}: cannot import {module_name!r} ({e})."
        ) from e
    try:
        return getattr(module, attr)
    except AttributeError as e:
        raise AttributeError(
            f"fetcher reference {fetcher!r}: {module_name!r} has no {attr!r}."
        ) from e


#: Names a front matter field cannot be kept under: they say where a file is, what it holds.
RESERVED_FIELDS = frozenset({"path", "filename", "local_path", "skill_path", "text"})


def check_front_matter_keys(metadata_keys: Iterable[str]) -> list[str]:
    """The names ``metadata_keys`` keep fields under; raises when one cannot be used."""
    from .front_matter import lifted_names

    if isinstance(metadata_keys, str):
        raise TypeError("metadata_keys is a sequence of keys, not a bare string")
    names = lifted_names(metadata_keys)
    if taken := RESERVED_FIELDS & set(names):
        raise ValueError(
            f"metadata_keys: {sorted(taken)} say where a file is and what it holds; "
            f"give the field another name (e.g. 'where=path')"
        )
    return names


#: Fields a tool record may carry its parameter schema under, in lookup order:
#: fastmcp's ``parameters``, the MCP wire format's ``inputSchema``, and the
#: Anthropic API's ``input_schema``.
MCP_TOOL_PARAM_KEYS = ("parameters", "inputSchema", "input_schema")


def _field(record: Any, key: str) -> Any:
    """``record[key]`` for a mapping, ``record.key`` for any other object."""
    if isinstance(record, Mapping):
        return record.get(key)
    return getattr(record, key, None)


def mcp_tool_record(tool: Any) -> dict:
    """Normalize one duck-typed tool to ``{name, description, parameters}``.

    ``tool`` is a mapping or an object (a fastmcp or ``mcp.types`` tool, say)
    with a ``name``, an optional ``description``, and an optional parameter
    schema under any of :data:`MCP_TOOL_PARAM_KEYS`. Every other field is
    dropped, so it neither reaches the index nor invalidates it.

    >>> mcp_tool_record({"name": "ping", "inputSchema": {"type": "object"}})
    {'name': 'ping', 'description': '', 'parameters': {'type': 'object'}}
    """
    name = _field(tool, "name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"tool record has no name: {tool!r}")
    parameters = next(
        (p for key in MCP_TOOL_PARAM_KEYS if (p := _field(tool, key)) is not None),
        {},
    )
    return {
        "name": name,
        "description": str(_field(tool, "description") or ""),
        "parameters": parameters,
    }


def mcp_tool_signal(artifact_id: str, raw: Any) -> str:
    """Change signal for a tool: SHA-256 over ``(name, description, parameters)``.

    The parameter schema takes part in the hash even though it is never
    embedded, so a schema change re-embeds the tool on the next build (ir_02
    §6). The schema is serialized as canonical JSON (sorted keys), so key order
    does not count as a change. ``raw`` is a tool record in any form
    :func:`mcp_tool_record` accepts.

    >>> len(mcp_tool_signal("ping", {"name": "ping"}))
    64
    """
    tool = mcp_tool_record(raw)
    canonical = json.dumps(
        [tool["name"], tool["description"], tool["parameters"]],
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _named(tool: Any, name: str) -> dict:
    """A record of *tool*'s indexed fields under *name* (any object or mapping)."""
    record = {"name": name, "description": _field(tool, "description")}
    for key in MCP_TOOL_PARAM_KEYS:
        value = _field(tool, key)
        if value is not None:
            record[key] = value
    return record


def _param_names(parameters: Any) -> list[str]:
    """The top-level argument names of a JSON-Schema ``parameters`` object."""
    props = parameters.get("properties") if isinstance(parameters, Mapping) else None
    return [str(k) for k in props] if isinstance(props, Mapping) else []


@dataclass
class CorpusSource:
    """A corpus definition: scope + change signal + strategy + embedder."""

    name: str
    scope: Mapping[str, Any]
    indexing_strategy: IndexingStrategy = field(default_factory=WholeText)
    change_signal: Callable[[str, Any], str] = content_hash_signal
    embedder: Any = "default"
    metadata_of: Callable[[str, Any], Mapping[str, Any]] | None = None
    #: Which registered definition this is (:func:`ir.registry.definition_id`), if it is one.
    #: An index built from it can be opened to others, so a source that ``dataclasses.replace``
    #: makes of it with another scope or strategy needs ``definition=None``.
    definition: str | None = None

    def items(self):
        """Iterate ``(artifact_id, raw)`` pairs over the corpus scope."""
        return self.scope.items()

    # ----- smart-default constructors ------------------------------------ #

    @classmethod
    def from_mapping(
        cls,
        mapping: Mapping[str, Any],
        *,
        name: str,
        strategy: IndexingStrategy | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """Any mapping ``{id -> raw}`` (dict, ``dol`` store) as a corpus."""
        return cls(
            name=name,
            scope=mapping,
            indexing_strategy=strategy or WholeText(),
            **kwargs,
        )

    @classmethod
    def from_records(
        cls,
        *,
        name: str,
        fetcher: Any,
        strategy: IndexingStrategy | None = None,
        metadata_keys: Iterable[str] | None = None,
        id_key: str = "id",
        text_key: str = "text",
        **kwargs,
    ) -> "CorpusSource":
        """Records produced by a **named callable** as a corpus.

        The generic, *persistable* counterpart of :meth:`from_mapping`: where
        ``from_mapping`` takes an in-process object (so a registry entry cannot
        name it), this takes a ``fetcher`` — a callable **or** a
        ``"module:attr"`` import reference (see :func:`resolve_fetcher`) — so a
        corpus owned by another package round-trips through
        ``~/.config/ir/corpora.json`` and rebuilds in a fresh process.

        Each record is a mapping; its ``id_key`` is the artifact id (falling back
        to ``<name>_<i>`` so no record is silently dropped). ``metadata_keys``
        names the record fields lifted into the strategy's **filter fields** —
        the JSON-friendly stand-in for a ``metadata_of`` callable, which no
        registry entry could carry. The default strategy chunks ``text_key``.

        >>> src = CorpusSource.from_records(
        ...     name="notes",
        ...     fetcher=lambda: [{"id": "a", "text": "hi", "project": "p"}],
        ...     metadata_keys=["project"],
        ... )
        >>> src.scope["a"]["text"], src.metadata_of("a", src.scope["a"])
        ('hi', {'project': 'p'})
        """
        records = list(resolve_fetcher(fetcher)())
        keys = tuple(metadata_keys or ())
        scope: dict[str, Any] = {}
        for i, record in enumerate(records):
            key = (record.get(id_key) if isinstance(record, Mapping) else None) or (
                f"{name}_{i}"
            )
            scope[str(key)] = record

        def metadata_of(aid, raw):
            if not keys or not isinstance(raw, Mapping):
                return {}
            return {k: raw[k] for k in keys if k in raw}

        kwargs.setdefault(
            "change_signal",
            records_change_signal(
                text_key=text_key,
                metadata_keys=keys,
                read_keys=getattr(strategy, "reads", ()),
            ),
        )
        return cls(
            name=name,
            scope=scope,
            indexing_strategy=strategy
            or Chunked(text_key=text_key, max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=metadata_of,
            **kwargs,
        )

    @classmethod
    def from_files(
        cls,
        root: str | Path,
        *,
        name: str | None = None,
        pattern: str = r".*\.md$",
        exclude: Callable[[str], bool] | None = None,
        strategy: IndexingStrategy | None = None,
        metadata_keys: Iterable[str] | None = None,
        id_key: str | None = None,
        exclude_nested_repos: bool = False,
        **kwargs,
    ) -> "CorpusSource":
        """A directory tree of text files as a corpus (lazy ``dol`` scope).

        A file that cannot be read (not UTF-8, no permission) or a sub-folder that cannot
        be listed is skipped, not fatal, and what was indexed of it before stays: see
        :class:`ir.text_files.ReadableTexts` (kept as ``source.scope``) and its
        ``failures``. When most files cannot be read, the build fails. So it does when
        ``root`` is missing or cannot be listed, unless nothing is indexed yet.

        ``exclude_nested_repos`` leaves out each folder under ``root`` that is a git
        repository or a worktree of one (``root`` itself may be one).

        ``metadata_keys`` names the fields of each file's front matter to keep as
        metadata a search can filter on: ``"tags"``, ``"description=about"`` (renamed)
        or ``"url=https://example.org/{name}"`` (a pattern); see
        :mod:`ir.front_matter`. ``id_key`` names the one that is the artifact's id
        (default, and for a file without it: its path under ``root``). Two files of one
        id are an error. With either, the files are read when the source is made, and a
        ``strategy`` such as :class:`~ir.strategy.Fields` reads by name the fields kept,
        and the whole file as ``text``.
        """
        from .text_files import ReadableTexts, TextFolder

        # Absolute, so the ``path`` stored for mode='grep' does not depend on the
        # working directory the corpus was built from.
        root = Path(root).expanduser().absolute()
        keep = re.compile(pattern)

        def predicate(k: str) -> bool:
            if not keep.search(k):
                return False
            return not (exclude and exclude(k))

        scope = ReadableTexts(
            TextFolder(root, keep=predicate, exclude_nested_repos=exclude_nested_repos),
            root=root,
        )

        if metadata_keys or id_key:
            return cls._from_front_matter(
                root,
                scope,
                name=name or root.name,
                metadata_keys=metadata_keys or (),
                id_key=id_key,
                strategy=strategy,
                **kwargs,
            )

        def metadata_of(aid, raw):
            return {"path": str(root / aid), "filename": os.path.basename(aid)}

        return cls(
            name=name or root.name,
            scope=scope,
            indexing_strategy=strategy or Chunked(max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=metadata_of,
            **kwargs,
        )

    @classmethod
    def _from_front_matter(
        cls, root, files, *, name, metadata_keys, id_key, strategy, **kwargs
    ) -> "CorpusSource":
        """:meth:`from_files` with fields of the files' front matter (``files``: which)."""
        from .front_matter import lift, split_front_matter
        from .text_files import TextRecords

        if not isinstance(metadata_keys, str):
            metadata_keys = tuple(metadata_keys)
        names = check_front_matter_keys(metadata_keys)
        scope: dict[str, dict] = {}
        where: dict[str, str] = {}
        for rel, text in sorted(files.items()):
            fields, _ = split_front_matter(text)
            named = fields.get(id_key) if id_key else None
            if isinstance(named, list):
                raise ValueError(f"the {id_key!r} of {rel} is a list, not an id")
            aid = str(rel if named in (None, "") else named)
            if aid in where:
                raise ValueError(
                    f"two files have the id {aid!r}: {where[aid]} and {rel} "
                    f"(id_key={id_key!r})"
                )
            where[aid] = rel
            scope[aid] = {
                **lift(fields, metadata_keys),
                "path": str(root / rel),
                "filename": os.path.basename(rel),
                "text": text,
            }
        kept = ("path", "filename", *names)
        kwargs.setdefault("change_signal", records_change_signal(metadata_keys=kept))
        return cls(
            name=name,
            scope=TextRecords(scope, texts=files),
            indexing_strategy=strategy or Chunked(max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=lambda aid, raw: {k: raw[k] for k in kept if k in raw},
            **kwargs,
        )

    @classmethod
    def from_documents(
        cls,
        root: str | Path,
        *,
        name: str | None = None,
        extensions: tuple[str, ...] | None = None,
        exclude: Callable[[str], bool] | None = None,
        extract: Callable[[Path], str] | None = None,
        cache: bool | str | Path = True,
        on_progress: Callable[[int, int, str], None] | None = None,
        strategy: IndexingStrategy | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """A folder of PDF and Office documents as a corpus (text extracted, cached).

        The counterpart of :meth:`from_files` for binary documents: ``extract`` (default
        the in-process converters of ``contaix``/``dn``, no OCR, no LLM) turns each file into text; the text is
        cached outside the folder by path, size and modification time, so a rebuild
        re-extracts only changed files. ``exclude`` (``relative_path -> bool``) is
        applied to folders and files before anything is opened. A file that cannot be
        read is skipped, not fatal: see :class:`ir.documents.DocumentTexts` (kept as
        ``source.scope``) and its ``failures``.
        """
        from .documents import DFLT_EXTENSIONS, DocumentTexts, default_extract

        root = Path(root).expanduser().absolute()
        scope = DocumentTexts(
            root,
            extensions=extensions or DFLT_EXTENSIONS,
            exclude=exclude,
            extract=extract or default_extract,
            cache=cache,
            on_progress=on_progress,
        )

        def metadata_of(aid, raw):
            return {"path": str(root / aid), "filename": os.path.basename(aid)}

        return cls(
            name=name or root.name,
            scope=scope,
            indexing_strategy=strategy or Chunked(max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=metadata_of,
            **kwargs,
        )

    @classmethod
    def from_md_reports(
        cls,
        *,
        name: str = "reports",
        projects_root: str | Path | None = None,
        strategy: IndexingStrategy | None = None,
        recursive: bool = True,
        exclude_dirs: Iterable[str] | None = None,
        extra_roots: Iterable[str | Path | Mapping[str, str]] | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """Markdown reports under projects' ``docs/`` and ``misc/docs/`` trees.

        Walks each ``*/*/docs`` and ``*/*/misc/docs`` folder, and those of
        pocket repos (``i/_zodals/<repo>/docs``, see :func:`iter_pocket_repos`) and
        root-level private companions (``_name/docs``, see :func:`iter_companion_repos`), **recursively**
        (``recursive=True``, default) so reports nested one or more levels deep —
        ``docs/research/…``, ``docs/decisions/…``, ``docs/adr/…`` — are indexed,
        not just files sitting directly in the folder. Pass ``recursive=False``
        for the old shallow (top-level-only) behavior.

        Excludes ALL-CAPS filenames (README/CLAUDE/MEMORY/SKILL...) and any file
        under a vendored/hidden directory (``exclude_dirs``, default
        :data:`DFLT_EXCLUDE_DIRS`; a dotted directory is always skipped). Each
        record is a project-tagged document; ids are paths relative to the
        projects root.

        Folders named in the local ``ir`` exclude file are left out.

        ``extra_roots`` adds folders outside the doc trees (a root that is missing or
        cannot be listed fails the build; see
        :func:`iter_extra_report_files`). The same filename and folder rules apply,
        plus the local ``ir`` exclude file; a file under the projects root keeps
        its relative id, any other is known by its absolute path, and its project
        is the root's folder name.

        A report that cannot be opened is skipped and what was indexed of it stays, as in
        :meth:`from_files` (bytes that are not UTF-8 are left out of its text). Not so a
        folder under the projects root that is missing or cannot be listed: its reports
        leave the index. When it is the root itself, the build fails and the index stays.
        """
        from .text_files import ReadableTexts, TextRecords

        root = Path(projects_root or _projects_root()).expanduser().absolute()
        _check_can_be_listed(root, "the projects folder")
        exclude = DFLT_EXCLUDE_DIRS if exclude_dirs is None else frozenset(exclude_dirs)
        scope: dict[str, dict] = {}
        meta: dict[str, dict] = {}
        patterns = excluded_patterns()
        found = [
            (path, None)
            for path in _iter_md_reports(
                root, recursive=recursive, exclude_dirs=exclude
            )
            if not _is_under_excluded(path, patterns, root=root)
        ]
        found += [
            (path, folder)
            for path, folder in iter_extra_report_files(
                extra_roots, recursive=recursive
            )
            if report_exclude_reason(path, folder, exclude_dirs=exclude) is None
            and not _is_under_excluded(path, patterns, root=root)
        ]
        # (once more: a disk that goes away during the walk ends it without an error)
        _check_can_be_listed(root, "the projects folder")
        taken: set[Path] = set()
        files: dict[str, tuple] = {}
        for path, extra_root in _symlinks_last(found):
            real = path.resolve()
            if real in taken:  # a root overlapping the doc trees, or another root
                continue
            taken.add(real)
            files[report_id(path, root)] = path, extra_root
        texts = ReadableTexts(_ReportTexts(files), root=root)
        for rel, text in texts.items():
            if not text.strip():
                continue
            path, extra_root = files[rel]
            scope[rel] = {"text": text}
            meta[rel] = {
                "project": _project_of(rel, root)
                if extra_root is None
                else extra_root.name,
                "path": str(path),
                "filename": path.name,
            }

        return cls(
            name=name,
            scope=TextRecords(scope, texts=texts),
            indexing_strategy=strategy or Chunked(max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=lambda aid, raw: meta.get(aid, {}),
            **kwargs,
        )

    @classmethod
    def from_skills(
        cls,
        *,
        name: str = "skills",
        filter: Any = None,
        fetcher: Callable[[], list] | str | None = None,
        strategy: IndexingStrategy | None = None,
        refresh: bool = True,
        **kwargs,
    ) -> "CorpusSource":
        """The agent-skills corpus, via ``priv.skills_index``.

        ``refresh`` (default) re-scans the ``SKILL.md`` files, so a new skill or
        a changed description is seen by this build. ``priv`` caches its index
        and rewrites it only on request. ``refresh=False`` reads that cache. A
        scan that fails or looks incomplete falls back to the cache, with a warning.

        ``fetcher`` overrides the source of skill records (each a mapping with
        ``name``/``description``/``parent``) — a callable (inject a test double
        to avoid the ``priv`` dependency) or a ``"module:attr"`` reference
        (:func:`resolve_fetcher`), which is the form a registry entry can carry.
        """
        if fetcher is not None:
            records = list(resolve_fetcher(fetcher)())
        else:
            records = _priv_skill_records(filter, refresh=refresh)
        # Preserve same-named skills from different packages (collision-safe ids).
        scope: dict[str, dict] = {}
        for r in records:
            key = r["name"]
            if key in scope:
                key = f"{r['name']}@{r.get('parent')}"
            scope[key] = r

        def metadata_of(aid, raw):
            return {
                "parent": raw.get("parent"),
                "skill_path": raw.get("skill_path"),
                "base_path": raw.get("base_path"),
            }

        return cls(
            name=name,
            scope=scope,
            indexing_strategy=strategy or Skill(),
            metadata_of=metadata_of,
            **kwargs,
        )

    @classmethod
    def from_mcp_tools(
        cls,
        tools: Any,
        *,
        name: str = "tools",
        strategy: IndexingStrategy | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """A catalogue of MCP tools as a corpus, for tool search.

        Each tool is indexed on ``name + description`` only, through the
        :class:`~ir.strategy.Skill` strategy: its parameter schema never enters
        the embedded text (ir_02 §4, "the body carries no retrieval
        responsibility"). The schema still drives invalidation, through
        :func:`mcp_tool_signal`, so a changed schema re-embeds the tool. Its
        top-level argument names ride along as the ``param_names`` metadata of
        every hit, so a caller can see what a tool takes without loading it.

        ``tools`` is an iterable of tool records, a ``{name: tool}`` mapping (the
        key names a record that has no ``name``; a record's own name wins), or
        a fetcher (a zero-argument callable or a ``"module:attr"`` reference,
        see :func:`resolve_fetcher`). A record is duck-typed (see
        :func:`mcp_tool_record`), so ``ir`` takes no MCP dependency; an adapter
        for a specific client lives with the consumer. Tool names are the
        artifact ids and must be unique: namespace them (``"server.tool"``)
        before merging several servers' catalogues.

        >>> src = CorpusSource.from_mcp_tools(
        ...     [{"name": "ping", "description": "Check the server is up"}]
        ... )
        >>> plan = src.indexing_strategy.decompose("ping", src.scope["ping"])
        >>> print(plan.surfaces[0].text)
        ping
        <BLANKLINE>
        Check the server is up
        """
        if isinstance(tools, str) or callable(tools):
            tools = resolve_fetcher(tools)()
        if isinstance(tools, Mapping):
            # The key names a tool whose record carries no name of its own.
            tools = [
                tool if _field(tool, "name") else _named(tool, key)
                for key, tool in tools.items()
            ]
        scope: dict[str, dict] = {}
        for tool in tools:
            record = mcp_tool_record(tool)
            if record["name"] in scope:
                raise ValueError(
                    f"duplicate tool name {record['name']!r}: tool names are the "
                    f"artifact ids; namespace them (e.g. 'server.tool') first."
                )
            scope[record["name"]] = record

        def metadata_of(aid, raw):
            return {"param_names": _param_names(raw.get("parameters"))}

        return cls(
            name=name,
            scope=scope,
            indexing_strategy=strategy or Skill(),
            change_signal=kwargs.pop("change_signal", mcp_tool_signal),
            metadata_of=kwargs.pop("metadata_of", metadata_of),
            **kwargs,
        )

    @classmethod
    def from_github_issues(
        cls,
        repos: str | Iterable[str],
        *,
        name: str = "issues",
        allow_private: bool = False,
        ask: Callable[..., Mapping[str, Any]] | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """The issues of GitHub repositories, with what blocks what and which is part of which.

        ``repos`` are ``owner/name``. The text is the title and the body, without the
        comments; an issue is read again when these, its labels, its state or its relations
        change. A private repository needs ``allow_private=True``. :mod:`ir.links` follows the relations. Asks GitHub with the ``gh`` command
        unless ``ask`` answers instead (see :mod:`ir.issues`).
        """
        from .issues import ISSUE_KEYS, issue_records

        return cls.from_records(
            name=name,
            fetcher=lambda: issue_records(repos, allow_private=allow_private, ask=ask),
            metadata_keys=ISSUE_KEYS,
            **kwargs,
        )

    @classmethod
    def from_claude_sessions(
        cls,
        *,
        name: str = "sessions",
        since: float | None = DFLT_SESSIONS_SINCE_DAYS,
        projects: Any = None,
        include_full: bool = False,
        include_session_title: bool = True,
        max_sessions: int | None = None,
        root: str | Path | None = None,
        fetcher: Callable[[], list] | str | None = None,
        strategy: IndexingStrategy | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """The user's Claude Code session transcripts as a corpus (turn pairs).

        Each artifact is one user→assistant turn pair; the default
        :class:`~ir.strategy.ClaudeTurn` strategy indexes the user prompt and the
        assistant's end-of-turn summary as separate surfaces (target either with
        ``surfaces={"user_prompt"}`` / ``{"assistant_summary"}``). ``include_full``
        adds the full assistant text surface (off by default — the summary is the
        signal). ``include_session_title`` (default on) also indexes one record per
        session whose surface is the session's persisted custom/AI title — a cheap
        "what was this session about" surface. Scope defaults to the last ``since``
        days (a full-history build is heavy); narrow with ``projects`` (a cwd
        substring or list) and ``max_sessions``.

        ``fetcher`` overrides the record source (each a mapping with
        ``user_prompt`` / ``assistant_summary`` / ... ) — a callable (inject a
        test double to avoid the ``priv`` dependency) or a ``"module:attr"``
        reference (:func:`resolve_fetcher`), the form a registry entry can carry,
        so another package can own the transcripts this corpus indexes. Otherwise
        records come from :func:`priv.claude_transcripts.turn_pair_records`.
        """
        if fetcher is not None:
            records = list(resolve_fetcher(fetcher)())
        else:
            from priv.claude_transcripts import turn_pair_records

            records = list(
                turn_pair_records(
                    root=root,
                    since=since,
                    projects=projects,
                    max_sessions=max_sessions,
                    include_session_title=include_session_title,
                )
            )
        # Collision-safe scope: ids are session_id:user_uuid (already unique); a
        # rare missing id falls back to enumeration so no pair is silently dropped.
        scope: dict[str, dict] = {}
        for i, r in enumerate(records):
            key = r.get("id") or f"turn_{i}"
            scope[key] = r

        return cls(
            name=name,
            scope=scope,
            indexing_strategy=strategy or ClaudeTurn(include_full=include_full),
            **kwargs,
        )

    @classmethod
    def from_packages(
        cls,
        *,
        name: str = "packages",
        manifest: str | Path | None = None,
        repos: Callable[[], Iterable] | str | None = None,
        exclude: Iterable[str] | None = None,
        readme_chars: int = 20000,
        strategy: IndexingStrategy | None = None,
        **kwargs,
    ) -> "CorpusSource":
        """The local repos: the ``.pth`` manifest plus every fleet repo on disk.

        ``repos`` overrides where the repo directories come from — a
        zero-argument callable yielding directory paths, or a ``"module:attr"``
        reference (:func:`resolve_fetcher`). The default is
        :func:`package_repo_dirs`: manifest packages first, then the repos
        ``priv.layout.scan_fleet`` finds under the letter dirs (JS/TS apps,
        data repos), so a repo is findable whether or not it is a Python package.

        ``exclude`` is a list of ``fnmatch`` patterns for repos never to read
        (see :func:`ir.config.exclude_path`); the default is that local file's
        patterns, applied to every directory whatever ``repos`` yields.
        """
        if repos is not None:
            dirs = [Path(d) for d in resolve_fetcher(repos)()]
        else:
            dirs = package_repo_dirs(manifest)
        patterns = excluded_patterns() if exclude is None else list(exclude)
        dirs = [d for d in dirs if not _is_excluded(d, patterns)]
        scope = _scan_packages(dirs, readme_chars=readme_chars)

        def metadata_of(aid, raw):
            return {"path": raw.get("path")}

        return cls(
            name=name,
            scope=scope,
            indexing_strategy=strategy or Package(max_tokens=DFLT_CHUNK_MAX_TOKENS),
            metadata_of=metadata_of,
            **kwargs,
        )


# --------------------------------------------------------------------------- #
# Source-specific scope helpers
# --------------------------------------------------------------------------- #


def _projects_root() -> Path:
    """Locate the projects folder (``$PP``), preferring ``priv.config``.

    Falls back to the ``$PP`` environment variable when ``priv.config`` is not
    installed. Only :class:`ImportError` triggers the fallback — a
    ``priv.config`` that *is* installed but raises is allowed to propagate, so a
    misconfigured projects folder fails loudly instead of being silently masked
    as "priv not installed".
    """
    try:
        from priv.config import projects_folder
    except ImportError:
        pass
    else:
        return Path(projects_folder())
    pp = os.environ.get("PP")
    if pp:
        return Path(pp).expanduser()
    raise RuntimeError(
        "Cannot locate the projects folder; set $PP or install priv.config."
    )


def _check_can_be_listed(folder: Path, what: str) -> None:
    """Raise the ``OSError`` of ``folder`` if it is not there or cannot be listed.

    A ``glob`` in such a folder finds nothing and says nothing, so a build would remove
    everything indexed from it (a disk or a ``$PP`` that is not there).
    """
    try:
        with os.scandir(folder) as entries:
            for _ in entries:  # (a stale network disk opens, and fails when read)
                pass
        if os.name != "nt":  # (there, being listed and being entered are one right)
            os.stat(os.path.join(folder, os.curdir))
    except OSError as error:
        raise type(error)(
            f"{what} {str(folder)!r} cannot be listed ({error.strerror}): "
            "nothing is built, and what is indexed stays"
        ) from error


#: The two per-project doc-tree roots reports are drawn from (relative globs).
REPORT_DOC_GLOBS = ("*/*/docs", "*/*/misc/docs")


def report_exclude_reason(
    path: Path, folder: Path, *, exclude_dirs: Iterable[str] = DFLT_EXCLUDE_DIRS
) -> str | None:
    """Why a ``*.md`` under *folder* is excluded from the reports corpus.

    The **SSOT** for "does this report file get indexed" — consumed by both the
    ingestion walk (:func:`_md_in`) and the coverage diagnostic
    (:func:`ir.coverage.reports_coverage`) so the two can never drift. Returns
    ``None`` when the file *should* be indexed, else a short reason tag:
    ``"allcaps"`` (a README/CLAUDE/… metadata file) or ``"excluded_dir"`` (under a
    vendored/hidden subtree).
    """
    if ALLCAPS_MD.match(path.name):
        return "allcaps"
    exclude = (
        exclude_dirs if isinstance(exclude_dirs, frozenset) else frozenset(exclude_dirs)
    )
    rel_dirs = path.relative_to(folder).parts[:-1]
    if any(part in exclude or part.startswith(".") for part in rel_dirs):
        return "excluded_dir"
    return None


#: The doc-tree roots inside a repo (relative to the repo folder).
REPO_DOC_SUBDIRS = ("docs", "misc/docs")


def iter_pocket_repos(root: Path):
    """Yield repos one level deeper than usual: ``<letter>/<pocket>/<repo>``.

    A *pocket* is a ``*/*`` folder that is not itself a git repo but holds repos
    (``i/_zodals/zodal-groups``, ``i/o/<repo>``, ``i/dols/<repo>``). A child counts
    as a repo only when its ``.git`` is a **directory**: a ``.git`` *file* marks a
    worktree or submodule, whose docs duplicate a checkout indexed elsewhere.
    """
    for pocket in root.glob("*/*"):
        if not pocket.is_dir() or (pocket / ".git").exists():
            continue
        for repo in pocket.iterdir():
            if (repo / ".git").is_dir():
                yield repo


#: Folder-name prefix of a private companion repository at the projects root.
COMPANION_PREFIX = "_"


def iter_companion_repos(root: Path):
    """Yield private companion repos ``<root>/_name``: git repos named with a leading ``_``.

    A ``_name`` repository beside ``name`` holds that project's private design
    documents. Only a folder whose ``.git`` is a **directory** counts, so working
    folders like ``_agent_work`` or ``_tmp`` (no repo) and worktrees (a ``.git`` file,
    docs duplicated elsewhere) stay out, as for :func:`iter_pocket_repos`.
    """
    for repo in sorted(root.glob(f"{COMPANION_PREFIX}*")):
        # ``__name`` is tooling data, and a symlink would index its target twice
        if repo.name.startswith(COMPANION_PREFIX * 2) or repo.is_symlink():
            continue
        if (repo / ".git").is_dir():
            yield repo


def iter_report_doc_folders(root: Path):
    """Yield each existing report doc folder under *root*.

    ``*/*/docs`` and ``*/*/misc/docs`` (a repo at ``<letter>/<repo>``), plus the
    same two folders of every pocket repo (:func:`iter_pocket_repos`) and of every
    root-level private companion (:func:`iter_companion_repos`). The single
    enumeration both ingestion and :func:`ir.coverage.reports_coverage` use.
    """
    seen: set[Path] = set()  # a companion's misc/docs is also matched by */*/docs
    candidates = (
        folder for pattern in REPORT_DOC_GLOBS for folder in root.glob(pattern)
    )
    repos = (*iter_pocket_repos(root), *iter_companion_repos(root))
    candidates = (
        *candidates,
        *(repo / sub for repo in repos for sub in REPO_DOC_SUBDIRS),
    )
    for folder in candidates:
        if folder.is_dir() and folder not in seen:
            seen.add(folder)
            yield folder


def _iter_md_reports(
    root: Path,
    *,
    recursive: bool = True,
    exclude_dirs: Iterable[str] = DFLT_EXCLUDE_DIRS,
):
    """Yield non-ALLCAPS ``*.md`` files under projects' docs/ and misc/docs/.

    Each ``*/*/docs`` and ``*/*/misc/docs`` folder is walked recursively by
    default (``recursive=True``); ``exclude_dirs`` (plus any dotted directory)
    prunes vendored/hidden subtrees.
    """
    for folder in iter_report_doc_folders(root):
        yield from _md_in(folder, recursive=recursive, exclude_dirs=exclude_dirs)


#: File pattern of an extra report root that names none.
DFLT_REPORT_PATTERN = "*.md"


def iter_extra_report_files(
    extra_roots: Iterable[str | Path | Mapping[str, str]] | None,
    *,
    recursive: bool = True,
    missing_ok: bool = False,
):
    """Yield ``(path, folder)`` for the report files of the extra roots.

    An extra root is a folder holding reports outside the repos' doc trees: an
    absolute path (``~`` and ``$VAR`` expanded), or ``{"path": ..., "pattern":
    "*.txt"}`` to choose the files (default ``*.md``). A symlink pointing outside
    its root is skipped.

    A root that is not there raises, or cannot be listed: a build would otherwise prune
    its reports (a disk that is gone, a scheduled job without ``$PP``). One that cannot be
    listed is no error when ``pattern`` names a folder in it, which may be open. With
    ``missing_ok`` a root that is not there is warned about and skipped.
    """
    for entry in extra_roots or ():
        spec = entry if isinstance(entry, Mapping) else {"path": entry}
        folder = Path(os.path.expandvars(str(spec["path"]))).expanduser()
        if not (folder.is_absolute() and folder.is_dir()):
            problem = (
                f"extra report root {spec['path']!r} is not an absolute folder here"
            )
            if not missing_ok:
                raise FileNotFoundError(problem)
            warnings.warn(f"{problem}; skipped.", stacklevel=2)
            continue
        walk = folder.rglob if recursive else folder.glob
        pattern = spec.get("pattern") or DFLT_REPORT_PATTERN
        real_folder = folder.resolve()
        for path in sorted(walk(pattern)):
            if path.is_file() and path.resolve().is_relative_to(real_folder):
                yield path, folder
        # (after the walk, which ends without an error when the folder goes away)
        names_a_folder = len(Path(pattern).parts) > 1
        if not missing_ok and not (names_a_folder and folder.is_dir()):
            _check_can_be_listed(folder, "the extra report root")


def _is_under_excluded(
    path: Path, patterns: Iterable[str], *, root: Path | None = None
) -> bool:
    """Is the file, or any folder holding it, matched by an exclude pattern?

    The exclude file names folders (``q/some-repo``) as well as globs, matched
    absolute or relative to ``root`` and to the projects folder. A file reached
    through a symlink is checked under its real path too.

    The filesystem is consulted a fixed number of times per call, not once per
    folder level: this runs for every report of every build.
    """
    patterns = list(patterns)
    if not patterns:
        return False
    path = Path(
        str(path).replace("\0", "")
    )  # in no file's name, and the system refuses it
    bases = [] if root is None else [root]
    try:
        bases.append(_projects_root().resolve())
    except RuntimeError:
        pass
    # as given; with its folders resolved; and wherever the file itself points
    spellings = {path, path.parent.resolve() / path.name, path.resolve()}
    for candidate in {c for p in spellings for c in (p, *p.parents)}:
        texts = [candidate.as_posix()]
        texts += [
            candidate.relative_to(base).as_posix()
            for base in bases
            if candidate != base and candidate.is_relative_to(base)
        ]
        if any(fnmatch.fnmatch(t, p) for t in texts for p in patterns):
            return True
    return False


class _ReportTexts(dict):
    """``{id: (path, extra root)}`` of reports, that gives the text of one when asked for it."""

    def __getitem__(self, rel: str) -> str:
        path, _extra_root = super().__getitem__(rel)
        return path.read_text(encoding="utf-8", errors="ignore")


def _symlinks_last(found: Iterable[tuple]) -> list[tuple]:
    """``(path, folder)`` pairs, real files first: of two names for one report the
    real one is the one indexed."""
    return sorted(found, key=lambda pair: pair[0].is_symlink())


def report_id(path: Path, root: Path) -> str:
    """A report's id: relative to the projects root, else its absolute path.

    POSIX-normalized, so an id is the same on every platform.
    """
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _md_in(
    folder: Path,
    *,
    recursive: bool = True,
    exclude_dirs: Iterable[str] = DFLT_EXCLUDE_DIRS,
):
    """Yield report ``*.md`` files in *folder*.

    Recurses into subdirectories when *recursive* (default), skipping ALL-CAPS
    filenames and any file living under an *exclude_dirs* or dotted directory
    (per :func:`report_exclude_reason`, the shared inclusion SSOT).
    """
    if not folder.is_dir():
        return
    exclude = frozenset(exclude_dirs)
    walk = folder.rglob if recursive else folder.glob
    for f in walk("*.md"):
        if not f.is_file():
            continue
        if report_exclude_reason(f, folder, exclude_dirs=exclude) is None:
            yield f


def _project_of(rel_path: str, root: Path | None = None) -> str:
    """``i/dol/docs/x.md`` -> ``dol`` (the package folder name).

    With *root*, a pocket repo resolves to the repo, not the pocket:
    ``i/_zodals/zodal-groups/docs/x.md`` -> ``zodal-groups``, and a root-level private
    companion to its folder: ``_name/docs/x.md`` -> ``_name``.
    """
    parts = Path(rel_path).parts
    if (
        root is not None
        and len(parts) >= 4
        and not (root / parts[0] / parts[1] / ".git").exists()
        and (root / parts[0] / parts[1] / parts[2] / ".git").is_dir()
    ):
        return parts[2]
    if (
        root is not None
        and parts
        and parts[0].startswith(COMPANION_PREFIX)
        and not parts[0].startswith(COMPANION_PREFIX * 2)
        and (root / parts[0] / ".git").is_dir()
    ):
        return parts[0]  # a root-level private companion: ``_name/docs/x.md``
    return parts[1] if len(parts) >= 2 else (parts[0] if parts else "")


def _manifest_paths(manifest: str | Path | None) -> list[Path]:
    """Absolute package directories listed in the ``.pth`` manifest."""
    manifest = manifest or os.environ.get("PTH_FILEPATH")
    if not manifest:
        raise RuntimeError("No manifest given and $PTH_FILEPATH is unset.")
    paths = []
    for line in Path(manifest).read_text().splitlines():
        line = line.strip()
        if line and Path(line).is_absolute() and Path(line).is_dir():
            paths.append(Path(line))
    return paths


def _fleet_repo_dirs() -> list[Path]:
    """Every repo checkout under the letter dirs, or ``[]`` when ``priv`` is absent.

    ``priv.layout.scan_fleet`` is the fleet's SSOT for what is on disk (it already
    drops symlinked aliases); linked git worktrees are dropped here, being the
    same checkout as their main clone under another name.
    """
    try:
        from priv.layout import scan_fleet
    except ImportError:
        return []
    repos, _ = scan_fleet()
    return [Path(r.path) for r in repos if not (Path(r.path) / ".git").is_file()]


def _is_excluded(path: Path, patterns: Iterable[str]) -> bool:
    """Does ``path`` (absolute, or relative to the projects folder) match a pattern?"""
    patterns = list(patterns)
    if not patterns:
        return False
    candidates = [path.as_posix()]
    try:
        candidates.append(
            path.resolve().relative_to(_projects_root().resolve()).as_posix()
        )
    except (ValueError, RuntimeError):
        pass
    return any(fnmatch.fnmatch(c, p) for c in candidates for p in patterns)


def package_repo_dirs(manifest: str | Path | None = None) -> list[Path]:
    """Manifest package directories, then fleet repos the manifest does not name."""
    dirs = _manifest_paths(manifest)
    seen = {d.resolve() for d in dirs}
    for d in _fleet_repo_dirs():
        if d.resolve() not in seen:
            seen.add(d.resolve())
            dirs.append(d)
    return dirs


def _setup_cfg_metadata(path: Path) -> dict:
    """``{"description", "dependencies"}`` from ``path/setup.cfg`` (``{}`` if none).

    ``[metadata] description`` and ``[options] install_requires``, for packages that
    predate ``pyproject.toml``'s ``[project]`` table. ``install_requires`` is read as
    setuptools reads it: one requirement per line, or a single line split on ``;``.
    A ``file:`` / ``attr:`` directive is not resolved and yields nothing. A repeated
    option keeps its last value; an unreadable file warns and yields ``{}``.
    """
    cfg_path = path / "setup.cfg"
    if not cfg_path.is_file():
        return {}
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cfg.read_string(cfg_path.read_text(encoding="utf-8"))
    except (configparser.Error, OSError, UnicodeDecodeError) as e:
        warnings.warn(
            f"Could not parse {cfg_path} ({e}); ignoring its metadata.", stacklevel=3
        )
        return {}

    def value(section, option):
        v = cfg.get(section, option, fallback="").strip()
        return "" if v.startswith(("file:", "attr:")) else v

    out: dict = {}
    if description := value("metadata", "description"):
        out["description"] = description
    requires = value("options", "install_requires")
    lines = requires.splitlines() if "\n" in requires else requires.split(";")
    if deps := [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]:
        out["dependencies"] = deps
    return out


def _package_json_description(path: Path) -> str:
    """The ``description`` of ``path/package.json``, or ``""``."""
    pj = path / "package.json"
    if not pj.is_file():
        return ""
    try:
        return json.loads(pj.read_text(encoding="utf-8")).get("description") or ""
    except (json.JSONDecodeError, OSError, ValueError, AttributeError):
        return ""


def _scan_packages(
    dirs: Iterable[Path], *, readme_chars: int | None
) -> dict[str, dict]:
    """Build ``{package_name: {name, description, readme, owner, deps, path}}``.

    ``description`` and ``deps`` come from ``pyproject.toml``'s ``[project]``, each
    falling back to ``setup.cfg`` when ``[project]`` does not declare it (and the
    description, last, to ``package.json``).

    The key is the directory name; a second directory with the same name (e.g.
    ``t/x`` and ``tt/x``) is keyed ``name@parent`` rather than overwriting it.
    """
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10: tomli if present, else no metadata
        try:
            import tomli as tomllib
        except ModuleNotFoundError:
            tomllib = None
            warnings.warn(
                "Neither tomllib (Python 3.11+) nor tomli is available; indexing "
                "packages without pyproject descriptions or deps.",
                stacklevel=2,
            )

    scope: dict[str, dict] = {}
    for path in dirs:
        name = path.name
        proj: dict = {}
        pyproject = path / "pyproject.toml"
        if tomllib is not None and pyproject.is_file():
            try:
                data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
                table = data.get("project", {})
                if not isinstance(table, dict):
                    raise ValueError("[project] is not a table")
                proj = table
            except (tomllib.TOMLDecodeError, OSError, ValueError) as e:
                # Warn rather than silently thinning the index (matching the
                # warn-on-degradation discipline used across ir).
                warnings.warn(
                    f"Could not parse {pyproject} for package {name!r} ({e}); "
                    f"falling back to setup.cfg / package.json metadata.",
                    stacklevel=2,
                )
        # A field [project] declares wins; otherwise setup.cfg's (older packages).
        cfg = _setup_cfg_metadata(path)
        description = (
            proj.get("description")
            or cfg.get("description")
            or _package_json_description(path)
        )
        deps = list(
            proj["dependencies"]
            if "dependencies" in proj
            else cfg.get("dependencies", [])
        )
        readme = ""
        for cand in ("README.md", "README.rst", "README.txt"):
            rp = path / cand
            if rp.is_file():
                readme = rp.read_text(encoding="utf-8", errors="ignore")[:readme_chars]
                break
        key = name if name not in scope else f"{name}@{path.parent.name}"
        scope[key] = {
            "name": name,
            "description": description,
            "readme": readme,
            "owner": "ours",
            "deps": deps,
            "path": str(path),
        }
    return scope
