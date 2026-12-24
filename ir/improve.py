"""``improve``: turn the query log's misses into fixes, measured before and after.

``ir find`` logs every search and ``ir feedback`` / ``ir misses`` say which ones missed
(:mod:`ir.querylog`). :func:`improve` is the maintenance run that acts on that report,
between searches, the way :func:`ir.synonyms_eval.replay_ledger` does for the ledger:
it changes ir's own data (the synonym ledger, the install's find cases, a metrics
file) and hands what only a person can fix to a ``propose=`` seam. It holds no
per-query back-edge: ``find`` and ``discover`` stay single-shot (ir/raglab boundary).

One run:

1. **Re-test the ledger**: each entry with provenance is judged again, ``improve``'s
   own the way they were admitted (their miss in ``find``), the others by
   ``synonyms-replay``; an entry that stopped helping is demoted.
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
   ir's own JSON-lines file; :func:`equerry_proposer` submits desk Items instead, on
   the desk's writer of record).
7. **Measure**: append one metrics row (cases, MRR and recall@k before and after,
   zero-result rate, entries, cases, proposals).

It never imports ``raglab``, and optional packages (``equerry``) only lazily, inside
the proposer that needs them.

Nothing is written without ``apply=True`` (``ir improve --apply``); a dry run does
the same measuring and says what it would write.

>>> name_of("acme/widgetlib"), name_of("some-skill@parent"), name_of("some-agent.md")
('widgetlib', 'some-skill', 'some-agent')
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
    FindCase,
    FindEvalReport,
    add_find_case,
    evaluate_find,
    find,
    has_find_case,
    load_find_cases,
    local_cases_path,
    open_built_corpus,
    target_ranks,
)
from .querylog import QueryLog, default_log, misses
from .synonyms import (
    ACTIVE,
    DEMOTED,
    SynonymEntry,
    add_synonyms,
    load_synonyms,
    make_synonym_formulator,
    update_entries,
)
from .synonyms_eval import DFLT_EPSILON as EPSILON
from .synonyms_eval import EntryVerdict, apply_verdicts

#: Miss classes.
FIXED, RANKED_LOW, STALE_ALIAS, INDEX_GAP, UNJUDGED, ERROR = (
    "fixed",
    "ranked_low",
    "stale_alias",
    "index_gap",
    "unjudged",
    "error",
)

#: Classes a person must act on: they go to ``propose=``.
PROPOSAL_KINDS = (INDEX_GAP, STALE_ALIAS)

#: Depth of the replays and of the eval guard (recall@k): a wanted item below it is lost.
DFLT_IMPROVE_K = 10

#: A wanted item at this rank or better counts as found (nothing to fix).
DFLT_FIXED_RANK = 1

#: Most misses handled per run (each may cost an eval of the case file per trial).
DFLT_MAX_MISSES = 50

#: Single-word ledger entries tried per miss, after the whole-query entry. Off by
#: default: a word entry expands every query holding that word, and the case file
#: cannot see the queries it does not hold, so unattended runs write only whole-query
#: entries; generalizing is for the person or agent running the loop.
DFLT_MAX_WORD_TRIALS = 0

#: Scored cases needed before any ledger entry is kept: no guard, no entry.
DFLT_MIN_CASES = 3

#: Names too common to identify one thing by name alone.
GENERIC_NAMES = frozenset(
    "readme skill index init __init__ main utils util config setup changelog "
    "license notes todo docs test tests".split()
)

#: Shortest name a "close name" (a rename) may be judged on: ``ir`` vs ``irc`` is noise.
MIN_ALIAS_NAME_CHARS = 4

#: How close a name must be (``difflib`` ratio) to count as a renamed thing.
DFLT_ALIAS_CUTOFF = 0.8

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
        if r.get("cut_short"):
            lines.append(
                "not answered in time: "
                + ", ".join(
                    f"{scope} in {n} of {r['n_searches']} searches"
                    for scope, n in sorted(r["cut_short"].items())
                )
                + ". `ir word-index NAME` keeps a large corpus's word index on disk"
            )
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


def _owner(artifact_id: str) -> str | None:
    """The ``owner`` of an ``owner/name`` id (``None`` for a bare name or a path)."""
    parts = str(artifact_id).split("@", 1)[0].split("/")
    return parts[0].casefold() if len(parts) == 2 else None


def _same_thing_by_name(wanted: str, aid: str) -> bool:
    """``aid`` is ``wanted`` by name: same name, not a generic one, owners not in conflict."""
    key = _name_key(wanted)
    if key in GENERIC_NAMES or key != _name_key(aid):
        return False
    w, a = _owner(wanted), _owner(aid)
    return w is None or a is None or w == a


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

    def locate(
        self, ids: Iterable[str], *, corpora: Iterable[str] | None = None
    ) -> list[tuple[str, str]]:
        """``(corpus, artifact_id)`` for the artifact ``ids`` name, in ``corpora`` (all).

        The exact id first. Failing that, the same name (``widget`` for
        ``acme/widget``), but only when exactly one indexed artifact has it, the name
        is not a generic one (README, SKILL...), and the owners do not conflict:
        an ambiguous name locates nothing rather than the wrong thing.
        """
        ids = list(ids)
        names = [n for n in (corpora or self.opened) if n in self.opened]
        exact = [(n, aid) for n in names for aid in self.texts(n) if aid in ids]
        if exact:
            return exact
        by_name = [
            (n, aid)
            for n in names
            for aid in self.texts(n)
            if any(_same_thing_by_name(w, aid) for w in ids)
        ]
        return by_name if len({aid for _, aid in by_name}) == 1 else []

    def close_names(
        self, wanted: str, *, cutoff: float = DFLT_ALIAS_CUTOFF
    ) -> list[str]:
        """Indexed artifact ids whose name is close to ``wanted``'s (a rename?)."""
        key = _name_key(wanted)
        if len(key) < MIN_ALIAS_NAME_CHARS or key in GENERIC_NAMES:
            return []
        owner = _owner(wanted)
        by_key: dict[str, str] = {}
        for name in self.opened:
            for aid in self.texts(name):
                k = _name_key(aid)
                if len(k) < MIN_ALIAS_NAME_CHARS:
                    continue
                if owner and _owner(aid) and _owner(aid) != owner:
                    continue
                by_key.setdefault(k, aid)
        close = difflib.get_close_matches(key, list(by_key), n=3, cutoff=cutoff)
        return [by_key[k] for k in close if k != key]

    def item_text(self, corpus: str, artifact_id: str) -> str:
        return "\n".join(self.texts(corpus).get(artifact_id, []))

    def mentions(self, term: str, *, k: int = 5) -> list[dict]:
        """Indexed artifacts whose text names ``term`` as a whole word (lexical search)."""
        from .miss import mentions_term

        needle = term.casefold()
        out = []
        for name, corpus in self.opened.items():
            try:
                hits = corpus.search(term, k=k, mode="lexical")
            except Exception:
                continue
            for h in hits:
                if mentions_term((h.text or "").casefold(), needle):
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


