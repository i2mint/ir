"""A corpus that keeps its word index: searched without loading its records, and current."""

import json

import pytest

import ir
from ir import lexical_fts5 as fts
from ir.find import find
from ir.index import keeps_word_index
from ir.querylog import MissReport
from ir.scopes import Scope
from ir.store import CorpusStore

NOTES = {
    "tides.md": "# Tides\n\nHow the moon pulls the harbour water twice a day.",
    "bread.md": "# Bread\n\nA sourdough starter, fed every morning with rye flour.",
    "kites.md": "# Kites\n\nBox kites lift a camera above the beach.",
}


@pytest.fixture
def notes(tmp_path, monkeypatch):
    """A registered corpus over a folder of notes; returns the folder."""
    for kind in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{kind}_DIR", str(tmp_path / kind.lower()))
    folder = tmp_path / "notes"
    folder.mkdir()
    for name, text in NOTES.items():
        (folder / name).write_text(text)
    ir.register("notes", "files", root=str(folder), pattern=r".*\.md$")
    ir.build_corpus("notes", embedder="light")
    return folder


def _found(query, **kw):
    hits = ir.search(ir.open_corpus("notes"), query, mode="lexical", **kw)
    return [h.artifact_id for h in hits]


@pytest.fixture
def no_loading(monkeypatch):
    """Loading all the records of a corpus is an error."""

    def refuse(self):
        raise AssertionError("the whole corpus was loaded")

    monkeypatch.setattr(CorpusStore, "metas", refuse)
    monkeypatch.setattr(CorpusStore, "matrix", refuse)


def test_a_kept_index_answers_without_loading_the_corpus(notes, no_loading):
    with pytest.raises(AssertionError):
        _found("moon")
    assert ir.keep_word_index("notes")["added"] == 3
    assert _found("moon") == ["tides.md"]
    assert _found("feeds starters") == ["bread.md"]  # words are stemmed
    assert _found("zeppelin") == []


def test_only_the_records_returned_are_read(notes, monkeypatch):
    ir.keep_word_index("notes")
    corpus = ir.open_corpus("notes")
    read = []
    meta = corpus.store.meta

    class Watched(dict):
        def __getitem__(self, k):
            read.append(k)
            return meta[k]

    corpus.store.meta = Watched()
    assert ir.search(corpus, "harbour", mode="lexical")
    assert len(read) == 1


def test_a_build_brings_the_index_up_to_date(notes, no_loading):
    ir.keep_word_index("notes")
    (notes / "bread.md").write_text("# Bread\n\nFlat bread on a griddle.")
    (notes / "tides.md").unlink()
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")
    ir.build_corpus("notes", embedder="light")
    assert _found("griddle") == ["bread.md"]
    assert _found("sourdough") == _found("moon") == []
    assert _found("bronze") == ["bells.md"]


def test_the_next_build_repairs_an_index_that_missed_a_write(notes, no_loading):
    """Records written while no build kept the index: a build that changes nothing mends it."""
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    rid = next(r for r in store.record_ids() if "Kites" in store.meta[r]["text"])
    record = store.get_record(rid)
    store.put_record(type(record)(**{**record.__dict__, "text": "a zeppelin"}))
    assert _found("zeppelin") == []  # served as it was, not loaded
    ir.build_corpus("notes", embedder="light")
    assert _found("zeppelin") == ["kites.md"]


def test_an_index_out_of_date_is_synced_unless_told_otherwise(notes):
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    record = store.get_record(next(iter(store.record_ids())))
    store.put_record(type(record)(**{**record.__dict__, "text": "a zeppelin"}))
    assert _found("zeppelin", lexical="fts5") == [record.artifact_id]
    assert fts.ranked_from_file(store, "zeppelin", fetch=5) is None


def test_a_restricted_search_still_applies_its_restriction(notes):
    ir.keep_word_index("notes")
    assert _found("moon", doc_filter=lambda meta: False) == []
    assert _found("moon", surfaces=["no-such-surface"]) == []


def test_it_survives_registering_again_and_can_be_dropped(notes):
    ir.keep_word_index("notes")
    ir.register("notes", "files", root=str(notes), pattern=r".*\.md$")
    store = CorpusStore.local("notes")
    assert keeps_word_index(store)
    ir.keep_word_index("notes", keep=False)
    assert not keeps_word_index(store)
    assert not (store.index_dir / fts.INDEX_FILENAME).exists()
    assert _found("moon") == ["tides.md"]


