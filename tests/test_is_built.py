"""Whether a corpus is built is told by what a build left, not by its folder."""

import os

import pytest

import ir
from ir import cli, registry
from ir.config import corpus_path
from ir.store import CorpusStore


@pytest.fixture
def notes(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    root = tmp_path / "notes"
    root.mkdir()
    (root / "tea.md").write_text("green tea and black tea")
    ir.register("notes", "files", root=str(root), embedder="light")
    return root


def _look_at(name):
    """Every way of looking that opens a corpus."""
    cli.ls()
    cli.info(name)
    assert len(ir.open_corpus(name)) == 0
    assert ir.search(ir.open_corpus(name), "tea", mode="lexical") == []
    ir.maintain(name, dry_run=True)


def test_looking_at_a_corpus_does_not_build_it(notes):
    _look_at("notes")
    assert not registry.is_built("notes")
    assert not corpus_path("notes").exists()  # nothing is left behind
    cli.visibility("notes", "relay")  # nothing is indexed, so nothing to build first
    assert registry.get("notes")["visibility"] == "relay"


def test_looking_at_a_preset_does_not_list_it_as_built(notes):
    ir.open_corpus("sessions")
    assert registry.built_presets() == []
    assert "sessions" not in cli.visibility()
    with pytest.raises(KeyError):
        registry.set_visibility("sessions", "owner")


def test_the_empty_folders_an_older_ir_made_are_no_index(notes):
    for view in ("meta", "vectors", "ledger", "config", "calibration", "links"):
        (corpus_path("notes") / view).mkdir(parents=True)
    assert not registry.is_built("notes")
    CorpusStore.local("notes").set_search_defaults({"fusion": "blend"})
    assert not registry.is_built("notes")


def test_a_built_corpus_is_built_also_when_it_holds_nothing(notes):
    ir.build_corpus("notes")
    assert registry.is_built("notes")
    (notes / "tea.md").unlink()
    assert len(ir.build_corpus("notes")) == 0
    assert registry.is_built("notes")


@pytest.mark.parametrize("left", ["ledger", "meta", "links", "config", "matrix"])
def test_whatever_a_build_left_counts(notes, left):
    """A folder that lost some of its parts is an index of unknown origin."""
    ir.build_corpus("notes")
    CorpusStore.local("notes").set_links("tea.md", {"about": ["x"]})
    assert ir.search("notes", "tea", mode="dense")  # writes the packed records
    away = corpus_path("notes").rename(corpus_path("notes").with_name("away"))
    corpus_path("notes").mkdir()
    (away / left).rename(corpus_path("notes") / left)
    assert registry.is_built("notes")
    if left != "config":
        assert registry.awaits_build("notes", registry.get("notes"))
        with pytest.raises(ValueError, match="build it"):
            registry.set_visibility("notes", "relay")


def test_a_damaged_config_is_still_that_of_an_index(notes):
    ir.build_corpus("notes")
    (corpus_path("notes") / "config" / "config").write_text("{")
    assert registry.is_built("notes")
    assert registry.awaits_build("notes", registry.get("notes"))


def test_a_first_build_that_stops_before_its_first_record_leaves_no_index(notes):
    def stops(source):
        def items():
            raise RuntimeError("stopped")
            yield

        scope = type("Scope", (dict,), {"items": lambda self: items()})()
        return ir.sources.CorpusSource(
            name="notes",
            scope=scope,
            indexing_strategy=source.indexing_strategy,
            embedder="light",
        )

    with pytest.raises(RuntimeError, match="stopped"):
        ir.build_registered("notes", prepare=stops)
    assert not registry.is_built("notes")
    assert len(ir.build_corpus("notes"))
    assert registry.is_built("notes")


@pytest.mark.skipif(os.name == "nt", reason="a link needs a right of its own there")
@pytest.mark.parametrize("part", ["meta", "config/config"])
def test_what_cannot_be_looked_into_counts(notes, part):
    path = corpus_path("notes") / part
    path.parent.mkdir(parents=True)
    path.symlink_to(path)  # (reading it fails, for root too)
    assert registry.is_built("notes")
