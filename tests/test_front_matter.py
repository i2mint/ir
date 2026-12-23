"""Fields of Markdown front matter as filterable metadata of a ``files`` corpus."""

import json
import time

import pytest

import ir
from ir import registry
from ir.find import find
from ir.front_matter import lift, split_front_matter
from ir.scopes import Scope
from ir.store import CorpusStore
from ir.strategy import Fields

ROPE = """---
name: acme/rope
about: Ties one boat to another: a strong line
tags: [knots, "sails, big"]
stars: 12
---
# Rope

Hemp, three strands.
"""
OAR = """---
name: acme/oar
about: Moves a small boat by hand
tags: [wood]
stars: 3
---
# Oar
"""
KEYS = [
    "title=name",
    "description=about",
    "tags",
    "stars",
    "url=https://github.com/{name}",
]


@pytest.fixture
def shelf(tmp_path):
    root = tmp_path / "shelf"
    root.mkdir()
    (root / "rope.md").write_text(ROPE)
    (root / "oar.md").write_text(OAR)
    (root / "plain.md").write_text("# No fields\n\nAn anchor.\n")
    return root


def _source(root, **kwargs):
    kwargs = {"metadata_keys": KEYS, "id_key": "name", **kwargs}
    return ir.CorpusSource.from_files(root, name="shelf", embedder="light", **kwargs)


def _built(source):
    return ir.build(source, store=CorpusStore.memory())


def test_fields_are_metadata_that_a_search_filters_on(shelf):
    corpus = _built(_source(shelf))

    def ids(filter):
        hits = ir.search(corpus, "boat", mode="lexical", filter=filter)
        return {h.artifact_id for h in hits}

    assert ids({"stars": {"$gte": 3}}) == {"acme/rope", "acme/oar"}
    assert ids({"tags": {"$in": ["knots"]}}) == {"acme/rope"}
    assert ids({"tags": {"$in": ["sails, big"]}}) == {"acme/rope"}


def test_a_file_without_front_matter_is_known_by_its_path(shelf):
    source = _source(shelf)
    assert set(source.scope) == {"acme/rope", "acme/oar", "plain.md"}
    assert source.metadata_of("plain.md", source.scope["plain.md"]) == {
        "path": str(shelf / "plain.md"),
        "filename": "plain.md",
    }


def test_without_keys_nothing_changes(shelf):
    source = ir.CorpusSource.from_files(shelf, embedder="light")
    assert set(source.scope) == {"rope.md", "oar.md", "plain.md"}
    assert source.scope["rope.md"] == ROPE
    assert set(source.metadata_of("rope.md", ROPE)) == {"path", "filename"}


def test_two_files_of_one_id_are_an_error(shelf):
    (shelf / "rope2.md").write_text(ROPE)
    with pytest.raises(ValueError, match="acme/rope.*rope"):
        _source(shelf)


def test_an_id_is_one_value_and_zero_is_one(shelf):
    (shelf / "plain.md").write_text("---\nname: 0\n---\nPaint.\n")
    assert "0" in _source(shelf).scope
    with pytest.raises(ValueError, match="oar.md is a list|rope.md is a list"):
        _source(shelf, id_key="tags")


def test_a_hostile_line_is_read_at_once():
    began = time.perf_counter()
    for part in (" ", ",'", ', "', "[", " #", "''"):
        split_front_matter(f"---\nk: a{part * 50_000}b\n---\n")
    assert time.perf_counter() - began < 5


