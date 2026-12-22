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


def _hit(id_, *, source="n", **parts):
    return SimpleNamespace(id=id_, source=source, **parts)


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
    for weights in ({"a": 0}, {"a": 1, "b": -1}, {"a": float("inf")}):
        with pytest.raises(ValueError, match="weights"):
            walk_scores([("a", "b")], weights)
    for restart in (0, -1, 1.5, 1e-17):
        with pytest.raises(ValueError, match="restart"):
            walk_scores([("a", "b")], {"a": 1}, restart=restart)


@pytest.mark.parametrize("restart", [1, 0.1, 0.01])
def test_the_walk_goes_on_until_it_is_exact(restart):
    import numpy as np

    n = 40
    names = [f"{i:02}" for i in range(n)]
    step = np.zeros((n, n))
    for i in range(n - 1):
        step[i, i + 1] = step[i + 1, i] = 1
    step /= step.sum(axis=0)
    home = np.eye(n)[0]
    exact = np.linalg.solve(np.eye(n) - (1 - restart) * step, restart * home)
    scores = walk_scores(
        zip(names, names[1:], strict=False), {"00": 1}, restart=restart
    )
    assert [scores.get(x, 0) for x in names] == pytest.approx(exact.tolist(), abs=1e-8)


def test_the_walk_ends_when_rounding_keeps_it_from_getting_closer():
    names = [f"{i:02}" for i in range(60)]
    chain = zip(names, names[1:], strict=False)
    assert sum(walk_scores(chain, {"00": 1}, restart=0.001).values()) == pytest.approx(
        1
    )


