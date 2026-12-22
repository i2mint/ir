"""Typed links read from the indexed documents, and what is around one of them (#241)."""

import dataclasses
import functools
import json
import os
import re

import pytest

import ir
from ir import links as L
from ir import secret_scan
from ir.find import find, live_redactor
from ir.links import LinkDocument, ego, link_graph, links_of
from ir.related import related
from ir.scopes import Scope


def _doc(text, *, path="/d/adr/0003-c.md", repo="acme/app", id_="n:c", **fields):
    return LinkDocument(id_, text, path=path, repo=repo, fields=fields)


def _found(text, **kw):
    return [(x.type, x.dst, x.how) for x in links_of(_doc(text, **kw))]


# ----- the extractors ----- #


@pytest.mark.parametrize(
    "text, target",
    [
        ("see [b](b.md)", "file:/d/adr/b.md"),
        ("see [b](../x/b.md#part)", "file:/d/x/b.md"),
        ("see [b](<my notes/b c.md>)", "file:/d/adr/my notes/b c.md"),
        ("see [b](my%20notes/b.md)", "file:/d/adr/my notes/b.md"),
        ('see [b](b.md "a title")', "file:/d/adr/b.md"),
        ("[b]: ../b.md", "file:/d/b.md"),
        ("[b](foo_(bar).md)", "file:/d/adr/foo_(bar).md"),
        ("[![badge](i.svg)](b.md)", "file:/d/adr/b.md"),
        ("[a [nested] label](b.md)", "file:/d/adr/b.md"),
        ("[Setup](b.md#2-install)", "file:/d/adr/b.md"),
        ("_[plan](b.md)_", "file:/d/adr/b.md"),
        ("- ```sh\n  [x](x.md)\n  ```\n- [b](b.md)", "file:/d/adr/b.md"),
        ("```pip install x``` installs it\n[b](b.md)", "file:/d/adr/b.md"),
    ],
)
def test_markdown_links_to_files(text, target):
    assert _found(text) == [("mentions", target, "recorded")]


@pytest.mark.parametrize(
    "text",
    [
        "an image ![b](b.png)",
        "[a section](#part)",
        "[a site](https://example.org/b.md)",
        "[mail](mailto:a@example.org)",
        "[a page of the site this came from](/docs/no/such/page)",
        "the form is `[b](b.md)` or `[[b]]`",
        "```\n[b](b.md) and [[b]] and acme/tool#4\n```",
        "~~~md\n```\n[b](b.md)\n```\n~~~",
        'where: [["status", "==", "queued"]]',
        "if [[ -f x ]]; then",
        "heading {#12} and &#35; and v1.#3",
        "a file.md#12 and x/#7",
        "[^1]: Smith et al",
        "[b](my notes/b.md)",
        "rows[0](x) and f[a](b)",
        "color: #333333 and #0",
    ],
)
def test_what_is_no_link(text):
    assert _found(text) == []


def test_a_fence_ends_where_it_ends():
    found = links_of(_doc("````\n```\n[a](a.md)\n````\n[b](b.md)"))
    assert [(x.dst, x.source_line) for x in found] == [("file:/d/adr/b.md", 5)]


