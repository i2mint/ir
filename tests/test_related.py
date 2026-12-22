"""What the links reach from the hits of a search: the walk, the ways, the verb (#241)."""

import json
from types import SimpleNamespace

import pytest

from ir.links import Link, LinkGraph
from ir.related import describe_related, related, walk_scores


def _node(id_, **kw):
    corpus, _, name = id_.partition(":")
    known = {"id": id_, "title": name.upper(), "kind": "document", "corpus": corpus}
    known |= {"path": None, "indexed": True, "dangling": False, "ambiguous": False}
    return known | kw


def _graph(*links, **flags):
    """A graph of ``(src, dst[, type])`` links; ``flags`` marks a node by its name."""
    links = [Link(*link) for link in links]
    ids = dict.fromkeys(i for link in links for i in (link.src, link.dst))
    marks = {i: flags.get(i.partition(":")[2], {}) for i in ids}
    return LinkGraph({i: _node(i, **marks[i]) for i in ids}, links)


def _hit(id_, *, ids=(), source="n", sources=()):
    return SimpleNamespace(id=id_, ids=ids, source=source, sources=sources)


def _finds(*hits, outcome="hits", error=None, note=""):
    def find(query, *, k):
        return SimpleNamespace(
            hits=list(hits[:k]), outcome=outcome, query_id="q1", error=error, note=note
        )

    return find


# ----- the walk ----- #


def test_near_to_several_starts_beats_near_to_one():
    pairs = [("a", "both"), ("b", "both"), ("a", "one"), ("b", "two")]
    scores = walk_scores(pairs, {"a": 1, "b": 1})
    assert scores["both"] > scores["one"] == pytest.approx(scores["two"])
    assert sum(scores.values()) == pytest.approx(1)


def test_a_thing_with_many_links_passes_little_on():
    crowd = [("hub", f"x{i}") for i in range(50)]
    scores = walk_scores([("a", "hub"), ("a", "b"), ("b", "c"), *crowd], {"a": 1})
    assert scores["c"] > 10 * scores["x0"]


def test_the_walk_against_the_exact_solution():
    import numpy as np

    pairs = [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("d", "e")]
    names = "abcde"
    step = np.zeros((5, 5))
    for one, other in pairs:
        i, j = names.index(one), names.index(other)
        step[i, j] = step[j, i] = 1
    step /= step.sum(axis=0)
    home = np.array([0.75, 0, 0, 0.25, 0])
    exact = np.linalg.solve(np.eye(5) - 0.7 * step, 0.3 * home)
    scores = walk_scores(pairs, {"a": 3, "d": 1}, restart=0.3)
    assert [scores[n] for n in names] == pytest.approx(exact.tolist(), abs=1e-6)


def test_a_repeated_or_reversed_pair_counts_once():
    once = walk_scores([("a", "b"), ("a", "c")], {"a": 1})
    assert (
        walk_scores([("a", "b"), ("b", "a"), ("a", "b"), ("a", "c")], {"a": 1}) == once
    )


def test_the_walk_with_nothing_to_walk():
    assert walk_scores([("a", "b")], {}) == {}
    assert walk_scores([], {"a": 2}) == {"a": pytest.approx(1)}
    alone = walk_scores([("a", "b")], {"a": 1, "z": 1})
    assert set(alone) == {"a", "b", "z"} and sum(alone.values()) == pytest.approx(1)
    for restart in (0, -1, 1.5):
        with pytest.raises(ValueError, match="restart"):
            walk_scores([("a", "b")], {"a": 1}, restart=restart)


# ----- from a query ----- #


def test_related_ranks_what_the_hits_lead_to_and_shows_the_way():
    graph = _graph(
        ("n:new", "n:old", "supersedes"),
        ("n:plan", "n:old"),
        ("n:far", "n:plan"),
        ("n:x", "n:y"),
    )
    document = related("q", graph=graph, find=_finds(_hit("old")))
    json.dumps(document)
    assert document["found"] == ["n:old"]
    assert set(document["related"][:2]) == {"n:new", "n:plan"}
    assert document["related"][2:] == ["n:far"]  # n:x and n:y are out of reach
    scores = {n["id"]: n.get("score") for n in document["nodes"]}
    assert scores["n:old"] is None and scores["n:plan"] > scores["n:far"] > 0
    shown = describe_related(document)
    far = shown[shown.index("FAR  (n:far)") :]
    assert "PLAN mentions -> OLD" in far and "FAR mentions -> PLAN" in far


