"""``improve``: turn the query log's misses into fixes, measured before and after.

``ir find`` logs every search and ``ir feedback`` / ``ir misses`` say which ones missed
(:mod:`ir.querylog`). :func:`improve` is the maintenance run that acts on that report,
between searches, the way :func:`ir.synonyms_eval.replay_ledger` does for the ledger:
it changes ir's own data (the synonym ledger, the install's find cases, a metrics
file) and hands what only a person can fix to a ``propose=`` seam. It holds no
per-query back-edge: ``find`` and ``discover`` stay single-shot (ir/raglab boundary).

One run:

1. **Re-test the ledger**: replay the entries with provenance on their corpora
   (``synonyms-replay --apply``), so an entry that stopped helping is demoted.
2. **Baseline**: score ``find`` on the case file (``ir eval find local``) with the
   current ledger; a case that ranked worse than in the last run is a *regressed* miss.
3. **Collect misses** from the query log: feedback naming the wanted id, failed
   searches, reformulation chains (:func:`ir.querylog.misses`).
4. **Replay and classify** each miss with a wanted id:

   - ``fixed``: the wanted id now ranks at the top (fresher indexes fixed it);
   - ``ranked_low``: it is indexed but ranks lower;
   - ``stale_alias``: no corpus holds that name, but a close name is indexed (the name
     the searcher had is out of date);
   - ``index_gap``: no corpus holds it, under that name or a close one.

   A miss without a wanted id (no feedback) is ``unjudged``: replayed and reported for
   the agent running the ``search-improve`` skill to judge.
5. **Fix what is reversible**: for ``ranked_low``, try one-way ledger entries that add
   the item's name to a query word the item lacks (then to the whole query); keep one
   only if the replay ranks the item higher and MRR and recall@k on the existing cases
   do not drop. Add the miss as a case (the recurrence guard).
6. **Propose the rest**: ``index_gap`` and ``stale_alias`` go to ``propose=`` (default:
   a desk Item through ``equerry`` when installed, else a JSON-lines file).
7. **Measure**: append one metrics row (cases, MRR and recall@k before and after,
   zero-result rate, entries, cases, proposals).

Nothing is written without ``apply=True`` (``ir improve --apply``); a dry run does
the same measuring and says what it would write.

>>> name_of("acme/widgetlib"), name_of("ge-write-issue@ge"), name_of("design-critic.md")
('widgetlib', 'ge-write-issue', 'design-critic')
>>> gap_words("svg avatars from a seed", "widgetlib renders svg widget thumbnails")
['avatars', 'seed']
"""

from __future__ import annotations

import difflib
import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .find import (
    DFLT_K,
    FindCase,
    FindEvalReport,
    _target_ranks,
    evaluate_find,
    find,
    load_find_cases,
    local_cases_path,
    open_built_corpus,
)
from .querylog import MISS_OUTCOMES, QueryLog, default_log, misses
from .synonyms import SynonymEntry, add_synonyms, load_synonyms, make_synonym_formulator

#: Miss classes.
FIXED, RANKED_LOW, STALE_ALIAS, INDEX_GAP, UNJUDGED = (
    "fixed",
    "ranked_low",
    "stale_alias",
    "index_gap",
    "unjudged",
)

#: Classes a person must act on: they go to ``propose=``.
PROPOSAL_KINDS = (INDEX_GAP, STALE_ALIAS)

#: Depth of the replays and of the eval guard (recall@k): a wanted item below it is lost.
DFLT_IMPROVE_K = 10

#: A wanted item at this rank or better counts as found (nothing to fix).
DFLT_FIXED_RANK = 1

#: Most misses handled per run (each may cost an eval of the case file per trial).
DFLT_MAX_MISSES = 50

#: Most single-word ledger entries tried per miss, before the whole-query entry.
DFLT_MAX_WORD_TRIALS = 3

#: How close a name must be (``difflib`` ratio) to count as a renamed thing.
DFLT_ALIAS_CUTOFF = 0.8

#: A metric drop smaller than this is float noise, not a drop.
EPSILON = 1e-9