def test_issues_by_url_short_form_and_bare_number():
    text = (
        "[Why](https://github.com/Acme/Tool/issues/7), acme/tool#8, #12, "
        "https://github.com/acme/app/pull/3#discussion_r1"
    )
    assert _found(text) == [
        ("mentions", "github:acme/tool#7", "recorded"),
        ("mentions", "github:acme/app#3", "recorded"),
        ("mentions", "github:acme/tool#8", "recorded"),
        ("mentions", "github:acme/app#12", "inferred"),
    ]
    assert links_of(_doc(text))[0].label == "Why"
    # with no known repository, nothing says which issue a bare number is
    assert "#12" not in str(_found(text, repo=None))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("- **Supersedes:** ADR-0001", ("c", "supersedes", "1", "recorded")),
        ("| Supersedes | ADR 1 |", ("c", "supersedes", "1", "recorded")),
        ("Supersedes:\n\n- ADR-1", ("c", "supersedes", "1", "recorded")),
        ("> **Superseded by ADR-0001.**", ("1", "supersedes", "c", "recorded")),
        ("Status: superseded by ADR-1", ("1", "supersedes", "c", "observed")),
        ("This amends ADR-0001, which says", ("c", "amends", "1", "observed")),
        ("Amended by: ADR_1", ("1", "amends", "c", "recorded")),
    ],
)
def test_decision_lines_point_from_the_later_decision(text, expected):
    (link,) = links_of(_doc(text))
    ends = {"n:c": "c", "adr:/d/adr#1": "1"}
    assert (ends[link.src], link.type, ends[link.dst], link.how) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Supersedes: none",
        "the old one was superseded. See ADR-1",
        "| superseded by the rewrite | ADR-1 |",
        "Supersedes the old way. ADR-1 stays",
        "- **Supersedes:** —\n- **Related:** none, see ADR",
        "- Supersedes:\n- Related: `x`",
    ],
)
def test_a_decision_line_ends_with_its_sentence_or_cell(text):
    assert _found(text) == []


def _typed(text, **kw):
    links = links_of(_doc(text, **kw))
    return [(x.src, x.dst) for x in links if x.type != "mentions"]


@pytest.mark.parametrize(
    "text",
    [
        "- **Supersedes:** —\n- **Related:** [ADR 9](0009-r.md)",
        "- **Supersedes:**\n- **Related:** [ADR 9](0009-r.md)",
        "- ADR-5 supersedes ADR-2",
        "| [ADR 5](0005-e.md) | supersedes ADR-2 |",
        "ADR-5 is out: it supersedes ADR-2 and amends ADR-1",
        "It is not superseded by ADR-4",
        "This was never amended by ADR-4",
        "None of this supersedes ADR-5",
        "Supersedes nothing; ADR-1 stays",
        "Supersedes: none (ADR-1 stays)",
        "| Alias | not worth it. *(Superseded by ADR-4: no alias.)* |",
        "declaring one supersedes nothing (#239)",
        "It isn't superseded by ADR-4",
        "Neither amends nor supersedes ADR-4",
        "Valid until superseded by ADR-4",
        "The old way (superseded by ADR-4) is gone",
        "This supersedes ADR-one, and ADR-5 amends ADR-2",
        "the form is `Superseded by [ADR-N](n.md)`",
        "**Supersedes:**\n- **Related:** [x](0009-r.md)",
    ],
)
def test_what_says_nothing_of_this_decision(text):
    assert _typed(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "ADR-3 supersedes ADR-1",  # its own number
        "As ADR-5 says. This supersedes ADR-1",
        "Supersedes:\n1. ADR-1",
        "- Supersedes:\n  - ADR-1\n- Related: ADR-2",
        "As the team agreed, this supersedes ADR-1",
        "_This_ supersedes ADR-1, but not ADR-2",
        "| Notes | It is old. This supersedes ADR-1 |",
        "Issue: #43 · Supersedes part of ADR-1",
        "(supersedes ADR-1), with playback fixed by ADR-2",
        "Status: accepted, 2026-01-02, supersedes ADR-1",
        "---\nsupersedes: ADR-1\n---",
    ],
)
def test_what_does(text):
    assert _typed(text) == [("n:c", "adr:/d/adr#1")]


def test_a_full_stop_in_a_label_ends_nothing():
    for label in ("2. Use Postgres", "ADR 1. Storage vs. files"):
        assert _found(f"Amends [{label}](0001-a.md)") == [
            ("amends", "file:/d/adr/0001-a.md", "recorded")
        ]


def test_the_subject_of_the_next_relation_is_no_target():
    assert _typed("This supersedes ADR-1 and ADR-2, and ADR-5 amends ADR-4") == [
        ("n:c", "adr:/d/adr#1"),
        ("n:c", "adr:/d/adr#2"),
    ]


