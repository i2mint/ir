"""``find``: scoped, federated search for people and assistants, with a query log.

:func:`ir.select.discover` is the engine an agent calls when it already knows which
corpora to search. People and assistants ask "find X among my things", name no corpora,
and need to be told when a search failed. :func:`find` is that facade:

1. resolve **scopes** (``repos``, ``packages``, ...) to corpora (:mod:`ir.scopes`),
   skipping, and naming, those not built on this machine;
2. run federated ``discover`` over the built ones (rank fusion across sources);
3. **merge** hits that are the same thing seen from two corpora (a package and its
   GitHub repository) into one result carrying both ids;
4. write one **query-log** record (:mod:`ir.query log <ir.querylog>`), whose id the
   output prints so a miss can be reported with ``ir feedback``.

Each step is a keyword seam with a working default: ``open_corpus=`` (which corpora
are built), ``search=`` (the federated engine), ``merge=`` (what counts as the same
thing), ``log=`` (where records go; ``None`` logs nothing).

:func:`evaluate_find` scores ``find`` on a case file (``query``, optional ``scope``,
``gold`` ids in order) with MRR and recall@k, so each fix to scopes, synonyms or
indexes is measured before and after. ``ir eval find CASES`` runs it.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .scopes import (
    Scope,
    corpus_kinds,
    default_scope_names,
    expand_scope_names,
    load_scopes,
    split_names,
)

#: Results shown by default: few enough to read on a phone, enough to see a near miss.
DFLT_K = 8

#: Candidates fetched per corpus, as a multiple of ``k``: merging a package with its
#: repository frees slots, which deeper candidates then fill.
DFLT_FETCH_FACTOR = 2

#: Metadata keys naming a local filesystem location for a hit.
LOCAL_PATH_KEYS = ("local_path", "path", "skill_path")

#: Metadata keys naming a web link for a hit.
LINK_KEYS = ("url", "html_url", "link")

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
    this machine, when known.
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

    def to_dict(self) -> dict:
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
        }


@dataclass(frozen=True)
class FindResult:
    """What :func:`find` returns; ``str()`` is the human rendering, ``to_dict()`` JSON."""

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

    def to_dict(self) -> dict:
        return {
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
            "hits": [h.to_dict() for h in self.hits],
        }

    def __str__(self) -> str:
        lines = []
        for i, h in enumerate(self.hits, 1):
            names = " | ".join(h.ids or (h.id,))
            where = " · ".join(x for x in (h.link, h.local_path) if x)
            desc = f"  {h.description}" if h.description else ""
            lines.append(f"{i:>2}. [{h.kind}] {names}{desc}")
            if where:
                lines.append(f"      {where}")
        if not self.hits:
            lines.append(
                {
                    "zero": "(nothing found)",
                    "abstained": "(nothing relevant enough to show)",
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
    without touching the store (opening a missing store would create it empty).
    """
    from . import registry
    from .config import data_dir, safe_name

    if registry.get(name) is None and name not in registry.PRESETS:
        return None
    if not (data_dir() / "corpora" / safe_name(name)).is_dir():
        return None
    from .index import open_corpus

    try:
        corpus = open_corpus(name)
        return corpus if len(corpus) else None
    except Exception:  # an unreadable store is "not usable here", reported as skipped
        return None


def federated_discover(corpora: Sequence[Any], query: str, *, k: int, mode: str, **kw):
    """The default engine: federated :func:`ir.select.discover`, a ranked top-k commit."""
    from .select import discover

    return discover(
        list(corpora), query, k=k, mode=mode, strategy="top_k", max_k=k, **kw
    )


def _git_origin(path: str) -> str | None:
    """``owner/name`` (lowercased) of a checkout's GitHub ``origin``, if it has one."""
    import re

    cfg = Path(path) / ".git" / "config"
    try:
        text = cfg.read_text(errors="replace")
    except OSError:
        return None
    m = re.search(
        r"url\s*=\s*\S*github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?\s*$", text, re.M
    )
    return f"{m.group(1)}/{m.group(2)}".lower() if m else None


def _github_id(url: str | None) -> str | None:
    """``owner/name`` (lowercased) of a GitHub repository URL.

    >>> _github_id("https://github.com/i2mint/dol")
    'i2mint/dol'
    """
    import re

    if not url:
        return None
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s#?]+?)(?:\.git)?/?$", str(url))
    return f"{m.group(1)}/{m.group(2)}".lower() if m else None


def identity_keys(hit: "FindHit") -> set[str]:
    """Keys under which two hits are the same thing: a local directory, a GitHub repo.

    A package hit (its ``path``) and a repository hit (its ``local_path``, or its URL)
    share a key when the package directory is the repository's clone, or when the
    package directory's git ``origin`` is that repository.
    """
    keys: set[str] = set()
    if hit.local_path and Path(hit.local_path).is_dir():
        resolved = str(Path(hit.local_path).resolve())
        keys.add(f"path:{resolved}")
        origin = _git_origin(resolved)
        if origin:
            keys.add(f"repo:{origin}")
    repo = _github_id(hit.link)
    if repo:
        keys.add(f"repo:{repo}")
    return keys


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