#: Words too common to be a corpus's own vocabulary.
STOPWORDS = frozenset(
    """a an the and or of to in on at by for with from into over under about as is are
    was were be been being it its this that these those there here what which who whom
    whose where when why how can could would should will shall may might must do does
    did done not no yes all any some many much more most one two three my our your their
    his her them they we you me us i that's thing things something way ways using use
    used make makes made find get gets got like than then also just only very""".split()
)

_WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)


# --------------------------------------------------------------------------- #
# Value types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Miss:
    """One search that missed: what was asked, and what was wanted when someone said.

    ``signal``: ``feedback`` | ``failed`` | ``chain`` | ``regressed``. ``wanted``: ids of
    the one thing wanted (aliases), empty when nobody said. ``likely``: for a chain,
    the last search's top hit (the probable answer, unconfirmed).
    """

    query: str
    signal: str
    wanted: tuple[str, ...] = ()
    scope: str | None = None
    query_ids: tuple[str, ...] = ()
    likely: str | None = None


@dataclass(frozen=True)
class Verdict:
    """What a replay found for one miss, and what was done about it."""

    miss: Miss
    kind: str
    rank: int | None = None
    rank_after: int | None = None
    located: tuple[tuple[str, str], ...] = ()
    candidates: tuple[str, ...] = ()
    mentions: tuple[Mapping[str, Any], ...] = ()
    entry: SynonymEntry | None = None
    trials: tuple[Mapping[str, Any], ...] = ()
    case_added: bool = False
    proposal: Any = None
    detail: str = ""

    def to_dict(self) -> dict:
        m = self.miss
        return {
            "kind": self.kind,
            "signal": m.signal,
            "query": m.query,
            "scope": m.scope,
            "query_ids": list(m.query_ids),
            "wanted": list(m.wanted),
            "likely": m.likely,
            "rank": self.rank,
            "rank_after": self.rank_after,
            "located": [list(x) for x in self.located],
            "candidates": list(self.candidates),
            "mentions": [dict(x) for x in self.mentions],
            "entry": json.loads(self.entry.to_json()) if self.entry else None,
            "trials": [dict(t) for t in self.trials],
            "case_added": self.case_added,
            "proposal": self.proposal,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ImproveReport:
    """One run: each miss's verdict, the case-file scores before and after, the metrics row."""

    verdicts: list[Verdict]
    before: FindEvalReport | None
    after: FindEvalReport | None
    row: dict
    applied: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "applied": self.applied,
            "row": self.row,
            "notes": self.notes,
            "verdicts": [v.to_dict() for v in self.verdicts],
        }

    def __str__(self) -> str:
        r = self.row
        lines = [
            f"{r['n_searches']} searches in the window, {r['n_misses']} misses "
            f"handled; zero-result rate {r['zero_rate']:.2f}"
        ]
        if self.before is not None:
            lines.append(
                f"cases: {r['cases']} scored  MRR {r['mrr_before']:.3f} -> "
                f"{r['mrr_after']:.3f}  recall@{r['k']} {r['recall_before']:.3f} -> "
                f"{r['recall_after']:.3f}"
            )
        for v in self.verdicts:
            m = v.miss
            ids = ",".join(m.query_ids) or "-"
            want = f" wanted {m.wanted[0]}" if m.wanted else ""
            rank = ""
            if m.wanted:
                rank = f" rank {v.rank or 'miss'}"
                if v.rank_after is not None and v.rank_after != v.rank:
                    rank += f" -> {v.rank_after}"
            lines.append(f"  {v.kind:<11} {ids}  {m.query!r}{want}{rank}")
            if v.entry is not None:
                lines.append(f"      ledger: {' -> '.join(v.entry.terms)}")
            if v.detail:
                lines.append(f"      {v.detail}")
        verb = "" if self.applied else "would be "
        lines.append(
            f"{r['entries_added']} ledger entries, {r['cases_added']} cases, "
            f"{r['proposals']} proposals {verb}added"
            + ("" if self.applied else " (dry run: ir improve --apply)")
        )
        lines.extend(f"note: {n}" for n in self.notes)
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Small pure helpers
# --------------------------------------------------------------------------- #


