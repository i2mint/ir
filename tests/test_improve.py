"""``ir improve``: misses replayed, classified, fixed under the eval guard, proposed, measured.

Hermetic: a tiny records corpus built with the ``light`` embedder under temporary
``IR_*`` directories, searched lexically; every file the run writes is a temp path.
"""

from __future__ import annotations

import json

import pytest

import ir
import ir.find
from ir.find import add_find_case as add_case
from ir.find import find
from ir.improve import (
    FIXED,
    INDEX_GAP,
    RANKED_LOW,
    STALE_ALIAS,
    UNJUDGED,
    Miss,
    collect_misses,
    desk_item,
    improve,
    name_of,
)
from ir.querylog import MemoryLog, log_feedback, misses
from ir.scopes import Scope
from ir.synonyms import load_synonyms

REPOS = [
    ("acme/widgetlib", "widgetlib: render widgets as svg thumbnails in the browser"),
    ("acme/bakery", "bakery: cake recipes, oven timings and flour ratios"),
    ("acme/coffee", "coffee: espresso maker timers and grind settings"),
    ("acme/sigils", "sigils: deterministic identicon images from a seed"),
]


@pytest.fixture
def world(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setenv("IR_QUERY_LOG", str(tmp_path / "querylog.jsonl"))
    monkeypatch.setenv("IR_SCOPES", str(tmp_path / "scopes.toml"))
    monkeypatch.setenv("IR_SYNONYMS", str(tmp_path / "synonyms.jsonl"))
    records = [{"id": i, "text": t} for i, t in REPOS]
    ir.registry.register("t_repos", "records", fetcher="unused:records")
    ir.build(
        ir.CorpusSource.from_records(name="t_repos", fetcher=lambda: records),
        embedder="light",
    )
    scopes = {"repos": Scope("repos", ("t_repos",), mode="lexical")}
    proposals: list = []
    files = {
        "ledger": tmp_path / "synonyms.jsonl",
        "cases": tmp_path / "find_cases.jsonl",
        "metrics": tmp_path / "metrics.jsonl",
    }
    add_case(files["cases"], "cake recipes", ["acme/bakery"], scope="repos")
    add_case(files["cases"], "espresso timers", ["acme/coffee"], scope="repos")
    add_case(files["cases"], "svg widget thumbnails", ["acme/widgetlib"], scope="repos")

    def run(log, **kw):
        return improve(
            log=log,
            scopes=scopes,
            propose=lambda p: proposals.append(p) or {"ok": True},
            **{k: str(v) for k, v in files.items()},
            **kw,
        )

    return {"scopes": scopes, "run": run, "proposals": proposals, **files}


def _searched(world, log, query, *, wanted=None):
    """A logged find (and feedback naming ``wanted``); returns its query id."""
    r = find(query, scope="repos", scopes=world["scopes"], log=log, formulate=None)
    if wanted:
        log_feedback(log, r.query_id, wanted=[wanted])
    return r.query_id


def test_ranked_low_miss_gets_a_kept_ledger_entry_and_a_case(world):
    log = MemoryLog()
    qid = _searched(world, log, "emblem maker", wanted="acme/sigils")
    before = find("emblem maker", scope="repos", scopes=world["scopes"], log=None)
    assert "acme/sigils" not in [h.id for h in before.hits][:1]

    report = world["run"](log, apply=True)

    (v,) = report.verdicts
    assert v.kind == RANKED_LOW and v.entry is not None
    assert v.entry.terms[-1].endswith(" sigils") and v.entry.oneway
    assert v.entry.provenance["query_ids"] == [qid]
    assert v.rank is None and v.rank_after is not None  # from not found to found
    # The entry is in the ledger and reaches `ir find` (its default formulator).
    assert [e.terms for e in load_synonyms(world["ledger"])] == [v.entry.terms]
    after = find("emblem maker", scope="repos", scopes=world["scopes"], log=None)
    assert [h.id for h in after.hits].index("acme/sigils") + 1 == v.rank_after
    assert "query variants also searched" in after.note
    # The guard held: the existing cases did not drop.
    assert report.row["mrr_after"] >= report.row["mrr_before"]
    cases = [json.loads(line) for line in open(world["cases"])]
    assert cases[-1]["query"] == "emblem maker"
    assert cases[-1]["gold"] == [["acme/sigils"]]
    row = json.loads(open(world["metrics"]).read().splitlines()[-1])
    assert row["entries_added"] == 1 and row["cases_added"] == 1


def test_guard_rejects_an_entry_when_the_cases_drop(world):
    # Existing cases scoring higher than any trial can reach: every entry that helps
    # the miss would "lower the cases", so none is kept.
    from ir.find import FindEvalReport
    from ir.improve import _Corpora, _handle

    unreachable = FindEvalReport(
        k=10, mrr=2.0, recall_at_1=2.0, recall_at_k=2.0, rows=[]
    )
    v = _handle(
        Miss("emblem maker", "feedback", wanted=("acme/sigils",), scope="repos"),
        entries=[],
        case_list=ir.find.load_find_cases(world["cases"]),
        current=unreachable,
        corpora=_Corpora(world["scopes"], ir.find.open_built_corpus),
        k=10,
        fixed_rank=1,
        max_word_trials=3,
        find_kw={"scopes": world["scopes"], "budget_s": 0},
    )
    assert v.kind == RANKED_LOW and v.entry is None
    assert v.trials and all(not t["kept"] for t in v.trials)
    assert {t.get("why") for t in v.trials} <= {
        "the cases dropped",
        "the miss did not rank higher",
    }
    assert "the cases dropped" in {t.get("why") for t in v.trials}


def test_index_gap_and_stale_alias_become_proposals(world):
    log = MemoryLog()
    _searched(world, log, "ghost hunting gear", wanted="acme/ghostbox")
    _searched(world, log, "widget thumbnails", wanted="acme/widgetlab")
    report = world["run"](log, apply=True)
    kinds = {v.miss.wanted[0]: v for v in report.verdicts}
    assert kinds["acme/ghostbox"].kind == INDEX_GAP
    stale = kinds["acme/widgetlab"]
    assert stale.kind == STALE_ALIAS and stale.candidates == ("acme/widgetlib",)
    assert [p["kind"] for p in world["proposals"]] == [INDEX_GAP, STALE_ALIAS]
    assert world["proposals"][0]["wanted"] == "acme/ghostbox"


def test_fixed_and_unjudged(world):
    log = MemoryLog()
    _searched(world, log, "cake recipes", wanted="acme/bakery")
    _searched(world, log, "zzqx nothing matches")
    report = world["run"](log)
    kinds = sorted(v.kind for v in report.verdicts)
    assert kinds == sorted([FIXED, UNJUDGED])


def test_dry_run_writes_nothing(world):
    log = MemoryLog()
    _searched(world, log, "emblem maker", wanted="acme/sigils")
    _searched(world, log, "ghost hunting gear", wanted="acme/ghostbox")
    cases_before = open(world["cases"]).read()
    report = world["run"](log)
    assert not report.applied
    assert not world["ledger"].exists() and not world["metrics"].exists()
    assert open(world["cases"]).read() == cases_before
    assert world["proposals"] == []
    assert report.row["entries_added"] == 1  # what --apply would add
    assert "dry run" in str(report)


def test_regressed_case_is_reopened(world):
    log = MemoryLog()
    world["run"](log, apply=True)  # records this run's ranks
    rows = open(world["metrics"]).read().splitlines()
    row = json.loads(rows[-1])
    key = "repos|cake recipes"
    assert row["ranks"][key] == 1
    # Pretend a fix was lost: the last run had the bakery case at rank 1, and now the
    # case's gold points at an item that ranks lower.
    lines = [json.loads(x) for x in open(world["cases"])]
    lines[0]["gold"] = [["acme/coffee"]]
    world["cases"].write_text("".join(json.dumps(x) + "\n" for x in lines))
    report = world["run"](MemoryLog())
    assert [v.miss.signal for v in report.verdicts] == ["regressed"]


def test_collect_misses_prefers_feedback_and_keeps_chains_unjudged():
    log = MemoryLog()
    from ir.querylog import log_find

    a = log_find(log, query="acme", caller="x", hits=[], outcome="zero", now=100)
    log_find(
        log, query="acme corp", caller="x", hits=[{"id": "y"}], outcome="hits", now=160
    )
    lone = log_find(log, query="other", caller="z", hits=[], outcome="zero", now=170)
    log_feedback(log, lone["query_id"], wanted=["w"], now=180)
    found = collect_misses(misses(log, since="1d", now=200))
    assert [m.signal for m in found] == ["feedback", "chain"]
    assert found[0].wanted == ("w",)
    assert found[1].query_ids[0] == a["query_id"] and found[1].likely == "y"


def test_desk_item_is_a_valid_equerry_item():
    equerry = pytest.importorskip("equerry")
    item = desk_item(
        {
            "kind": STALE_ALIAS,
            "query": "q",
            "wanted": "acme/old",
            "candidates": ["acme/new"],
            "query_ids": ["q-1"],
            "mentions": [{"id": "notes.md", "path": "/tmp/notes.md"}],
        }
    )
    full = {
        **item,
        "id": "x",
        "revision": 1,
        "state": "submitted",
        "created": "2026-12-05T00:00:00Z",
        "updated": "2026-12-05T00:00:00Z",
    }
    assert equerry.errors(full, "Item") == []


def test_names():
    assert name_of("owner/repo") == "repo"
    assert name_of("skill@parent") == "skill"
    assert name_of("a/b/docs/report_1.md") == "report_1"
    assert name_of("v1.2") == "v1"  # short suffixes read as extensions: known limit
    assert Miss("q", "failed").wanted == ()


def test_equerry_proposer_puts_one_item_per_recurring_proposal(tmp_path):
    pytest.importorskip("equerry")
    from ir.improve import equerry_proposer

    propose = equerry_proposer(rootdir=tmp_path / "desk", machine="m1")
    proposal = {
        "kind": INDEX_GAP,
        "query": "q",
        "wanted": "acme/ghost",
        "query_ids": ["q-1"],
    }
    first = propose(proposal)
    again = propose({**proposal, "query_ids": ["q-1", "q-2"]})
    assert first["created"] and not again["created"]
    assert again["desk_item"] == first["desk_item"]


def test_a_second_run_rejudges_its_entry_and_adds_no_duplicate(world):
    log = MemoryLog()
    _searched(world, log, "emblem maker", wanted="acme/sigils")
    world["run"](log, apply=True)
    report = world["run"](log, apply=True)  # same miss, same log
    lines = [x for x in open(world["ledger"]).read().splitlines() if x.strip()]
    assert len(lines) == 1
    assert report.row["ledger_replay"] == {"helps": 1}
    assert json.loads(lines[0])["verified"] == 2  # admitted once, won its re-test once


def test_a_demoted_entry_admitted_again_is_reactivated_not_duplicated(world):
    from ir.improve import _record_entry
    from ir.synonyms import DEMOTED, SynonymEntry, add_synonyms

    add_synonyms(["emblem", "emblem sigils"], oneway=True, path=world["ledger"])
    (old,) = load_synonyms(world["ledger"])
    from ir.synonyms import update_entries
    from dataclasses import replace

    update_entries([(old, replace(old, status=DEMOTED))], world["ledger"])
    assert load_synonyms(world["ledger"]) == []
    _record_entry(
        SynonymEntry(("emblem", "emblem sigils"), oneway=True), world["ledger"]
    )
    assert len(open(world["ledger"]).read().strip().splitlines()) == 1
    assert [e.terms for e in load_synonyms(world["ledger"])] == [
        ("emblem", "emblem sigils")
    ]


def test_a_miss_source_is_a_seam(world):
    from ir.improve import MissBatch

    def source(*, since, now):
        return MissBatch(
            [Miss("emblem maker", "session", wanted=("acme/sigils",), scope="repos")]
        )

    report = improve(
        source=source,
        scopes=world["scopes"],
        ledger=str(world["ledger"]),
        cases=str(world["cases"]),
        metrics=str(world["metrics"]),
    )
    (v,) = report.verdicts
    assert v.kind == RANKED_LOW and v.miss.signal == "session"
    assert report.row["n_searches"] == 0


def test_proposals_default_to_irs_own_file_and_survive_a_failing_proposer(
    world, tmp_path, monkeypatch
):
    monkeypatch.setenv("IR_IMPROVE_PROPOSALS", str(tmp_path / "proposals.jsonl"))
    log = MemoryLog()
    _searched(world, log, "ghost hunting gear", wanted="acme/ghostbox")

    def refusing(proposal):
        raise PermissionError("desk is read-only")

    report = improve(
        log=log,
        scopes=world["scopes"],
        propose=refusing,
        apply=True,
        **{k: str(world[k]) for k in ("ledger", "cases", "metrics")},
    )
    kept = [json.loads(x) for x in open(tmp_path / "proposals.jsonl")]
    assert [p["kind"] for p in kept] == [INDEX_GAP]
    assert any("proposer failed" in n for n in report.notes)


def test_too_few_cases_keep_no_entry(world):
    world["cases"].write_text("")
    log = MemoryLog()
    _searched(world, log, "emblem maker", wanted="acme/sigils")
    report = world["run"](log, apply=True)
    (v,) = report.verdicts
    assert v.kind == RANKED_LOW and v.entry is None
    assert not world["ledger"].exists()
    assert any("no ledger entries kept" in n for n in report.notes)


def test_an_unknown_scope_in_the_log_or_cases_does_not_end_the_run(world):
    from ir.querylog import log_find

    add_case(world["cases"], "old query", ["acme/bakery"], scope="oldscope")
    log = MemoryLog()
    log_find(log, query="x", hits=[], outcome="zero", scopes=["oldscope"])
    _searched(world, log, "emblem maker", wanted="acme/sigils")
    report = world["run"](log)
    kinds = {v.kind for v in report.verdicts}
    assert "error" in kinds and RANKED_LOW in kinds
    assert any("oldscope" in (r.get("unscored") or "") for r in report.before.rows)


def test_names_locate_only_when_unambiguous(world):
    from ir.improve import _Corpora

    corpora = _Corpora(world["scopes"], ir.find.open_built_corpus)
    assert corpora.locate(["acme/sigils"]) == [("t_repos", "acme/sigils")]
    assert corpora.locate(["sigils"]) == [("t_repos", "acme/sigils")]
    assert corpora.locate(["other/sigils"]) == []  # another owner's sigils
    assert corpora.close_names("acme/ir") == []  # too short to judge a rename
    assert corpora.close_names("acme/widgetlab") == ["acme/widgetlib"]
