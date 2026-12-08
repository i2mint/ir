"""Asking by name many times in one process opens and indexes a corpus once."""

import pytest

import ir
from ir import index
from ir.store import CorpusStore


@pytest.fixture
def corpus_name(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setattr(index, "_reused", type(index._reused)())
    _build([{"id": "a", "text": "apples and pears"}])
    return "t_reuse"


def _build(records):
    source = ir.CorpusSource.from_records(name="t_reuse", fetcher=lambda: records)
    ir.build(source, embedder="light")


def test_unchanged_corpus_is_the_same_object(corpus_name):
    first = index.open_corpus_reused(corpus_name)
    ir.discover(corpus_name, "apples")
    ir.search(corpus_name, "pears")
    assert index.open_corpus_reused(corpus_name) is first
    assert getattr(first, "_bm25_index_cache", None)


def test_a_rebuild_with_changes_is_seen(corpus_name):
    first = index.open_corpus_reused(corpus_name)
    assert [h.artifact_id for h in ir.search(corpus_name, "apples")] == ["a"]
    _build([{"id": "b", "text": "kiwis"}])
    assert index.open_corpus_reused(corpus_name) is not first
    assert [h.artifact_id for h in ir.search(corpus_name, "kiwis")] == ["b"]


def test_reuse_is_bounded_by_records_and_can_be_disabled(corpus_name, monkeypatch):
    ir.build(
        ir.CorpusSource.from_records(
            name="t_other", fetcher=lambda: [{"id": "z", "text": "zebra"}]
        ),
        embedder="light",
    )
    monkeypatch.setattr(index, "REUSE_MAX_RECORDS", 1)
    index.open_corpus_reused(corpus_name)
    other = index.open_corpus_reused("t_other")
    assert [name for _, name in index._reused] == ["t_other"]
    monkeypatch.setattr(index, "REUSE_MAX_RECORDS", 0)
    assert index.open_corpus_reused("t_other") is not other
    assert not index._reused


def test_a_store_with_no_write_stamp_is_not_reused():
    assert CorpusStore.memory().write_stamp() is None