def test_a_front_matter_field_is_read():
    assert _typed("superseded_by: ADR-0004") == [("adr:/d/adr#4", "n:c")]


def test_a_wiki_link_with_its_own_text_is_a_target():
    assert _typed("Supersedes: [[0001-storage|the old one]]") == [
        ("n:c", "wiki:0001-storage")
    ]


def test_two_relations_on_one_line():
    found = links_of(_doc("Supersedes ADR-1, amended by ADR-2"))
    assert {(x.src, x.type, x.dst) for x in found} == {
        ("n:c", "supersedes", "adr:/d/adr#1"),
        ("adr:/d/adr#2", "amends", "n:c"),
    }


def test_a_typed_link_replaces_the_mention_of_the_same_target():
    assert _found("Supersedes: [ADR 1](0001-a.md)") == [
        ("supersedes", "file:/d/adr/0001-a.md", "recorded")
    ]


def test_skills_and_fields():
    found = _found(
        "the `tidy-up` skill, skill `x:sort`, .claude/skills/deploy/SKILL.md, `other`",
        deps=["My_Lib>=1", "numpy"],
        parent="toolbox",
    )
    assert found == [
        ("depends_on", "package:my-lib", "recorded"),
        ("depends_on", "package:numpy", "recorded"),
        ("part_of", "package:toolbox", "recorded"),
        ("mentions", "skill:tidy-up", "observed"),
        ("mentions", "skill:x:sort", "observed"),
        ("mentions", "skill:deploy", "observed"),
    ]


def test_hostile_text_is_read_in_linear_time():
    import time

    n = 30_000
    start = time.perf_counter()
    for text in ("[" * n, "[[" * n, "`" * n, "[a](" * n, "a/b#" * n, "skill `" * n):
        links_of(_doc(text))
        links_of(_doc("supersedes " + text))
    for text in (
        "supersedes ",
        "- Supersedes:\n",
        "Supersedes:\n",
        "- a\n  - amends\n",
    ):
        links_of(_doc(text * n))
    links_of(_doc(("amends[[" * 1200 + "\n") * 30))
    links_of(_doc(("this and " * 1000 + "supersedes ADR-1\n") * 20))
    assert time.perf_counter() - start < 20  # about 1 s; it was minutes when quadratic


# ----- the graph of built corpora ----- #


