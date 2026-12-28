"""``find``: scoped, federated search for people and assistants, with a query log.

:func:`ir.select.discover` is the engine an agent calls when it already knows which
corpora to search. People and assistants ask "find X among my things", name no corpora,
and need to be told when a search failed. :func:`find` is that facade:

1. resolve **scopes** (``repos``, ``packages``, ...) to corpora (:mod:`ir.scopes`),
   skipping, and naming, those not built on this machine;
2. run federated ``discover`` over the built ones (rank fusion across sources);
3. **merge** hits that are the same thing seen from two corpora (a package and its
   GitHub repository) into one result carrying both ids;
4. **order** them in tiers (:mod:`ir.tiers`): the thing whose id was typed first;
5. write one **query-log** record (:mod:`ir.query log <ir.querylog>`), whose id the
   output prints so a miss can be reported with ``ir feedback``.

Each step is a keyword seam with a working default: ``open_corpus=`` (which corpora
are built), ``search=`` (the federated engine), ``formulate=`` (query variants: the
synonym ledger, identity while it is empty), ``merge=`` (what counts as the same
thing), ``order=`` (what goes first), ``log=`` (where records go; ``None`` logs nothing).

:func:`evaluate_find` scores ``find`` on a case file (``query``, optional ``scope``,
``gold`` ids in order) with MRR and recall@k, so each fix to scopes, synonyms or
indexes is measured before and after. ``ir eval find CASES`` runs it.
"""

from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .base import ledger_key
from .config import excluded_patterns
from .front_matter import written_text
from .secret_scan import redact_secrets
from .scopes import (
    Scope,
    corpus_kinds,
    default_scope_names,
    expand_scope_names,
    load_scopes,
    split_names,
)
from .visibility import (
    LIVE_MODES,
    check_mode,
    is_for_others,
    shown_to,
    withheld_from,
)
from .tiers import (
    is_identifier_shaped,
    lookup_words,
    order_by_tiers,
    query_words,
)

#: Results shown by default: few enough to read on a phone, enough to see a near miss.
DFLT_K = 8

#: Candidates fetched per corpus, as a multiple of ``k``: merging a package with its
#: repository frees slots, which deeper candidates then fill.
DFLT_FETCH_FACTOR = 2

#: Candidates fetched per corpus at least, however few results are asked for. The order
#: is settled among the candidates (a title match goes first), so a depth that followed a
#: small ``k`` would change which results there are, not only how many. (With the default
#: factor that holds up to ``k=12``; a larger ``k`` reads deeper.)
MIN_FETCH = 24

#: Metadata keys naming a local filesystem location for a hit.
LOCAL_PATH_KEYS = ("local_path", "path", "skill_path")

#: Metadata keys naming a web link for a hit.
LINK_KEYS = ("url", "html_url", "link")

#: Seconds ``find`` waits for a scope before reporting it over budget (``0``: no limit).
#: A person asking "where is X" needs an answer in seconds; a scope that is slow here
#: (a large index, a model still loading) is named, not waited on.
DFLT_BUDGET_S = 30.0

#: Ranking mode for a corpus whose scope names none.
DFLT_MODE = "hybrid"

#: Longest one-line description printed per hit.
DFLT_DESCRIPTION_CHARS = 110


# --------------------------------------------------------------------------- #
# Value types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FindHit:
    """One result: possibly several hits (one per corpus) for the same thing.

    ``id`` is the best-ranked hit's id; ``ids`` every id merged into this result,
    best first (a package name and its ``owner/repo``); ``kind`` the scope(s) it came
    from (``"packages+repos"``); ``link`` a web URL and ``local_path`` where it is on
    this machine, when known. ``parts`` are the ``(source, id)`` pairs merged into this
    result. ``state`` and ``time`` come from the corpus metadata of
    the same names, for corpora that record them. ``weak``: each corpus it was found in
    has a calibrated floor and matched the query under it (:attr:`FindResult.strength`).
    """

    id: str
    kind: str
    title: str
    description: str = ""
    link: str | None = None
    local_path: str | None = None
    score: float = 0.0
    source: str | None = None
    ids: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    state: str | None = None
    time: str | None = None
    parts: tuple[tuple[str | None, str], ...] = ()
    weak: bool = False

    def to_dict(self) -> dict:
        known = {"state": self.state, "time": self.time, "weak": self.weak}
        return {
            "id": self.id,
            "ids": list(self.ids or (self.id,)),
            "kind": self.kind,
            "title": self.title,
            "description": self.description,
            "link": self.link,
            "local_path": self.local_path,
            "score": float(self.score),
            "source": self.source,
            "sources": list(self.sources or ((self.source,) if self.source else ())),
            **{k: v for k, v in known.items() if v},
        }


@dataclass(frozen=True)
class FindResult:
    """What :func:`find` returns; ``str()`` is the human rendering, ``to_dict()`` JSON.

    ``strength`` says, for each corpus where something was found, whether its best match is
    good enough: ``{corpus: {"weak": bool or None, "top_score": float or None, "floor":
    float or None}}``. ``weak`` is ``None`` when there is no telling, which is not the same
    as good: the corpus has no floor for its scores (:func:`ir.eval.calibrate_min_score`),
    or they are not those of a plain search. ``all_weak``: only weak matches were found,
    counting those that ``k`` left no room for. Never so when a corpus could not be opened,
    or its search failed or ran out of time: the good match may be there.
    """

    query: str
    query_id: str | None
    hits: list[FindHit]
    outcome: str
    scopes: list[str]
    corpora: list[str]
    skipped_scopes: list[str] = field(default_factory=list)
    skipped_corpora: list[str] = field(default_factory=list)
    mode: str = "hybrid"
    latency_ms: float = 0.0
    note: str = ""
    error: str | None = None
    timed_out: list[str] = field(default_factory=list)
    strength: dict[str, dict] = field(default_factory=dict)
    all_weak: bool = False

    def _corpora_where(self, weak: bool | None) -> list[str]:
        return [name for name, s in self.strength.items() if s["weak"] is weak]

    def to_dict(self) -> dict:
        return {
            "timed_out": self.timed_out,
            "query_id": self.query_id,
            "query": self.query,
            "outcome": self.outcome,
            "scopes": self.scopes,
            "corpora": self.corpora,
            "skipped_scopes": self.skipped_scopes,
            "skipped_corpora": self.skipped_corpora,
            "mode": self.mode,
            "latency_ms": round(self.latency_ms, 1),
            "note": self.note,
            "error": self.error,
            "all_weak": self.all_weak,
            "strength": self.strength,
            "hits": [h.to_dict() for h in self.hits],
        }

    def __str__(self) -> str:
        lines = []
        if (
            self.timed_out
        ):  # first: a cut-off answer read as a whole one is a wrong "no"
            lines.append(
                f"INCOMPLETE: {', '.join(self.timed_out)} NOT searched (no answer in "
                "time). What is not listed here may still exist."
            )
        if self.all_weak:
            lines.append(
                "WEAK: every match is under the calibrated floor of its corpus. "
                "Perhaps nothing here fits."
            )
        for i, h in enumerate(self.hits, 1):
            names = " | ".join(h.ids or (h.id,))
            where = " · ".join(x for x in (h.link, h.local_path) if x)
            desc = f"  {h.description}" if h.description else ""
            lines.append(
                f"{i:>2}. [{h.kind}] {names}{' (weak)' if h.weak else ''}{desc}"
            )
            if where:
                lines.append(f"      {where}")
        if not self.hits:
            lines.append(
                {
                    "zero": "(nothing found)",
                    "abstained": "(nothing relevant enough to show)",
                    "timeout": "(no scope answered within its time budget)",
                    "error": f"(search failed: {self.error})",
                }.get(self.outcome, "(nothing found)")
            )
        if self.skipped_scopes or self.skipped_corpora:
            parts = []
            if self.skipped_scopes:
                parts.append(f"scopes {', '.join(self.skipped_scopes)}")
            if self.skipped_corpora:
                parts.append(f"corpora {', '.join(self.skipped_corpora)}")
            lines.append(f"not searched (not built here): {'; '.join(parts)}")
        if weak := self._corpora_where(True):
            lines.append(
                f"weak (best match under the corpus's floor): {', '.join(weak)}"
            )
        if unknown := self._corpora_where(None):
            lines.append(
                f"not judged, so weak matches are not marked: {', '.join(unknown)}"
            )
        if self.note:
            lines.append(f"note: {self.note}")
        searched = ", ".join(self.scopes) or "-"
        if self.query_id:
            lines.append(
                f"query {self.query_id} ({searched}; {self.mode}; "
                f"{self.latency_ms / 1000:.1f}s). Not it? "
                f"ir feedback {self.query_id} --wanted ID"
            )
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Seams: which corpora are built, the engine, the same-thing merge
# --------------------------------------------------------------------------- #