def test_ties_are_settled_by_name_on_every_run():
    """Strings hash differently in each process, so the order must not come from a set."""
    import os
    import subprocess
    import sys

    code = (
        "import test_related as t\n"
        # five hits, each with things of its own (and theirs), three with things they share
        "own = [(f'n:{h}', f'n:{h}{j}') for h in 'abcde' for j in range(23)]\n"
        "far = [(own, f'{own}_{m}') for _, own in own for m in range(3)]\n"
        "shared = [(f'n:{h}', f'n:s{j}') for h in 'ace' for j in range(30)]\n"
        "graph = t._graph(*own, *far, *shared)\n"
        "find = t._finds(*map(t._hit, 'abcde'))\n"
        "print(t.related('q', k=200, graph=graph, find=find)['related'])"
    )
    here = os.path.dirname(__file__)
    path = os.pathsep.join([here, *filter(None, sys.path)])
    seen = {
        subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": path},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    (order,) = seen
    assert order.startswith("['n:s0', 'n:s1', 'n:s10', 'n:s11', 'n:s12', 'n:s13'")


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


def test_of_two_hits_as_near_the_more_telling_link_is_shown():
    graph = _graph(("n:a", "n:g"), ("n:b", "n:g", "supersedes"))
    document = related("q", graph=graph, find=_finds(_hit("a"), _hit("b")))
    assert [(x["source"], x["type"]) for x in document["links"]] == [
        ("n:b", "supersedes")
    ]


def test_a_guess_and_a_missing_target_are_shown_as_such():
    links = [
        Link("n:a", "wiki:gone", how="inferred", source_file="/d/a.md", source_line=3),
        Link("n:b", "wiki:gone"),
    ]
    nodes = {i: _node(i) for i in ("n:a", "n:b")}
    nodes["wiki:gone"] = _node("wiki:gone", dangling=True, indexed=False)
    document = related("q", graph=LinkGraph(nodes, links), find=_finds(_hit("a")))
    shown = describe_related(document)
    assert "A mentions -> GONE  (nothing answers to it, inferred)  /d/a.md:3" in shown


def test_a_package_no_corpus_holds_is_not_given():
    graph = _graph(("p:lib", "package:numpy"), ("p:other", "package:numpy"))
    graph.nodes["package:numpy"].update(kind="package", indexed=False)
    find = _finds(_hit("lib", parts=(("p", "lib"),)))
    assert related("q", graph=graph, find=find)["related"] == ["p:other"]


def test_a_file_in_two_corpora_is_one_thing(tmp_path):
    graph = _graph(("n:c", "a:x"), ("b:x", "n:d"), ("a:y", "n:d"), ("b:y", "n:d"))
    for name in ("x", "y"):
        for corpus in "ab":
            graph.nodes[f"{corpus}:{name}"]["path"] = str(tmp_path / f"{name}.md")
    find = _finds(_hit("x", parts=(("b", "x"),)))
    document = related("q", graph=graph, find=find)
    assert document["found"] == ["b:x"]
    assert set(document["related"]) == {"n:c", "n:d", "a:y"}


def test_the_records_one_corpus_keeps_in_a_file_stay_apart(tmp_path):
    """Else the links of one would be told of the other."""
    graph = _graph(("n:row1", "n:doc"), ("n:row2", "n:other"), ("b:log", "n:far"))
    for id_ in ("n:row1", "n:row2", "b:log"):
        graph.nodes[id_]["path"] = str(tmp_path / "log.md")
    document = related("q", graph=graph, find=_finds(_hit("row2")))
    assert document["found"] == ["n:row2"] and document["related"] == ["n:other"]


def test_two_packages_that_share_a_readme_are_two_and_a_readme_is_its_packages(
    tmp_path,
):
    for name in ("pa", "pb"):
        (tmp_path / name).mkdir()
    (tmp_path / "pa" / "README.md").write_text("# Both\n")
    try:
        (tmp_path / "pb" / "README.md").symlink_to(tmp_path / "pa" / "README.md")
    except OSError:
        pytest.skip("no links here")
    graph = _graph(("p:pa", "p:pc"), ("q:pb", "p:pd"), ("r:readme", "n:x"))
    for id_, path in (("p:pa", "pa"), ("q:pb", "pb")):
        graph.nodes[id_].update(kind="package", path=str(tmp_path / path))
    graph.nodes["r:readme"]["path"] = str(tmp_path / "pa" / "README.md")
    document = related("q", graph=graph, find=_finds(_hit("pa", source="p")))
    assert document["related"] == ["n:x", "p:pc"]


def test_an_indexed_thing_is_never_shown_as_the_name_several_things_answer_to(tmp_path):
    graph = _graph(
        ("n:a", "repos:lib"), ("n:b", "file:lib"), lib={"path": str(tmp_path)}
    )
    graph.nodes["file:lib"].update(ambiguous=True, indexed=False)
    document = related("q", graph=graph, find=_finds(_hit("a")))
    assert document["related"] == ["repos:lib"]


def test_a_ranking_of_the_whole_graph_gives_only_what_the_hits_reach():
    graph = _graph(("n:a", "n:b"), ("n:b", "n:c"), ("n:b", "n:d"), ("n:x", "n:y"))
    seen = []

    def degree(pairs, starts):
        seen.extend([len(list(pairs)), len(list(pairs))])
        return {i: sum(i in pair for pair in pairs) for pair in pairs for i in pair}

    document = related("q", graph=graph, find=_finds(_hit("a")), rank=degree)
    assert document["related"] == ["n:b", "n:c", "n:d"] and seen == [4, 4]
    assert "2 scored, but no link leads there" in document["note"]


def test_a_way_is_told_from_the_hit_on():
    graph = _graph(("n:b", "n:a"), ("n:b", "n:c"), ("n:d", "n:c"))
    document = related("q", graph=graph, find=_finds(_hit("a")))
    ways = {n["id"]: n["way"] for n in document["nodes"] if "way" in n}
    steps = [(x["source"], x["target"]) for x in document["links"]]
    assert [steps[i] for i in ways["n:d"]] == [
        ("n:b", "n:a"),
        ("n:b", "n:c"),
        ("n:d", "n:c"),
    ]


def test_the_weight_of_a_hit_is_shared_by_its_nodes_and_summed_for_one_file(tmp_path):
    graph = _graph(("p:lib", "n:x"), ("r:lib", "n:x"), ("a:f", "n:y"), ("b:f", "n:y"))
    for id_ in ("a:f", "b:f"):
        graph.nodes[id_]["path"] = str(tmp_path / "f.md")
    seen = {}
    rank = lambda pairs, starts: seen.update(starts) or {}
    hits = [
        _hit("lib", parts=(("p", "lib"), ("r", "lib"))),
        _hit("f", source="a"),
        _hit("f", source="b"),
    ]
    related("q", graph=graph, find=_finds(*hits), rank=rank)
    assert seen == {"p:lib": 0.5, "r:lib": 0.5, "a:f": pytest.approx(1 / 2 + 1 / 3)}


def test_a_relative_path_does_not_say_which_file():
    graph = _graph(("a:x", "n:one"), ("b:x", "n:two"))
    for id_ in ("a:x", "b:x"):
        graph.nodes[id_]["path"] = "README.md"
    document = related("q", graph=graph, find=_finds(_hit("x", source="a")))
    assert document["related"] == ["n:one"]


def test_small_scores_keep_their_order():
    graph = _graph(("n:a", "n:b"), ("n:a", "n:c"))
    small = lambda pairs, starts: {"n:b": 1e-11, "n:c": 9e-11}
    document = related("q", graph=graph, find=_finds(_hit("a")), rank=small)
    assert document["related"] == ["n:c", "n:b"]


def test_the_ids_of_a_merged_hit_are_not_mixed_across_corpora():
    """``p:me/lib`` is another thing than the ``lib`` of p and the ``me/lib`` of r."""
    from ir.find import FindHit, merge_same_thing

    graph = _graph(("p:lib", "p:dep"), ("r:me/lib", "r:other"), ("p:me/lib", "p:wrong"))
    link = "https://github.com/me/lib"
    hits = [
        FindHit("lib", "packages", "lib", link=link, source="p"),
        FindHit("me/lib", "repos", "lib", link=link, source="r"),
    ]
    (merged,) = merge_same_thing(hits)
    document = related("q", graph=graph, find=_finds(merged))
    assert document["found"] == ["p:lib", "r:me/lib"]
    assert document["related"] == ["p:dep", "r:other"]


def test_another_ranking_can_be_given():
    graph = _graph(("n:a", "n:b"), ("n:a", "n:c"))
    by_name = lambda pairs, starts: {i: ord(i[-1]) for p in pairs for i in p}
    document = related("q", graph=graph, find=_finds(_hit("a")), rank=by_name)
    assert document["related"] == ["n:c", "n:b"]


def test_only_the_asked_types_are_followed():
    graph = _graph(
        ("n:a", "n:b"), ("n:a", "n:c", "amends"), ("n:c", "n:d", "supersedes")
    )
    find = _finds(_hit("a"))
    document = related("q", types="amends,supersedes", graph=graph, find=find)
    assert document["related"] == ["n:c", "n:d"]
    assert related("q", types=["amends"], graph=graph, find=find)["related"] == ["n:c"]
    none = related("q", types="cites", graph=graph, find=find)
    assert none["related"] == [] and "there are: amends, mentions" in none["note"]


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
    lib = _hit("lib", parts=(("p", "lib"), ("r", "me/lib")))
    document = related("q", graph=graph, find=_finds(lib, _hit("nowhere")))
    assert document["found"] == ["p:lib", "r:me/lib"]
    assert document["related"] == ["p:dep", "r:other"]
    assert document["unlinked"] == ["nowhere"]
    assert "not in the link graph: nowhere" in describe_related(document)


def test_the_earlier_hit_pulls_more():
    graph = _graph(("n:a", "n:from-a"), ("n:b", "n:from-b"))
    document = related("q", graph=graph, find=_finds(_hit("b"), _hit("a")))
    assert document["related"] == ["n:from-b", "n:from-a"]
    none = related("q", k=0, graph=graph, find=_finds(_hit("b")))
    assert "no links lead" not in describe_related(none)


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
    # looking around an answer is not asking again
    from ir.querylog import misses

    F.find("zebra", scope="notes", caller="cli")
    verb("zebra", scope="notes", caller="cli")
    related("zebra folder")
    related("zebra folder kept")
    assert misses().chains == []
    before = [h.id for h in F.find("zebra", scope="notes", log=None).hits]
    assert before == ["uploads.md"]  # the search itself returns what it did
    with pytest.raises(SystemExit, match="ir related: "):
        verb("zebra", scope="no-such-scope")