def _key_hash(wanted: str) -> str:
    """A short, file-name-safe key for one wanted thing (case and separators folded)."""
    import hashlib

    return hashlib.sha1(
        _name_key(wanted).encode() + str(_owner(wanted)).encode()
    ).hexdigest()[:16]


def desk_item(proposal: Mapping[str, Any], *, raised_by: str = "ir-improve") -> dict:
    """A proposal as a desk Item (the ``equerry`` contract's fields), not yet validated.

    The ``dedupe_key`` names the kind and the wanted id, so a miss that recurs every
    week merges into the open item instead of adding another; the query ids and the
    evidence ride in ``ext.ir``.

    >>> item = desk_item({"kind": "index_gap", "wanted": "acme/widget", "query": "q"})
    >>> item["dedupe_key"].startswith("ir-improve:index_gap:"), item["labels"]
    (True, ['search-miss', 'index_gap'])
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
        {"label": m.get("id") or m.get("path"), "url": Path(m["path"]).as_uri()}
        for m in proposal.get("mentions") or []
        if m.get("path")
    ]
    return {
        "dedupe_key": f"ir-improve:{kind}:{_key_hash(wanted)}",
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


def proposals_path() -> Path:
    """Proposals in ir's own words: ``$IR_IMPROVE_PROPOSALS`` or ``<data dir>/improve_proposals.jsonl``."""
    env = os.environ.get("IR_IMPROVE_PROPOSALS")
    if env:
        return Path(env).expanduser()
    from .config import data_dir

    return data_dir() / "improve_proposals.jsonl"


def default_proposer() -> Callable[[Mapping[str, Any]], dict]:
    """ir's own JSON-lines file of proposals (:func:`proposals_path`).

    A desk reads that file through its own adapter, or a run on the desk's writer of
    record passes ``propose=equerry_proposer()`` (``ir improve --desk``): only that
    machine may submit desk Items.
    """
    return jsonl_proposer(proposals_path())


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


add_case = add_find_case  # a find case file is find's: see ir.find


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


BY_IMPROVE = "ir improve"


