"""Who may see a corpus, and ``find`` for an audience (#215)."""

import contextlib
import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import threading
import types

import pytest

import ir
import ir.cli
from ir.find import federated_discover, find
from ir.querylog import MemoryLog
from ir.scopes import Scope, load_scopes
from ir.visibility import AUDIENCES, NotOpen, is_open_to, visibility_of


def _build(source, **kw):
    """Build ``source`` as the registered definition of its name, whose fetcher is not there."""
    definition = ir.registry.definition_id(ir.registry.get(source.name))
    source = dataclasses.replace(source, definition=definition)
    return ir.build(source, embedder="light", **kw)


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Three built corpora, each with a note on tea: ``mine``, ``shared`` and ``blog``."""
    monkeypatch.setenv("IR_SCOPES", str(tmp_path / "scopes.toml"))
    for name in ("mine", "shared", "blog"):
        ir.registry.register(name, "records", fetcher="unused:records")
        records = [{"id": f"{name}-tea", "text": f"notes on tea for {name}"}]
        _build(ir.CorpusSource.from_records(name=name, fetcher=lambda r=records: r))
    ir.registry.set_visibility("shared", "relay")
    ir.registry.set_visibility("blog", "public")
    return tmp_path


SCOPES = {
    "all_notes": Scope("all_notes", ("mine", "shared", "blog")),
    "private": Scope("private", ("mine",)),
    "ghosts": Scope("ghosts", ("never_built",), visibility="public"),
}


def _find(query="tea", **kw):
    kw = {"scopes": SCOPES, "log": None, "mode": "lexical", "formulate": None} | kw
    return find(query, **kw)


def _sources(result):
    return {h.source for h in result.hits}


@pytest.mark.parametrize(
    "audience, seen",
    [
        (None, {"mine", "shared", "blog"}),
        ("owner", {"mine", "shared", "blog"}),
        ("relay", {"shared", "blog"}),
        ("public", {"blog"}),
    ],
)
def test_an_audience_finds_only_what_is_open_to_it(world, audience, seen):
    assert _sources(_find(audience=audience, scope="all_notes")) == seen


def test_an_owners_search_is_the_same_as_one_without_an_audience(world):
    def shown(result):
        return {**result.to_dict(), "latency_ms": 0}

    assert shown(_find(audience="owner")) == shown(_find())


def test_a_withheld_corpus_is_neither_opened_nor_looked_up_nor_named(world):
    opened = []

    def spy(name):
        opened.append(name)
        return ir.find.open_built_corpus(name)

    log = MemoryLog()
    # the id is typed in full, which finds a thing that ranking left out
    result = _find(
        "mine-tea", audience="relay", scope="all_notes", open_corpus=spy, log=log
    )
    assert "mine" not in opened
    shown = result.to_dict()
    assert shown.pop("query") == "mine-tea"
    assert "mine" not in json.dumps(shown) and "private" not in json.dumps(shown)
    assert result.note == "corpora of these scopes not open to this audience: 1"
    assert opened == ["shared", "blog"]
    (record,) = log
    assert record["withheld_corpora"] == ["mine"] and record["audience"] == "relay"


def test_a_scope_withheld_whole_is_not_called_unbuilt(world):
    result = _find(audience="public", scope="private")
    assert result.hits == [] and result.outcome == "zero"
    assert "not built" not in str(result) and "audience: 1" in result.note
    assert "no scope open to this audience is built" in result.note
    ir.registry.register("never_built", "records", fetcher="unused:records")
    ghosts = _find(audience="public", scope="ghosts")
    assert ghosts.skipped_scopes == ["ghosts"] and "is built" in ghosts.note
    assert "is built" not in _find(audience="public").note


def test_an_unknown_scope_does_not_list_the_others(world):
    with pytest.raises(ValueError) as error:
        _find(audience="relay", scope="nope")
    assert "private" not in str(error.value)
    with pytest.raises(ValueError, match="private"):
        _find(scope="nope")


def test_query_variants_are_not_told_to_others(world):
    def formulate(query):
        return [query, "a private nickname"]

    assert "nickname" in _find(formulate=formulate).note
    log = MemoryLog()
    result = _find(formulate=formulate, audience="relay", log=log)
    assert "nickname" not in str(result.to_dict())
    assert next(iter(log))["variants"] == ["a private nickname"]


def test_an_unknown_audience_is_an_error(world):
    with pytest.raises(ValueError, match="owner, relay, public"):
        _find(audience="friends")


@pytest.mark.parametrize("own", [None, *AUDIENCES])
@pytest.mark.parametrize("scope", [None, *AUDIENCES])
def test_the_strictest_label_holds(own, scope):
    scopes = {
        "a": Scope("a", ("c",), visibility=scope),
        "b": Scope("b", ("c",)),
        "other": Scope("other", ("d",), visibility="owner"),
    }
    entry = {"visibility": own} if own else {}
    label = visibility_of("c", scopes=scopes.values(), registered={"c": entry})
    given = [x for x in (own, scope) if x]
    assert label == (min(given, key=AUDIENCES.index) if given else "owner")


@pytest.mark.parametrize(
    "registry",
    [
        {"c": {"visibility": "team"}},
        {"c": {"visibility": None}},
        {"c": {"visibility": ["public"]}},
        {"c": "public"},
        {},
        ["c"],
        {"c": {}, "c!": {"visibility": "owner"}},  # kept in the same folder
        {"c": {"visibility": "public"}, "c!": {}},
    ],
)
def test_what_cannot_be_read_is_the_owners(registry):
    scopes = [Scope("a", ("c",), visibility="public")]
    assert visibility_of("c", scopes=scopes, registered=registry) == "owner"
    assert not is_open_to("team", "relay")


def test_labels_are_kept_and_validated(world):
    assert ir.registry.get("blog")["visibility"] == "public"
    assert ir.registry.get("blog")["kind"] == "records"
    with pytest.raises(ValueError, match="visibility must be one of"):
        ir.registry.set_visibility("blog", "all")
    with pytest.raises(KeyError):
        ir.registry.set_visibility("nope", "relay")
    ir.registry.register("blog", "records", fetcher="unused:records")
    assert visibility_of("blog") == "public"  # the same definition again


def test_a_redefined_corpus_is_closed_even_under_an_open_scope(world):
    scopes = {"s": Scope("s", ("mine", "blog"), visibility="public")}
    ir.registry.set_visibility("mine", "owner")
    for fetcher in ("unused:records", "other:records"):
        ir.registry.register("mine", "records", fetcher=fetcher)
        assert _sources(_find(audience="public", scopes=scopes)) == {"blog"}
    ir.registry.register("blog", "records", fetcher="other:records")
    assert _sources(_find(audience="public", scopes=scopes)) == set()


def test_a_scope_label_holds_for_every_name_of_its_folder():
    scopes = [Scope("a", ("c!",), visibility="owner")]
    entries = {"c": {"visibility": "public"}}
    assert visibility_of("c", scopes=scopes, registered=entries) == "owner"


def test_an_index_filled_by_another_definition_is_not_opened(world):
    again = {"fetcher": "unused:records", "metadata_keys": ("a", "b")}
    with pytest.raises(ValueError, match="has an index already"):
        ir.registry.register("mine", "records", visibility="public", **again)
    ir.registry.register("mine", "records", **again)  # saved now, not built
    with pytest.raises(ValueError, match="has an index already"):
        ir.registry.register("mine", "records", visibility="public", **again)
    ir.registry.unregister("mine")  # its data stay
    with pytest.raises(ValueError, match="has an index already"):
        ir.registry.register("mine", "records", visibility="public", **again)
    ir.registry.register("new", "records", visibility="public", **again)
    for _ in range(2):  # at each refresh, with a tuple that the file keeps as a list
        ir.registry.register("new", "records", **again)
        assert ir.registry.get("new")["visibility"] == "public"
    ir.registry.register("new", "records", visibility="relay", **again)
    assert ir.registry.get("new")["visibility"] == "relay"


def test_labelling_a_preset_starts_no_background_work(world):
    with pytest.raises(KeyError):
        ir.registry.set_visibility("sessions", "owner")  # never built here
    assert ir.registry.get("sessions") is None
    from ir.cli import visibility

    assert "sessions" not in visibility()
    ir.store.CorpusStore.local("sessions").set_config({"name": "sessions"})
    assert "owner   sessions" in visibility()
    ir.registry.set_visibility("sessions", "owner")
    entry = ir.registry.get("sessions")
    assert entry["kind"] == "sessions"
    assert entry["maintenance"]["reindex"]["on"] == "manual"


def test_a_configured_label_holds_for_scopes_given_in_the_call(world):
    (world / "scopes.toml").write_text(
        '[scopes.notes]\ncorpora = ["blog"]\nvisibility = "owner"\n'
    )
    assert _sources(_find(audience="public")) == set()


def test_errors_do_not_tell_others_what_they_quote(world):
    (world / "scopes.toml").write_text(
        '[scopes.lawsuit]\ncorpora = ["mine"]\nvisibility = "all"\n'
    )
    with pytest.raises(ValueError) as error:
        _find(audience="public", scopes=None)
    assert "lawsuit" not in str(error.value)
    (world / "scopes.toml").write_text("")

    def failing(corpora, query, **kw):
        raise ValueError("cannot parse 'a private nickname'")

    log = MemoryLog()
    result = _find(audience="public", search=failing, log=log)
    assert "nickname" not in json.dumps(result.to_dict()) + str(result)
    assert "nickname" in json.dumps(next(iter(log)))


def test_a_failure_is_told_to_others_without_what_it_says(world, capsys):
    def opener(name):
        if name == "shared":
            raise OSError("cannot read the nickname file")
        return ir.find.open_built_corpus(name)

    def formulate(query):
        raise RuntimeError("no such nickname")

    result = _find(audience="relay", open_corpus=opener, formulate=formulate)
    assert _sources(result) == {"blog"} and "did not run as usual" in result.note
    assert "nickname" not in str(result) + capsys.readouterr().err
    scopes_failing = {"s": Scope("s", ("blog",))}
    with pytest.raises(ValueError) as error:
        _find(audience="relay", scopes=scopes_failing, scope="nickname")
    assert "nickname" not in str(error.value)


def test_a_damaged_config_stops_the_command_before_it_writes(world):
    from ir import cli

    (world / "scopes.toml").write_text('[scopes.x]\ncorpora = "blog"\n')
    with pytest.raises(SystemExit, match="needs corpora"):
        cli.visibility("blog", "owner")
    assert ir.registry.get("blog")["visibility"] == "public"


def test_a_search_with_nothing_open_to_it_is_no_miss(world):
    from ir.querylog import misses

    log = MemoryLog()
    _find("tea", audience="public", scope="private", log=log)
    _find("zzzz", scope="private", log=log)
    _find("yyyy", audience="public", scope="all_notes", log=log)  # searched one
    ir.registry.register("ghost", "records", fetcher="u:r", visibility="public")
    some = {"s": Scope("s", ("mine", "ghost"))}
    _find("xxxx", audience="public", scopes=some, log=log)  # one open, not built
    report = misses(log)
    assert [r["query"] for r in report.failed] == ["zzzz", "yyyy", "xxxx"]
    assert [len(chain) for chain in report.chains] == [3]


def test_a_scope_is_labelled_in_the_config(world):
    config = world / "scopes.toml"
    config.write_text('[scopes.notes]\ncorpora = ["mine"]\nvisibility = "relay"\n')
    assert load_scopes()["notes"].visibility == "relay"
    assert visibility_of("mine") == "relay"
    config.write_text('[scopes.notes]\ncorpora = ["mine"]\nvisibility = "team"\n')
    with pytest.raises(ValueError, match=r"\[scopes.notes\] visibility must be"):
        load_scopes()


def test_cli(world):
    from ir import cli

    assert cli.visibility().split() == "public blog owner mine relay shared".split()
    assert cli.visibility("mine", "relay").split() == ["relay", "mine"]
    with pytest.raises(SystemExit, match="no corpus is registered or built"):
        cli.visibility("nope")
    with pytest.raises(SystemExit, match="must be one of"):
        cli.visibility("mine", "everyone")
    (world / "scopes.toml").write_text('[scopes.notes]\ncorpora = ["mine", "blog"]\n')
    cli.visibility("mine", "owner")
    shown = json.loads(
        cli.find("tea", scope="notes", mode="lexical", audience="relay", json=True)
    )
    assert [h["source"] for h in shown["hits"]] == ["blog"]


@pytest.mark.parametrize("damaged", ["text", ["a"], 3, None])
def test_a_damaged_entry_is_registered_again(world, damaged):
    path = ir.config.registry_path()
    path.write_text(json.dumps({"x": damaged}))
    ir.registry.register("x", "records", fetcher="unused:records")
    assert ir.registry.get("x")["kind"] == "records"


def test_a_damaged_registry_ends_the_command_cleanly(world):
    from ir import cli

    ir.config.registry_path().write_text('{"x": ')
    with pytest.raises(SystemExit, match="ir visibility: "):
        cli.visibility()


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links and file modes")
def test_the_registry_file_keeps_its_link_and_its_mode(world):
    path, real = ir.config.registry_path(), world / "real.json"
    path.rename(real)
    real.chmod(0o600)
    path.symlink_to(real)
    ir.registry.register("x", "records", fetcher="unused:records")
    assert path.is_symlink() and "x" in json.loads(real.read_text())
    assert real.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_a_scopes_config_that_leads_nowhere_opens_nothing(world):
    (world / "scopes.toml").symlink_to(world / "gone.toml")
    with pytest.raises(ValueError, match="scopes config"):
        _find(audience="public")
    assert _sources(_find(scope="all_notes")) == {"mine", "shared", "blog"}


def test_names_that_differ_by_case_need_a_label_each():
    entries = {"Notes": {"visibility": "public"}, "notes": {}}
    assert visibility_of("Notes", scopes=[], registered=entries) == "owner"


# ------------------------------------------------- search, discover, and what links to what


OPENERS = {
    "search": lambda corpus, **kw: ir.search(corpus, "tea", mode="lexical", **kw),
    "discover": lambda corpus, **kw: ir.discover(corpus, "tea", mode="lexical", **kw),
    "tool": lambda corpus, **kw: ir.tools.search(
        "tea", corpus=corpus, mode="lexical", **kw
    ),
    "bound tool": lambda corpus, **kw: ir.make_search(corpus, mode="lexical", **kw)(
        "tea"
    ),
}


@pytest.fixture
def opened(monkeypatch):
    """The names of the corpora whose store was opened, or asked what it was built from."""
    from ir.store import CorpusStore

    names, local = [], CorpusStore.local
    monkeypatch.setattr(
        CorpusStore,
        "local",
        lambda name, *a, **kw: names.append(name) or local(name, *a, **kw),
    )
    return names


@pytest.mark.parametrize("ask", OPENERS.values(), ids=OPENERS)
def test_a_named_corpus_is_refused_to_whom_it_is_not_open(world, ask, opened):
    for audience, corpora in {
        None: ("mine", "shared", "blog"),
        "owner": ("mine", "shared", "blog"),
        "relay": ("shared", "blog"),
        "public": ("blog",),
    }.items():
        for corpus in corpora:
            assert ask(corpus, audience=audience)
    opened.clear()
    said = []
    for corpus in ("mine", "zzzz"):  # one that is there reads as one that is not
        with pytest.raises(NotOpen) as refused:
            ask(corpus, audience="relay")
        said.append(str(refused.value).replace(corpus, "X"))
    assert said[0] == said[1] and opened == []
    with pytest.raises(ValueError, match="audience must be one of"):
        ask("blog", audience="everybody")


def test_an_opened_corpus_goes_by_the_label_of_its_name(world):
    assert ir.search(ir.open_corpus("shared"), "tea", mode="lexical", audience="relay")
    mine, shared = ir.open_corpus("mine"), ir.open_corpus("shared")
    for corpus in (mine, shared, ("blog", mine), [shared, "blog"]):
        with pytest.raises(NotOpen):
            ir.discover(corpus, "tea", audience="public")
    loose = ir.build(
        ir.CorpusSource.from_records(
            name="loose", fetcher=lambda: [{"id": "a", "text": "tea"}]
        ),
        embedder="light",
    )
    with pytest.raises(NotOpen, match="loose"):
        ir.search(loose, "tea", audience="relay")


def test_an_opened_corpus_does_not_give_what_it_held_before_its_label(world):
    held = ir.open_corpus("mine")
    tool = ir.make_search(held, audience="public", mode="dense")
    assert ir.search(held, "tea", mode="dense")[0].artifact_id == "mine-tea"
    clean = ir.CorpusSource.from_records(
        name="mine", fetcher=lambda: [{"id": "clean", "text": "tea for all"}]
    )
    _build(clean)
    ir.registry.set_visibility("mine", "public")
    assert "mine-tea" not in repr(tool("tea")) and "clean" in repr(tool("tea"))
    for search in (ir.search, ir.discover):
        found = repr(search(held, "tea", mode="dense", audience="public"))
        assert "mine-tea" not in found and "clean" in found


def test_several_corpora_are_refused_when_one_is_not_open(world, opened):
    both = ir.discover(["shared", "blog"], "tea", mode="lexical", audience="relay")
    assert both.results
    opened.clear()
    with pytest.raises(NotOpen, match="'mine'") as refused:
        ir.discover(["blog", "mine"], "tea", mode="lexical", audience="relay")
    assert "blog" not in str(refused.value) and "mine" not in opened


def test_a_bound_audience_is_no_parameter_of_the_tool(world):
    import inspect

    tool = ir.make_search("shared", mode="lexical", audience="relay")
    assert "audience" not in inspect.signature(tool).parameters and tool("tea")
    ir.registry.set_visibility(
        "shared", "owner"
    )  # closed since: refused at the next call
    with pytest.raises(NotOpen):
        tool("tea")


def test_labels_that_cannot_be_read_open_nothing(world):
    (world / "scopes.toml").write_text(
        '[scopes.secret_plans]\ncorpora = "', encoding="utf-8"
    )
    with pytest.raises(NotOpen) as refused:
        ir.search("blog", "tea", audience="public")
    assert "secret_plans" not in str(refused.value)
    assert ir.search("blog", "tea", mode="lexical")


@pytest.fixture
def linked(world):
    """``open.md`` (relay) and ``closed.md`` (its owner's), each linking to the other."""
    for name, other, title in (
        ("open", "closed", "Tea plan"),
        ("closed", "open", "Secret blend"),
    ):
        file = world / name / f"{name}.md"
        file.parent.mkdir()
        file.write_text(
            f"# {title}\n\ntea, see [the other](../{other}/{other}.md)\n",
            encoding="utf-8",
        )
        records = [
            {
                "id": file.name,
                "text": file.read_text(encoding="utf-8"),
                "path": str(file),
            }
        ]
        ir.registry.register(f"{name}_notes", "records", fetcher="unused:records")
        source = ir.CorpusSource.from_records(
            name=f"{name}_notes", fetcher=lambda r=records: r, metadata_keys=["path"]
        )
        _build(source)
    ir.registry.set_visibility("open_notes", "relay")
    return world


def test_links_are_read_only_from_what_is_open(linked, opened):
    from ir.links import link_graph

    whole = link_graph()
    assert {"open_notes", "closed_notes"} <= set(opened)
    opened.clear()
    graph = link_graph(audience="relay")
    assert not {"closed_notes", "mine"} & set(opened)
    assert "Secret blend" not in repr(graph) and "Tea plan" in repr(graph)
    assert link_graph(audience="relay") is graph  # kept, apart from the whole one
    assert link_graph() is whole and link_graph(audience="owner") is whole
    # the same corpora for the owner are another graph, whichever was made first
    assert link_graph(["open_notes", "shared", "blog"]) != graph
    ir.registry.set_visibility("open_notes", "owner")
    assert "Tea plan" not in repr(link_graph(audience="relay"))
    for corpora in ("closed_notes", ["shared", "zzzz"]):
        with pytest.raises(NotOpen):
            link_graph(corpora, audience="relay")


def test_whether_a_closed_file_is_there_is_not_told(linked):
    from ir.links import link_graph

    file = linked / "open" / "open.md"
    text = "# Tea plan\n\n[a](../closed/closed.md) [b](../closed/nothere.md) [c]({}) [d](/no/such.md) o/r#3\n"
    records = [
        {
            "id": "open.md",
            "text": text.format(linked / "closed" / "closed.md"),
            "path": str(file),
        }
    ]
    source = ir.CorpusSource.from_records(
        name="open_notes", fetcher=lambda: records, metadata_keys=["path"]
    )
    file.write_text(records[0]["text"], encoding="utf-8")
    _build(source)
    told = link_graph(audience="relay")
    assert [x.dst for x in told.links_at("open_notes:open.md")] == ["github:o/r#3"]
    assert not any("closed" in id_ or "such" in id_ for id_ in told.nodes)
    assert "nothere.md" in repr(link_graph())


@pytest.mark.parametrize("damaged", ["a scope", "a folder", "the registry"])
def test_labels_that_cannot_be_read_are_not_quoted_by_the_links(linked, damaged):
    from ir import cli
    from ir.config import registry_path
    from ir.links import link_graph

    if damaged == "a scope":
        text = '[scopes.nightfall]\ncorpora = ["mine"]\nvisibility = "x"\n'
        (linked / "scopes.toml").write_text(text, encoding="utf-8")
    elif damaged == "a folder":
        (linked / "scopes.toml").mkdir()
    else:
        registry_path().write_text("{nightfall", encoding="utf-8")
    for ask in (
        lambda: link_graph(audience="relay"),
        lambda: cli.neighbors("open.md", audience="relay"),
        lambda: cli.related("tea", audience="relay"),
        lambda: cli.search("blog", "tea", audience="relay"),
    ):
        with pytest.raises((SystemExit, ValueError)) as refused:
            ask()
        assert "who may see a corpus cannot be read here" in str(refused.value)
        assert "nightfall" not in str(refused.value) and str(linked) not in str(
            refused.value
        )


def _build_open(name, records):
    ir.registry.register(name, "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name=name, fetcher=lambda: records, metadata_keys=["path", "title"]
    )
    _build(source)
    ir.registry.set_visibility(name, "public")


def test_a_file_is_not_read_for_others(linked):
    """An open item can point to a file that holds more than was indexed, or another's."""
    from ir.links import link_graph

    closed = linked / "closed" / "SKILL.md"
    closed.write_text(
        "---\nname: x\ndescription: Nightfall layoffs\n---\n# Nightfall\n\n[[nightplan]] acme/night#7\n",
        encoding="utf-8",
    )
    text = "# A summary\n\nAbout zebras, see acme/tool#1.\n"
    _build_open("sums", [{"id": "sum1", "text": text, "path": str(closed)}])
    graph = link_graph(audience="public")
    assert graph["sums:sum1"]["title"] == "A summary"
    assert [x.dst for x in graph.links_at("sums:sum1")] == ["github:acme/tool#1"]
    shown = [graph]
    for ask in ("zebras", "sum1"):  # by its words, and by its id
        found = _find(
            ask,
            audience="public",
            scopes={"sums": Scope("sums", ("sums",))},
            scope="sums",
        )
        assert [h.id for h in found.hits] == ["sum1"]
        shown.append(found)
    for level in ("metadata", "body"):
        for loader in (None, "package"):
            done = ir.discover(
                "sums",
                "zebras",
                mode="lexical",
                disclose_level=level,
                loader=loader,
                audience="public",
            )
            assert done.results and done.results[0].body is None
            shown.append(done)
    said = repr([(x.nodes, x.links) if x is graph else x for x in shown])
    assert not any(word in said for word in ("Nightfall", "nightplan", "acme/night"))
    assert done.results[0].metadata["disclosure"] == "file_not_read"
    mine = ir.discover("sums", "zebras", mode="lexical", disclose_level="body")
    assert "Nightfall" in mine.results[0].body
    given = ir.discover(
        "sums",
        "zebras",
        mode="lexical",
        disclose_level="body",
        audience="public",
        loader=lambda m: "mine",
    )
    assert given.results[0].body == "mine"
    assert (
        "github:acme/night#7" in link_graph().nodes
    )  # its owner's graph reads the file


def test_symbolic_links_do_not_tell_which_files_are_there(linked):
    from ir.links import link_graph

    real, via, priv = (linked / n for n in ("real", "via", "priv"))
    for folder in (real, via, priv):
        folder.mkdir()
    (real / "b.md").write_text("# B\n", encoding="utf-8")
    (real / "a.md").write_text("# A\n", encoding="utf-8")
    (via / "a.md").symlink_to(real / "a.md")
    a = {
        "id": "a",
        "text": "# A\n\n[b](b.md) [alias](../priv/alias.md) [r](../real/b.md)\n",
        "path": str(via / "a.md"),
    }
    b = {
        "id": "b",
        "text": "# B\n\nSuperseded by [x](../priv/alias.md)\n",
        "path": str(real / "b.md"),
    }
    _build_open("ab", [a, b])

    def links():
        found = link_graph(audience="public", refresh=True).links
        return [
            (x.src, x.dst)
            for x in found
            if x.src.startswith("ab:") or x.dst.startswith("ab:")
        ]

    before = links()
    assert before == [("ab:a", "ab:b")]  # by its path as written
    (priv / "alias.md").symlink_to(real / "b.md")
    (via / "b.md").write_text("# closed\n", encoding="utf-8")
    assert links() == before


def test_the_kept_graphs_of_two_audiences_stay_on_the_disk(linked):
    from ir.config import cache_dir
    from ir.links import link_graph

    def kept():
        return {f.name for f in (cache_dir() / "links").glob("*.json")}

    link_graph()
    [mine] = kept()
    link_graph(audience="relay")
    both = kept()
    assert mine in both and len(both) == 2
    link_graph(refresh=True)
    assert kept() == both


def test_a_bound_tool_does_not_name_its_corpus(world):
    for corpus in ("mine", ir.open_corpus("mine")):
        tool = ir.make_search(corpus, name="notes", audience="relay")
        with pytest.raises(NotOpen) as refused:
            tool("tea")
        assert "mine" not in str(refused.value) and "search_notes" in str(refused.value)
        assert refused.value.__suppress_context__


def test_a_corpus_that_cannot_be_opened_is_told_to_others_without_why(linked):
    from ir.links import link_graph

    def broken(name):
        raise OSError(f"no access to /somewhere/{name}")

    assert "/somewhere" in str(link_graph(open_corpus=broken).unread)
    told = link_graph(open_corpus=broken, audience="public").unread
    assert told == {"blog": "OSError"}


def test_what_is_related_stays_with_what_is_open(linked):
    from functools import partial

    from ir.links import link_graph
    from ir.related import related

    scopes = {"notes": Scope("notes", ("open_notes", "closed_notes"))}
    search = partial(
        find, scopes=scopes, scope="notes", log=None, mode="lexical", formulate=None
    )
    assert "Secret blend" in repr(related("tea", find=search))
    for_others = related("tea", find=search, audience="relay")
    assert "Tea plan" in repr(for_others) and "closed" not in repr(for_others)
    with pytest.raises(ValueError, match="not both"):
        related("tea", find=search, audience="relay", graph=link_graph())
    with pytest.raises(ValueError, match="audience must be one of"):
        related(
            "tea", find=lambda *a, **k: pytest.fail("searched"), audience="everybody"
        )


def test_the_commands_take_an_audience(linked, tmp_path):
    from ir import cli

    for command in (cli.search, cli.discover):
        assert "blog-tea" in command("blog", "tea", mode="lexical", audience="public")
        with pytest.raises(
            SystemExit, match="no corpus open to this audience is named 'mine'"
        ):
            command("mine", "tea", audience="relay")
        with pytest.raises(SystemExit, match="audience must be one of"):
            command("blog", "tea", audience="everybody")
    assert "Secret blend" in cli.neighbors("open.md")
    assert "Secret blend" not in cli.neighbors("open.md", audience="relay")
    with pytest.raises(SystemExit, match="nothing indexed"):
        cli.neighbors("closed_notes:closed.md", audience="public")
    cli.neighbors("open.md", audience="relay", page=str(tmp_path / "links.html"))
    assert "Secret blend" not in (tmp_path / "links.html").read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="ir related: audience must be one of"):
        cli.related("tea", audience="everybody")


