"""Per-corpus search defaults (i2mint/ir#183, phase 1: the mechanism, shipped empty)."""

import pytest

import ir
from ir import registry
from ir.search_defaults import (
    SEARCH_DEFAULT_KEYS,
    apply_search_defaults,
    corpus_search_defaults,
    validate_search_defaults,
)


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("IR_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("IR_CACHE_DIR", str(tmp_path / "cache"))


def _notes(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "deploy.md").write_text("deploy the app to the server with systemd")
    (docs / "baking.md").write_text("bake a cake in the oven with flour and sugar")
    return docs


def _build(tmp_path, **register_kw):
    ir.register(
        "notes", "files", root=str(_notes(tmp_path)), pattern=r".*\.md$", **register_kw
    )
    ir.build_corpus("notes", embedder="light")
    return ir.open_corpus("notes")


def test_unknown_key_is_rejected():
    with pytest.raises(ValueError, match="unknown search_defaults"):
        validate_search_defaults({"fusoin": "blend"})


def test_bad_values_are_rejected():
    with pytest.raises(ValueError, match="fusion"):
        validate_search_defaults({"fusion": "nope"})
    with pytest.raises(ValueError):
        validate_search_defaults({"surface_weights": {"deps": -1}})


def test_register_validates_and_persists(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        ir.register("x", "files", root=str(tmp_path), search_defaults={"bogus": 1})
    assert registry.get("x") is None
    entry = ir.register(
        "y", "files", root=str(tmp_path), search_defaults={"fusion": "blend"}
    )
    assert entry["search_defaults"] == {"fusion": "blend"}


def test_ships_empty_and_changes_nothing(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    assert corpus_search_defaults(corpus) == {}
    kw = {}
    assert apply_search_defaults(corpus, kw) == {}
    assert "search_defaults" not in registry.get("notes")


def test_precedence_explicit_over_registry_over_store(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path, search_defaults={"fusion": "blend"})
    corpus.store.set_search_defaults(
        {"fusion": "rrf", "surface_weights": {"document": 2.0}}
    )
    assert corpus_search_defaults(corpus) == {
        "fusion": "blend",  # registry beats store config
        "surface_weights": {"document": 2.0},
    }
    assert (
        apply_search_defaults(corpus, {"fusion": "rrf"})["fusion"] == "rrf"
    )  # explicit
    assert apply_search_defaults(corpus, {})["fusion"] == "blend"
    assert (
        apply_search_defaults(corpus, {"surface_weights": {}})["surface_weights"] == {}
    )


def test_search_uses_the_corpus_default_when_caller_passes_none(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    plain = corpus.search("deploy server", mode="hybrid", k=2)
    blend = corpus.search("deploy server", mode="hybrid", k=2, fusion="blend")
    assert [h.score for h in plain] != [h.score for h in blend]

    corpus.store.set_search_defaults({"fusion": "blend"})
    assert [h.score for h in corpus.search("deploy server", mode="hybrid", k=2)] == [
        h.score for h in blend
    ]
    # an explicit argument still wins
    assert [
        h.score
        for h in corpus.search("deploy server", mode="hybrid", k=2, fusion="rrf")
    ] == [h.score for h in plain]


def test_keys_are_the_documented_ones():
    assert SEARCH_DEFAULT_KEYS == (
        "fusion",
        "surface_weights",
        "lexical",
        "lexical_options",
    )


def test_discover_grep_ignores_defaults(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    corpus.store.set_search_defaults({"surface_weights": {"document": 2.0}})
    result = ir.discover("notes", "deploy", mode="grep")
    assert result is not None  # not a ValueError about surface_weights


def test_federated_floor_follows_each_corpus_defaults(tmp_path, monkeypatch):
    import warnings

    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    corpus.store.set_search_defaults({"surface_weights": {"document": 2.0}})
    # Weights rescale the scores and have a floor of their own: none is stored for
    # these, so warn, like the single-corpus form does, instead of gating on the
    # plain floor.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ir.discover(["notes"], "deploy", mode="dense", min_score="auto")
    assert any(
        "no calibration stored" in str(w.message)
        and "surface_weights" in str(w.message)
        for w in caught
    )


def test_unreadable_registry_does_not_break_search(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    registry_file = ir.config.registry_path()
    registry_file.write_text("{ not json")
    assert corpus.search("deploy", k=1)


def test_cli_calibrate_and_discover_follow_the_corpus_fusion_default(
    tmp_path, monkeypatch
):
    """The CLI no longer pins fusion to rrf, so a corpus defaulting to blend is
    calibrated and discovered under the same key as through the Python API."""
    from ir import cli
    from ir.rerank import calibration_key

    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)
    corpus.store.set_search_defaults({"fusion": "blend"})
    cases = tmp_path / "cases.json"
    cases.write_text(
        '{"query": "deploy the app", "gold": ["deploy.md"]}\n'
        '{"query": "zzz unrelated", "gold": []}\n'
    )
    cli.calibrate_min_score("notes", str(cases), mode="hybrid", persist=True)
    assert corpus.store.calibration_modes() == [
        calibration_key("hybrid", fusion="blend")
    ]


def test_cli_search_follows_the_corpus_fusion_default(tmp_path, monkeypatch):
    """Without ``--fusion`` the corpus default decides; with it, the flag holds."""
    from ir import cli

    _isolate(tmp_path, monkeypatch)
    corpus = _build(tmp_path)

    def shown(**kw):
        return cli.search("notes", "deploy server", mode="hybrid", **kw)

    rrf, blend = shown(fusion="rrf"), shown(fusion="blend")
    assert rrf != blend
    assert shown() == rrf  # no corpus default: the global one, as before

    corpus.store.set_search_defaults({"fusion": "blend"})
    assert shown() == blend
    assert shown(fusion="rrf") == rrf