def test_a_caller_naming_a_backend_does_not_get_the_options_of_another(notes):
    ir.keep_word_index("notes")
    assert _found("moon", lexical="bm25") == ["tides.md"]


def test_keeping_the_index_of_a_corpus_not_built_is_an_error(notes):
    with pytest.raises(ValueError, match="not built"):
        ir.keep_word_index("elsewhere")


def test_a_stopped_refresh_is_completed_by_the_next(notes, monkeypatch):
    monkeypatch.setattr(fts, "_ROWS_PER_COMMIT", 1)
    store = CorpusStore.local("notes")
    n = 0

    def text_of(rid):
        nonlocal n
        n += 1
        if n == 3:
            raise KeyboardInterrupt
        return store.meta[rid]["text"]

    known = dict(record_ids=store.record_ids, write_stamp=store.write_stamp)
    with pytest.raises(KeyboardInterrupt):
        fts.refresh(store.index_dir, text_of=text_of, **known)
    options = {"serve_stale": True}
    assert fts.ranked_from_file(store, "moon", fetch=5, options=options) is None
    done = fts.refresh(
        store.index_dir, text_of=lambda r: store.meta[r]["text"], **known
    )
    assert done["added"] == 1
    assert fts.ranked_from_file(store, "moon", fetch=5)


# --- saying that a scope did not answer ------------------------------------------- #


def _slow_find(budget_s):
    import time

    from ir.find import federated_discover

    def search(corpora, query, **kw):
        if corpora[0].name == "slow":
            time.sleep(1)
        return federated_discover(corpora, query, **kw)

    def open_corpus(name):
        corpus = ir.open_corpus("notes")
        corpus.name = name
        return corpus

    scopes = {
        "notes": Scope("notes", ("notes",), mode="lexical"),
        "attic": Scope("attic", ("slow",), mode="lexical", budget_s=budget_s),
    }
    return find(
        "moon", scope="all", scopes=scopes, search=search, open_corpus=open_corpus,
        log=None,
    )  # fmt: skip


def test_a_scope_cut_off_is_said_in_the_first_line(notes):
    result = _slow_find(0.05)
    assert [h.id for h in result.hits] == ["tides.md"]
    first = str(result).splitlines()[0]
    assert "attic" in first and "NOT searched" in first
    assert "NOT searched" not in str(_slow_find(30))


def test_searches_cut_short_are_counted_though_they_had_hits(tmp_path):
    from datetime import datetime, timezone

    from ir.querylog import JsonlLog, misses

    path = tmp_path / "log.jsonl"
    now = datetime.now(timezone.utc).isoformat()
    row = dict(kind="find", ts=now, query="moon", outcome="hits", hits=[{"id": "x"}])
    rows = [
        {**row, "query_id": "q-1", "timed_out": ["attic"]},
        {**row, "query_id": "q-2", "query": "bread", "timed_out": None},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report = misses(JsonlLog(path), since="1d")
    assert isinstance(report, MissReport)
    assert report.cut_short == {"attic": 1} and not report.failed


# --- which scope goes first ------------------------------------------------------- #


def _result(source, *scores, fused=False):
    from types import SimpleNamespace as NS

    return NS(
        results=[
            NS(
                source=source,
                artifact_id=f"{source}{i}",
                score=0.01 if fused else s,
                metadata={"source_score": s} if fused else {},
            )
            for i, s in enumerate(scores, 1)
        ]
    )


def test_the_strongest_scope_goes_first_and_every_scope_keeps_its_turn():
    from ir.find import _fuse_results

    results = [_result("a", 5.0, 4.0), _result("b", 9.0, 1.0, fused=True)]
    ids = lambda **kw: [d.artifact_id for d in _fuse_results(results, k=9, **kw)]  # noqa: E731
    assert ids() == ["a1", "b1", "a2", "b2"]
    assert ids(by_strength=True) == ["b1", "a1", "a2", "b2"]


@pytest.mark.parametrize("mode, by_strength", [("lexical", True), ("hybrid", False)])
def test_strength_decides_only_among_word_scores(notes, monkeypatch, mode, by_strength):
    from ir import find as module

    asked = []

    def fuse(results, *, k, by_strength=False):
        asked.append(by_strength)
        return []

    monkeypatch.setattr(module, "_fuse_results", fuse)
    scopes = {"notes": Scope("notes", ("notes",))}
    find("moon", scope="notes", scopes=scopes, mode=mode, log=None)
    assert asked == [by_strength]
