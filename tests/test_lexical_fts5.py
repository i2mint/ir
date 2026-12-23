"""The persisted FTS5 lexical backend: ranking, prefix, filters, incremental sync."""

import random
import sqlite3
from types import SimpleNamespace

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


def test_a_restricted_search_scores_as_an_index_of_its_candidates_alone():
    """Over words that stem, split, repeat and fold, and empty texts."""
    words = "run running apple apples foo_bar foo bar café Cafe the web serves _ 2024"
    r = random.Random(3)
    for trial in range(60):
        lengths = [r.choice([0, 1, 3, 12, 200]) for _ in range(r.randint(2, 15))]
        docs = {
            f"d{i}": " ".join(r.choices(words.split(), k=n))
            for i, n in enumerate(lengths)
        }
        ids, metas = list(docs), [{"text": t} for t in docs.values()]
        keep = sorted(r.sample(range(len(ids)), r.randint(1, len(ids) - 1)))
        alone_ids, alone_metas = [ids[j] for j in keep], [metas[j] for j in keep]
        whole, alone = (
            SimpleNamespace(store=SimpleNamespace(index_dir=None)) for _ in "ab"
        )
        for match in ("any", "all"):
            query = " ".join(
                r.choices([*words.split(), "ap", "zzz"], k=r.randint(1, 4))
            )
            options = {"match": match, "prefix": trial % 2 == 0}
            got = fts.fts5_backend(
                whole, ids, metas, keep, query, fetch=99, options=options
            )
            expected = fts.fts5_backend(
                alone,
                alone_ids,
                alone_metas,
                range(len(keep)),
                query,
                fetch=99,
                options=options,
            )
            assert [rid for rid, _ in got] == [rid for rid, _ in expected]
            assert dict(got) == pytest.approx(dict(expected), rel=1e-12), query


def _of(folder=None):
    return SimpleNamespace(store=SimpleNamespace(index_dir=folder))


@pytest.mark.parametrize("on_disk", [False, True])
def test_equal_records_keep_the_order_of_an_index_of_the_candidates_alone(
    tmp_path, on_disk
):
    """Also once some were edited: an edited record is indexed again, after the others."""
    r = random.Random(5)
    texts = {
        f"d{i:03}": " ".join(r.choices(["alpha", "beta", "of"], k=3)) for i in range(90)
    }
    hidden = {i for i in texts if r.random() < 0.3}
    whole, alone = (_of(str(tmp_path / n) if on_disk else None) for n in "ab")
    for _ in range(4):
        ids = list(texts)
        keep = [j for j, i in enumerate(ids) if i not in hidden]
        kept = [ids[j] for j in keep]
        metas = [{"text": texts[i]} for i in ids]
        for query in ("alpha", "beta of", "alpha beta alpha"):
            got = fts.fts5_backend(whole, ids, metas, keep, query, fetch=60)
            expected = fts.fts5_backend(
                alone,
                kept,
                [metas[j] for j in keep],
                range(len(keep)),
                query,
                fetch=60,
            )
            assert got == expected, query
        for i in r.sample(ids, 20):
            texts[i] = " ".join(r.choices(["alpha", "beta", "of"], k=3))


def test_what_the_file_lacks_does_not_count_among_the_candidates():
    corpus = _of()
    ids, metas = ["a", "b", "c"], [{"text": t} for t in ("fig", "fig oak", "elm")]
    fts.fts5_backend(corpus, ids, metas, range(3), "fig", fetch=9)
    db, _lock = corpus._fts5_index[:2]
    phrases = ['"fig"']
    known = fts._ranked_among(db, '"fig"', phrases, ["a", "b"])
    assert known and known == fts._ranked_among(db, '"fig"', phrases, ["a", "b", "x"])
    assert not db.in_transaction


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


def test_a_rebuild_into_the_same_store_is_picked_up_by_the_next_query():
    store = CorpusStore.memory()
    c = _corpus(store=store)
    assert [
        h.artifact_id for h in ir.search(c, "fruit", mode="lexical", lexical="fts5")
    ] == ["fruit"]
    _corpus({"fruit": "apples", "new": "a brand new fruit stand"}, store=store)
    got = {
        h.artifact_id
        for h in ir.search(c, "fruit stand", mode="lexical", lexical="fts5")
    }
    assert got == {"new"} or "new" in got
    assert "svc" not in got


def test_two_syncs_of_one_file_take_turns(tmp_path):
    path = str(tmp_path / "i.sqlite")
    a, b = fts._connect(path), fts._connect(path)
    docs = [{"text": f"doc {i}"} for i in range(50)]
    ids = [f"r{i}" for i in range(50)]
    assert fts.sync(a, ids, docs)["added"] == 50
    assert fts.sync(b, ids, docs) == {
        "added": 0,
        "changed": 0,
        "removed": 0,
        "kept": 50,
    }


def test_a_file_with_another_layout_is_rebuilt(tmp_path):
    path = str(tmp_path / "i.sqlite")
    db = fts._connect(path)
    fts.sync(db, ["a"], [{"text": "one"}])
    db.execute("UPDATE meta SET layout='0:old'")
    db.close()
    db = fts._connect(path)
    assert db.execute("SELECT count(*) FROM rec").fetchone() == (0,)


def test_bm25_params_are_not_passed_to_the_fts5_backend():
    c = _corpus()
    assert ir.search(c, "fruit", mode="lexical", lexical="fts5", bm25={"k1": 1.2})


def test_cli_lexical_kw_is_empty_for_the_defaults():
    from ir.cli import _lexical_kw

    assert _lexical_kw() == {}
    assert _lexical_kw("fts5", True) == {
        "lexical": "fts5",
        "lexical_options": {"prefix": True},
    }


def test_discover_refuses_the_bm25_floor_for_another_backend():
    c = _corpus()
    with pytest.raises(ValueError, match="no calibrated floor"):
        ir.discover(c, "fruit", mode="lexical", min_score="auto", lexical="fts5")
    assert ir.discover(c, "fruit", mode="lexical", lexical="fts5").results