def name_of(artifact_id: str) -> str:
    """The plain name of an artifact id: no owner, ``@parent``, folder or extension."""
    s = str(artifact_id).split("@", 1)[0].rstrip("/")
    s = s.rsplit("/", 1)[-1]
    stem, dot, ext = s.rpartition(".")
    if dot and stem and ext.isalnum() and len(ext) <= 4:
        s = stem
    return s


def _name_key(artifact_id: str) -> str:
    return re.sub(r"[-_\s]+", "-", name_of(artifact_id).casefold())


def _words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text or "")]


def gap_words(query: str, item_text: str) -> list[str]:
    """The query's content words that the wanted item's text lacks, in query order."""
    have = set(_words(item_text))
    out: list[str] = []
    for w in _words(query):
        if w not in STOPWORDS and w not in have and w not in out:
            out.append(w)
    return out


def _rank_better(new: int | None, old: int | None) -> bool:
    return new is not None and (old is None or new < old)


def _epoch_now() -> float:
    return time.time()


# --------------------------------------------------------------------------- #
# Collecting misses
# --------------------------------------------------------------------------- #


def collect_misses(report: Any, *, max_misses: int = DFLT_MAX_MISSES) -> list[Miss]:
    """The misses of a :class:`~ir.querylog.MissReport`, feedback first, each search once.

    Feedback with ``wanted`` ids gives one miss per wanted id; a chain gives one miss
    (its first query, the last search's top hit as ``likely``); a failed search gives
    one miss unless feedback or a chain already covers it.
    """
    out: list[Miss] = []
    seen: set[str] = set()

    def scope_of(rec):
        return ",".join(rec.get("scopes") or []) or None

    for f in report.feedback:
        search = f.get("search") or {}
        qid = f.get("query_id")
        if not search.get("query"):
            continue
        for wanted in f.get("wanted") or []:
            out.append(
                Miss(
                    query=search["query"],
                    signal="feedback",
                    wanted=(wanted,),
                    scope=scope_of(search),
                    query_ids=(qid,),
                )
            )
        if not f.get("wanted"):
            out.append(
                Miss(
                    query=search["query"],
                    signal="feedback",
                    scope=scope_of(search),
                    query_ids=(qid,),
                )
            )
        seen.add(qid)
    for chain in report.chains:
        ids = tuple(r["query_id"] for r in chain)
        if seen & set(ids):  # feedback already says what was wanted
            continue
        last = chain[-1]
        likely = (last.get("hits") or [{}])[0].get("id") if last.get("hits") else None
        out.append(
            Miss(
                query=chain[0].get("query") or "",
                signal="chain",
                scope=scope_of(chain[0]),
                query_ids=ids,
                likely=likely,
            )
        )
        seen.update(ids)
    for r in report.failed:
        if r["query_id"] in seen:
            continue
        out.append(
            Miss(
                query=r.get("query") or "",
                signal="failed",
                scope=scope_of(r),
                query_ids=(r["query_id"],),
            )
        )
        seen.add(r["query_id"])
    return out[:max_misses]


def _case_key(query: str, scope: str | None) -> str:
    return f"{scope or ''}|{query}"


def regressed_misses(
    before: FindEvalReport, previous_ranks: Mapping[str, int | None]
) -> list[Miss]:
    """Cases that rank worse than in the last run: their fix was lost."""
    out = []
    for row in before.rows:
        if not row["scored"] or not row["gold"]:
            continue
        key = _case_key(row["query"], row["scope"])
        if key not in previous_ranks:
            continue
        old, new = previous_ranks[key], row["rank"]
        if old is not None and (new is None or new > old):
            out.append(
                Miss(
                    query=row["query"],
                    signal="regressed",
                    wanted=tuple(row["gold"][0]),
                    scope=row["scope"],
                )
            )
    return out


# --------------------------------------------------------------------------- #
# Where things are: locating the wanted id, close names, mentions
# --------------------------------------------------------------------------- #


