"""Tests for the agent-callable tool surface (``ir.tools``)."""

import json

import ir
from ir.store import CorpusStore


def _corpus():
    docs = {
        "deploy": "deploy the app to the server with systemd units",
        "embed": "embed text with a model and cache the vectors",
        "search": "vector similarity search with metadata filters",
    }
    return ir.build(
        ir.CorpusSource.from_mapping(docs, name="t_tools", strategy=ir.WholeText()),
        store=CorpusStore.memory(),
        embedder="light",
    )


def test_search_returns_jsonable_dict():
    out = ir.tools.search("deploy the app to the server", corpus=_corpus(), k=2)
    assert isinstance(out, dict)
    json.dumps(out)  # must be JSON-serializable (MCP/HTTP-ready)


def test_make_search_binds_corpus_and_names_the_tool():
    fn = ir.tools.make_search(_corpus(), name="demo-corpus")
    assert fn.__name__ == "search_demo_corpus"  # sanitized
    assert "demo-corpus" in (fn.__doc__ or "")
    out = fn("deploy the app")
    assert isinstance(out, dict)
    json.dumps(out)


def test_top_level_aliases_exist():
    assert ir.search_tool is ir.tools.search
    assert ir.make_search is ir.tools.make_search


def _rev_reranker(query, passages):
    # prefers the last passage: proves the rerank hook is actually applied
    return [float(i) for i, _ in enumerate(passages)]


def test_search_rerank_is_forwarded_and_off_by_default():
    c = _corpus()
    base = ir.tools.search("deploy the app", corpus=c, k=3, mode="dense")
    rr = ir.tools.search(
        "deploy the app", corpus=c, k=3, mode="dense", rerank=_rev_reranker
    )
    assert base != rr
    bound = ir.tools.make_search(c, mode="dense", rerank=_rev_reranker)
    assert bound("deploy the app", k=3) == rr


def _alike(n, name="alike"):
    docs = {f"kite-{i:02}": f"fly the kite, part {i:02}" for i in range(n)}
    docs["soup"] = "a long text about soup and bread " * 20 + "kite"
    return ir.build(
        ir.CorpusSource.from_mapping(docs, name=name, strategy=ir.WholeText()),
        store=CorpusStore.memory(),
        embedder="light",
    )


def _found(result):
    return [r["artifact_id"] for r in result["results"]]


def test_a_tool_returns_as_many_results_as_asked_for():
    corpus = _alike(12)
    bound = ir.make_search(corpus, mode="lexical")
    filtered = ir.make_search(corpus, mode="lexical", expose_filter=True)
    for k in (1, 2, 5, 10):
        found = _found(
            ir.tools.search("fly the kite", corpus=corpus, k=k, mode="lexical")
        )
        assert len(found) == k
        assert _found(bound("fly the kite", k=k)) == found
        assert _found(filtered("fly the kite", k=k)) == found
    assert len(_found(bound("fly the kite"))) == 8  # the default of the tool


def test_a_tool_over_several_corpora_returns_as_many_too():
    pair = [_alike(6, "a"), _alike(6, "b")]
    assert len(_found(ir.tools.search("fly the kite", corpus=pair, k=7))) == 7


def test_what_matches_much_less_is_still_left_out():
    found = _found(
        ir.tools.search("fly the kite", corpus=_alike(4), k=10, mode="lexical")
    )
    assert sorted(found) == ["kite-00", "kite-01", "kite-02", "kite-03"]


def test_hybrid_scores_come_from_ranks_so_fewer_come_back():
    """What the docstring of the tool says; ``discover`` has ``rel=`` to change it."""
    docs = {f"kite-{i:02}": "fly the kite" for i in range(30)}
    corpus = ir.build(
        ir.CorpusSource.from_mapping(docs, name="same", strategy=ir.WholeText()),
        store=CorpusStore.memory(),
        embedder="light",
    )
    found = _found(ir.tools.search("fly the kite", corpus=corpus, k=20))
    assert 3 < len(found) < 10
    assert len(_found(ir.tools.search("fly the kite", corpus=corpus, k=5))) == 5
