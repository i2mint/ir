"""The metas of a corpus are read once, until a record is written by whichever process."""

import pytest

import ir
from ir import lexical_fts5
from ir.store import CorpusStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    _build({"tea": "green tea", "soup": "leek soup"})
    return CorpusStore.local("d")


def _build(docs):
    source = ir.CorpusSource.from_mapping(docs, name="d", strategy=ir.WholeText())
    return ir.build(source, embedder="light")


def _count_reads(store, monkeypatch):
    """The ids of the records whose file is read from now on."""
    read = []
    kind = type(store.meta)
    real = kind.__getitem__
    monkeypatch.setattr(
        kind, "__getitem__", lambda self, k: (read.append(k), real(self, k))[1]
    )
    return read


def test_the_records_are_read_once(store, monkeypatch):
    read = _count_reads(store, monkeypatch)
    ids, metas = store.metas()
    n = len(read)
    assert n >= 2 and {m["text"] for m in metas} == {"green tea", "leek soup"}
    again = store.metas()
    assert len(read) == n
    assert again[0] is ids and again[1] is metas


def test_a_write_by_another_store_is_seen(store):
    assert len(store.metas()[0]) == 2
    _build({"tea": "black tea", "bread": "rye bread"})  # (through a store of its own)
    assert {m["text"] for m in store.metas()[1]} == {"black tea", "rye bread"}
    _build({"tea": "black tea"})
    assert {m["text"] for m in store.metas()[1]} == {"black tea"}


def test_a_write_by_this_store_is_seen(store):
    ids, _ = store.metas()
    store.delete_record(ids[0])
    assert len(store.metas()[0]) == 1


def test_a_write_during_the_read_is_seen_by_the_next_one(store, monkeypatch):
    kind = type(store.meta)
    real, wrote = kind.__getitem__, []

    def read(self, key):
        value = real(self, key)
        if not wrote:
            wrote.append(True)
            _build({"tea": "black tea"})
        return value

    monkeypatch.setattr(kind, "__getitem__", read)
    store.metas()
    assert [m["text"] for m in store.metas()[1]] == ["black tea"]


def test_a_read_that_missed_a_record_is_not_kept(store, monkeypatch):
    kind = type(store.meta)
    real, torn = kind.__getitem__, []

    def read(self, key):
        if not torn:
            torn.append(key)
            raise ValueError("half-written")
        return real(self, key)

    monkeypatch.setattr(kind, "__getitem__", read)
    assert len(store.metas()[0]) == 1
    assert len(store.metas()[0]) == 2


def test_records_without_a_write_stamp_are_read_each_time(store):
    store._write_stamp_path().unlink()
    first = store.metas()
    assert store.metas()[1] is not first[1]


def test_fts5_compares_its_index_once(store, monkeypatch):
    synced = []
    real = lexical_fts5.sync
    monkeypatch.setattr(
        lexical_fts5, "sync", lambda *a: (synced.append(1), real(*a))[1]
    )
    corpus = ir.open_corpus("d")

    def found(query):
        hits = ir.search(corpus, query, mode="lexical", lexical="fts5")
        return [h.artifact_id for h in hits]

    assert found("green") == ["tea"] and found("leek") == ["soup"]
    assert len(synced) == 1
    _build({"tea": "black tea"})
    assert found("black") == ["tea"] and found("leek") == []
    assert len(synced) == 2


def _found(corpus, query):
    hits = ir.search(corpus, query, mode="lexical", lexical="fts5")
    return [h.artifact_id for h in hits]


@pytest.mark.parametrize("with_matrix", [False, True])
def test_a_reader_that_indexes_late_takes_nothing_from_another(store, with_matrix):
    """It has read the records before a build, and syncs the shared file after it."""
    late = ir.open_corpus("d")
    ids, metas = late.store.metas()
    _build({"tea": "green tea", "bread": "rye bread"})
    other = ir.open_corpus("d")
    if with_matrix:
        other.store.matrix()
    assert _found(other, "bread") == ["bread"]
    lexical_fts5._index_for(late, ids, metas)
    assert _found(other, "bread") == ["bread"]


def test_what_a_caller_does_to_a_hit_stays_there(store):
    corpus = ir.open_corpus("d")
    ir.search(corpus, "tea", mode="lexical")[0].metadata["mine"] = 1
    assert "mine" not in ir.search(corpus, "tea", mode="lexical")[0].metadata


def test_a_removal_that_fails_half_way_is_seen(store, monkeypatch):
    class Held(dict):
        def __delitem__(self, key):
            raise PermissionError(key)

    writer = CorpusStore.local("d")
    ids, _ = store.metas()
    writer.metas()
    monkeypatch.setattr(writer, "vectors", Held())
    with pytest.raises(PermissionError):
        writer.delete_record(ids[0])
    assert store.metas()[0] == writer.metas()[0] == ids[1:]


def test_the_texts_are_held_once(store):
    _, metas = store.metas()
    store.matrix()
    assert store._metas_cache is None and store.metas()[1] is not metas