def open_built_corpus(name: str) -> Any | None:
    """The built corpus ``name``, or ``None`` when it is not registered or not built.

    Never creates anything: an unregistered or never-built name returns ``None``
    without touching the store. A
    store that exists but cannot be opened raises: it is broken, not absent, and
    :func:`find` reports it as such.
    """
    from . import registry

    if registry.get(name) is None and name not in registry.PRESETS:
        return None
    if not registry.is_built(name):
        return None
    from .index import open_corpus_reused

    corpus = open_corpus_reused(name)
    return None if _is_empty(corpus) else corpus


def _is_empty(corpus: Any) -> bool:
    is_empty = getattr(getattr(corpus, "store", None), "is_empty", None)
    return is_empty() if callable(is_empty) else not len(corpus)


def _is_from_word_index(corpus: Any) -> bool:
    """Whether a word search of ``corpus`` that nothing restricts asks its kept index."""
    from .index import keeps_word_index
    from .word_index import answers

    store = getattr(corpus, "store", None)
    return keeps_word_index(store) and answers(store.index_dir)


def _is_one_scale(corpora: Iterable[Any], *, restricted: bool) -> bool:
    """Whether a word search scores ``corpora`` alike: all by their kept index, or none.

    A ``restricted`` search uses no kept index (:func:`ir.search`).
    """
    return restricted or len({_is_from_word_index(c) for c in corpora}) <= 1


#: The strength of a corpus when there is no telling.
_NOT_JUDGED = {"weak": None, "top_score": None, "floor": None}


def _strength(corpus: Any, mode: str, top_score: float, *, restricted: bool) -> dict:
    """An entry of :attr:`FindResult.strength` for a search of the query as typed."""
    from .select import floor_of_plain_search

    # A floor is on the scale of the scores that a search of all the records gives: words
    # and ranks count otherwise among fewer records. (To get such a score here would load
    # them all, which is what a kept index is there to avoid.)
    is_plain = mode == "dense" or not (
        restricted or (mode == "lexical" and _is_from_word_index(corpus))
    )
    floor = floor_of_plain_search(corpus, mode) if is_plain else None
    is_weak = None if floor is None else top_score < floor
    return {"weak": is_weak, "top_score": top_score, "floor": floor}


def federated_discover(corpora: Sequence[Any], query: str, *, k: int, mode: str, **kw):
    """The default engine: federated :func:`ir.select.discover`, a ranked top-k commit."""
    from .select import discover

    return discover(
        list(corpora), query, k=k, mode=mode, strategy="top_k", max_k=k, **kw
    )


_REMOTE = re.compile(r'^\s*\[remote\s+"([^"]+)"\]\s*$')
_SECTION = re.compile(r"^\s*\[")
_URL = re.compile(r"^\s*url\s*=\s*(\S+)\s*$")


def _git_dir(path: Path) -> Path | None:
    """The git directory of a checkout (``.git``, or where a worktree's ``.git`` file points)."""
    dot = path / ".git"
    if os.path.isdir(dot):
        return dot
    if os.path.isfile(dot):
        line = dot.read_text(errors="replace").strip()
        if line.startswith("gitdir:"):
            gitdir = Path(line.split(":", 1)[1].strip())
            gitdir = gitdir if gitdir.is_absolute() else (path / gitdir)
            # a worktree's gitdir is <main>/.git/worktrees/<name>; config is in <main>/.git
            common = gitdir / "commondir"
            if os.path.isfile(common):
                return (gitdir / common.read_text().strip()).resolve()
            return gitdir
    return None


def git_origin(path: str | Path) -> str | None:
    """``owner/name`` (lowercased) of a checkout's ``origin`` remote, if it is on GitHub.

    Only the ``[remote "origin"]`` section counts: an ``upstream`` remote is someone
    else's repository.
    """
    gdir = _git_dir(Path(path))
    if gdir is None:
        return None
    try:
        lines = (gdir / "config").read_text(errors="replace").splitlines()
    except OSError:
        return None
    in_origin = False
    for line in lines:
        m = _REMOTE.match(line)
        if m:
            in_origin = m.group(1) == "origin"
            continue
        if _SECTION.match(line):
            in_origin = False
            continue
        url = _URL.match(line) if in_origin else None
        if url:
            return _github_id(url.group(1))
    return None


def _github_id(url: str | None) -> str | None:
    """``owner/name`` (lowercased) of a GitHub repository URL.

    >>> _github_id("https://github.com/i2mint/dol")
    'i2mint/dol'
    >>> _github_id("git@github.com:i2mint/dol.git")
    'i2mint/dol'
    """
    if not url:
        return None
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s#?]+?)(?:\.git)?/?$", str(url))
    return f"{m.group(1)}/{m.group(2)}".lower() if m else None