@pytest.fixture
def world(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setenv("PP", str(tmp_path / "pp"))
    monkeypatch.setattr(L, "_LOADED", {})
    root = tmp_path / "pp" / "app" / "docs"
    (root / "adr").mkdir(parents=True)
    git = tmp_path / "pp" / "app" / ".git"
    git.mkdir()
    (git / "config").write_text(
        '[remote "origin"]\n  url = https://github.com/acme/app.git\n'
    )
    (root / "plan.md").write_text("# The plan\n\nAfter #12. See [[storage]].\n")
    (root / "adr" / "0001-storage.md").write_text("# Files first\n")
    (root / "adr" / "0002-storage.md").write_text(
        "---\ntitle: Then S3\n---\nSupersedes: ADR-1\n\nWhy: [plan](../plan.md), "
        "[lost](../lost.md), [[no such note]]\n"
    )
    return root


def _build(root, name="notes", **kw):
    records = [
        {
            "id": p.relative_to(root).as_posix(),
            "text": p.read_text(),
            "path": str(p),
        }
        for p in sorted(root.rglob("*.md"))
    ]
    ir.registry.register(name, "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name=name, fetcher=lambda: records, metadata_keys=["path"]
    )
    return ir.build(source, embedder="light", **kw)


def _links(document):
    return {(x["source"], x["type"], x["target"]) for x in document["links"]}


def test_ego_is_a_document_of_titled_nodes_and_sourced_links(world):
    _build(world)
    document = ego("adr/0002-storage.md")
    json.dumps(document)
    focus, *others = document["nodes"]
    assert document["focus"] == focus["id"] == "notes:adr/0002-storage.md"
    assert focus["title"] == "Then S3"
    titles = {n["title"]: n for n in others}
    assert set(titles) == {"Files first", "The plan", "lost.md: lost", "no such note"}
    assert not titles["The plan"]["dangling"] and titles["The plan"]["indexed"]
    assert titles["no such note"]["dangling"] and titles["lost.md: lost"]["dangling"]
    first = document["links"][0]  # typed links come before mentions
    assert (first["type"], first["target"]) == (
        "supersedes",
        "notes:adr/0001-storage.md",
    )
    assert (
        first["source_file"].endswith("0002-storage.md") and first["source_line"] == 4
    )
    assert document["omitted"] == 0


def test_links_are_followed_backwards_by_type_and_depth(world):
    _build(world)
    old = "notes:adr/0001-storage.md"
    new, plan = "notes:adr/0002-storage.md", "notes:plan.md"
    assert _links(ego(old)) == {(new, "supersedes", old)}
    two = ego(old, depth=2)
    assert {(new, "supersedes", old), (new, "mentions", plan)} <= _links(two)
    assert (plan, "mentions", "github:acme/app#12") not in _links(two)
    assert _links(ego(old, depth=2, types=["supersedes"])) == {(new, "supersedes", old)}
    assert ego(old, depth=0)["links"] == []


def test_the_limit_keeps_the_typed_links_and_counts_the_rest(world):
    _build(world)
    document = ego("adr/0002-storage.md", limit=1)
    assert [x["type"] for x in document["links"]] == ["supersedes"]
    assert document["omitted"] == 3


def test_an_ambiguous_name_is_not_guessed(world):
    _build(world)
    # "storage" is the stem of neither file, and two decisions share it with a number
    assert "wiki:storage" in {n["id"] for n in ego("plan.md")["nodes"]}
    (world / "a").mkdir()
    (world / "b").mkdir()
    for folder in "ab":
        (world / folder / "same.md").write_text("# Same\n")
    (world / "a" / "x.md").write_text("to [[same]]")
    (world / "x.md").write_text("to [[same]]")
    _build(world)
    graph = link_graph()
    assert graph.neighbors("notes:a/x.md") == ["notes:a/same.md"]  # the one beside it
    assert graph.neighbors("notes:x.md") == ["wiki:same"]
    (world / "a" / "0007-x.md").write_text("# Seven")
    (world / "a" / "0007-y.md").write_text("# Also seven")
    (world / "a" / "0008-z.md").write_text("Amends: ADR-7")
    _build(world)
    graph = link_graph()
    assert graph.neighbors("notes:a/0008-z.md")[0].startswith("adr:")  # two sevens
    with pytest.raises(LookupError, match="names 2 things"):
        graph.resolve("Same")
    with pytest.raises(LookupError, match="close: notes:plan.md"):
        graph.resolve("notes:plans.md")


def test_a_name_of_several_things_is_told_from_one_of_none(world):
    (world / "a").mkdir()
    (world / "a" / "same.md").write_text("# Same\n")
    (world / "same.md").write_text("# Same\n")
    (world / "adr" / "x.md").write_text("[[same]] and [[nowhere]]")
    _build(world)
    around = ego("adr/x.md")
    state = {n["id"]: (n["dangling"], n["ambiguous"]) for n in around["nodes"]}
    assert state["wiki:same"] == (False, True)
    assert state["wiki:nowhere"] == (True, False)
    assert "several things answer to it" in L.describe(around)


def test_a_file_indexed_in_two_corpora_keeps_its_links(world):
    (world / "x.md").write_text("[plan](plan.md) and [[adr/0001-storage]]")
    _build(world)
    _build(world, name="again")
    graph = link_graph()
    for corpus in ("notes", "again"):
        assert graph.neighbors(f"{corpus}:x.md") == [
            f"{corpus}:plan.md",
            f"{corpus}:adr/0001-storage.md",
        ]
    _build(world / "adr", name="adrs")  # a third corpus, without the plan
    (world / "adr" / "y.md").write_text("[plan](../plan.md)")
    _build(world / "adr", name="adrs")
    assert link_graph().neighbors("adrs:y.md") == ["again:plan.md"]


def _build_records(name, *records):
    ir.registry.register(name, "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name=name, fetcher=lambda: list(records), metadata_keys=["path"]
    )
    definition = ir.registry.definition_id(ir.registry.get(name))
    ir.build(dataclasses.replace(source, definition=definition), embedder="light")


@pytest.mark.parametrize("audience", [None, "relay"])
def test_a_link_to_a_file_of_several_records_is_to_none_of_them(
    world, audience, monkeypatch
):
    log, note = world / "log.md", world / "note.md"
    log.write_text("# Log\n\nMonday, see [the log](log.md).\n\nTuesday\n")
    note.write_text("# Note\n\nIt is in [the log](log.md), that is [[log]].\n")
    text = "Monday, see [the log](log.md)."
    _build_records(
        "days",
        {"id": "rec1", "text": text, "path": str(log)},
        {"id": "rec2", "text": "Tuesday", "path": str(log)},
        {"id": "note", "text": note.read_text(), "path": str(note)},
    )
    ir.registry.set_visibility("days", "relay")
    graph = link_graph("days", audience=audience)
    file = f"file:{log.as_posix()}"
    assert graph.neighbors("days:note") == [file]
    assert graph.nodes[file]["ambiguous"] and not graph.nodes[file]["dangling"]
    monkeypatch.chdir(world)
    assert graph.resolve("log.md") == graph.resolve(str(log)) == file
    assert graph.neighbors("days:rec1") == []  # its own file
    assert not graph.links_at("days:rec1") and not graph.links_at("days:rec2")


def test_the_corpus_of_the_link_settles_which_record_of_a_file_it_is_to(world):
    log, note = world / "log.md", world / "note.md"
    log.write_text("# Log\n")
    note.write_text("[the log](log.md)\n")
    days = [{"id": f"rec{n}", "text": f"Day {n}", "path": str(log)} for n in (1, 2)]
    _build_records("days", *days)
    whole = {"id": "log", "text": "# Log", "path": str(log)}
    _build_records(
        "whole", whole, {"id": "note", "text": note.read_text(), "path": str(note)}
    )
    _build_records("a_note", {"id": "n", "text": note.read_text(), "path": str(note)})
    graph = link_graph()
    assert graph.neighbors("whole:note") == ["whole:log"]  # one record in its own corpus
    assert graph.neighbors("a_note:n") == ["whole:log"]  # and not "days", the first by name


def test_a_readme_linked_into_an_excluded_folder_is_not_read(world, tmp_path):
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "README.md").write_text("# Hush\n\n[[hushed note]]")
    package = tmp_path / "pkg"
    package.mkdir()
    try:
        os.symlink(hidden / "README.md", package / "README.md")
    except OSError:
        pytest.skip("no symbolic links here")
    records = [{"id": "pkg", "text": "a package", "path": str(package)}]
    ir.registry.register("p", "records", fetcher="unused:records")
    ir.build(
        ir.CorpusSource.from_records(
            name="p", fetcher=lambda: records, metadata_keys=["path"]
        ),
        embedder="light",
    )
    assert "wiki:hushed note" in link_graph().nodes
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text(f"{hidden.as_posix()}\n")
    assert "ush" not in json.dumps(dict(link_graph().nodes))
    # nor does a graph made before the file was excluded stay on the disk
    assert len(list((tmp_path / "cache" / "links").iterdir())) == 1