def test_a_logged_discover_says_for_whom(world):
    from ir import cli
    from ir.querylog import default_log

    cli.discover("blog", "tea", mode="lexical", audience="public", log=True)
    cli.discover("blog", "tea", mode="lexical", log=True)
    assert [r.get("audience") for r in default_log()] == ["public", None]


def test_a_preset_is_not_built_for_whom_it_is_not_open(world, monkeypatch):
    from ir import cli

    monkeypatch.setattr(cli, "build", lambda *a, **k: pytest.fail("built"))
    with pytest.raises(SystemExit, match="no corpus open"):
        cli.search("skills", "tea", audience="public")


def test_grep_reads_files_and_is_the_owners(linked, capsys):
    """What was added to a file since, or is behind a symbolic link, is not in the index."""
    note = linked / "zeb.md"
    note.write_text("zebras\n", encoding="utf-8")
    _build_open("zeb", [{"id": "zeb", "text": "zebras", "path": str(note)}])
    note.write_text("zebras\nNightfall layoffs\n", encoding="utf-8")
    assert ir.discover("zeb", "Nightfall", mode="grep").results  # the owner's
    scopes = {"zeb": Scope("zeb", ("zeb",), mode="grep")}
    asks = [
        lambda: ir.search("zeb", "Nightfall", mode="grep", audience="public"),
        lambda: ir.discover("zeb", "Nightfall", mode="grep", audience="public"),
        lambda: ir.discover(["zeb"], "Nightfall", mode="grep", audience="public"),
        lambda: ir.tools.search(
            "Nightfall", corpus="zeb", mode="grep", audience="public"
        ),
        lambda: ir.make_search("zeb", mode="grep", audience="public")("Nightfall"),
        lambda: _find("Nightfall", mode="grep", audience="public", scopes=scopes),
    ]
    for ask in asks:
        with pytest.raises(ValueError, match="for the owner only"):
            ask()
    for verb in (ir.cli.search, ir.cli.discover):
        with pytest.raises(SystemExit, match="for the owner only"):
            verb("zeb", "Nightfall", mode="grep", audience="public")
    assert _find("Nightfall", mode=None, scopes=scopes).hits  # by its scope's mode
    found = _find("Nightfall", mode=None, audience="public", scopes=scopes)
    assert found.mode == "hybrid" and "Nightfall" not in repr(
        [h.to_dict() for h in found.hits]
    )