class _Corpora:
    """Every built corpus of every scope, opened once and indexed by artifact id."""

    def __init__(self, scopes: Mapping[str, Any], open_corpus: Callable[[str], Any]):
        self._names = []
        for s in scopes.values():
            self._names.extend(c for c in s.corpora if c not in self._names)
        self._open = open_corpus
        self._opened: dict[str, Any] | None = None
        self._texts: dict[str, dict[str, list[str]]] = {}

    @property
    def opened(self) -> dict[str, Any]:
        if self._opened is None:
            self._opened = {}
            for n in self._names:
                try:
                    c = self._open(n)
                except Exception:  # broken here: find reports it; skip
                    c = None
                if c is not None:
                    self._opened[n] = c
        return self._opened

    def texts(self, name: str) -> dict[str, list[str]]:
        """``{artifact_id: [surface texts]}`` of corpus ``name`` (read once)."""
        if name not in self._texts:
            by_id: dict[str, list[str]] = {}
            _ids, metas = self.opened[name].store.metas()
            for meta in metas:
                by_id.setdefault(meta["artifact_id"], []).append(meta.get("text") or "")
            self._texts[name] = by_id
        return self._texts[name]

    def locate(self, ids: Iterable[str]) -> list[tuple[str, str]]:
        """``(corpus, artifact_id)`` for every artifact named by ``ids``: same id or name."""
        ids = list(ids)
        exact = set(ids)
        keys = {_name_key(i) for i in ids}
        found = []
        for name in self.opened:
            for aid in self.texts(name):
                if aid in exact or _name_key(aid) in keys:
                    found.append((name, aid))
        return found

    def close_names(
        self, wanted: str, *, cutoff: float = DFLT_ALIAS_CUTOFF
    ) -> list[str]:
        """Indexed artifact ids whose name is close to ``wanted``'s (a rename?)."""
        key = _name_key(wanted)
        by_key: dict[str, str] = {}
        for name in self.opened:
            for aid in self.texts(name):
                by_key.setdefault(_name_key(aid), aid)
        close = difflib.get_close_matches(key, list(by_key), n=3, cutoff=cutoff)
        return [by_key[k] for k in close if k != key]

    def item_text(self, corpus: str, artifact_id: str) -> str:
        return "\n".join(self.texts(corpus).get(artifact_id, []))

    def mentions(self, term: str, *, k: int = 5) -> list[dict]:
        """Indexed artifacts whose text names ``term`` as a whole word (lexical search)."""
        from .miss import _mentions

        needle = term.casefold()
        out = []
        for name, corpus in self.opened.items():
            try:
                hits = corpus.search(term, k=k, mode="lexical")
            except Exception:
                continue
            for h in hits:
                if _mentions((h.text or "").casefold(), needle):
                    meta = h.metadata or {}
                    path = (
                        meta.get("path")
                        or meta.get("local_path")
                        or meta.get("skill_path")
                    )
                    out.append({"corpus": name, "id": h.artifact_id, "path": path})
        return out[:k]


# --------------------------------------------------------------------------- #
# Proposals: what only a person can fix
# --------------------------------------------------------------------------- #


def proposal_of(verdict: Verdict) -> dict:
    """The proposal a verdict implies, in ir's own words (a plain dict)."""
    m = verdict.miss
    return {
        "kind": verdict.kind,
        "query": m.query,
        "scope": m.scope,
        "query_ids": list(m.query_ids),
        "wanted": m.wanted[0] if m.wanted else None,
        "candidates": list(verdict.candidates),
        "mentions": [dict(x) for x in verdict.mentions],
        "detail": verdict.detail,
    }