def _is_own(entry: SynonymEntry) -> bool:
    return (entry.provenance or {}).get("by") == BY_IMPROVE


def _find_rank(query, aliases, formulate, *, scope, k, find_kw) -> int | None:
    r = find(query, scope=scope, k=k, log=None, formulate=formulate, **find_kw)
    return target_ranks(r.hits, [tuple(aliases)])[0]


def _judge_own(entry, active, *, k, find_kw) -> EntryVerdict:
    """Re-test one of ``improve``'s entries the way it was admitted: its miss in ``find``.

    ``helps`` when the found item ranks higher with the entry than without it;
    ``hurts`` when lower; ``no_effect`` otherwise (the item may rank first on its own
    now). An entry without a usable provenance is ``unverifiable``.
    """
    from .synonyms_eval import HELPS, HURTS, NO_EFFECT, UNVERIFIABLE

    prov = entry.provenance or {}
    query, found = prov.get("miss_query"), prov.get("found_ids") or []
    if not (isinstance(query, str) and query.strip() and found):
        return EntryVerdict(entry, UNVERIFIABLE)
    others = [e for e in active if e.terms != entry.terms]
    scope = prov.get("scope")
    without = _find_rank(
        query, found, make_synonym_formulator(others), scope=scope, k=k, find_kw=find_kw
    )
    withe = _find_rank(
        query,
        found,
        make_synonym_formulator([*others, entry]),
        scope=scope,
        k=k,
        find_kw=find_kw,
    )
    if _rank_better(withe, without):
        verdict = HELPS
    elif _rank_better(without, withe):
        verdict = HURTS
    else:
        verdict = NO_EFFECT
    return EntryVerdict(entry, verdict, without, withe)


def _retest_ledger(ledger, corpora: _Corpora, *, apply, k, find_kw, notes) -> dict:
    """Re-test every ledger entry with provenance; ``{verdict: count}``.

    ``improve``'s own entries are judged as they were admitted (:func:`_judge_own`);
    the others by :func:`ir.synonyms_eval.replay_entry` on their corpus. Verdicts
    apply as in ``ir synonyms-replay --apply`` (a win bumps ``verified``, a loss
    demotes).
    """
    from .synonyms_eval import replay_entry

    pool = load_synonyms(ledger, include_demoted=True)
    active = [e for e in pool if e.status == ACTIVE]
    verdicts = []
    for e in pool:
        try:
            if _is_own(e):
                verdicts.append(_judge_own(e, active, k=k, find_kw=find_kw))
                continue
            name = (e.provenance or {}).get("corpus") or e.corpus
            corpus = corpora.opened.get(name) if name else None
            if corpus is not None and e.provenance:
                verdicts.append(replay_entry(corpus, e))
        except Exception as error:  # a replay that cannot run is reported, not fatal
            notes.append(
                f"ledger re-test of {' / '.join(e.terms)} failed: "
                f"{type(error).__name__}: {error}"
            )
    if apply:
        update_entries(apply_verdicts(verdicts), ledger)
    return dict(Counter(v.verdict for v in verdicts))


# --------------------------------------------------------------------------- #
# Where misses come from (a seam: another source adds misses without new code here)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class MissBatch:
    """Misses to handle, with the window's search counts when the source knows them."""

    misses: list[Miss]
    n_searches: int | None = None
    n_zero: int = 0
    #: ``{scope: searches}`` in which the scope did not answer within its time budget
    cut_short: dict[str, int] = field(default_factory=dict)


def log_source(
    log: QueryLog | None = None,
    *,
    window: str | float = "5m",
    max_misses: int = DFLT_MAX_MISSES,
) -> Callable[..., MissBatch]:
    """The default miss source: :func:`ir.querylog.misses` over ``log`` (the install's)."""

    def source(*, since: str | float, now: float) -> MissBatch:
        report = misses(
            default_log() if log is None else log, since=since, window=window, now=now
        )
        zero = sum(r.get("outcome") in ("zero", "abstained") for r in report.failed)
        return MissBatch(
            collect_misses(report, max_misses=max_misses),
            report.n_searches,
            zero,
            report.cut_short,
        )

    return source