def test_a_circular_link_does_not_stop_the_graph(world, tmp_path):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text("nothing\n")
    (world / "x.md").write_text("[a](loop.md) [plan](plan.md)")
    _build(world)
    try:
        os.symlink(world / "loop.md", world / "loop.md")
    except OSError:
        pytest.skip("no symbolic links here")
    assert "notes:plan.md" in link_graph().neighbors("notes:x.md")


def test_a_damaged_corpus_is_named_and_an_unknown_one_refused(world):
    _build(world)

    def opener(name):
        if name == "broken":
            raise ValueError("damaged ghp_" + "a1B2" * 9)
        return ir.find.open_built_corpus(name)

    graph = link_graph(["notes", "broken"], open_corpus=opener)
    assert graph.unread["broken"].startswith("ValueError: damaged [redacted")
    assert "corpus broken could not be read" in L.describe(graph.ego("plan.md"))
    with pytest.raises(LookupError, match="'nope'"):
        link_graph("nope")
    assert link_graph("notes").ego("plan.md", types="mentions")["links"]


def test_many_things_of_one_name_are_matched_in_linear_time():
    import time

    docs = [_doc("[[same]]", id_=f"n:{i}/same", path=None) for i in range(3000)]
    nodes = [
        L._node_of(d, "n", d.id[2:], path=f"/d/{i}/same.md") for i, d in enumerate(docs)
    ]
    start = time.perf_counter()
    L.make_graph(zip(docs, nodes, strict=True))
    assert time.perf_counter() - start < 10  # well under 1 s; it was minutes


