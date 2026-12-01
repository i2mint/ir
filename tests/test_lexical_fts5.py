"""The persisted FTS5 lexical backend: ranking, prefix, filters, incremental sync."""

import sqlite3

import pytest

import ir
from ir import lexical_fts5 as fts
from ir.store import CorpusStore

DOCS = {
    "svc": "a web service that serves requests",
    "fruit": "apples and oranges are fruit",
    "net": "networking sockets and servers",
}


def _corpus(docs=DOCS, store=None):
    src = ir.CorpusSource.from_mapping(docs, name="fts", strategy=ir.WholeText())
    return ir.build(
        src, store=CorpusStore.memory() if store is None else store, embedder="light"
    )


def test_match_expression_quotes_words_and_never_exposes_syntax():
    assert fts.match_expression("web AND (service") == '"web" OR "AND" OR "service"'
    assert fts.match_expression("serv", prefix=True) == '"serv"*'
    assert fts.match_expression("a b", match="all") == '"a" AND "b"'
    assert fts.match_expression("  ?! ") is None
    with pytest.raises(ValueError, match="match"):
        fts.match_expression("x", match="some")


def test_fts5_ranks_stems_and_prefixes():
    c = _corpus()
    top = lambda q, **o: [  # noqa: E731
        h.artifact_id
        for h in ir.search(c, q, mode="lexical", lexical="fts5", lexical_options=o)
    ]
    assert top("serving requests")[0] == "svc"  # Porter: serving ~ serves
    assert top("fru") == []  # whole words only by default
    assert top("fru", prefix=True) == ["fruit"]
    assert top("") == []


def test_fts5_ranks_only_the_candidates_it_is_given():
    c = _corpus()
    ids, metas = c.store.metas()
    keep = [j for j, rid in enumerate(ids) if "svc" not in rid]
    ranked = fts.fts5_backend(
        c, ids, metas, keep, "servers service fruit", fetch=10, options=None
    )
    assert ranked and all("svc" not in rid for rid, _ in ranked)


def test_fts5_works_in_hybrid_and_rejects_unknown_options():
    c = _corpus()
    assert ir.search(c, "fruit", mode="hybrid", lexical="fts5")
    with pytest.raises(ValueError, match="unknown fts5 options"):
        ir.search(c, "fruit", mode="lexical", lexical="fts5", lexical_options={"x": 1})


def test_sync_is_incremental_and_persists_in_the_index_file(tmp_path):
    db = fts._connect(str(tmp_path / "i.sqlite"))
    ids = ["a", "b"]
    assert fts.sync(db, ids, [{"text": "one"}, {"text": "two"}]) == {
        "added": 2,
        "changed": 0,
        "removed": 0,
        "kept": 0,
    }
    again = fts.sync(db, ids, [{"text": "one"}, {"text": "two"}])
    assert again == {"added": 0, "changed": 0, "removed": 0, "kept": 2}
    edited = fts.sync(db, ["a", "c"], [{"text": "one changed"}, {"text": "new"}])
    assert edited == {"added": 1, "changed": 1, "removed": 1, "kept": 0}
    db.close()
    reopened = sqlite3.connect(str(tmp_path / "i.sqlite"))
    assert reopened.execute("SELECT count(*) FROM rec").fetchone() == (2,)


def test_a_file_backed_corpus_keeps_its_index_next_to_the_corpus(tmp_path, monkeypatch):
    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    store = CorpusStore.local("fts-test")
    c = _corpus(store=store)
    assert ir.search(c, "fruit", mode="lexical", lexical="fts5")
    assert (store.index_dir / fts.INDEX_FILENAME).is_file()