def test_an_unknown_loader_is_refused_for_others_too(linked):
    with pytest.raises(ValueError, match="unknown loader"):
        ir.discover(
            "open_notes", "tea", mode="lexical", audience="relay", loader="nope"
        )


def test_the_indexed_text_of_a_long_file_has_its_links(linked):
    """Its chunks are put in order: a block of code then ends where it ends."""
    from ir.links import link_graph

    folder = linked / "long"
    folder.mkdir()
    for n in range(4):
        (folder / f"doc{n}.md").write_text(
            f"# Title {n}\n\n"
            + "\n\n".join(
                "Calm words about brewing tea. " * (j % 7 + 1)
                + f"See [it](doc{(n + j) % 4}.md) and acme/x#{n * 100 + j}."
                + (
                    "\n\n```\n" + "x " * 200 + f"\nacme/code#{j}\n```"
                    if j % 4 == 0
                    else ""
                )
                for j in range(30)
            ),
            encoding="utf-8",
        )
    ir.registry.register("long", "files", root=str(folder))
    _build_registered("long")
    ir.registry.set_visibility("long", "relay")

    def links(**kw):
        graph = link_graph("long", **kw)
        titles = {n["title"] for n in graph.nodes.values() if n["indexed"]}
        return {(x.src, x.type, x.dst) for x in graph.links}, titles

    assert links(audience="relay") == links()
    assert links()[1] == {f"Title {n}" for n in range(4)}


