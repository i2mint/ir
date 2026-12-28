"""``ir find`` marks what is found only under a corpus's calibrated floor (#278)."""

import importlib
import json
import threading

import pytest

import ir
from ir import cli
from ir.find import FindHit, find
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


def _set_floor(corpus, floor, mode="lexical", **more):
    record = {"mode": mode, "min_score": floor, "embedder_id": corpus.embedder_id}
    record |= more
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
    assert "not judged, so weak matches are not marked: books" in str(result)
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


def test_a_query_with_variants_is_not_judged(corpora):
    _set_floor(corpora["notes"], HIGH)
    # (the synonyms are there for a query that finds nothing as typed)
    result = _find("lunar", scope="notes", formulate=lambda q: [q, "moon"])
    assert result.hits and not result.hits[0].weak and not result.all_weak
    assert result.strength["notes"]["weak"] is None


def test_a_good_match_without_room_is_counted(corpora):
    """What is cut off at ``k`` does not make the rest all there is."""
    _set_floor(corpora["notes"], HIGH)
    _set_floor(corpora["books"], LOW)
    result = _find(k=1, order=lambda _q, hits: sorted(hits, key=lambda h: not h.weak))
    assert [h.source for h in result.hits] == ["notes"] and result.hits[0].weak
    assert not result.all_weak and "WEAK" not in str(result)


@pytest.mark.parametrize("how", ["broken", "failed", "timed out"])
def test_a_search_that_was_not_whole_says_nothing_of_all(corpora, how, monkeypatch):
    for corpus in corpora.values():
        _set_floor(corpus, HIGH)
    select = importlib.import_module("ir.select")  # (``ir.select`` is the function)
    real, more = select.discover, {}

    def opens(name):
        if name == "books" and how == "broken":
            raise OSError("disk")
        return corpora[name]

    def discover(opened, *a, **kw):
        if opened[0].name == "books" and how == "failed":
            raise OSError("disk")
        if opened[0].name == "books" and how == "timed out":
            wake.wait(20)
        return real(opened, *a, **kw)

    wake = threading.Event()
    monkeypatch.setattr(select, "discover", discover)
    if how == "timed out":
        more = {"budget_s": 1.0}
    before = set(threading.enumerate())
    try:
        result = _find(open_corpus=opens, **more)
    finally:
        wake.set()
        for thread in set(threading.enumerate()) - before:
            thread.join(20)
    assert result.hits and all(h.weak for h in result.hits)
    assert not result.all_weak and "WEAK" not in str(result)


def test_a_word_search_for_an_audience_is_not_judged(corpora, monkeypatch):
    """Words count otherwise among the records that are left."""
    monkeypatch.setattr("ir.find.withheld_from", lambda *a, **kw: [])
    monkeypatch.setattr("ir.find.shown_to", lambda *a, **kw: lambda metadata: True)
    for mode in ("lexical", "hybrid", "dense"):
        _set_floor(corpora["notes"], HIGH, mode=mode)
        weak = _find(scope="notes", mode=mode).strength["notes"]["weak"]
        assert weak is (True if mode == "dense" else None), mode


def test_an_engine_of_the_callers_is_not_judged(corpora):
    from ir.find import federated_discover

    def engine(*a, **kw):
        return federated_discover(*a, **kw)

    _set_floor(corpora["notes"], HIGH)
    assert _find(scope="notes", search=engine).strength["notes"]["weak"] is None


def test_a_match_that_is_left_out_vouches_for_no_other(corpora, monkeypatch):
    _set_floor(corpora["notes"], LOW)
    monkeypatch.setattr(
        "ir.find.drop_excluded",
        lambda hits, patterns: ([h for h in hits if h.id != "tides"], 1),
    )
    result = _find("moon salt", scope="notes")
    assert [h.id for h in result.hits] == ["bread"]
    assert result.strength["notes"]["weak"] is None