def identity_keys(hit: "FindHit") -> set[str]:
    """Keys under which two hits are the same thing: a local directory, a GitHub repo or issue.

    A package hit (its ``path``) and a repository hit (its ``local_path``, or its URL)
    share a key when the package directory is the repository's clone, or when the
    package directory's git ``origin`` is that repository.
    """
    keys: set[str] = set()
    if hit.local_path and os.path.isdir(hit.local_path):
        resolved = str(Path(hit.local_path).resolve())
        keys.add(f"path:{resolved}")
        origin = git_origin(resolved)
        if origin:
            keys.add(f"repo:{origin}")
    repo = _github_id(hit.link)
    if repo:
        keys.add(f"repo:{repo}")
    at = _ISSUE_URL.match(hit.link or "")
    issue = f"{at[1]}#{at[2]}".lower() if at else None
    if issue and issue == hit.id.lower():  # else it is a note about it
        keys.add(f"issue:{issue}")
    return keys


#: A GitHub issue or pull request: they share their numbers, and one URL leads to the other.
_ISSUE_URL = re.compile(
    r"https?://(?:www[.])?github[.]com/([^/\s]+/[^/\s]+)/(?:issues|pull)/(\d+)/?$"
)


def merge_same_thing(
    hits: Sequence[FindHit], *, keys: Callable[[FindHit], set[str]] = identity_keys
) -> list[FindHit]:
    """Collapse hits that share an identity key; each result keeps its best rank.

    >>> a = FindHit("pkg", "packages", "pkg", link="https://github.com/o/pkg", source="p")
    >>> b = FindHit("o/pkg", "repos", "o/pkg", link="https://github.com/o/pkg", source="r")
    >>> [(h.ids, h.kind) for h in merge_same_thing([a, b])]
    [(('pkg', 'o/pkg'), 'packages+repos')]
    """
    groups: list[list[FindHit]] = []
    owner: dict[str, int] = {}
    for hit in hits:
        ks = keys(hit)
        found = sorted({owner[k] for k in ks if k in owner})
        if found:
            gi = found[0]
            for other in found[1:]:  # this hit bridges two groups: fold the later in
                groups[gi].extend(groups[other])
                for k, v in list(owner.items()):
                    if v == other:
                        owner[k] = gi
                groups[other] = []
            groups[gi].append(hit)
        else:
            gi = len(groups)
            groups.append([hit])
        for k in ks:
            owner[k] = gi
    return [_combine(g) for g in groups if g]


def _unique(xs: Iterable[Any]) -> tuple:
    return tuple(dict.fromkeys(x for x in xs if x))


def _location(paths: Iterable[str]) -> str | None:
    """Where a thing is: its folder when one is known, not a file that describes it."""
    paths = list(paths)
    return next((p for p in paths if os.path.isdir(p)), paths[0] if paths else None)


def _combine(group: Sequence[FindHit]) -> FindHit:
    """One result from same-thing hits: best hit first, fields filled from the rest."""
    if len(group) == 1:
        h = group[0]
        return FindHit(
            **{
                **h.__dict__,
                "ids": h.ids or (h.id,),
                "sources": h.sources or _unique([h.source]),
                "parts": h.parts or ((h.source, h.id),),
            }
        )
    best = group[0]
    return FindHit(
        id=best.id,
        kind="+".join(_unique(k for h in group for k in h.kind.split("+"))),
        title=best.title,
        description=next((h.description for h in group if h.description), ""),
        link=next((h.link for h in group if h.link), None),
        local_path=_location(h.local_path for h in group if h.local_path),
        score=best.score,
        source=best.source,
        ids=_unique(i for h in group for i in (h.ids or (h.id,))),
        sources=_unique(s for h in group for s in (h.sources or (h.source,))),
        state=next((h.state for h in group if h.state), None),
        time=next((h.time for h in group if h.time), None),
        weak=all(h.weak for h in group),
        parts=_unique(p for h in group for p in (h.parts or ((h.source, h.id),))),
    )


def _one_line(
    text: str, *, skip: Iterable[str] = (), limit: int = DFLT_DESCRIPTION_CHARS
) -> str:
    """The first informative line of ``text``, trimmed to ``limit`` characters."""
    skip = {s.strip().lower() for s in skip if s}
    for line in (text or "").splitlines():
        line = line.strip().lstrip("#>*-").strip()
        if len(line) < 3 or line.lower() in skip or line.startswith(("```", "<", "[!")):
            continue
        return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"
    return ""


#: Bytes read from the head of a file to find its frontmatter.
FRONTMATTER_HEAD_BYTES = 16_384


def frontmatter_description(text: str) -> str:
    r"""The ``description`` of a Markdown file's YAML frontmatter (``""`` if none).

    Reads a plain, quoted, folded (``>-``) or literal (``|``) value, on one line or
    continued on indented lines, without a YAML parser. ``text`` must start at the
    top of the file: a chunk from the middle that opens with a ``---`` rule is not
    frontmatter, which is why :func:`to_find_hit` reads the file itself first.

    >>> frontmatter_description("---\nname: x\ndescription: >-\n  Finds\n  things.\n---\nbody")
    'Finds things.'
    >>> frontmatter_description("---\ndescription: 'It''s here'\n---")
    "It's here"
    >>> frontmatter_description('---\ndescription: say "hi"\n---')
    'say "hi"'
    >>> frontmatter_description("---\ndescription: first line\n  and the second\n---")
    'first line and the second'
    >>> frontmatter_description("no frontmatter")
    ''
    """
    return written_text(text, "description")


def _file_description(path: str | None) -> str:
    """The frontmatter description of a local Markdown file (``""`` if unreadable)."""
    if not path or not str(path).lower().endswith(".md"):
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return frontmatter_description(f.read(FRONTMATTER_HEAD_BYTES))
    except (OSError, ValueError):  # not there, closed, or no name for a file
        return ""


def _as_ledgered(corpus: Any) -> str | None:
    """The redaction of a corpus whose config does not say it, as an older ir left it."""
    store = getattr(corpus, "store", None)
    if not getattr(store, "ledger", None):
        return "default"
    from .index import redaction_of

    if store not in _LEDGERED:  # reading a whole ledger takes a while
        _LEDGERED[store] = redaction_of(store)
    return _LEDGERED[store]


_LEDGERED: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def live_redactor(corpus: Any) -> Callable[[str], str]:
    """What to apply to text read from a source file of ``corpus`` before showing it.

    The redaction its build used (read in the ledger when the config does not say): the
    default one, nothing for a corpus built with ``redact=None``. A custom callable cannot be reopened
    from the store, so its corpus's files are not quoted (``""``): the indexed text, which
    did go through it, is shown instead.
    """
    config = getattr(getattr(corpus, "store", None), "get_config", dict)()
    used = config["redact"] if "redact" in config else _as_ledgered(corpus)
    if used is None:
        return lambda text: text
    return redact_secrets if used == "default" else lambda text: ""