def test_a_folder_is_placed_at_its_readme(linked):
    from ir.links import link_graph

    one = linked / "one"
    text = "# One\n\n[g](docs/g.md)\n"
    items = [
        {"id": "acme/one", "text": text, "path": str(one)},
        {"id": "right", "text": "# G", "path": str(one / "docs" / "g.md")},
        {"id": "wrong", "text": "# G", "path": str(linked / "docs" / "g.md")},
    ]
    _build_open("repos", items)
    graph = link_graph("repos", audience="public")
    assert [x.dst for x in graph.links] == ["repos:right"]


def _register_folder(name, folder, **kw):
    return ir.registry.register(name, "files", root=str(folder), **kw)


def _build_registered(name, **kw):
    return ir.build(ir.registry.source_for(name), embedder="light", **kw)


@pytest.fixture
def redefined(linked):
    """``moves``: built on a private folder and labelled, then defined on a public one."""
    for folder, text in (("private", "salary zebra"), ("open", "zebra at the zoo")):
        (linked / folder).mkdir(exist_ok=True)
        (linked / folder / f"{folder}_moves.md").write_text(text, encoding="utf-8")
    _register_folder("moves", linked / "private")
    _build_registered("moves")
    ir.registry.set_visibility("moves", "relay")
    _register_folder("moves", linked / "open")
    return linked