def desk_item(proposal: Mapping[str, Any], *, raised_by: str = "ir-improve") -> dict:
    """A proposal as a desk Item (the ``equerry`` contract's fields), not yet validated.

    The ``dedupe_key`` names the kind and the wanted id, so a miss that recurs every
    week merges into the open item instead of adding another; the query ids and the
    evidence ride in ``ext.ir``.

    >>> item = desk_item({"kind": "index_gap", "wanted": "acme/widget", "query": "q"})
    >>> item["dedupe_key"], item["labels"]
    ('ir-improve:index_gap:acme/widget', ['search-miss', 'index_gap'])
    """
    kind, wanted = proposal["kind"], proposal.get("wanted") or proposal["query"]
    if kind == STALE_ALIAS:
        close = ", ".join(proposal.get("candidates") or []) or "a renamed thing"
        title = f"Search knows no {wanted!r}; it may now be {close}"
        ask = (
            f"Confirm what {wanted!r} is called now, and update the notes or registries "
            f"that still use the old name."
        )
    else:
        title = f"Search cannot find {wanted!r}: no index holds it"
        ask = (
            f"Say where {wanted!r} lives so it can be indexed (a scope or corpus for "
            f"ir find), or that it should stay out of search."
        )
    n = len(proposal.get("query_ids") or []) or 1
    why_now = f"{n} search(es) wanted it and missed: {proposal['query']!r}."
    links = [
        {"label": m.get("id") or m.get("path"), "url": f"file://{m['path']}"}
        for m in proposal.get("mentions") or []
        if m.get("path")
    ]
    return {
        "dedupe_key": f"ir-improve:{kind}:{wanted}",
        "title": title,
        "ask": ask,
        "why_now": why_now,
        "raised_by": raised_by,
        "source": raised_by,
        "band": "review",
        "severity": "fyi",
        "labels": ["search-miss", kind],
        "links": links,
        "ext": {"ir": {k: v for k, v in proposal.items() if v not in (None, [], "")}},
    }


def jsonl_proposer(path: str | Path) -> Callable[[Mapping[str, Any]], dict]:
    """A proposer that appends each proposal as one JSON line to ``path``."""
    from .querylog import JsonlLog

    log = JsonlLog(path)

    def propose(proposal: Mapping[str, Any]) -> dict:
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        record.update(proposal)
        log.append(record)
        return {"recorded": str(path)}

    return propose


def equerry_proposer(
    *, rootdir: str | Path | None = None, machine: str | None = None
) -> Callable[[Mapping[str, Any]], dict]:
    """A proposer that submits each proposal to the ``equerry`` desk as an Item.

    Uses equerry's own verb (``equerry.verbs.submit``), which validates the Item
    against equerry's schema and merges a recurring proposal into its open item.
    """
    from equerry.store import mk_desk
    from equerry.verbs import submit

    desk = mk_desk(rootdir)

    def propose(proposal: Mapping[str, Any]) -> dict:
        out = submit(desk, desk_item(proposal), machine=machine)
        return {"desk_item": out["item"]["id"], "created": out["created"]}

    return propose


def default_proposer() -> Callable[[Mapping[str, Any]], dict]:
    """The desk (``equerry``) when installed, else ``<data dir>/improve_proposals.jsonl``."""
    try:
        return equerry_proposer()
    except ImportError:
        from .config import data_dir

        return jsonl_proposer(data_dir() / "improve_proposals.jsonl")


# --------------------------------------------------------------------------- #
# Files the run appends to
# --------------------------------------------------------------------------- #


def metrics_path() -> Path:
    """One JSON line per run: ``$IR_IMPROVE_METRICS`` or ``<data dir>/improve_metrics.jsonl``."""
    env = os.environ.get("IR_IMPROVE_METRICS")
    if env:
        return Path(env).expanduser()
    from .config import data_dir

    return data_dir() / "improve_metrics.jsonl"


def _last_row(path: Path) -> dict:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    for line in reversed(lines):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return {}


def _append_json(path: Path, record: Mapping[str, Any]) -> None:
    from .querylog import JsonlLog

    JsonlLog(path).append(record)


def add_case(
    path: str | Path,
    query: str,
    gold: Sequence[str],
    *,
    scope: str | None = None,
    note: str = "",
) -> bool:
    """Append a find case (one target, its aliases) unless the query is already a case."""
    p = Path(path)
    if p.is_file():
        for c in load_find_cases(p):
            if c.query == query and (c.scope or None) == (scope or None):
                return False
    record = {"query": query, "gold": [list(dict.fromkeys(gold))]}
    if scope:
        record["scope"] = scope
    if note:
        record["note"] = note
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return True


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def _replay_ledger(ledger, corpora: _Corpora, *, apply: bool, notes: list) -> dict:
    """Re-test ledger entries on their corpora; ``{verdict: count}``."""
    from .synonyms_eval import replay_ledger

    names = set()
    for e in load_synonyms(ledger, include_demoted=True):
        corpus = (e.provenance or {}).get("corpus") or e.corpus
        if corpus:
            names.add(corpus)
    counts: Counter = Counter()
    for name in sorted(names):
        corpus = corpora.opened.get(name)
        if corpus is None:
            continue
        try:
            verdicts = replay_ledger(corpus, path=ledger, apply=apply)
        except Exception as e:  # a replay that cannot run is reported, not fatal
            notes.append(f"ledger replay on {name} failed: {type(e).__name__}: {e}")
            continue
        counts.update(v.verdict for v in verdicts)
    return dict(counts)