def _texts(value: Any) -> list[str]:
    """The texts a metadata value holds: itself, or those in a list; a number is none."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return [v for v in values if isinstance(v, str) and v]


def _as_text(value: Any) -> str:
    """A metadata value as text to show: a year is not a string, nor is a list of words."""
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value))
    return "" if value is None else str(value)


def to_find_hit(
    disclosure: Any,
    *,
    kinds: Mapping[str, str],
    redact: Callable[[str], str] = redact_secrets,
    read_files: bool = True,
) -> FindHit:
    """A :class:`~ir.select.Disclosure` as a :class:`FindHit` (kind from its corpus).

    ``redact`` is applied to a description read from the file itself, which never went
    through the build's redaction (see :func:`live_redactor`). ``read_files=False`` reads
    none: the description is then what was indexed.
    """
    meta = dict(disclosure.metadata or {})
    source = disclosure.source
    local = next((meta[k] for k in LOCAL_PATH_KEYS if meta.get(k)), None)
    link = next((v for k in LINK_KEYS for v in _texts(meta.get(k))), None)
    # An agent or skill file says what it is in its frontmatter; the matched chunk
    # is only where the query's words were.
    description = (
        _as_text(meta.get("description"))
        or (redact(_file_description(local)) if read_files else "")
        or _one_line(disclosure.summary, skip=[disclosure.artifact_id, disclosure.name])
    )
    return FindHit(
        id=disclosure.artifact_id,
        kind=kinds.get(source, source or "?"),
        title=disclosure.name or disclosure.artifact_id,
        description=_one_line(description),
        link=link,
        local_path=str(local) if local else None,
        score=float(disclosure.score),
        source=source,
        state=str(meta["state"]) if meta.get("state") else None,
        time=str(meta["time"]) if meta.get("time") else None,
    )


# --------------------------------------------------------------------------- #
# find
# --------------------------------------------------------------------------- #


def find_by_id(
    query: str,
    corpora: Mapping[str, Any],
    *,
    kinds: Mapping[str, str],
    read_files: bool = True,
) -> list[FindHit]:
    """The things of ``corpora`` whose full id was typed.

    Retrieval can leave out the very thing that was typed (a short name matches
    little text). Only a one-word query, or a word shaped like an identifier, is
    looked up, so "time budget" does not fetch a thing called ``time``. One ledger
    read per word and corpus: no scan.
    """
    words = lookup_words(query)
    if len(query_words(query)) > 1:
        words = [w for w in words if is_identifier_shaped(w)]
    # an id is stored as spelled (``Owner/RepoName``): try it as typed too
    typed = query_words(query, lower=False)
    spellings = list(dict.fromkeys([*words, *(w for w in typed if w.lower() in words)]))
    hits = []
    for source, corpus in corpora.items():
        store = getattr(corpus, "store", None)
        if store is None:  # a custom corpus object
            continue
        for word in spellings:
            entry = store.get_ledger_entry(ledger_key(word))
            if not entry or not entry.get("record_ids"):
                continue
            try:
                meta = store.meta[entry["record_ids"][0]]
            except (KeyError, OSError):  # a ledger entry outliving its record
                continue
            extra = meta.get("metadata") or {}
            found = SimpleNamespace(
                artifact_id=meta["artifact_id"],
                name=str(extra.get("name") or meta["artifact_id"]),
                metadata=extra,
                summary=meta.get("text", ""),
                source=source,
                score=0.0,
            )
            hits.append(
                to_find_hit(
                    found,
                    kinds=kinds,
                    redact=live_redactor(corpus),
                    read_files=read_files,
                )
            )
    return hits


def corpus_modes(
    corpora: Iterable[str],
    *,
    scopes: Mapping[str, Scope],
    kinds: Mapping[str, str],
    mode: str | None = None,
) -> dict[str, str]:
    """``{corpus: mode}``: ``mode`` when given, else its scope's ``mode``, else hybrid."""
    return {
        c: mode or getattr(scopes.get(kinds.get(c, "")), "mode", None) or DFLT_MODE
        for c in corpora
    }


def _fuse_results(
    results: Sequence[Any], *, k: int, rrf_k: int = 60, by_strength: bool = False
) -> list[Any]:
    """Merge the committed disclosures of several engine results, by rank (RRF, ordinal).

    Results of different scopes share no item, so this takes the first of each scope, then
    the second of each, and so on. Who goes first among equals is then the order of the
    scopes, whatever they found. ``by_strength`` lets the match decide instead: the same
    rounds, each one from the best to the weakest score. Only for scores on one scale, which
    word (BM25) scores roughly are and the scores of a model or of a fusion are not.
    Measured on 98 known-answer questions (i2mint/ir#268): MRR 0.44 to 0.53 and 0.80 to
    0.81, better both for things one scope holds and for things several hold.
    """
    if len(results) == 1:
        return list(results[0].results)
    scored: dict[tuple, list] = {}
    for result in results:
        for rank, d in enumerate(result.results):
            key = (d.source, d.artifact_id)
            entry = scored.setdefault(key, [0.0, 0.0, d])
            entry[0] += 1.0 / (rrf_k + rank + 1)
            if by_strength:  # the score its corpus gave, not the one of a fusion
                own = (d.metadata or {}).get("source_score", d.score)
                entry[1] = max(entry[1], float(own))
    fused = sorted(scored.values(), key=lambda e: (-e[0], -e[1]))
    return [d for *_, d in fused[:k]]


#: Embedders whose model this process has already loaded (see :func:`_first_load`).
_WARM: set = set()
_LOAD_LOCK = threading.Lock()


def _first_load(search, corpora, query, *, k, mode):
    """Run ``search``; the first use of an embedder in this process runs alone.

    Two threads loading one model at once can break it (torch: "Cannot copy out of
    meta tensor"). So the first search that needs an embedder holds a lock while it
    loads; the others wait for it, then search in parallel on the loaded model.
    """
    if mode == "lexical":
        return search(corpora, query, k=k, mode=mode)
    ids = {getattr(c, "embedder_id", None) for c in corpora}
    if ids <= _WARM:
        return search(corpora, query, k=k, mode=mode)
    with _LOAD_LOCK:
        if not ids <= _WARM:
            result = search(corpora, query, k=k, mode=mode)
            _WARM.update(ids)
            return result
    return search(corpora, query, k=k, mode=mode)


def _search_task(search, corpora, names, query, *, k, mode):
    """One engine call; an unavailable embedder drops it to lexical (and says so)."""
    from .embed import EmbedderUnavailable

    try:
        return _first_load(search, corpora, query, k=k, mode=mode), mode, None
    except EmbedderUnavailable as e:
        if mode == "lexical":
            raise
        note = (
            f"{', '.join(names)}: dense search unavailable here, lexical only "
            f"({_one_line(str(e))})"
        )
        return search(corpora, query, k=k, mode="lexical"), "lexical", note