def test_few_graphs_are_kept(world, tmp_path):
    _build(world)
    link_graph()
    names = [f"c{i}" for i in range(L._MAX_KEPT + 2)]
    for name in names:
        _build(world, name=name)
        link_graph(name)
    kept = list((tmp_path / "cache" / "links").iterdir())
    assert len(kept) == L._MAX_KEPT + 1
    assert any(f.name.endswith("-all.json") for f in kept)  # the default one stays
    assert not link_graph([]).nodes


def test_the_title_is_no_comment_of_a_script(world):
    (world / "x.md").write_text(
        "\ufeff```sh\n# a comment\n```\n\n# The title #\n", "utf-8"
    )
    _build(world)
    assert link_graph()["notes:x.md"]["title"] == "The title"


def test_names_a_node_answers_to(world):
    _build(world)
    graph = link_graph()
    for name in ("notes:plan.md", "plan.md", str(world / "plan.md"), "the plan"):
        assert graph.resolve(name) == "notes:plan.md"
    for name in ("acme/app#12", "https://github.com/acme/app/issues/12"):
        assert graph.resolve(name) == "github:acme/app#12"
    assert isinstance(graph, ir.GraphStore)


def test_the_graph_is_kept_until_a_corpus_is_built_again(world, monkeypatch):
    _build(world)
    before = link_graph()
    calls = []
    real = L.make_graph
    monkeypatch.setattr(
        L, "make_graph", lambda *a, **k: calls.append(1) or real(*a, **k)
    )
    assert link_graph() is before
    L._LOADED.clear()  # another process
    again = link_graph()
    assert (again.nodes, again.links) == (before.nodes, before.links) and not calls
    (world / "plan.md").write_text("# The plan\n\nNothing.\n")
    assert link_graph() is again  # as old as the last build
    assert link_graph(refresh=True).neighbors("notes:plan.md") == []
    _build(world)
    assert link_graph().neighbors("notes:plan.md") == [] and len(calls) == 2
    (file,) = (world.parents[2] / "cache" / "links").glob("*.json")
    file.write_text("{damaged")
    L._LOADED.clear()
    assert link_graph().nodes and len(calls) == 3


def test_excluded_folders_are_neither_read_nor_shown(world, tmp_path):
    (world / "hushed-notes").mkdir()
    (world / "hushed-notes" / "p.md").write_text("# Hush\n\n[plan](../plan.md)")
    (world / "plan.md").write_text("# The plan\n\n[p](hushed-notes/p.md) [q](hushed-notes/q.md)")
    _build(world)
    assert "notes:hushed-notes/p.md" in link_graph().nodes
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text("app/docs/hushed-notes\n")
    graph = link_graph()
    assert "hushed-notes" not in json.dumps(
        [dict(graph.nodes), [vars(x) for x in graph.links]]
    )