def improve(
    *,
    since: str | float = "7d",
    window: str | float = "5m",
    apply: bool = False,
    k: int = DFLT_IMPROVE_K,
    mode: str | None = None,
    log: QueryLog | None = None,
    source: Callable[..., MissBatch] | None = None,
    ledger: str | Path | None = None,
    cases: str | Path | None = None,
    metrics: str | Path | None = None,
    propose: Callable[[Mapping[str, Any]], Any] | None = None,
    replay: bool = True,
    fixed_rank: int = DFLT_FIXED_RANK,
    max_misses: int = DFLT_MAX_MISSES,
    max_word_trials: int = DFLT_MAX_WORD_TRIALS,
    min_cases: int = DFLT_MIN_CASES,
    scopes: Mapping[str, Any] | None = None,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    now: float | None = None,
    **find_kw: Any,
) -> ImproveReport:
    """One improvement run over the misses of the last ``since`` (see the module doc).

    ``apply=False`` (default) measures and reports without writing. ``source`` gives the
    misses (default: :func:`log_source` over ``log``, the install's query log);
    ``ledger``, ``cases`` (default: the install's ``find_cases.jsonl``), ``metrics``
    and ``propose`` (default: :func:`default_proposer`) are where it reads and
    writes; ``scopes``, ``open_corpus``, ``mode`` and ``find_kw`` go to every ``find``
    it runs.
    """
    from .scopes import load_scopes

    started = time.perf_counter()
    now = _epoch_now() if now is None else now
    source = (
        log_source(log, window=window, max_misses=max_misses)
        if source is None
        else source
    )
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
        _retest_ledger(ledger, corpora, apply=apply, k=k, find_kw=find_kw, notes=notes)
        if replay
        else {}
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

    batch = source(since=since, now=now)
    todo = list(batch.misses)
    if before is not None:
        todo = regressed_misses(before, previous) + todo
    todo = list({(m.query, m.wanted, m.scope): m for m in reversed(todo)}.values())[
        ::-1
    ]
    guarded = before is not None and before.n_scored >= min_cases
    if not guarded:
        notes.append(
            f"no ledger entries kept: {before.n_scored if before else 0} scored "
            f"case(s), {min_cases} needed to check that an entry costs nothing"
        )

    current = before
    verdicts: list[Verdict] = []
    for miss in todo:
        try:
            v = _handle(
                miss,
                entries=entries,
                case_list=case_list,
                current=current,
                corpora=corpora,
                k=k,
                fixed_rank=fixed_rank,
                max_word_trials=max_word_trials,
                guarded=guarded,
                find_kw=find_kw,
            )
        except Exception as e:  # one bad miss (a scope gone since) never ends the run
            v = Verdict(miss, ERROR, detail=f"{type(e).__name__}: {e}")
        if v.entry is not None:
            entries = [*entries, v.entry]
            # The fixed miss is a case from now on: later entries must not undo it.
            case_list = [
                *case_list,
                FindCase(miss.query, (_gold_of(v),), scope=miss.scope),
            ]
            current = evaluate_find(
                case_list, k=k, formulate=make_synonym_formulator(entries), **find_kw
            )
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

    n_searches, zero = batch.n_searches, batch.n_zero
    kinds = Counter(v.kind for v in verdicts)
    same = _scores(after.rows[: len(before.rows)], k) if before and after else None
    row = {
        "ts": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "since": str(since),
        "mode": mode or "scope defaults",
        "k": k,
        "n_searches": n_searches or 0,
        "zero_rate": (zero / n_searches) if n_searches else 0.0,
        "cut_short": dict(batch.cut_short),
        "n_misses": len(verdicts),
        "kinds": dict(kinds),
        "cases": before.n_scored if before else 0,
        "mrr_before": before.mrr if before else None,
        "recall_before": before.recall_at_k if before else None,
        # The same cases before and after; cases this run added are counted apart.
        "mrr_after": same[0] if same else None,
        "recall_after": same[1] if same else None,
        "cases_after": after.n_scored if after else 0,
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
    guarded: bool = True,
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

    from .scopes import resolve_scopes

    in_scope = (
        resolve_scopes(miss.scope, scopes=find_kw["scopes"]) if miss.scope else None
    )
    located = corpora.locate(miss.wanted, corpora=in_scope) or corpora.locate(
        miss.wanted
    )
    aliases = tuple(dict.fromkeys([*miss.wanted, *(aid for _, aid in located)]))
    rank = target_ranks(result.hits, [aliases])[0]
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
    if not guarded:
        return Verdict(
            miss,
            RANKED_LOW,
            rank=rank,
            located=tuple(located),
            detail="no entry tried: too few scored cases to guard it",
        )
    candidates = [(miss.query, f"{miss.query} {target}")]
    words = gap_words(miss.query, text)[:max_word_trials]
    candidates += [(w, f"{w} {target}") for w in words]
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
            "scope": miss.scope,
            "by": BY_IMPROVE,
        },
        verified=1,
    )
    formulate = make_synonym_formulator([*entries, entry])
    result = find(
        miss.query, scope=miss.scope, k=k, log=None, formulate=formulate, **find_kw
    )
    new_rank = target_ranks(result.hits, [aliases])[0]
    trial = {"terms": list(terms), "rank": new_rank, "kept": False, "_entry": entry}
    if not _rank_better(new_rank, rank):
        trial["why"] = "the miss did not rank higher"
        return trial
    after = evaluate_find(case_list, k=k, formulate=formulate, **find_kw)
    trial.update(mrr=after.mrr, recall=after.recall_at_k)
    worse = _cases_worse(current, after, target=aid)
    if (
        worse
        or after.mrr + EPSILON < current.mrr
        or after.recall_at_k + EPSILON < current.recall_at_k
    ):
        trial["why"] = "the cases dropped" + (f": {worse}" if worse else "")
        return trial
    trial["kept"] = True
    trial["_report"] = after
    return trial