def _search_groups(search, opened, modes, query, *, k, groups, budgets):
    """Search each (scope, mode) group in parallel; stop waiting at its scope's budget.

    ``groups`` is ``{scope: [corpus names]}`` (each corpus in its first scope),
    ``budgets`` ``{scope: seconds or None}``. A group still running at its deadline is
    reported in ``timed_out`` and left behind (a daemon thread), never waited on. A
    group that fails is noted and the others are kept; if every group failed, the first
    error is raised. A broken index (``EmbedderMismatch``) is an error, not a missing
    model. Returns ``(results, used_modes, notes, timed_out)``.
    """
    tasks = []
    for scope_name, names in groups.items():
        by_mode: dict[str, list[str]] = {}
        for n in names:
            by_mode.setdefault(modes[n], []).append(n)
        tasks.extend((scope_name, m, ns) for m, ns in by_mode.items())

    outcomes: dict[int, tuple] = {}

    def run(i, m, ns):
        try:
            corpora = [opened[n] for n in ns]
            outcomes[i] = ("ok", _search_task(search, corpora, ns, query, k=k, mode=m))
        except Exception as e:  # handed to the caller below
            outcomes[i] = ("error", e)

    started = time.monotonic()
    threads = []
    for i, (_scope, m, ns) in enumerate(tasks):
        t = threading.Thread(target=run, args=(i, m, ns), daemon=True)
        t.start()
        threads.append(t)

    results, used, notes, timed_out, errors = [], {}, [], [], []
    for i, ((scope_name, _m, ns), t) in enumerate(zip(tasks, threads, strict=True)):
        budget = budgets.get(scope_name)
        timeout = (
            None if budget is None else max(0.0, started + budget - time.monotonic())
        )
        t.join(timeout)
        if i not in outcomes:
            if scope_name not in timed_out:
                timed_out.append(scope_name)
            continue
        status, value = outcomes[i]
        if status == "error":
            errors.append((scope_name, value))
            continue
        result, used_mode, note = value
        results.append(result)
        used.update(dict.fromkeys(ns, used_mode))
        if note:
            notes.append(note)
    if timed_out:
        notes.append(
            "over time budget, not waited on: "
            + ", ".join(f"{s} ({budgets[s]:g}s)" for s in timed_out)
        )
    if errors and not results and not timed_out:
        raise errors[0][1]
    for scope_name, e in errors:
        notes.append(f"{scope_name} failed: {type(e).__name__}: {_one_line(str(e))}")
    return results, used, notes, timed_out


def drop_excluded(
    hits: Sequence[FindHit], patterns: Sequence[str]
) -> tuple[list[FindHit], int]:
    """Hits whose local path is not under an excluded pattern, and how many were dropped.

    Patterns are ``fnmatch`` patterns over the path, absolute or relative to the
    projects folder (``~/.config/ir/exclude``, :func:`ir.config.excluded_patterns`):
    what must never be indexed must not be shown either, even from a stale index.
    """
    if not patterns:
        return list(hits), 0
    from .sources import _is_under_excluded

    kept = [
        h
        for h in hits
        if not (h.local_path and _is_under_excluded(Path(h.local_path), patterns))
    ]
    return kept, len(hits) - len(kept)


_NOT_BUILT = "no requested scope is built on this machine"