def test_secrets_in_a_text_do_not_reach_the_graph(world):
    token = "ghp_" + "a1B2" * 9
    (world / "plan.md").write_text(f"# Plan {token}\n\n[use {token}](x.md) [[{token}]]")
    _build(world)
    kept = json.dumps(ego("plan.md"))
    assert token not in kept and "[redacted" in kept


def test_a_custom_redaction_is_not_bypassed(world):
    (world / "plan.md").write_text("# For Acme\n\n[Acme](acme.md)")
    _build(world, redact=lambda text: text.replace("Acme", "[client]"))
    document = ego("notes:plan.md")
    assert "Acme" not in json.dumps(document)


def test_links_hold_from_the_real_file_of_a_symlinked_document(world):
    away = world.parent / "shipped" / "deep"
    away.mkdir(parents=True)
    (away / "s.md").write_text("[beside](../note.md)")
    (away.parent / "note.md").write_text("# Note")
    try:
        os.symlink(away / "s.md", world / "s.md")
    except OSError:
        pytest.skip("no symbolic links here")
    _build(world)
    (link,) = [x for x in link_graph().links if x.src == "notes:s.md"]
    assert link.dst.endswith("/shipped/note.md")
    assert not link_graph()[link.dst]["dangling"]


def test_a_third_partys_extractor_adds_its_own_type(world):
    def implements(doc):
        for n, line in doc.prose:
            if line.startswith("Implements "):
                yield doc.link(f"wiki:{line[11:]}", line=n, type="implements")

    docs = [_doc("Implements the plan", id_="n:c"), _doc("# The plan", id_="n:p")]
    nodes = [L._node_of(d, "n", d.id[2:], path=None) for d in docs]
    graph = L.make_graph(zip(docs, nodes, strict=True), extractors=[implements])
    assert [(x.src, x.type, x.dst) for x in graph.links] == [
        ("n:c", "implements", "n:p")
    ]


def test_cli_neighbors_writes_a_page(world, tmp_path):
    from ir.cli import neighbors

    _build(world)
    out = tmp_path / "links.html"
    assert neighbors("plan.md", page=str(out)) == f"wrote {out}"
    assert "<title>The plan</title>" in out.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="nothing indexed"):
        neighbors("zzzz", page=str(tmp_path / "none.html"))
    assert not (tmp_path / "none.html").exists()
    for place in (tmp_path, tmp_path / "no_folder" / "links.html"):
        with pytest.raises(SystemExit, match="the page was not written"):
            neighbors("plan.md", page=str(place))


def test_a_label_that_only_repeats_the_number_is_left_out():
    doc = _doc("see [#12](https://github.com/ada/bread/issues/12)")
    graph = L.make_graph([(doc, L._node_of(doc, "n", "c", path=None))])
    assert graph["github:ada/bread#12"]["title"] == "ada/bread#12"


def test_cli_neighbors(world, capsys):
    from ir.cli import neighbors

    _build(world)
    shown = neighbors("adr/0002-storage.md", types="supersedes")
    assert "supersedes -> Files first  (notes:adr/0001-storage.md)" in shown
    assert "0002-storage.md:4" in shown and "The plan" not in shown
    assert "nothing answers to it" in neighbors("adr/0002-storage.md")
    assert "<- supersedes Then S3" in neighbors("adr/0001-storage.md")
    assert json.loads(neighbors("plan.md", json=True))["focus"] == "notes:plan.md"
    with pytest.raises(SystemExit, match="nothing indexed"):
        neighbors("zzzz")


def _quoting(world, name="r", **kw):
    """A corpus whose file says more than its record, built with the redaction of ``kw``."""
    (world / "a.md").write_text("# A\n\nsee [plan CODENAME-FALCON](b.md)\n")
    (world / "b.md").write_text("# B\n")
    records = [{"id": x, "text": "plans", "path": str(world / f"{x}.md")} for x in "ab"]
    ir.registry.register(name, "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name=name, fetcher=lambda: records, metadata_keys=["path"]
    )
    return ir.build(source, embedder="light", **kw)