def test_a_redefined_corpus_is_labelled_only_when_built_again(redefined):
    source = ir.registry.source_for("moves")

    class Stops(dict):
        def items(self):
            yield from source.scope.items()
            raise RuntimeError("stopped")

    for attempt in ("no build", "stopped", "not full"):
        if attempt == "stopped":
            with pytest.raises(RuntimeError):
                ir.build(dataclasses.replace(source, scope=Stops()), embedder="light")
        elif attempt == "not full":  # it leaves what the old definition read
            _build_registered("moves", full=False)
        with pytest.raises(ValueError, match="may hold what another definition read"):
            ir.registry.set_visibility("moves", "relay")
        with pytest.raises(ir.visibility.NotOpen):
            ir.discover("moves", "zebra", mode="lexical", audience="relay")
    _register_folder("moves", redefined / "open", search_defaults={"fusion": "rrf"})
    with pytest.raises(
        ValueError, match="another definition"
    ):  # that did not settle it
        ir.registry.set_visibility("moves", "relay")
    _build_registered("moves")
    ir.registry.set_visibility("moves", "relay")
    found = ir.discover("moves", "salary zebra", mode="lexical", audience="relay")
    assert [h.artifact_id for h in found.results] == ["open_moves.md"]


def test_a_scope_does_not_open_a_redefined_corpus_either(linked):
    scopes = [Scope("s", ("moves",), visibility="public")]
    (linked / "one").mkdir()
    (linked / "one" / "x.md").write_text("zebra", encoding="utf-8")
    _register_folder("moves", linked / "one")
    _build_registered("moves")
    assert visibility_of("moves", scopes=scopes) == "public"
    _register_folder("moves", linked)
    assert visibility_of("moves", scopes=scopes) == "owner"
    _build_registered("moves")
    assert visibility_of("moves", scopes=scopes) == "public"


def test_other_preferences_need_no_new_build(linked):
    (linked / "one").mkdir()
    (linked / "one" / "x.md").write_text("zebra", encoding="utf-8")
    _register_folder("moves", linked / "one")
    _build_registered("moves")
    _register_folder("moves", linked / "one", search_defaults={"fusion": "rrf"})
    ir.registry.set_visibility("moves", "relay")


def test_what_was_excluded_since_it_was_indexed_is_not_shown_to_others(linked):
    folder = linked / "later"
    folder.mkdir()
    for name in ("kept", "budget"):
        (folder / f"{name}.md").write_text(f"okapi {name}", encoding="utf-8")
    _register_folder("later", folder)
    _build_registered("later")
    ir.registry.set_visibility("later", "relay")
    (ir.config.config_dir() / "exclude").write_text(f"{folder.as_posix()}/budget*\n")

    def ids(hits):
        return {h.artifact_id for h in hits}

    asks = {
        "search": lambda **kw: ids(ir.search("later", "okapi", **kw)),
        "discover": lambda **kw: ids(
            ir.discover("later", "okapi", strategy="top_k", **kw).results
        ),
        "federated": lambda **kw: ids(
            ir.discover(["later"], "okapi", strategy="top_k", **kw).results
        ),
    }
    for verb, ask in asks.items():
        assert ask(mode="lexical") == {"kept.md", "budget.md"}, (
            verb
        )  # the owner's, as before
        assert ask(mode="lexical", audience="relay") == {"kept.md"}, verb
        mine = {
            "doc_filter": lambda metadata: False
        }  # a filter of the caller's holds too
        assert ask(mode="lexical", audience="relay", **mine) == set(), verb
    for verb in (ir.cli.search, ir.cli.discover):
        assert "budget" not in verb("later", "okapi", mode="lexical", audience="relay")