def find(
    query: str,
    *,
    scope: str | Iterable[str] | None = None,
    k: int = DFLT_K,
    caller: str | None = None,
    session: str | None = None,
    mode: str | None = None,
    log: Any = ...,
    scopes: Mapping[str, Scope] | None = None,
    default_scopes: Sequence[str] | None = None,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    search: Callable[..., Any] = federated_discover,
    merge: Callable[[Sequence[FindHit]], list[FindHit]] | None = merge_same_thing,
    fetch_factor: int = DFLT_FETCH_FACTOR,
    order: Callable[[str, Sequence[FindHit]], list[FindHit]] | None = order_by_tiers,
    budget_s: float | None = None,
    lookup: Callable[..., list[FindHit]] | None = find_by_id,
    exclude: Iterable[str] | None = None,
    formulate: Callable[[str], Any] | None = ...,
    audience: str | None = None,
    verb: str | None = None,
) -> FindResult:
    """Find ``query`` among the corpora of ``scope`` (default: the configured scopes).

    Scopes not built here are skipped and named in the result, never an error; a
    corpus whose store cannot be opened is reported as broken. ``mode`` forces one
    ranking mode; by default each corpus uses its scope's ``mode`` (else hybrid), and
    corpora searched in different modes are rank-fused. When a dense embedder cannot
    load here, those corpora fall back to lexical and ``note`` says so.

    Scopes are searched in parallel, each within a time budget (``budget_s``; default:
    the scope's ``budget_s``, else :data:`DFLT_BUDGET_S`; ``0``: no limit). A scope
    over its budget is named in ``timed_out`` and not waited on. Hits whose local path
    matches ``exclude`` (default: ``~/.config/ir/exclude``) are never shown.

    ``formulate`` turns the query into the queries actually searched (fused, the
    original first). The default expands it from the synonym ledger
    (:func:`ir.synonyms.make_synonym_formulator`, re-read on each call): the query
    alone while the ledger is empty or names none of its words, so the default changes
    nothing until an entry exists. ``None`` searches the query alone. Variants used are
    named in ``note`` and logged.

    ``lookup(query, corpora, kinds=...)`` adds the things whose id was typed that
    retrieval did not return (:func:`find_by_id`), from the corpora that answered;
    ``order`` then puts them first. ``None`` adds nothing.

    ``order(query, hits)`` reorders the merged results before the cut to ``k``. The
    default (:func:`ir.tiers.order_by_tiers`) puts first the result whose id the
    query names or starts, then title matches, and leaves the rest in fused order.
    ``None`` keeps the fused order throughout.

    ``audience`` (``"owner"``, ``"relay"`` or ``"public"``) says who will see the
    result, and leaves out every corpus not open to them (:mod:`ir.visibility`: a corpus
    nobody labelled is the owner's). ``None`` leaves out none. For an audience other than
    the owner the result says how many corpora were left out, not which, and gives no
    detail of a failure or of the query variants; the log has them. It still names the
    scopes it searched and gives the local paths of its hits.

    Nothing is left out for being a weak match, it is marked: a result is ``weak``, and
    ``strength`` says of which corpora, when the best score is under the floor calibrated
    for that corpus and mode. A corpus that cannot be judged is named.

    ``fetch_factor`` times ``k`` candidates are read of each corpus, and at least
    :data:`MIN_FETCH`.

    ``verb`` names what the search is a step of (``"related"``), for the log: such a search
    is not taken for a reformulation of the one before it.

    A failed search is returned (``outcome="error"``, ``error``), not raised. One record
    goes to ``log`` (default: the install's query log; ``None``: no record); its id is
    ``result.query_id``. A log that cannot be written never costs the search: it warns
    and ``query_id`` is ``None``.
    """
    started = time.perf_counter()
    to_others = is_for_others(audience)
    check_mode(audience, mode)
    if to_others and lookup is find_by_id:
        lookup = functools.partial(find_by_id, read_files=False)
    withheld: list[str] = []
    try:
        if scopes is None:
            scopes = load_scopes()
            if default_scopes is None and not split_names(scope):
                default_scopes = default_scope_names(scopes=scopes)
        scope_names = expand_scope_names(scope, scopes=scopes, default=default_scopes)
        kinds = corpus_kinds(scopes, scope_names)
        if to_others:
            withheld = withheld_from(audience, kinds, scopes=scopes.values())
            kinds = {name: kind for name, kind in kinds.items() if name not in withheld}
    except (ValueError, RuntimeError, OSError):
        if to_others:  # the message names the scopes there are
            raise ValueError(
                "an unknown scope was asked for, or the scopes config has an error"
            ) from None
        raise

    opened: dict[str, Any] = {}
    skipped_corpora: list[str] = []
    broken: dict[str, str] = {}
    for name in kinds:
        try:
            corpus = open_corpus(name)
        except Exception as e:  # present but unreadable: say so, search the rest
            broken[name] = f"{type(e).__name__}: {_one_line(str(e))}"
            continue
        if corpus is None:
            skipped_corpora.append(name)
        else:
            opened[name] = corpus
    searched_scopes = [
        s for s in scope_names if any(c in opened for c in scopes[s].corpora)
    ]
    skipped_scopes = [
        s
        for s in scope_names
        if s not in searched_scopes and not set(withheld) & set(scopes[s].corpora)
    ]
    modes = corpus_modes(opened, scopes=scopes, kinds=kinds, mode=mode)
    if to_others:  # a scope's own mode may read files
        modes = {c: DFLT_MODE if m in LIVE_MODES else m for c, m in modes.items()}

    groups: dict[str, list[str]] = {}
    for name in opened:
        groups.setdefault(kinds[name], []).append(name)
    budgets = {
        s: _budget(budget_s, getattr(scopes[s], "budget_s", None)) for s in groups
    }
    patterns = list(excluded_patterns() if exclude is None else exclude)
    variants = _variants(query, formulate, quote_errors=not to_others)

    # Other scores than those that the floors were calibrated on: an engine of the caller's,
    # or several variants of the query (often there because the typed one finds nothing).
    is_plain = search is federated_discover and len(variants) == 1
    if (doc_filter := shown_to(audience, patterns=patterns)) is not None:
        search = _with_doc_filter(search, doc_filter)

    hits: list[FindHit] = []
    outcome, notes, error, per_source = "zero", [], None, {}
    timed_out: list[str] = []
    n_excluded = 0
    strength: dict[str, dict] = {}
    all_weak = False
    if len(variants) > 1:
        search = _with_variants(search, variants)
    if opened:
        fetch_k = max(k * fetch_factor, k, MIN_FETCH)
        try:
            results, modes, notes, timed_out = _search_groups(
                search, opened, modes, query, k=fetch_k, groups=groups, budgets=budgets
            )
            for r in results:
                per_source.update(_per_source(r))
            for name, found in per_source.items():
                if not found["n_retrieved"]:
                    continue
                strength[name] = {**_NOT_JUDGED, "top_score": found["top_score"]}
                if not is_plain or name not in modes:
                    continue  # (a corpus can have another name than it was asked by)
                try:
                    strength[name] = _strength(
                        opened[name],
                        modes[name],
                        found["top_score"],
                        restricted=bool(doc_filter),
                    )
                except Exception as e:  # an extra must never cost the search
                    notes.append(f"{name}: strength not known: {type(e).__name__}: {e}")
            redactors = {name: live_redactor(c) for name, c in opened.items()}
            raw = [
                to_find_hit(
                    d,
                    kinds=kinds,
                    redact=redactors.get(d.source, redact_secrets),
                    read_files=not to_others,
                )
                # (all of them: what several scopes hold is merged into one below)
                for d in _fuse_results(
                    results,
                    k=fetch_k * len(results),
                    by_strength=set(modes.values()) == {"lexical"}
                    and len(variants) == 1  # (their scores come from ranks)
                    and _is_one_scale(opened.values(), restricted=bool(doc_filter)),
                )
            ]
            shown = set(map(id, drop_excluded(raw, patterns)[0]))
            for name in {h.source for h in raw if id(h) not in shown}:
                if strength.get(name, _NOT_JUDGED)["weak"] is False:
                    # (the good match may be the one that is left out)
                    strength[name] = {**strength[name], "weak": None}
            raw = [
                replace(
                    h,
                    weak=bool(strength.get(h.source, _NOT_JUDGED)["weak"])
                    and h.title.strip().casefold() != query.strip().casefold(),
                )
                for h in raw
            ]
            if lookup:
                try:
                    named = list(
                        lookup(query, {n: opened[n] for n in modes}, kinds=kinds)
                    )
                except Exception as e:  # an extra must never cost the search
                    named = []
                    notes.append(f"id lookup failed: {type(e).__name__}: {e}")
                # What was typed is no weak match.
                typed = {(h.source, h.id) for h in named}
                raw = [
                    replace(h, weak=False) if (h.source, h.id) in typed else h
                    for h in raw
                ]
                present = {(h.source, h.id) for h in raw}
                raw += [h for h in named if (h.source, h.id) not in present]
            raw, n_excluded = drop_excluded(raw, patterns)
            hits = list(merge(raw) if merge else raw)
            all_weak = (  # before the cut at ``k``, and of the whole search or not at all
                bool(hits)
                and not broken
                and set(opened) == set(modes)
                and all(h.weak for h in hits)
                and all(s["weak"] for s in strength.values())
            )
            hits = (order(query, hits) if order else hits)[:k]
            if hits:
                outcome = "hits"
            elif timed_out:
                outcome = "timeout"
            elif any(r.abstained and r.n_retrieved for r in results):
                outcome = "abstained"
        except Exception as e:  # the facade reports a failure; it does not raise it
            outcome, error, hits = "error", f"{type(e).__name__}: {e}", []
    elif kinds or not withheld:
        notes.append(_NOT_BUILT)
    if broken:
        notes.append(
            "broken (could not open): "
            + "; ".join(f"{n} ({why})" for n, why in broken.items())
        )

    n_failed = len(notes)
    if len(variants) > 1:
        notes.append(
            "query variants also searched: " + "; ".join(map(repr, variants[1:]))
        )
    note = " | ".join(notes)
    used = sorted(set(modes.values()))
    mode_name = (
        used[0] if len(used) == 1 else ("mixed" if used else (mode or DFLT_MODE))
    )
    query_id = _log(
        log,
        query=query,
        hits=[
            {
                "source": h.source,
                "id": h.id,
                "score": h.score,
                "ids": list(h.ids),
                "kind": h.kind,
            }
            for h in hits
        ],
        outcome=outcome,
        caller=caller,
        session=session,
        scopes=scope_names,
        corpora=list(opened),
        k=k,
        mode=mode_name,
        skipped_scopes=skipped_scopes,
        skipped_corpora=skipped_corpora,
        latency_ms=(time.perf_counter() - started) * 1000,
        modes=modes if len(used) > 1 else None,
        per_source={
            name: {**found, **_judged(strength.get(name))}
            for name, found in per_source.items()
        }
        or None,
        broken_corpora=broken or None,
        timed_out=timed_out or None,
        n_excluded=n_excluded or None,
        note=note or None,
        error=error,
        variants=variants[1:] or None,
        audience=audience,
        verb=verb,
        withheld_corpora=withheld or None,
    )
    if to_others:  # the log has the details: they may quote what was left out
        notes = []
        if broken or (opened and n_failed):
            notes.append("part of the search did not run as usual")
        elif not opened:
            notes.append("no scope open to this audience is built on this machine")
        if withheld:
            notes.append(
                f"corpora of these scopes not open to this audience: {len(withheld)}"
            )
        note = " | ".join(notes)
        error = error and error.partition(":")[0]
    return FindResult(
        query=query,
        query_id=query_id,
        hits=hits,
        outcome=outcome,
        scopes=searched_scopes,
        corpora=list(opened),
        skipped_scopes=skipped_scopes,
        skipped_corpora=skipped_corpora,
        mode=mode_name,
        latency_ms=(time.perf_counter() - started) * 1000,
        note=note,
        error=error,
        timed_out=timed_out,
        strength=strength,
        all_weak=all_weak and bool(hits),
    )


