"""``ir find`` marks what is found only under a corpus's calibrated floor (#278)."""

import json

import pytest

import ir
from ir import cli
from ir.find import find
from ir.querylog import MemoryLog
from ir.scopes import Scope

SCOPES = {
    "notes": Scope("notes", ("notes",), mode="lexical"),
    "books": Scope("books", ("books",), mode="lexical"),
}
NOTES = {"tides": "the moon pulls the tides", "bread": "rye bread and salt"}
BOOKS = {"moon-book": "a history of the moon", "salt-book": "salt roads"}


@pytest.fixture
def corpora(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    built = {}
    for name, docs in (("notes", NOTES), ("books", BOOKS)):
        ir.registry.register(name, "records", fetcher="unused:records")
        source = ir.CorpusSource.from_mapping(docs, name=name, strategy=ir.WholeText())
        built[name] = ir.build(source, embedder="light")
    return built


def _set_floor(corpus, floor, mode="lexical"):
    record = {"mode": mode, "min_score": floor, "embedder_id": corpus.embedder_id}
    corpus.store.set_calibration(mode, record)


def _find(query="moon", *, scope="notes,books", **kw):
    kw = {"scopes": SCOPES, "log": None, "formulate": None} | kw
    return find(query, scope=scope, **kw)


HIGH, LOW = 1000.0, 1e-9


def test_all_under_their_floors_is_said_first_and_nothing_is_left_out(corpora):
    plain = _find()
    for corpus in corpora.values():
        _set_floor(corpus, HIGH)
    result = _find()
    assert [h.id for h in result.hits] == [h.id for h in plain.hits] != []
    assert result.all_weak and all(h.weak for h in result.hits)
    assert str(result).startswith("WEAK: ")
    said = json.loads(json.dumps(result.to_dict()))
    assert said["all_weak"] is True and said["hits"][0]["weak"] is True
    assert said["strength"]["notes"]["weak"] is True
    assert said["strength"]["notes"]["floor"] == HIGH


def test_each_corpus_is_judged_by_its_own_floor(corpora):
    _set_floor(corpora["notes"], HIGH)
    _set_floor(corpora["books"], LOW)
    result = _find()
    assert {h.source: h.weak for h in result.hits} == {"notes": True, "books": False}
    assert not result.all_weak and "WEAK" not in str(result)
    assert "floor): notes" in str(result)


def test_a_corpus_without_a_floor_is_named_not_guessed(corpora):
    _set_floor(corpora["notes"], HIGH)
    result = _find()
    assert result.strength["books"]["weak"] is None
    assert not result.all_weak
    assert "no calibrated floor, so weak matches are not marked: books" in str(result)
    assert "weak" not in next(h for h in result.hits if h.source == "books").to_dict()


def test_the_floor_is_that_of_the_mode_searched(corpora):
    _set_floor(corpora["notes"], HIGH, mode="dense")
    assert _find(scope="notes").strength["notes"]["weak"] is None
    assert _find(scope="notes", mode="dense").strength["notes"]["weak"] is True


def test_a_floor_of_another_embedder_is_not_used(corpora):
    record = {"mode": "lexical", "min_score": HIGH, "embedder_id": "another"}
    corpora["notes"].store.set_calibration("lexical", record)
    assert _find(scope="notes").strength["notes"]["weak"] is None


@pytest.mark.filterwarnings("error")
def test_a_missing_floor_warns_of_nothing(corpora):
    assert _find().hits


def test_the_query_as_typed_is_judged_not_its_variants(corpora):
    top = _find(scope="notes").strength["notes"]["top_score"]
    _set_floor(corpora["notes"], top * 0.9)
    result = _find(scope="notes", formulate=lambda q: [q, "tides", "pulls"])
    assert result.strength["notes"] == {
        "weak": False,
        "top_score": top,
        "floor": top * 0.9,
    }
    # found by a variant only: weak for what was asked
    result = _find("lunar", scope="notes", formulate=lambda q: [q, "moon"])
    assert result.hits and result.hits[0].weak


def test_a_kept_word_index_is_not_judged_by_a_bm25_floor(corpora):
    ir.keep_word_index("notes")
    _set_floor(corpora["notes"], HIGH)
    result = _find(scope="notes")
    assert result.hits and result.strength["notes"]["weak"] is None


def test_search_defaults_need_a_floor_of_their_own(corpora):
    _set_floor(corpora["notes"], HIGH)
    corpora["notes"].store.set_search_defaults({"surface_weights": {"document": 2.0}})
    assert _find(scope="notes").strength["notes"]["weak"] is None


def test_an_id_that_was_typed_is_no_weak_match(corpora):
    for corpus in corpora.values():
        _set_floor(corpus, HIGH)
    result = _find("bread", scope="notes")
    assert result.hits[0].id == "bread" and not result.hits[0].weak


def test_a_result_of_two_corpora_is_weak_when_both_are(corpora):
    def one(hits):
        from ir.find import _combine

        return [_combine(hits)]

    _set_floor(corpora["notes"], HIGH)
    assert _find(merge=one).hits[0].weak is False
    _set_floor(corpora["books"], HIGH)
    assert _find(merge=one).hits[0].weak is True


def test_nothing_found_is_not_called_weak(corpora):
    _set_floor(corpora["notes"], HIGH)
    result = _find("zebra", scope="notes")
    assert result.outcome == "zero" and not result.all_weak and not result.strength


def test_a_floor_that_cannot_be_read_costs_nothing(corpora, monkeypatch):
    def fails(self, mode):
        raise OSError("disk")

    monkeypatch.setattr("ir.store.CorpusStore.get_calibration", fails)
    result = _find(scope="notes")
    assert result.hits and "strength not known" in result.note


def test_the_log_and_the_command_say_it(corpora, tmp_path, monkeypatch, capsys):
    _set_floor(corpora["notes"], HIGH)
    log = MemoryLog()
    _find(log=log)
    found = list(log)[0]["per_source"]
    assert found["notes"]["weak"] is True and found["notes"]["floor"] == HIGH
    assert "weak" not in found["books"]
    path = tmp_path / "scopes.toml"
    path.write_text('[scopes.notes]\ncorpora = ["notes"]\nmode = "lexical"\n')
    monkeypatch.setenv("IR_SCOPES", str(path))
    monkeypatch.setenv("IR_QUERY_LOG", str(tmp_path / "log.jsonl"))
    assert cli.find("moon", scope="notes").startswith("WEAK: ")
    assert json.loads(cli.find("moon", scope="notes", json=True))["all_weak"] is True