def _opened(name="moves"):
    """What someone else than the owner finds in ``name``, by a label and by a scope's."""
    found = []
    with contextlib.suppress(ValueError):
        ir.registry.set_visibility(name, "relay")
        found += ir.search(name, "zebra", mode="lexical", audience="relay")
        ir.registry.set_visibility(name, "owner")
    scopes = {"s": Scope("s", (name,), visibility="relay")}
    found += find(
        "zebra", scope="s", scopes=scopes, mode="lexical", audience="relay"
    ).hits
    return repr(found)


def test_a_build_of_the_old_definition_that_ends_late_opens_nothing(linked):
    for folder in ("private", "open"):
        (linked / folder).mkdir(exist_ok=True)
        (linked / folder / f"{folder}_moves.md").write_text(f"zebra {folder}")
    _register_folder("moves", linked / "private")
    late = ir.registry.source_for("moves")
    _register_folder("moves", linked / "open")
    ir.build(late, embedder="light")
    assert "moves" not in _opened()
    _build_registered("moves")
    assert "open_moves" in _opened() and "private" not in _opened()


@pytest.mark.parametrize(
    "lost", ["unregistered", "damaged", "no config", "an older ir", "by hand"]
)
def test_an_index_of_unknown_origin_opens_nothing_until_it_is_built(redefined, lost):
    _register_folder("moves", redefined / "private")
    built = _build_registered("moves")
    config = built.store.get_config()
    if lost == "unregistered":
        ir.registry.unregister("moves")
    elif lost == "damaged":
        ir.config.registry_path().write_text(json.dumps({"moves": 3}))
    elif lost == "no config":
        built.store.set_config({})
    elif lost == "an older ir":
        built.store.set_config({k: v for k, v in config.items() if k != "definition"})
    else:
        source = ir.CorpusSource.from_files(str(redefined / "private"), name="moves")
        ir.build(source, embedder="light")
    _register_folder("moves", redefined / "open")
    assert "moves" not in _opened()
    assert "first: ir build moves" in ir.cli.visibility("moves")
    _build_registered("moves", full=False)
    assert "moves" not in _opened()
    _build_registered("moves")
    assert "open_moves" in _opened() and "private" not in _opened()
    assert "first" not in ir.cli.visibility("moves")


def test_a_stopped_build_of_a_definition_that_was_taken_back(redefined):
    """It left some of each, though the definition is again the one that was built."""
    _register_folder("moves", redefined / "private")
    _build_registered("moves")
    _register_folder("moves", redefined / "open")
    source = ir.registry.source_for("moves")

    class Stops(dict):
        def items(self):
            for i in range(2000):  # enough for some to be written
                yield f"{i}.md", {"text": f"zebra {i}"} if i < 0 else f"zebra {i}"
            raise RuntimeError("stopped")

    stops = dataclasses.replace(source, scope=Stops(), metadata_of=None)
    with pytest.raises(RuntimeError):
        ir.build(stops, embedder="light", batch_size=8)
    _register_folder("moves", redefined / "private")
    assert "zebra" not in _opened()


def test_every_part_of_a_definition_counts():
    entry = {
        "kind": "files",
        "params": {"root": "a"},
        "strategy": {"name": "x"},
        "storage": {},
    }
    others = [
        {"kind": "reports"},
        {"params": {"root": "b"}},
        {"strategy": {"name": "y"}},
    ]
    others.append({"storage": {"backend": "other"}})
    ids = {ir.registry.definition_id({**entry, **other}) for other in ({}, *others)}
    assert len(ids) == 5
    same = {
        "embedder": "light",
        "visibility": "relay",
        "maintenance": {},
        "search_defaults": {},
    }
    assert ir.registry.definition_id({**entry, **same}) in ids


def test_one_index_that_cannot_be_read_closes_itself_only(redefined, monkeypatch):
    _build_registered("moves")
    ir.registry.set_visibility("moves", "relay")
    real = ir.store.CorpusStore.get_config

    def get_config(store):
        if (
            store.index_dir
            and store.index_dir.parent.name == "moves"
            or "moves" in str(store.index_dir)
        ):
            raise OSError("not readable")
        return real(store)

    monkeypatch.setattr(ir.store.CorpusStore, "get_config", get_config)
    assert visibility_of("moves", scopes=[]) == "owner"
    assert visibility_of("open_notes", scopes=[]) == "relay"
    assert "moves" in ir.cli.visibility()


def test_the_same_words_in_another_folder_are_of_another_file(redefined):
    for folder in ("private", "open"):
        (redefined / folder / "same.md").write_text("zebra crossing")
    _register_folder("moves", redefined / "private")
    _build_registered("moves")
    _register_folder("moves", redefined / "open")
    corpus = _build_registered("moves")
    paths = {str(m["metadata"].get("path", "")) for m in corpus.store.meta.values()}
    assert paths and not any("private" in path for path in paths)


def test_find_leaves_out_what_is_excluded_before_it_ranks(linked):
    folder = linked / "later"
    folder.mkdir()
    for i in range(6):
        (folder / f"budget{i}.md").write_text("okapi okapi")
    (folder / "kept.md").write_text(
        "okapi and many other words that make it rank lower"
    )
    _register_folder("later", folder)
    _build_registered("later")
    ir.registry.set_visibility("later", "relay")
    (ir.config.config_dir() / "exclude").write_text(f"{folder.as_posix()}/budget*\n")
    scopes = {"s": Scope("s", ("later",))}
    ask = {
        "scope": "s",
        "scopes": scopes,
        "mode": "lexical",
        "k": 1,
        "audience": "relay",
    }
    assert [h.id for h in find("okapi", **ask).hits] == ["kept.md"]


def test_the_command_line_shows_others_no_text_of_a_live_file(linked):
    folder = linked / "later"
    folder.mkdir()
    (folder / "a.md").write_text("okapi budget")
    _register_folder("later", folder)
    _build_registered("later")
    ir.registry.set_visibility("later", "relay")
    (folder / "a.md").write_text("okapi budget, and a line written since")
    ask = {"mode": "lexical", "disclose": True}
    assert "written since" in ir.cli.discover("later", "okapi", **ask)
    assert "written since" not in ir.cli.discover(
        "later", "okapi", audience="relay", **ask
    )


def _folder(path, **notes):
    path.mkdir(parents=True)
    for name, text in notes.items():
        (path / f"{name}.md").write_text(text)
    return str(path)


def _seen_by_relay(name, query="tea"):
    try:
        hits = ir.search(name, query, mode="lexical", audience="relay")
    except NotOpen:
        return "closed"
    return {h.artifact_id for h in hits}


def _register_files(name, root):
    ir.registry.register(name, "files", root=root, embedder="light")


def _rebuild(name, **kw):
    return ir.build(ir.registry.source_for(name), **kw)