def _budget(explicit: float | None, scope_budget: float | None) -> float | None:
    """Seconds to wait for a scope: the call's, else the scope's, else the default.

    ``0`` (or less) means no limit.
    """
    for b in (explicit, scope_budget, DFLT_BUDGET_S):
        if b is not None:
            return None if b <= 0 else float(b)
    return None


def _variants(
    query: str, formulate: Callable[[str], Any] | None, *, quote_errors: bool = True
) -> list[str]:
    """The queries to search: ``query`` first, then its distinct variants.

    ``formulate=...`` is the synonym ledger. A formulator that fails costs the
    variants, never the search.
    """
    if formulate is ...:
        from .synonyms import make_synonym_formulator

        formulate = make_synonym_formulator()
    if formulate is None:
        return [query]
    try:
        produced = formulate(query)
    except Exception as e:  # never let query expansion cost the answer
        import sys

        why = f"{type(e).__name__}: {e}" if quote_errors else type(e).__name__
        print(f"ir: query not expanded ({why})", file=sys.stderr)
        return [query]
    produced = [produced] if isinstance(produced, str) else list(produced or ())
    out = [query]
    for q in produced:
        if isinstance(q, str) and q.strip() and q not in out:
            out.append(q)
    return out


def _with_doc_filter(search: Callable[..., Any], doc_filter: Callable):
    """``search`` that ranks only what ``doc_filter`` lets through.

    An engine that takes no ``doc_filter`` keyword ranks everything; what the exclude file
    names is dropped from its hits all the same, after the search.
    """

    def search_filtered(corpora, query, **kw):
        try:
            return search(corpora, query, doc_filter=doc_filter, **kw)
        except TypeError as e:
            if "doc_filter" not in str(e):
                raise
            return search(corpora, query, **kw)

    return search_filtered


def _with_variants(search: Callable[..., Any], variants: Sequence[str]):
    """``search`` that runs every variant (formulated once, per find, not per corpus).

    The variants reach the engine as ``formulate=`` (the default engine fuses them).
    An engine that takes no ``formulate`` keyword searches the query alone.
    """
    fixed = list(variants)

    def search_variants(corpora, query, **kw):
        try:
            return search(corpora, query, formulate=lambda _q: fixed, **kw)
        except TypeError as e:
            if "formulate" not in str(e):
                raise
            return search(corpora, query, **kw)

    return search_variants


def _per_source(result: Any) -> dict[str, dict]:
    """Each source's ``n_retrieved`` and ``top_score``: what a consumer thresholds on.

    The ranked top-k commit always shows something when anything was retrieved, so a
    weak top score, not the outcome, is the sign of a probable miss.
    """
    out = {}
    for name, sig in (result.signals.get("per_source") or {}).items():
        out[name] = {
            "n_retrieved": sig.get("n_retrieved"),
            "top_score": sig.get("top_score"),
        }
    return out


def _judged(strength: Mapping[str, Any] | None) -> dict:
    """What the log adds to a source's numbers: whether it was weak, when that is known."""
    if not strength or strength["weak"] is None:
        return {}
    return {"weak": strength["weak"], "floor": strength["floor"]}


def _log(log, **record) -> str | None:
    """Write the find record (``log=None``: nothing); return its query id.

    A log that cannot be written (read-only data dir, full disk) warns on stderr and
    returns ``None``: the search result stands.
    """
    import sys

    from .querylog import default_log, log_find

    if log is None:
        return None
    try:
        log = default_log() if log is ... else log
        extra = {k: v for k, v in record.items() if v is not None}
        return log_find(log, **extra)["query_id"]
    except Exception as e:  # never let bookkeeping cost the answer
        print(f"ir: query not logged ({type(e).__name__}: {e})", file=sys.stderr)
        return None


# --------------------------------------------------------------------------- #
# The find case file and its evaluation
# --------------------------------------------------------------------------- #

#: The case file shipped with ir: public examples only.
SHIPPED_CASES = Path(__file__).parent / "data" / "find_cases.jsonl"


def local_cases_path() -> Path:
    """An install's own find cases: ``<data dir>/find_cases.jsonl``."""
    from .config import data_dir

    return data_dir() / "find_cases.jsonl"


def cases_path(cases: str | Path) -> Path:
    """``"shipped"`` / ``"local"`` or a path, as a path."""
    if str(cases) == "shipped":
        return SHIPPED_CASES
    if str(cases) == "local":
        return local_cases_path()
    return Path(cases).expanduser()


@dataclass(frozen=True)
class FindCase:
    """A query, its scope (``None``: the default scopes) and its gold targets in order.

    Each target is a tuple of **aliases**, ids of one thing as different corpora name
    it (``("i2mint/dol", "dol")``): any alias found counts for the target.
    """

    query: str
    gold: tuple[tuple[str, ...], ...]
    scope: str | None = None
    note: str = ""