def improve(
    *,
    since: str | float = "7d",
    window: str | float = "5m",
    apply: bool = False,
    k: int = DFLT_IMPROVE_K,
    mode: str | None = None,
    log: QueryLog | None = None,
    ledger: str | Path | None = None,
    cases: str | Path | None = None,
    metrics: str | Path | None = None,
    propose: Callable[[Mapping[str, Any]], Any] | None = None,
    replay: bool = True,
    fixed_rank: int = DFLT_FIXED_RANK,
    max_misses: int = DFLT_MAX_MISSES,
    max_word_trials: int = DFLT_MAX_WORD_TRIALS,
    scopes: Mapping[str, Any] | None = None,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    now: float | None = None,
    **find_kw: Any,
) -> ImproveReport:
    """One improvement run over the misses of the last ``since`` (see the module doc).

    ``apply=False`` (default) measures and reports without writing. ``log``, ``ledger``,
    ``cases`` (default: the install's ``find_cases.jsonl``), ``metrics`` and
    ``propose`` (default: :func:`default_proposer`) are where it reads and writes;
    ``scopes``, ``open_corpus``, ``mode`` and ``find_kw`` go to every ``find`` it runs.
    """
    from .scopes import load_scopes

    started = time.perf_counter()
    now = _epoch_now() if now is None else now
    log = default_log() if log is None else log
    cases_file = Path(cases) if cases is not None else local_cases_path()
    metrics_file = Path(metrics) if metrics is not None else metrics_path()
    scopes = load_scopes() if scopes is None else scopes
    find_kw = {
        "scopes": scopes,
        "open_corpus": open_corpus,
        "mode": mode,
        "budget_s": 0,
        **find_kw,
    }
    corpora = _Corpora(scopes, open_corpus)
    notes: list[str] = []

    replayed = (
        _replay_ledger(ledger, corpora, apply=apply, notes=notes) if replay else {}
    )
    entries = load_synonyms(ledger)

    case_list: list[FindCase] = (
        load_find_cases(cases_file) if cases_file.is_file() else []
    )
    before = (
        evaluate_find(
            case_list, k=k, formulate=make_synonym_formulator(entries), **find_kw
        )
        if case_list
        else None
    )
    previous = _last_row(metrics_file).get("ranks") or {}

    report = misses(log, since=since, window=window, now=now)
    todo = collect_misses(report, max_misses=max_misses)
    if before is not None:
        todo = regressed_misses(before, previous) + todo

    current = before
    verdicts: list[Verdict] = []
    for miss in todo:
        v = _handle(
            miss,
            entries=entries,
            case_list=case_list,
            current=current,
            corpora=corpora,
            k=k,
            fixed_rank=fixed_rank,
            max_word_trials=max_word_trials,
            find_kw=find_kw,
        )
        if v.entry is not None:
            entries = [*entries, v.entry]
            current = v.trials[-1].get("_report", current)
        verdicts.append(v)

    after = current
    verdicts = [_strip_reports(v) for v in verdicts]
    verdicts = _write(
        verdicts,
        apply=apply,
        ledger=ledger,
        cases_file=cases_file,
        propose=propose,
        notes=notes,
    )

    n_searches = report.n_searches
    zero = sum(r.get("outcome") in ("zero", "abstained") for r in report.failed)
    kinds = Counter(v.kind for v in verdicts)
    row = {
        "ts": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "since": str(since),
        "mode": mode or "scope defaults",
        "k": k,
        "n_searches": n_searches,
        "zero_rate": (zero / n_searches) if n_searches else 0.0,
        "n_misses": len(verdicts),
        "kinds": dict(kinds),
        "cases": before.n_scored if before else 0,
        "mrr_before": before.mrr if before else None,
        "recall_before": before.recall_at_k if before else None,
        "mrr_after": after.mrr if after else None,
        "recall_after": after.recall_at_k if after else None,
        "entries_added": sum(v.entry is not None for v in verdicts),
        "cases_added": sum(v.case_added for v in verdicts),
        "proposals": sum(v.kind in PROPOSAL_KINDS for v in verdicts),
        "regressed": sum(v.miss.signal == "regressed" for v in verdicts),
        "ledger_replay": replayed,
        "seconds": round(time.perf_counter() - started, 1),
        "ranks": {
            _case_key(r["query"], r["scope"]): r["rank"]
            for r in (after.rows if after else [])
            if r["scored"]
        },
    }
    if apply:
        _append_json(metrics_file, row)
    return ImproveReport(verdicts, before, after, row, apply, notes)