def test_a_good_match_that_is_left_out_is_counted(corpora, monkeypatch):
    _set_floor(corpora["notes"], HIGH)
    _set_floor(corpora["books"], LOW)
    monkeypatch.setattr(
        "ir.find.drop_excluded",
        lambda hits, patterns: ([h for h in hits if h.source != "books"], 1),
    )
    result = _find()
    assert [h.weak for h in result.hits] == [True] and not result.all_weak


@pytest.fixture
def named(tmp_path, monkeypatch):
    """Notes whose titles are not their ids, all under their floor."""
    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path / "data"))
    ir.registry.register("notes", "records", fetcher="unused:records")
    docs = {f"n{i}": f"Roadmap {i} of the harbour" for i in range(30)}
    source = ir.CorpusSource.from_mapping(
        docs | {"n99": "Roadmap of the harbour"},
        name="notes",
        strategy=ir.WholeText(),
        metadata_of=lambda key, raw: {"name": raw.removesuffix(" of the harbour")},
    )
    corpus = ir.build(source, embedder="light")
    _set_floor(corpus, HIGH)
    return corpus


def test_a_title_that_was_typed_is_no_weak_match(named):
    result = _find("roadmap", scope="notes", k=40)
    assert [h.id for h in result.hits if not h.weak] == ["n99"]


def test_an_id_that_was_typed_is_no_weak_match_by_its_title(named):
    result = _find("n7", scope="notes", k=40)
    assert [h.id for h in result.hits if not h.weak] == ["n7"]
    # (found by its words as well)
    result = _find(
        "harbour n7-x",
        scope="notes",
        k=40,
        lookup=lambda q, c, *, kinds: [
            FindHit("n7", "notes", "Roadmap 7", source="notes")
        ],
    )
    assert [h.id for h in result.hits if not h.weak] == ["n7"]


@pytest.mark.parametrize("k", [3, 40])
def test_a_title_that_was_typed_counts_without_room(named, k):
    def last(_query, hits):
        return sorted(hits, key=lambda h: h.id == "n99")

    result = _find("roadmap", scope="notes", k=k, order=last)
    assert len(result.hits) == min(k, 31) and not result.all_weak


def test_a_lookup_may_yield(corpora):
    def lookup(query, opened, *, kinds):
        yield FindHit("tides", "notes", "tides", source="notes")
        yield FindHit("other", "notes", "other", source="notes")

    _set_floor(corpora["notes"], HIGH)
    result = _find(scope="notes", lookup=lookup)
    assert {h.id: h.weak for h in result.hits} == {"tides": False, "other": False}


@pytest.mark.parametrize("gain, weak", [(0.0, None), (-0.2, None), (0.4, True)])
def test_a_floor_that_separates_nothing_judges_nothing(corpora, gain, weak):
    _set_floor(corpora["notes"], HIGH, youden_j=gain)
    assert _find(scope="notes").strength["notes"]["weak"] is weak


@pytest.mark.parametrize("floor", [float("inf"), float("nan")])
def test_a_floor_that_is_no_number_judges_nothing(corpora, floor):
    _set_floor(corpora["notes"], floor)
    assert _find(scope="notes").strength["notes"]["weak"] is None


def test_a_corpus_of_another_name_is_not_judged(corpora):
    _set_floor(corpora["books"], HIGH)
    result = _find(scope="notes", open_corpus=lambda name: corpora["books"])
    assert result.strength["books"]["weak"] is None and not result.note


def test_a_score_at_the_floor_passes(corpora):
    top = _find(scope="notes").strength["notes"]["top_score"]
    _set_floor(corpora["notes"], top)
    assert _find(scope="notes").strength["notes"]["weak"] is False


def test_a_kept_word_index_is_not_judged_by_a_bm25_floor(corpora):
    ir.keep_word_index("notes")
    _set_floor(corpora["notes"], HIGH)
    result = _find(scope="notes")
    assert result.hits and result.strength["notes"]["weak"] is None
    # (which only a word search asks)
    for mode in ("hybrid", "dense"):
        _set_floor(corpora["notes"], HIGH, mode=mode)
        assert _find(scope="notes", mode=mode).strength["notes"]["weak"] is True, mode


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