def _targets(gold: Any) -> tuple[tuple[str, ...], ...]:
    """Gold as targets: ``"a"`` -> ``(("a",),)``; ``["a", ["b", "c"]]`` -> two targets.

    >>> _targets(["i2mint/dol", ["i2mint/ir", "ir"]])
    (('i2mint/dol',), ('i2mint/ir', 'ir'))
    """
    if not gold:
        return ()
    if isinstance(gold, str):
        gold = [gold]
    return tuple((g,) if isinstance(g, str) else tuple(g) for g in gold)


def load_find_cases(cases: str | Path) -> list[FindCase]:
    """Read a find case file (JSON lines: ``{"query", "gold", "scope"?, "note"?}``).

    ``gold`` lists targets in order; a target is an id or a list of aliases of one thing.
    """
    out = []
    for line in cases_path(cases).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        if "__meta__" in obj:
            continue
        out.append(
            FindCase(
                query=obj["query"],
                gold=_targets(obj.get("gold")),
                scope=obj.get("scope"),
                note=obj.get("note", ""),
            )
        )
    return out


def has_find_case(path: str | Path, query: str, *, scope: str | None = None) -> bool:
    """Whether the case file at ``path`` already holds ``query`` (in ``scope``)."""
    p = Path(path)
    return os.path.isfile(p) and any(
        c.query == query and (c.scope or None) == (scope or None)
        for c in load_find_cases(p)
    )


def add_find_case(
    path: str | Path,
    query: str,
    gold: Sequence[str],
    *,
    scope: str | None = None,
    note: str = "",
) -> bool:
    """Append a case (one target: ``gold``'s aliases) unless ``query`` is one already.

    The file holds people's queries, so it is written private (see
    :class:`ir.querylog.JsonlLog`). Returns whether a case was added.
    """
    if has_find_case(path, query, scope=scope):
        return False
    from .querylog import JsonlLog

    record: dict = {"query": query, "gold": [list(dict.fromkeys(gold))]}
    if scope:
        record["scope"] = scope
    if note:
        record["note"] = note
    JsonlLog(Path(path)).append(record)
    return True


@dataclass(frozen=True)
class FindEvalReport:
    """MRR and recall@k of ``find`` over the scored cases, with each case's first rank.

    A case is *unscored* when it has no gold, or when none of its corpora is built here:
    the metrics measure retrieval, not what this machine happens to have built.
    """

    k: int
    mrr: float
    recall_at_1: float
    recall_at_k: float
    rows: list[dict]

    @property
    def n_scored(self) -> int:
        return sum(r["scored"] for r in self.rows)

    def to_dict(self) -> dict:
        return {
            "k": self.k,
            "n_cases": len(self.rows),
            "n_scored": self.n_scored,
            "mrr": self.mrr,
            "recall@1": self.recall_at_1,
            f"recall@{self.k}": self.recall_at_k,
            "rows": self.rows,
        }

    def __str__(self) -> str:
        lines = [
            f"find eval: {self.n_scored}/{len(self.rows)} cases scored  "
            f"MRR={self.mrr:.3f}  recall@1={self.recall_at_1:.3f}  "
            f"recall@{self.k}={self.recall_at_k:.3f}"
        ]
        for r in self.rows:
            rank = r["rank"] or ("miss" if r["scored"] else "n/a")
            gold = ", ".join("|".join(t) for t in r["gold"])
            why = f"  ({r['unscored']})" if r.get("unscored") else ""
            lines.append(f"  {str(rank):>4}  {r['query']!r}  -> {gold}{why}")
        return "\n".join(lines)


def target_ranks(hits: Sequence[FindHit], gold: Sequence[Sequence[str]]) -> list:
    """The 1-based rank of the first result holding any alias of each target (or None)."""
    ranks = []
    for aliases in gold:
        rank = next(
            (i for i, h in enumerate(hits, 1) if set(aliases) & set(h.ids or (h.id,))),
            None,
        )
        ranks.append(rank)
    return ranks


_target_ranks = target_ranks  # the name before it was public


def _unscored_row(case: FindCase, gold, why: str) -> dict:
    return {
        "query": case.query,
        "scope": case.scope,
        "gold": [list(t) for t in gold],
        "rank": None,
        "target_ranks": [None] * len(gold),
        "top": [],
        "skipped": [],
        "scored": False,
        "unscored": why,
        "error": why,
    }


def evaluate_find(
    cases: str | Path | Sequence[FindCase],
    *,
    k: int = DFLT_K,
    find: Callable[..., FindResult] = find,
    **find_kw: Any,
) -> FindEvalReport:
    """Score ``find`` on ``cases`` (MRR, recall@1, recall@k over targets); nothing is logged.

    A result counts for a target when it carries any of the target's aliases, so a
    package and its repository, merged or not, are one target found once. Scopes get
    no time budget unless ``budget_s`` is passed: an eval measures ranking, not load.
    Queries are not expanded from the synonym ledger unless ``formulate`` is passed,
    so the numbers do not depend on an install's ledger. A case naming an unknown
    scope is listed as unscored, not raised.
    """
    find_kw.setdefault("budget_s", 0)
    # The ledger is an install's own data: an eval expands queries only when asked.
    find_kw.setdefault("formulate", None)
    case_list = (
        load_find_cases(cases) if isinstance(cases, (str, Path)) else list(cases)
    )
    if not case_list:
        raise ValueError("no find cases to evaluate")
    rows, rrs, r1s, rks = [], [], [], []
    for case in case_list:
        gold = (
            _targets(case.gold)
            if case.gold and isinstance(case.gold[0], str)
            else case.gold
        )
        try:
            result = find(case.query, scope=case.scope, k=k, log=None, **find_kw)
        except ValueError as e:  # a case naming a scope this install does not have
            rows.append(_unscored_row(case, gold, f"error: {e}"))
            continue
        ranks = target_ranks(result.hits, gold)
        found = [r for r in ranks if r]
        unscored = (
            "no gold"
            if not gold
            else (
                f"not built here: {', '.join(result.skipped_scopes)}"
                if not result.corpora
                else ""
            )
        )
        if not unscored:
            rrs.append(1 / min(found) if found else 0.0)
            r1s.append(sum(r <= 1 for r in found) / len(gold))
            rks.append(sum(r <= k for r in found) / len(gold))
        rows.append(
            {
                "query": case.query,
                "scope": case.scope,
                "gold": [list(t) for t in gold],
                "rank": min(found) if found else None,
                "target_ranks": ranks,
                "top": [h.id for h in result.hits[:3]],
                "skipped": result.skipped_scopes,
                "scored": not unscored,
                "unscored": unscored,
                "error": result.error,
            }
        )
    n = len(rrs) or 1
    return FindEvalReport(
        k=k,
        mrr=sum(rrs) / n,
        recall_at_1=sum(r1s) / n,
        recall_at_k=sum(rks) / n,
        rows=rows,
    )