def _strip_reports(v: Verdict) -> Verdict:
    """Drop the eval reports kept on trials while choosing (they are not data)."""
    if not any("_report" in t for t in v.trials):
        return v
    trials = tuple({k: x for k, x in t.items() if k != "_report"} for t in v.trials)
    return replace(v, trials=trials)


def _handle(
    miss: Miss,
    *,
    entries: list[SynonymEntry],
    case_list: list[FindCase],
    current: FindEvalReport | None,
    corpora: _Corpora,
    k: int,
    fixed_rank: int,
    max_word_trials: int,
    find_kw: Mapping[str, Any],
) -> Verdict:
    """Replay one miss, classify it, and for ``ranked_low`` choose a ledger entry."""
    formulate = make_synonym_formulator(entries)
    result = find(
        miss.query, scope=miss.scope, k=k, log=None, formulate=formulate, **find_kw
    )
    if not miss.wanted:
        top = result.hits[0].id if result.hits else None
        if miss.likely:
            detail = f"likely answer (the chain's last search): {miss.likely}"
        elif result.outcome == "hits":
            detail = f"returns hits now (top: {top}); judge whether it is the answer"
        else:
            detail = f"still {result.outcome}"
        return Verdict(miss, UNJUDGED, detail=detail)

    located = corpora.locate(miss.wanted)
    aliases = tuple(dict.fromkeys([*miss.wanted, *(aid for _, aid in located)]))
    rank = _target_ranks(result.hits, [aliases])[0]
    if rank is not None and rank <= fixed_rank:
        return Verdict(miss, FIXED, rank=rank, located=tuple(located))
    if not located:
        wanted = miss.wanted[0]
        close = corpora.close_names(wanted)
        mentions = tuple(corpora.mentions(name_of(wanted)))
        if close:
            detail = f"no {wanted!r} indexed; close names: {', '.join(close)}"
            return Verdict(
                miss,
                STALE_ALIAS,
                candidates=tuple(close),
                mentions=mentions,
                detail=detail,
            )
        detail = f"no corpus holds {wanted!r}" + (
            f"; named in {len(mentions)} indexed item(s)" if mentions else ""
        )
        return Verdict(miss, INDEX_GAP, mentions=mentions, detail=detail)

    corpus, aid = located[0]
    text = corpora.item_text(corpus, aid)
    target = name_of(aid)
    # Each entry adds the item's name next to a query word (it does not replace the
    # word): a variant about as long as the query scores on the query's scale, so the
    # fused ranking can lift the item; a bare name would score far below the original.
    words = gap_words(miss.query, text)[:max_word_trials]
    candidates = [(w, f"{w} {target}") for w in words]
    candidates.append((miss.query, f"{miss.query} {target}"))
    trials: list[dict] = []
    best: dict | None = None
    for terms in candidates:
        trial = _trial(
            miss,
            terms,
            corpus=corpus,
            aid=aid,
            aliases=aliases,
            rank=rank,
            entries=entries,
            case_list=case_list,
            current=current,
            k=k,
            find_kw=find_kw,
        )
        trials.append(trial)
        if trial["kept"] and (best is None or trial["rank"] < best["rank"]):
            best = trial
        if best is not None and best["rank"] <= fixed_rank:
            break  # at the top: no later candidate can do better
    entry = best["_entry"] if best else None
    for t in trials:
        t.pop("_entry", None)
        if t is not best:
            t["kept"] = False
            t.pop("_report", None)
    if best is not None:
        trials.remove(best)
        trials.append(best)  # the kept trial last: the run reads its eval report
        return Verdict(
            miss,
            RANKED_LOW,
            rank=rank,
            rank_after=best["rank"],
            located=tuple(located),
            entry=entry,
            trials=tuple(trials),
        )
    return Verdict(
        miss,
        RANKED_LOW,
        rank=rank,
        located=tuple(located),
        trials=tuple(trials),
        detail="no ledger entry raised it without lowering the cases; judge it (search-improve)",
    )


