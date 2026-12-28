"""Asking for fewer results shortens the list; it does not change who is on it."""

import pytest

import ir
from ir.base import IndexPlan, Surface
from ir.find import find
from ir.scopes import Scope
from ir.store import CorpusStore


class ByLine:
    """Each line of a text is a surface of its own."""

    name = "by-line"

    def decompose(self, artifact_id, raw, metadata):
        lines = [Surface(artifact_id, "line", line) for line in raw.splitlines()]
        return IndexPlan(dict(metadata or {}), lines)


def _corpus(docs, name="lines", **kw):
    source = ir.CorpusSource.from_mapping(docs, name=name, strategy=ByLine())
    return ir.build(source, embedder="light", **kw)


#: One document whose many lines hold the words, and others that hold them once.
DOCS = {
    "long": "\n".join(f"kite string number {n}" for n in range(60)),
    **{
        f"short-{n}": f"a longer line about a kite and one string and more words {n}"
        for n in range(12)
    },
}


def _two(query):
    return [query, f"{query} reel"]


@pytest.mark.parametrize("mode", ["lexical", "dense", "hybrid"])
def test_a_formulated_query_finds_as_many_things_as_the_plain_one(mode):
    corpus = _corpus(DOCS, store=CorpusStore.memory())
    kw = {"k": 5, "mode": mode, "fetch_k": 80}
    plain = ir.search(corpus, "kite string", **kw)
    assert len(plain) == 5
    assert len(ir.search(corpus, "kite string", formulate=_two, **kw)) == 5


def test_the_default_depth_is_that_of_a_plain_query():
    docs = {**DOCS, "long": "\n".join(DOCS["long"].splitlines()[:20])}
    corpus = _corpus(docs, store=CorpusStore.memory())
    found = ir.search(corpus, "kite string", k=5, mode="lexical", formulate=_two)
    assert len(found) == 5


def test_a_surface_that_several_variants_find_is_one_hit():
    corpus = _corpus({"a": "kite string", "b": "kite"}, store=CorpusStore.memory())
    hits = ir.search(
        corpus, "kite", k=4, mode="lexical", formulate=_two, per_artifact=False
    )
    assert sorted(h.artifact_id for h in hits) == ["a", "b"]


@pytest.fixture
def scopes(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    notes = {f"note-{n:02}": "kite " * (30 - n) + "wind sail" for n in range(20)}
    notes["kite-reel"] = "sail wind boat " * 20 + "kite"  # deep, but named so
    logs = {f"log-{n:02}": "wind " * (30 - n) + "kite" for n in range(30)}
    for name, docs in {"notes": notes, "logs": logs}.items():
        ir.register(name, "records", fetcher="unused:records")
        _corpus(docs, name=name)
    return {name: Scope(name, (name,), mode="lexical") for name in ("notes", "logs")}


@pytest.mark.parametrize("formulate", [None, _two])
@pytest.mark.parametrize("mode", ["lexical", "hybrid"])
def test_fewer_results_are_the_first_of_more(scopes, formulate, mode):
    def ids(k):
        found = find(
            "kite",
            scope="notes,logs",
            scopes=scopes,
            k=k,
            mode=mode,
            formulate=formulate,
            log=None,
        )
        return [hit.id for hit in found.hits]

    twelve = ids(12)
    assert twelve[0] == "kite-reel" and len(twelve) == 12
    for k in (1, 3, 5, 8):
        assert ids(k) == twelve[:k]


def test_each_query_reads_as_deep_as_surface_weights_need():
    """A weighted surface counts from further down than what is returned."""
    from ir.base import IndexPlan, Surface

    class ByKind:
        def decompose(self, artifact_id, raw, metadata=None):
            surface = Surface(artifact_id, raw["kind"], raw["text"])
            return IndexPlan(surfaces=[surface])

    strong = {"kind": "readme", "text": "kite string kite string"}
    docs = {f"readme-{i:03}": strong for i in range(150)}
    docs["target"] = {"kind": "deps", "text": "kite and other words that say less"}
    corpus = ir.build(
        ir.CorpusSource.from_mapping(docs, name="weighted", strategy=ByKind()),
        store=CorpusStore.memory(),
        embedder="light",
    )
    hits = ir.search(
        corpus,
        "kite string",
        mode="lexical",
        k=3,
        surface_weights={"deps": 50.0},
        formulate=lambda q: [q, "string kite"],
    )
    assert hits[0].artifact_id == "target"