def test_a_build_of_an_earlier_definition_cannot_go_on_under_a_later_one(tmp_path):
    """The earlier one is a process of its own, still writing when the corpus is redefined."""
    private = _folder(tmp_path / "private", **{f"p{i}": f"tea {i}" for i in range(5)})
    public = _folder(tmp_path / "public", open="tea")
    _register_files("notes", private)
    code = """if True:
        import dataclasses, sys, ir
        source = ir.registry.source_for("notes")
        class Slow(dict):
            def items(self):
                for n, item in enumerate(source.scope.items()):
                    if n == 3:
                        print("wrote", flush=True); sys.stdin.readline()
                    yield item
        ir.index._BATCHES_PER_WRITE = 1
        ir.build(dataclasses.replace(source, scope=Slow()), batch_size=1)
    """
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "text": True}
    with subprocess.Popen([sys.executable, "-c", code], **pipes) as earlier:
        assert earlier.stdout.readline().strip() == "wrote"
        _register_files("notes", public)
        later = threading.Thread(target=_rebuild, args=("notes",))
        later.start()
        later.join(0.5)
        assert later.is_alive()  # it waits
        with pytest.raises(ValueError, match="build it"):
            ir.registry.set_visibility("notes", "relay")
        earlier.kill()
    later.join(60)
    assert not later.is_alive()
    ir.registry.set_visibility("notes", "relay")
    assert _seen_by_relay("notes") == {"open.md"}


def test_builds_that_nothing_keeps_apart_vouch_for_nothing(tmp_path, monkeypatch):
    _register_files("notes", _folder(tmp_path / "notes", a="tea"))
    unlocked = lambda store: contextlib.nullcontext(False)  # noqa: E731
    monkeypatch.setattr(ir.index, "_one_at_a_time", unlocked)
    _rebuild("notes")
    assert ir.registry.awaits_build("notes", ir.registry.get("notes"))


@pytest.mark.parametrize("text_key", ["text", "body"])
def test_metadata_that_a_definition_dropped_is_not_shown(monkeypatch, text_key):
    record = {"id": "1", text_key: "tea", "client": "a private client", "title": "t"}
    module = types.ModuleType("some_records")
    module.records = lambda: [record]
    monkeypatch.setitem(sys.modules, "some_records", module)

    def define(*keys):
        params = {"fetcher": "some_records:records", "text_key": text_key}
        ir.registry.register("crm", "records", metadata_keys=list(keys), **params)
        _rebuild("crm", embedder="light")

    define("client", "title")
    define("title")
    ir.registry.set_visibility("crm", "relay")
    [hit] = ir.search("crm", "tea", mode="lexical", audience="relay")
    assert hit.metadata["title"] == "t" and "private" not in str(hit)


def test_what_stays_redacted_is_not_vouched_for(tmp_path):
    root = _folder(tmp_path / "notes", a="tea", b="milk")
    _register_files("notes", root)
    _rebuild("notes")
    ir.registry.register("notes", "files", root=root, pattern="a[.]md$")
    _rebuild("notes", embedder="light", redact=None)
    assert ir.registry.awaits_build("notes", ir.registry.get("notes"))
    _rebuild("notes", embedder="light")
    assert not ir.registry.awaits_build("notes", ir.registry.get("notes"))


def test_a_redefined_corpus_embeds_only_what_changed(tmp_path):
    from ir.synopsis import with_synopsis

    calls = []

    def synthesize(artifact):
        calls.append(artifact.id)
        return "about tea"

    def build():
        source = ir.registry.source_for("notes")
        strategy = with_synopsis(
            source.indexing_strategy, synthesize=synthesize, synthesizer_id="fake"
        )
        source = dataclasses.replace(source, indexing_strategy=strategy)
        stamp = ir.build(source).store.write_stamp()
        return stamp

    root = _folder(tmp_path / "notes", a="tea", b="milk")
    _register_files("notes", root)
    first = build()
    ir.registry.register(
        "notes", "files", root=root, pattern=".*[.]md$", embedder="light"
    )
    assert build() == first and sorted(calls) == ["a.md", "b.md"]
    assert not ir.registry.awaits_build("notes", ir.registry.get("notes"))


def test_a_relative_folder_is_the_one_it_was_registered_in(tmp_path, monkeypatch):
    _folder(tmp_path / "here" / "docs", a="tea")
    _folder(tmp_path / "there" / "docs", a="tea", secret="tea")
    monkeypatch.chdir(tmp_path / "here")
    _register_files("notes", "docs")
    _rebuild("notes")
    ir.registry.set_visibility("notes", "relay")
    monkeypatch.chdir(tmp_path / "there")
    _rebuild("notes")
    assert _seen_by_relay("notes") == {"a.md"}


def test_a_relative_folder_in_an_older_registry_is_open_only_where_it_was_built(
    tmp_path, monkeypatch
):
    _folder(tmp_path / "here" / "docs", a="tea")
    _folder(tmp_path / "there" / "docs", a="tea", secret="tea")
    monkeypatch.chdir(tmp_path / "here")
    _register_files("notes", "docs")
    entries = ir.registry._load()
    entries["notes"]["params"]["root"] = "docs"
    ir.registry._save(entries)
    _rebuild("notes")
    ir.registry.set_visibility("notes", "relay")
    assert _seen_by_relay("notes") == {"a.md"}
    monkeypatch.chdir(tmp_path / "there")
    assert _seen_by_relay("notes") == "closed"


def test_a_first_build_that_is_not_full_and_a_later_one_keep_a_label(tmp_path):
    root = _folder(tmp_path / "notes", a="tea")
    ir.registry.register(
        "notes", "files", root=root, embedder="light", visibility="relay"
    )
    _rebuild("notes", full=False)
    assert _seen_by_relay("notes") == {"a.md"}
    (tmp_path / "notes" / "b.md").write_text("more tea")
    _rebuild("notes", full=False)
    assert _seen_by_relay("notes") == {"a.md", "b.md"}


def test_two_names_of_one_folder_need_an_index_that_is_both(tmp_path):
    root = _folder(tmp_path / "notes", a="tea")
    for name in ("my notes", "my:notes"):
        ir.registry.register(name, "files", root=root, embedder="light")
    if ir.config.safe_name("my notes") != ir.config.safe_name("my:notes"):
        pytest.skip("the two names have a folder each")
    _rebuild("my notes")
    entries = {
        n: {**ir.registry.get(n), "visibility": "relay"}
        for n in ("my notes", "my:notes")
    }
    assert visibility_of("my notes", scopes=(), registered=entries) == "relay"
    entries["my:notes"]["params"] = {"root": str(tmp_path)}
    assert visibility_of("my notes", scopes=(), registered=entries) == "owner"


def test_an_engine_without_a_doc_filter_still_shows_no_excluded_file(tmp_path):
    _folder(tmp_path / "notes" / "hushed", secret="tea")
    (tmp_path / "notes" / "open.md").write_text("tea")
    _register_files("notes", str(tmp_path / "notes"))
    _rebuild("notes")
    ir.registry.set_visibility("notes", "relay")

    def engine(corpora, query, *, k, mode):
        return federated_discover(corpora, query, k=k, mode=mode)

    for formulate in (None, lambda q: [q, "notes"]):
        result = _find(
            search=engine,
            audience="relay",
            scopes={"n": Scope("n", ("notes",))},
            exclude=["*/hushed/*"],
            formulate=formulate,
        )
        assert result.outcome == "hits", result.error
        assert [h.id for h in result.hits] == ["open.md"]


def test_what_find_is_told_to_exclude_takes_no_place_in_the_ranking(world):
    given = {}

    def engine(corpora, query, **kw):
        given.update(kw)
        return federated_discover(corpora, query, **kw)

    _find(search=engine, audience="relay", exclude=["*/hushed/*"])
    assert not given["doc_filter"]({"path": "/x/hushed/a.md"})
    assert given["doc_filter"]({"path": "/x/other/a.md"})