def _trial(
    miss, terms, *, corpus, aid, aliases, rank, entries, case_list, current, k, find_kw
) -> dict:
    """Try one ledger entry: replay the miss, then (if it helped) the case file."""
    entry = SynonymEntry(
        terms=tuple(terms),
        oneway=True,
        note=f"ir improve: {miss.query_ids[0] if miss.query_ids else miss.signal}",
        added=date.today().isoformat(),
        corpus=corpus,
        provenance={
            "miss_query": miss.query,
            "found_ids": [aid],
            "corpus": corpus,
            "query_ids": list(miss.query_ids),
            "by": "ir improve",
        },
        verified=1,
    )
    formulate = make_synonym_formulator([*entries, entry])
    result = find(
        miss.query, scope=miss.scope, k=k, log=None, formulate=formulate, **find_kw
    )
    new_rank = _target_ranks(result.hits, [aliases])[0]
    trial = {"terms": list(terms), "rank": new_rank, "kept": False, "_entry": entry}
    if not _rank_better(new_rank, rank):
        trial["why"] = "the miss did not rank higher"
        return trial
    if current is None:
        trial["kept"] = True
        return trial
    after = evaluate_find(case_list, k=k, formulate=formulate, **find_kw)
    trial.update(mrr=after.mrr, recall=after.recall_at_k)
    if (
        after.mrr + EPSILON < current.mrr
        or after.recall_at_k + EPSILON < current.recall_at_k
    ):
        trial["why"] = "the cases dropped"
        return trial
    trial["kept"] = True
    trial["_report"] = after
    return trial


def _write(verdicts, *, apply, ledger, cases_file, propose, notes) -> list[Verdict]:
    """Write entries, cases and proposals (``apply``); mark what was (or would be) added."""
    out = []
    proposer = None
    for v in verdicts:
        m = v.miss
        case_added = False
        if m.wanted and m.signal != "regressed":
            gold = [*m.wanted, *(aid for _, aid in v.located)]
            note = (
                f"from {', '.join(m.query_ids) or m.signal} (ir improve {date.today()})"
            )
            if apply:
                case_added = add_case(
                    cases_file, m.query, gold, scope=m.scope, note=note
                )
            else:
                known = cases_file.is_file() and any(
                    c.query == m.query and (c.scope or None) == (m.scope or None)
                    for c in load_find_cases(cases_file)
                )
                case_added = not known
        if v.entry is not None and apply:
            e = v.entry
            add_synonyms(
                e.terms,
                note=e.note,
                oneway=e.oneway,
                corpus=e.corpus,
                provenance=e.provenance,
                path=ledger,
                verified=e.verified,
            )
        proposal = None
        if v.kind in PROPOSAL_KINDS:
            proposal = proposal_of(v)
            if apply:
                try:
                    proposer = proposer or propose or default_proposer()
                    proposal = {**proposal, "recorded": proposer(proposal)}
                except Exception as e:  # a desk that refuses is reported, not fatal
                    notes.append(f"proposal not recorded ({type(e).__name__}: {e})")
        out.append(replace(v, case_added=case_added, proposal=proposal))
    return out


__all__ = [
    "FIXED",
    "RANKED_LOW",
    "STALE_ALIAS",
    "INDEX_GAP",
    "UNJUDGED",
    "Miss",
    "Verdict",
    "ImproveReport",
    "improve",
    "collect_misses",
    "regressed_misses",
    "gap_words",
    "name_of",
    "add_case",
    "desk_item",
    "proposal_of",
    "jsonl_proposer",
    "equerry_proposer",
    "default_proposer",
    "metrics_path",
    "MISS_OUTCOMES",
    "DFLT_K",
]