def _combine(group: Sequence[FindHit]) -> FindHit:
    """One result from same-thing hits: best hit first, fields filled from the rest."""
    if len(group) == 1:
        h = group[0]
        return FindHit(
            **{
                **h.__dict__,
                "ids": h.ids or (h.id,),
                "sources": h.sources or _unique([h.source]),
            }
        )
    best = group[0]
    return FindHit(
        id=best.id,
        kind="+".join(_unique(k for h in group for k in h.kind.split("+"))),
        title=best.title,
        description=next((h.description for h in group if h.description), ""),
        link=next((h.link for h in group if h.link), None),
        local_path=next((h.local_path for h in group if h.local_path), None),
        score=best.score,
        source=best.source,
        ids=_unique(i for h in group for i in (h.ids or (h.id,))),
        sources=_unique(s for h in group for s in (h.sources or (h.source,))),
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


def to_find_hit(disclosure: Any, *, kinds: Mapping[str, str]) -> FindHit:
    """A :class:`~ir.select.Disclosure` as a :class:`FindHit` (kind from its corpus)."""
    meta = dict(disclosure.metadata or {})
    source = disclosure.source
    local = next((meta[k] for k in LOCAL_PATH_KEYS if meta.get(k)), None)
    link = next((meta[k] for k in LINK_KEYS if meta.get(k)), None)
    description = meta.get("description") or _one_line(
        disclosure.summary, skip=[disclosure.artifact_id, disclosure.name]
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
    )


# --------------------------------------------------------------------------- #
# find
# --------------------------------------------------------------------------- #


def find(
    query: str,
    *,
    scope: str | Iterable[str] | None = None,
    k: int = DFLT_K,
    caller: str | None = None,
    session: str | None = None,
    mode: str = "hybrid",
    log: Any = ...,
    scopes: Mapping[str, Scope] | None = None,
    default_scopes: Sequence[str] | None = None,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    search: Callable[..., Any] = federated_discover,
    merge: Callable[[Sequence[FindHit]], list[FindHit]] | None = merge_same_thing,
    fetch_factor: int = DFLT_FETCH_FACTOR,
) -> FindResult:
    """Find ``query`` among the corpora of ``scope`` (default: the configured scopes).

    Scopes not built here are skipped and named in the result, never an error. When the
    dense embedder cannot load on this machine, the search falls back to lexical and
    says so in ``note``. One record goes to ``log`` (default: the install's query log;
    ``None``: no record); its id is ``result.query_id``.
    """
    from .embed import EmbedderError

    started = time.perf_counter()
    scopes = load_scopes() if scopes is None else scopes
    if default_scopes is None and not split_names(scope):
        default_scopes = default_scope_names(scopes=scopes)
    scope_names = expand_scope_names(scope, scopes=scopes, default=default_scopes)
    kinds = corpus_kinds(scopes, scope_names)

    opened: dict[str, Any] = {}
    skipped_corpora: list[str] = []
    for name in kinds:
        corpus = open_corpus(name)
        if corpus is None:
            skipped_corpora.append(name)
        else:
            opened[name] = corpus
    searched_scopes = [
        s for s in scope_names if any(c in opened for c in scopes[s].corpora)
    ]
    skipped_scopes = [s for s in scope_names if s not in searched_scopes]

    hits: list[FindHit] = []
    outcome, note, error, used_mode = "zero", "", None, mode
    if opened:
        fetch_k = max(k * fetch_factor, k)
        try:
            try:
                result = search(list(opened.values()), query, k=fetch_k, mode=mode)
            except EmbedderError as e:
                if mode == "lexical":
                    raise
                used_mode = "lexical"
                note = (
                    f"dense search unavailable here, lexical only ({_one_line(str(e))})"
                )
                result = search(list(opened.values()), query, k=fetch_k, mode="lexical")
            raw = [to_find_hit(d, kinds=kinds) for d in result.results]
            hits = (merge(raw) if merge else raw)[:k]
            if hits:
                outcome = "hits"
            elif result.abstained and result.n_retrieved:
                outcome = "abstained"
        except Exception as e:  # logged as a miss, then re-raised to the caller
            outcome, error = "error", f"{type(e).__name__}: {e}"
            _log(
                log,
                query,
                [],
                outcome,
                caller,
                session,
                scope_names,
                list(opened),
                k,
                used_mode,
                skipped_scopes,
                skipped_corpora,
                started,
                error=error,
            )
            raise
    else:
        note = "no requested scope is built on this machine"

    query_id = _log(
        log,
        query,
        hits,
        outcome,
        caller,
        session,
        scope_names,
        list(opened),
        k,
        used_mode,
        skipped_scopes,
        skipped_corpora,
        started,
        note=note or None,
    )
    return FindResult(
        query=query,
        query_id=query_id,
        hits=hits,
        outcome=outcome,
        scopes=searched_scopes,
        corpora=list(opened),
        skipped_scopes=skipped_scopes,
        skipped_corpora=skipped_corpora,
        mode=used_mode,
        latency_ms=(time.perf_counter() - started) * 1000,
        note=note,
        error=error,
    )


def _log(
    log,
    query,
    hits,
    outcome,
    caller,
    session,
    scopes,
    corpora,
    k,
    mode,
    skipped_scopes,
    skipped_corpora,
    started,
    **extra,
) -> str | None:
    """Write the find record (``log=None``: nothing); return its query id."""
    from .querylog import default_log, log_find

    if log is None:
        return None
    log = default_log() if log is ... else log
    record = log_find(
        log,
        query=query,
        hits=[
            {
                "source": h.source,
                "id": h.id,
                "score": h.score,
                **({"ids": list(h.ids)} if len(h.ids) > 1 else {}),
            }
            for h in hits
        ],
        outcome=outcome,
        caller=caller,
        session=session,
        scopes=scopes,
        corpora=corpora,
        k=k,
        mode=mode,
        skipped_scopes=skipped_scopes,
        skipped_corpora=skipped_corpora,
        latency_ms=(time.perf_counter() - started) * 1000,
        **{key: v for key, v in extra.items() if v is not None},
    )
    return record["query_id"]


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
    """A query, the scope it is asked in (``None``: the default scopes), gold ids in order."""

    query: str
    gold: tuple[str, ...]
    scope: str | None = None
    note: str = ""


def load_find_cases(cases: str | Path) -> list[FindCase]:
    """Read a find case file (JSON lines: ``{"query", "gold", "scope"?, "note"?}``)."""
    out = []
    for line in cases_path(cases).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        if "__meta__" in obj:
            continue
        gold = obj.get("gold") or ()
        out.append(
            FindCase(
                query=obj["query"],
                gold=(gold,) if isinstance(gold, str) else tuple(gold),
                scope=obj.get("scope"),
                note=obj.get("note", ""),
            )
        )
    return out


@dataclass(frozen=True)
class FindEvalReport:
    """MRR and recall@k of ``find`` over a case file, with each case's first gold rank."""

    k: int
    mrr: float
    recall_at_1: float
    recall_at_k: float
    rows: list[dict]

    def to_dict(self) -> dict:
        return {
            "k": self.k,
            "n_cases": len(self.rows),
            "mrr": self.mrr,
            "recall@1": self.recall_at_1,
            f"recall@{self.k}": self.recall_at_k,
            "rows": self.rows,
        }

    def __str__(self) -> str:
        lines = [
            f"find eval: {len(self.rows)} cases  MRR={self.mrr:.3f}  "
            f"recall@1={self.recall_at_1:.3f}  recall@{self.k}={self.recall_at_k:.3f}"
        ]
        for r in self.rows:
            rank = r["rank"] if r["rank"] else "miss"
            skipped = (
                f"  (not built: {', '.join(r['skipped'])})" if r["skipped"] else ""
            )
            lines.append(
                f"  {str(rank):>4}  {r['query']!r}  -> {', '.join(r['gold'])}{skipped}"
            )
        return "\n".join(lines)


def _project(hits: Sequence[FindHit], gold: Sequence[str]) -> list[str]:
    """Each result as the gold id it contains (else its own id): a ranked id list."""
    out = []
    for h in hits:
        ids = h.ids or (h.id,)
        out.append(next((g for g in gold if g in ids), h.id))
    return out


def evaluate_find(
    cases: str | Path | Sequence[FindCase],
    *,
    k: int = DFLT_K,
    find: Callable[..., FindResult] = find,
    **find_kw: Any,
) -> FindEvalReport:
    """Score ``find`` on ``cases`` (MRR, recall@1, recall@k); nothing is logged.

    A result counts for every gold id merged into it, so a case whose gold is a
    package and its repository is satisfied by the one merged result.
    """
    from ef.evaluation import reciprocal_rank

    def recall(hits: Sequence[FindHit], gold: Sequence[str], cutoff: int) -> float:
        found = {i for h in hits[:cutoff] for i in (h.ids or (h.id,))}
        return len(found & set(gold)) / len(gold)

    case_list = (
        load_find_cases(cases) if isinstance(cases, (str, Path)) else list(cases)
    )
    if not case_list:
        raise ValueError("no find cases to evaluate")
    rows, rrs, r1s, rks = [], [], [], []
    for case in case_list:
        result = find(case.query, scope=case.scope, k=k, log=None, **find_kw)
        ranked = _project(result.hits, case.gold)
        relevant = {g: 1.0 for g in case.gold}
        rr = reciprocal_rank(ranked, relevant) if relevant else 0.0
        rrs.append(rr)
        r1s.append(recall(result.hits, case.gold, 1) if relevant else 0.0)
        rks.append(recall(result.hits, case.gold, k) if relevant else 0.0)
        rows.append(
            {
                "query": case.query,
                "scope": case.scope,
                "gold": list(case.gold),
                "rank": round(1 / rr) if rr else None,
                "top": ranked[:3],
                "skipped": result.skipped_scopes,
            }
        )
    n = len(case_list)
    return FindEvalReport(
        k=k,
        mrr=sum(rrs) / n,
        recall_at_1=sum(r1s) / n,
        recall_at_k=sum(rks) / n,
        rows=rows,
    )