def _record_entry(entry: SynonymEntry, ledger) -> None:
    """Append ``entry``, or re-activate the same terms if the ledger already holds them.

    A demoted entry admitted again (its case regressed and the trial won) goes back to
    active instead of gaining a duplicate line.
    """
    for old in load_synonyms(ledger, include_demoted=True):
        if old.terms == entry.terms and old.oneway == entry.oneway:
            if old.status == DEMOTED:
                new = replace(old, status=ACTIVE, verified=max(old.verified, 1))
                update_entries([(old, new)], ledger)
            return
    add_synonyms(
        entry.terms,
        note=entry.note,
        oneway=entry.oneway,
        corpus=entry.corpus,
        provenance=entry.provenance,
        path=ledger,
        verified=entry.verified,
    )


def _scores(rows: Sequence[Mapping[str, Any]], k: int) -> tuple[float, float]:
    """MRR and recall@k over the scored ``rows`` of a find eval (as :func:`evaluate_find`)."""
    rrs, rks = [], []
    for r in rows:
        if not r["scored"]:
            continue
        found = [x for x in r["target_ranks"] if x]
        rrs.append(1 / min(found) if found else 0.0)
        rks.append(sum(x <= k for x in found) / len(r["gold"]))
    n = len(rrs) or 1
    return sum(rrs) / n, sum(rks) / n


def _gold_of(v: Verdict) -> tuple[str, ...]:
    return tuple(dict.fromkeys([*v.miss.wanted, *(aid for _, aid in v.located)]))


def _cases_worse(before: FindEvalReport, after: FindEvalReport, *, target: str) -> str:
    """The first case the change hurt: a gold ranks lower, or ``target`` newly enters
    its top k above where its gold was (``""`` when none)."""
    for b, a in zip(before.rows, after.rows, strict=False):
        if not b["scored"]:
            continue
        old, new = b["rank"], a["rank"]
        if old is not None and (new is None or new > old):
            return f"{b['query']!r} rank {old} -> {new or 'miss'}"
        if (
            target not in b["top"]
            and target in a["top"]
            and target not in {g for t in b["gold"] for g in t}
        ):
            return f"{b['query']!r} now shows {target}"
    return ""


def _write(verdicts, *, apply, ledger, cases_file, propose, notes) -> list[Verdict]:
    """Write entries, cases and proposals (``apply``); mark what was (or would be) added."""
    out = []
    proposer = None
    for v in verdicts:
        m = v.miss
        case_added = False
        if m.wanted and m.signal != "regressed" and v.kind != ERROR:
            gold = list(_gold_of(v))
            note = (
                f"from {', '.join(m.query_ids) or m.signal} (ir improve {date.today()})"
            )
            if apply:
                case_added = add_find_case(
                    cases_file, m.query, gold, scope=m.scope, note=note
                )
            else:
                case_added = not has_find_case(cases_file, m.query, scope=m.scope)
        if v.entry is not None and apply:
            _record_entry(v.entry, ledger)
        proposal = None
        if v.kind in PROPOSAL_KINDS:
            proposal = proposal_of(v)
            if apply:
                proposer = proposer or propose or default_proposer()
                try:
                    proposal = {**proposal, "recorded": proposer(proposal)}
                except Exception as e:  # a desk that refuses: keep it in ir's own file
                    notes.append(
                        f"proposal kept in {proposals_path()} "
                        f"(the proposer failed: {type(e).__name__}: {e})"
                    )
                    proposal = {**proposal, "recorded": default_proposer()(proposal)}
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
    "MissBatch",
    "log_source",
    "proposals_path",
    "desk_item",
    "proposal_of",
    "jsonl_proposer",
    "equerry_proposer",
    "default_proposer",
    "metrics_path",
]