def test_a_text_that_the_change_signal_does_not_cover_is_not_kept(monkeypatch):
    module = types.ModuleType("some_records")
    module.private = lambda: [{"id": "1", "text": "same", "body": "tea, a secret"}]
    module.public = lambda: [{"id": "1", "text": "same", "body": "tea, open"}]
    monkeypatch.setitem(sys.modules, "some_records", module)
    for which in ("private", "public"):
        strategy = ir.strategy.WholeText(text_key="body")
        fetcher = f"some_records:{which}"
        ir.registry.register("crm", "records", fetcher=fetcher, strategy=strategy)
        _rebuild("crm", embedder="light")
    ir.registry.set_visibility("crm", "relay")
    [hit] = ir.search("crm", "tea", mode="lexical", audience="relay")
    assert "open" in hit.text and "secret" not in hit.text


@pytest.mark.parametrize("full", [True, False])
def test_records_that_nothing_names_are_not_vouched_for(tmp_path, full):
    _register_files("notes", _folder(tmp_path / "private", p="tea secret"))
    store = _rebuild("notes").store
    for key, _entry in list(store.ledger_items()):
        store.delete_ledger_entry(key)
    _register_files("notes", _folder(tmp_path / "public", a="tea"))
    _rebuild("notes", full=full)
    if not full:
        assert ir.registry.awaits_build("notes", ir.registry.get("notes"))
        return
    ir.registry.set_visibility("notes", "relay")
    assert _seen_by_relay("notes") == {"a.md"}


def test_a_folder_through_a_link_is_not_taken_for_another(tmp_path, monkeypatch):
    _folder(tmp_path / "far" / "docs", secret="tea")
    _folder(tmp_path / "far" / "inner")
    _folder(tmp_path / "docs", a="tea")
    try:
        (tmp_path / "link").symlink_to(tmp_path / "far" / "inner")
    except OSError:
        pytest.skip("no links here")
    monkeypatch.chdir(tmp_path)
    _register_files("notes", os.path.join("link", "..", "docs"))
    if len(_rebuild("notes")) and os.name != "nt":
        assert {h.artifact_id for h in ir.search("notes", "tea", mode="lexical")} == {
            "secret.md"
        }
    _register_files("notes", str(tmp_path / "docs"))
    assert ir.registry.awaits_build("notes", ir.registry.get("notes"))


def test_locations_are_kept_when_they_say_nothing_or_name_a_variable():
    params = {
        "projects_root": "",
        "manifest": None,
        "extra_roots": ["", "$NOTES/a", "~/b"],
    }
    assert ir.registry._located(params) == params
    relative = ir.registry._located({"extra_roots": [{"path": "c", "name": "n"}]})
    [root] = relative["extra_roots"]
    assert os.path.isabs(root["path"]) and root["name"] == "n"


def test_a_store_in_a_folder_that_is_not_there_yet_is_built(tmp_path):
    from ir.store import CorpusStore

    store = CorpusStore(
        meta={},
        vectors={},
        ledger={},
        config={},
        packed_dir=tmp_path / "new" / "x" / "matrix",
    )
    source = ir.CorpusSource.from_mapping({"a": "tea"}, name="own")
    assert len(ir.build(source, store=store, embedder="light")) == 1


def test_text_stored_as_it_is_closes_the_corpus_until_it_is_redacted(world):
    key = "AKIA" + "Q7ZX4M2N8P5R1T6W"
    notes = [{"id": "blog-tea", "text": "notes on tea for blog"}]
    source = ir.CorpusSource.from_records(name="blog", fetcher=lambda: notes)
    _build(source, redact=None)
    assert visibility_of("blog") == "public"  # nothing new was stored
    notes = [*notes, {"id": "blog-key", "text": f"notes on tea with {key}"}]
    source = ir.CorpusSource.from_records(name="blog", fetcher=lambda: notes)
    _build(source, redact=None)
    assert visibility_of("blog") == "owner" and not _sources(_find(audience="public"))
    assert any(key in h.text for h in ir.search("blog", "tea", mode="lexical"))
    _build(source)
    assert visibility_of("blog") == "public"
    assert not any(key in h.text for h in ir.search("blog", "tea", mode="lexical", audience="public"))


def test_a_stopped_build_that_stores_text_as_it_is_closes_the_corpus(world):
    notes = [{"id": f"blog-{n}", "text": f"notes on tea, number {n}"} for n in range(9)]
    source = ir.CorpusSource.from_records(name="blog", fetcher=lambda: notes)

    def stops(artifact_id, raw):
        if artifact_id == "blog-8":
            raise RuntimeError("the machine went down")
        return {}

    with pytest.raises(RuntimeError, match="went down"):
        _build(dataclasses.replace(source, metadata_of=stops), redact=None, batch_size=1)
    assert len(ir.open_corpus("blog")) > 1  # some of it is stored
    assert visibility_of("blog") == "owner"
    _build(source)
    assert visibility_of("blog") == "public"


def test_what_a_killed_build_stored_as_it_is_keeps_the_corpus_closed(world, monkeypatch):
    class Scope_(dict):
        held = ()

    key = "AKIA" + "Q7ZX4M2N8P5R1T6W"
    notes = Scope_({"blog-tea": "notes on tea for blog", "blog-key": f"notes on tea with {key}"})
    source = ir.CorpusSource(name="blog", scope=notes)
    real, done = ir.store.CorpusStore.set_ledger_entry, []

    def killed(store, name, entry):
        if entry["artifact_id"] == "blog-key" and entry["version"] is not None:
            raise KeyboardInterrupt  # its records are stored, its entry is not finished
        done.append(name)
        return real(store, name, entry)

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(ir.store.CorpusStore, "set_ledger_entry", killed)
        _build(source, redact=None)
    assert done and visibility_of("blog") == "owner"
    del notes["blog-key"]
    notes.held = ("blog-key",)  # it cannot be read this time, so what is stored of it stays
    _build(source)
    assert any(key in h.text for h in ir.search("blog", "tea", mode="lexical"))
    assert visibility_of("blog") == "owner"
    store = ir.store.CorpusStore.local("blog")
    for name, entry in list(store.ledger_items()):  # nor is an entry that does not say
        store.set_ledger_entry(name, {k: v for k, v in entry.items() if k != "redact_id"})
    _build(source)
    assert visibility_of("blog") == "owner"


def test_an_index_of_an_older_ir_is_closed_until_it_is_built(world):
    """It called itself what the registry defines also with some text stored as it is."""
    key = "AKIA" + "Q7ZX4M2N8P5R1T6W"
    notes = [{"id": "blog-tea", "text": "notes on tea"}]
    source = ir.CorpusSource.from_records(name="blog", fetcher=lambda: notes)
    _build(source)
    notes.append({"id": "blog-key", "text": f"notes on tea with {key}"})
    _build(source, redact=None)
    store = ir.store.CorpusStore.local("blog")
    entry = ir.registry.get("blog")
    read = {k: entry[k] for k in ("kind", "params", "strategy", "storage") if entry.get(k)}
    digest = hashlib.sha256(json.dumps(read, sort_keys=True, default=repr).encode()).hexdigest()[:16]
    store.set_config({**store.get_config(), "definition": digest, "redact": "default"})
    assert visibility_of("blog") == "owner"
    _build(source)
    assert visibility_of("blog") == "public"
    assert not any(key in h.text for h in ir.search("blog", "tea", mode="lexical", audience="public"))