def test_register_refuses_a_key_that_cannot_be_kept(shelf, tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    from ir import cli

    with pytest.raises(ValueError, match="another name"):
        cli.register("shelf", "files", root=str(shelf), metadata_keys="path")
    assert registry.get("shelf") is None


def test_one_bare_string_is_not_a_list_of_keys(shelf):
    with pytest.raises(TypeError, match="bare string"):
        _source(shelf, metadata_keys="name")


def test_keys_may_come_from_a_generator(shelf):
    source = _source(shelf, metadata_keys=(k for k in KEYS))
    assert source.metadata_of("acme/oar", source.scope["acme/oar"])["stars"] == 3


@pytest.mark.parametrize("about", ["2024", "true", "[a, b]"])
def test_a_description_that_is_no_text_is_shown_as_text(shelf, about):
    (shelf / "oar.md").write_text(
        f"---\nname: x\nabout: {about}\nurl: [7, 'http://a.org']\n---\nAn oar.\n"
    )
    corpus = _built(_source(shelf, metadata_keys=["description=about", "url"]))
    scopes = {"s": Scope("s", ("shelf",), mode="lexical")}
    found = find(
        "oar", scopes=scopes, scope="s", log=None, open_corpus=lambda n: corpus
    )
    assert (found.outcome, found.hits[0].link) == ("hits", "http://a.org")
    assert found.hits[0].description == {"true": "True", "[a, b]": "a, b"}.get(
        about, about
    )


def test_a_store_follows_keys_and_files(shelf, tmp_path):
    from ir.store import CorpusStore

    store = CorpusStore.memory()

    def ids(keys, filter):
        corpus = ir.build(_source(shelf, metadata_keys=keys), store=store)
        return {
            h.artifact_id
            for h in ir.search(corpus, "boat", mode="lexical", filter=filter)
        }

    assert ids(["stars"], {"stars": 3}) == {"acme/oar"}
    assert ids(["grade=stars"], {"stars": 3}) == set()
    assert ids(["grade=stars"], {"grade": 3}) == {"acme/oar"}
    (shelf / "oar.md").rename(tmp_path / "oar.md")
    assert ids(["grade=stars"], {"grade": 3}) == set()


def test_a_merged_result_is_located_by_its_folder(tmp_path):
    from ir.find import FindHit, merge_same_thing

    (tmp_path / "card.md").write_text("x")
    link = "https://github.com/acme/rope"
    hits = [
        FindHit(id="acme/rope", kind="files", title="rope", link=link, local_path=str(p),
                source=s, score=1.0)
        for s, p in [("cards", tmp_path / "card.md"), ("packages", tmp_path)]
    ]  # fmt: skip
    [merged] = merge_same_thing(hits)
    assert merged.local_path == str(tmp_path)


@pytest.mark.parametrize("key", ["path", "text=about", "filename=name", "local_path"])
def test_a_field_cannot_take_the_place_of_the_file(shelf, key):
    with pytest.raises(ValueError, match="another name"):
        _source(shelf, metadata_keys=[key])


def test_a_strategy_reads_the_fields_by_name(shelf):
    corpus = _built(_source(shelf, strategy=Fields(["tags"], head=["title"])))
    assert ir.search(corpus, "knots", mode="lexical")[0].artifact_id == "acme/rope"
    assert not ir.search(corpus, "hemp", mode="lexical")


def test_a_changed_field_is_a_changed_file(shelf):
    before = _source(shelf)
    (shelf / "oar.md").write_text(OAR.replace("stars: 3", "stars: 4"))
    after = _source(shelf)
    changed = [
        k
        for k in before.scope
        if before.change_signal(k, before.scope[k])
        != after.change_signal(k, after.scope[k])
    ]
    assert changed == ["acme/oar"]


def test_a_registered_corpus_keeps_its_fields_and_find_shows_them(
    shelf, tmp_path, monkeypatch
):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    from ir import cli

    cli.register(
        "shelf", "files", root=str(shelf), metadata_keys=",".join(KEYS), id_key="name",
        embedder="light",
    )  # fmt: skip
    json.dumps(registry.get("shelf"))
    corpus = ir.build(registry.source_for("shelf"))
    scopes = {"cards": Scope("cards", ("shelf",), mode="lexical")}
    [hit] = find(
        "three strands", scopes=scopes, scope="cards", log=None, open_corpus=lambda n: corpus
    ).hits  # fmt: skip
    assert (hit.id, hit.title) == ("acme/rope", "acme/rope")
    assert hit.link == "https://github.com/acme/rope"
    assert hit.description == "Ties one boat to another: a strong line"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "body",
        "---\nnever: closed\n",
        "text first\n---\na: b\n---\n",
        "\n---\na: b\n---\n",
    ],
)
def test_no_front_matter_leaves_the_text_as_it_is(text):
    assert split_front_matter(text) == ({}, text)


@pytest.mark.parametrize(
    "line, value",
    [
        ("k: 007", "007"),
        ("k: 1.10", "1.10"),
        ("k: -4", -4),
        ("k: true", True),
        ("k: []", []),
        ("k: [a, 'it''s', 3]", ["a", "it's", 3]),
        ("k:\n  - a\n  - b: c", ["a", "b: c"]),
        ("k: one\n  two", "one two"),
        ("k: http://example.org/#x", "http://example.org/#x"),
        ("k:", None),
        ("k: [a, b] # two", ["a", "b"]),
        ("k: 12 # a dozen", 12),
        ("k: 'a # b' # c", "a # b"),
        ("k: a#b", "a#b"),
        ("k: # nothing", None),
        ("k:\n  - a\n# why\n  - b", ["a", "b"]),
        ("k: [\n  a, # one\n  b # two\n]", ["a", "b"]),
        ("k: [a, b] # see [1]", ["a", "b"]),
        ('k:\n  - "a # b\n    c"', ["a # b c"]),
        ("k: > # note\n  one\n  two", "one two"),
        ("k: it's # one", "it's"),
        ("k: [#a, #b]", ["#a", "#b"]),
        ("k: [a, #b] # two", ["a", "#b"]),
        ("k:\n  - #a\n  - #b", ["#a", "#b"]),
        ("k:\n  - # none\n  - b", ["b"]),
        ("k:\n  - a\n  # why\n  - b # c", ["a", "b"]),
        ("k:\n  - a long\n    item\n  - b", ["a long item", "b"]),
        ("k: >\n  issue #4 and # 5\n  too", "issue #4 and # 5 too"),
        ("k:\n  a: 1\n  b: 2", None),
        ("k: first\nk: second", "first"),
    ],
)
def test_values(line, value):
    assert split_front_matter(f"---\n{line}\nz: 1\n---\n")[0] == {"k": value, "z": 1}


def test_lift_leaves_out_what_a_pattern_misses():
    fields = {"a": "x", "zero": 0, "off": False, "empty": ""}
    assert lift(fields, ["u={a}/{b}", "zero", "off", "empty", "a"]) == {
        "zero": 0,
        "off": False,
        "a": "x",
    }


@pytest.mark.parametrize("kwargs", [{"metadata_keys": "a"}, {"id_key": "a"}])
def test_the_fields_of_other_kinds_are_refused_when_registering(kwargs):
    from ir import cli

    with pytest.raises(ValueError, match="'records' and 'files'"):
        cli.register("mine", "skills", **kwargs)


def test_a_description_is_read_from_a_head_cut_short():
    from ir.find import frontmatter_description

    assert frontmatter_description("---\ndescription:close\nother: >-\n  x") == "close"
    assert frontmatter_description("---\ndescription: [a, b]\n---") == "[a, b]"