def test_the_nodes_and_links_are_whole_when_the_way_passes_through_others():
    graph = _graph(("n:a", "n:m"), ("n:m", "n:b"), ("n:m", "n:c"))
    document = related("q", k=1, graph=graph, find=_finds(_hit("a"), _hit("b")))
    ids = {n["id"] for n in document["nodes"]}
    assert document["related"] == ["n:m"] and document["omitted"] == 1
    assert {i for x in document["links"] for i in (x["source"], x["target"])} <= ids


def test_a_typed_way_is_shown_before_a_mention_as_short():
    graph = _graph(("n:a", "n:b"), ("n:b", "n:a", "supersedes"))
    document = related("q", graph=graph, find=_finds(_hit("a")))
    assert [x["type"] for x in document["links"]] == ["supersedes"]


def test_only_the_asked_types_are_followed():
    graph = _graph(
        ("n:a", "n:b"), ("n:a", "n:c", "amends"), ("n:c", "n:d", "supersedes")
    )
    find = _finds(_hit("a"))
    document = related("q", types="amends,supersedes", graph=graph, find=find)
    assert document["related"] == ["n:c", "n:d"]
    assert related("q", types=["amends"], graph=graph, find=find)["related"] == ["n:c"]


def test_a_missing_target_is_walked_through_and_an_ambiguous_one_is_not():
    links = [("n:a", "wiki:gone"), ("n:b", "wiki:gone")]
    links += [("n:a", "wiki:two"), ("n:c", "wiki:two")]
    flags = {"gone": {"dangling": True}, "two": {"ambiguous": True}}
    graph = _graph(*links, **flags)
    document = related("q", graph=graph, find=_finds(_hit("a")))
    assert document["related"] == ["n:b"]
    assert "wiki:gone" in {n["id"] for n in document["nodes"]}


def test_a_merged_hit_starts_at_each_of_its_nodes_and_an_unknown_one_is_named():
    graph = _graph(("p:lib", "p:dep"), ("r:me/lib", "r:other"))
    lib = _hit("lib", ids=("lib", "me/lib"), source="p", sources=("p", "r"))
    document = related("q", graph=graph, find=_finds(lib, _hit("nowhere")))
    assert document["found"] == ["p:lib", "r:me/lib"]
    assert document["related"] == ["p:dep", "r:other"]
    assert document["unlinked"] == ["nowhere"]
    assert "not in the link graph: nowhere" in describe_related(document)


def test_the_earlier_hit_pulls_more():
    graph = _graph(("n:a", "n:from-a"), ("n:b", "n:from-b"))
    document = related("q", graph=graph, find=_finds(_hit("b"), _hit("a")))
    assert document["related"] == ["n:from-b", "n:from-a"]


def test_nothing_found_and_a_failed_search_are_said():
    graph = _graph(("n:a", "n:b"))
    document = related("q", graph=graph, find=_finds(outcome="zero"))
    assert document["related"] == [] and document["nodes"] == []
    assert "(nothing)" in describe_related(document)
    failed = _finds(outcome="error", error="ValueError: no")
    assert "note: ValueError: no" in describe_related(
        related("q", graph=graph, find=failed)
    )


# ----- the verb, over a built corpus ----- #


def test_cli_related(tmp_path, monkeypatch, capsys):
    import ir
    from ir import find as F
    from ir import links as L
    from ir.cli import related as verb

    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setenv("PP", str(tmp_path / "pp"))
    monkeypatch.setattr(L, "_LOADED", {})
    texts = {
        "uploads.md": "# Uploads\n\nUploads are kept in a zebra folder.\n",
        "adr/0002-s3.md": "# Then S3\n\nSupersedes: [the old one](../uploads.md)\n",
        "cooking.md": "# Soup\n\nLeeks.\n",
    }
    records = []
    for name, text in texts.items():
        path = tmp_path / "docs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        records.append({"id": name, "text": text, "path": str(path)})
    ir.registry.register("notes", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="notes", fetcher=lambda: records, metadata_keys=["path"]
    )
    ir.build(source, embedder="light")
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "scopes.toml").write_text(
        '[scopes.notes]\ncorpora = ["notes"]\nmode = "lexical"\n'
    )

    shown = verb("zebra", scope="notes")
    assert "found:\n  Uploads  (notes:uploads.md)" in shown
    assert "1. Then S3  (notes:adr/0002-s3.md)" in shown
    assert "Then S3 supersedes -> Uploads" in shown and "0002-s3.md:3" in shown
    assert "Soup" not in shown
    document = json.loads(verb("zebra", scope="notes", json=True))
    assert document["query_id"] and document["related"] == ["notes:adr/0002-s3.md"]
    before = [h.id for h in F.find("zebra", scope="notes", log=None).hits]
    assert before == ["uploads.md"]  # the search itself returns what it did
    with pytest.raises(SystemExit, match="ir related: "):
        verb("zebra", scope="no-such-scope")
