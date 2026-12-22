"""Who may see a corpus, and ``find`` for an audience (#215)."""

import json

import pytest

import ir
from ir.find import find
from ir.querylog import MemoryLog
from ir.scopes import Scope, load_scopes
from ir.visibility import AUDIENCES, is_open_to, visibility_of


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Three built corpora, each with a note on tea: ``mine``, ``shared`` and ``blog``."""
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setenv("IR_SCOPES", str(tmp_path / "scopes.toml"))
    for name in ("mine", "shared", "blog"):
        ir.registry.register(name, "records", fetcher="unused:records")
        records = [{"id": f"{name}-tea", "text": f"notes on tea for {name}"}]
        ir.build(
            ir.CorpusSource.from_records(name=name, fetcher=lambda r=records: r),
            embedder="light",
        )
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
    result = _find("mine-tea", audience="relay", open_corpus=spy, log=log)
    assert "mine" not in opened
    shown = result.to_dict()
    assert shown.pop("query") == "mine-tea"
    assert "mine" not in json.dumps(shown) and "private" not in json.dumps(shown)
    assert "1 corpora not open to this audience" in result.note
    (record,) = log
    assert record["withheld_corpora"] == ["mine"] and record["audience"] == "relay"


def test_a_scope_withheld_whole_is_not_called_unbuilt(world):
    result = _find(audience="public", scope="private")
    assert result.hits == [] and result.outcome == "zero"
    assert "not built" not in str(result) and "left out" in result.note
    assert _find(audience="public", scope="ghosts").skipped_scopes == ["ghosts"]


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
    label = visibility_of("c", scopes=scopes, registered={"c": {"visibility": own}})
    given = [x for x in (own, scope) if x]
    assert label == (min(given, key=AUDIENCES.index) if given else "owner")


def test_a_label_nobody_knows_is_the_owners():
    entry = {"c": {"visibility": "team"}}
    scopes = {"a": Scope("a", ("c",), visibility="public")}
    assert visibility_of("c", scopes=scopes, registered=entry) == "owner"
    assert not is_open_to("team", "relay")


def test_labels_are_kept_and_validated(world):
    assert ir.registry.get("blog")["visibility"] == "public"
    assert ir.registry.get("blog")["kind"] == "records"
    with pytest.raises(ValueError, match="visibility must be one of"):
        ir.registry.set_visibility("blog", "all")
    with pytest.raises(KeyError):
        ir.registry.set_visibility("nope", "relay")
    ir.registry.set_visibility("skills", "relay")  # a preset nobody registered yet
    assert ir.registry.get("skills")["kind"] == "skills"
    # a new definition is not covered by the old label
    ir.registry.register("blog", "records", fetcher="unused:records")
    assert visibility_of("blog", scopes={}) == "owner"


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
    with pytest.raises(SystemExit, match="must be one of"):
        cli.visibility("mine", "everyone")
    (world / "scopes.toml").write_text('[scopes.notes]\ncorpora = ["mine", "blog"]\n')
    cli.visibility("mine", "owner")
    shown = json.loads(
        cli.find("tea", scope="notes", mode="lexical", audience="relay", json=True)
    )
    assert [h["source"] for h in shown["hits"]] == ["blog"]