def _hide(text):
    return text.replace("CODENAME-FALCON", "[hidden]")


def test_the_kept_graph_goes_with_the_redaction(world, monkeypatch):
    stamp = _quoting(world).store.write_stamp()
    assert "FALCON" in repr(link_graph("r"))
    assert _quoting(world, redact=_hide).store.write_stamp() == stamp  # no record changed
    assert "FALCON" not in repr(link_graph("r"))
    _quoting(world, name="other")
    assert "FALCON" in repr(link_graph("other"))
    codename = re.compile("CODENAME-[A-Z]+")
    monkeypatch.setitem(secret_scan.SECRET_PATTERNS, "codename", codename)
    monkeypatch.setattr(secret_scan.redact_secrets, "redact_id", "secrets-next")
    assert "FALCON" not in repr(link_graph("other"))


def test_a_store_that_does_not_say_its_redaction_is_read_by_its_ledger(world):
    store = _quoting(world, redact=_hide).store
    config = store.get_config()
    del config["redact"]  # as an older ir left it
    store.set_config(config)
    L._LOADED.clear()
    assert "FALCON" not in repr(link_graph("r", refresh=True))
    _quoting(world, name="plain")
    config = ir.open_corpus("plain").store.get_config()
    del config["redact"]
    ir.open_corpus("plain").store.set_config(config)
    assert "FALCON" in repr(link_graph("plain", refresh=True))


def test_a_path_that_no_file_can_have_does_not_stop_the_graph(world, monkeypatch):
    _build(world)
    closed = world / "closed" / "x.md"
    real = L.Path.is_dir

    def is_dir(self, **kw):
        if self == closed:
            raise PermissionError(13, "Permission denied")
        return real(self, **kw)

    monkeypatch.setattr(L.Path, "is_dir", is_dir)
    paths = (f"/{'q' * 5000}", "/nul\0", str(closed))
    _build_records("bad", *({"id": f"x{i}", "text": "x", "path": p} for i, p in enumerate(paths)))
    for patterns in ("", "/elsewhere/*\n"):
        (ir.config.config_dir() / "exclude").write_text(patterns)
        graph = link_graph(refresh=True)
        assert {"bad:x0", "bad:x1", "bad:x2"} <= set(graph.nodes)
        assert graph.neighbors("notes:plan.md")
        scopes = {"s": Scope("s", ("bad",))}
        search = functools.partial(find, scope="s", scopes=scopes, mode="lexical")
        assert search("x").outcome == "hits", search("x").error
        assert related("x", find=search, graph=graph)["found"]


def test_a_ledger_from_before_redactions_were_noted_is_read_strictly(world):
    store = _quoting(world).store
    for key, entry in store.ledger_items():
        store.set_ledger_entry(key, {k: v for k, v in entry.items() if k != "redact_id"})
    store.set_config({k: v for k, v in store.get_config().items() if k != "redact"})
    redact = live_redactor(ir.open_corpus("r"))
    assert "AKIA" not in redact("key AKIA" + "A1B2C3D4E5F6G7H8")


@pytest.mark.skipif(os.name == "nt", reason="no such modes there")
def test_the_kept_graph_is_its_owners(world):
    _build(world)
    folder = ir.config.cache_dir() / "links"
    folder.mkdir(parents=True)
    folder.chmod(0o755)
    left, fresh = folder / ".x.json.1.tmp", folder / ".x.json.2.tmp"
    for file in (left, fresh):
        file.write_text("x")
    os.utime(left, (0, 0))
    link_graph()
    assert folder.stat().st_mode & 0o777 == 0o700
    [file] = folder.glob("*.json")
    assert file.stat().st_mode & 0o777 == 0o600
    assert not left.exists() and fresh.exists()
