"""A synopsis that could not be written is reported, and tried again by later builds."""

import sys
import time
import types

import pytest

import ir
from ir import cli, registry
from ir.store import CorpusStore


class Llm:
    """A summarizer that fails on the texts holding one of ``fails_on``."""

    def __init__(self):
        self.fails_on = ("tea",)
        self.asked = []

    def __call__(self, text):
        self.asked.append(text)
        if any(word in text for word in self.fails_on):
            raise TimeoutError("no answer")
        return f"about {text}"


@pytest.fixture
def llm():
    return Llm()


DOCS = {"tea": "green tea", "soup": "leek soup"}


def _build(store, llm, docs=DOCS, embedder="light", **kw):
    strategy = ir.with_synopsis(
        ir.WholeText(),
        synthesize=ir.make_llm_synthesizer(summarize=llm, synthesizer_id="fake"),
    )
    source = ir.CorpusSource.from_mapping(docs, name="d", strategy=strategy)
    return ir.build(source, store=store, embedder=embedder, **kw)


def _synopses(store):
    _ids, metas = store.metas()
    return {
        m["artifact_id"]: m["text"] for m in metas if m["surface_kind"] == "synopsis"
    }


def test_a_failed_synopsis_is_reported_and_tried_again(llm):
    store = CorpusStore.memory()
    built = _build(store, llm)
    assert built.incomplete == {"tea": "TimeoutError: no answer"}
    assert set(_synopses(store)) == {"soup"}
    assert ir.search(built, "green tea", mode="lexical")[0].artifact_id == "tea"

    llm.fails_on, llm.asked = (), []
    again = _build(store, llm)
    assert llm.asked == ["green tea"]  # the one that was written is not asked again
    assert again.incomplete == {}
    assert _synopses(store) == {"tea": "about green tea", "soup": "about leek soup"}

    llm.asked = []
    _build(store, llm)
    assert llm.asked == []


def test_one_that_keeps_failing_is_not_embedded_or_written_again(llm):
    embedded = []

    def embedder(texts, **kw):
        import numpy as np

        embedded.extend(texts)
        return np.ones((len(texts), 4), dtype="float32")

    store = CorpusStore.memory()
    _build(store, llm, embedder=embedder)
    records = store.metas()
    embedded.clear()
    for _ in range(4):
        assert set(_build(store, llm, embedder=embedder).incomplete) == {"tea"}
    assert embedded == [] and store.metas() == records


def _tries(store, llm, n_builds, docs=DOCS):
    llm.asked = []
    for _ in range(n_builds):
        assert set(_build(store, llm, docs=docs).incomplete) == {"tea"}
    return len([text for text in llm.asked if "tea" in text])


def test_one_that_keeps_failing_is_tried_three_times_and_then_once_a_day(
    llm, monkeypatch
):
    store, now = CorpusStore.memory(), time.time()
    monkeypatch.setattr("ir.index.time.time", lambda: now)
    assert _tries(store, llm, 10) == 3
    now += 23 * 3600
    assert _tries(store, llm, 5) == 0
    assert "failed 3 times" in _build(store, llm).incomplete["tea"]
    now += 2 * 3600
    assert _tries(store, llm, 5) == 1
    now -= 48 * 3600  # the clock was wrong, and is set back
    assert _tries(store, llm, 5) == 1
    # a text that changed is a new one
    assert _tries(store, llm, 5, docs={**DOCS, "tea": "black tea"}) == 3
    llm.fails_on = ()
    now += 25 * 3600
    assert _build(store, llm, docs={**DOCS, "tea": "black tea"}).incomplete == {}
    assert not any("incomplete" in entry for _, entry in store.ledger_items())


def test_a_build_that_does_not_redact_says_what_is_still_missing(llm):
    store = CorpusStore.memory()
    _build(store, llm)
    assert set(_build(store, llm, redact=None).incomplete) == {"tea"}


def test_a_legitimately_empty_synopsis_is_complete(llm):
    store = CorpusStore.memory()
    _build(store, llm)
    llm.fails_on = ()
    empty = types.SimpleNamespace(asked=[])

    def says_nothing(text):
        empty.asked.append(text)
        return ""

    assert _build(store, says_nothing).incomplete == {}
    _build(store, says_nothing)
    assert empty.asked == ["green tea"]


def test_a_text_that_changed_loses_the_synopsis_of_the_old_one(llm):
    store = CorpusStore.memory()
    llm.fails_on = ()
    _build(store, llm)
    llm.fails_on = ("tea",)
    built = _build(store, llm, docs={**DOCS, "tea": "black tea"})
    assert set(built.incomplete) == {"tea"} and set(_synopses(store)) == {"soup"}


def test_the_links_are_kept_up_while_a_synopsis_is_missing(llm):
    store = CorpusStore.memory()
    for to in ("a", "b"):
        _build(store, llm, edge_extractor=lambda _id, _fields, to=to: {"about": [to]})
        assert store.get_links("tea") == {"about": [to]}


def test_what_was_redacted_stays_so_in_a_build_that_does_not_redact(llm):
    secret = "ghp_" + "a1B2" * 9
    docs = {"tea": f"green tea {secret}"}
    store = CorpusStore.memory()
    _build(store, llm, docs=docs)
    llm.fails_on = ()
    _build(store, llm, docs=docs, redact=None)
    assert secret not in str(store.metas()[1])
    _build(store, llm, docs=docs)
    assert set(_synopses(store)) == {"tea"}
    assert secret not in str(store.metas()[1])


def test_the_reason_is_short_and_shows_no_key(llm):
    def refuses(text):
        raise RuntimeError("wrong key: ghp_" + "a1B2" * 9 + "\n" + "x" * 5000)

    built = _build(CorpusStore.memory(), refuses)
    assert "a1B2" not in str(built.incomplete) and len(built.incomplete["tea"]) <= 200


def test_a_damaged_record_is_written_again(llm, tmp_path, monkeypatch):
    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    store = CorpusStore.local("d")
    _build(store, llm)
    [damaged] = [
        path
        for path in (tmp_path / "corpora" / "d" / "meta").rglob("*")
        if path.is_file() and "green tea" in path.read_text()
    ]
    damaged.write_text("{tor")
    store = CorpusStore.local("d")
    assert set(_build(store, llm).incomplete) == {"tea"}
    assert "green tea" in {m["text"] for m in store.metas()[1]}


def test_an_error_that_cannot_say_what_it_is_stops_no_build(llm):
    class Mute(Exception):
        def __str__(self):
            raise RuntimeError

    def refuses(text):
        raise Mute

    assert _build(CorpusStore.memory(), refuses).incomplete["tea"] == "Mute"


@pytest.mark.parametrize(
    "key",
    [
        "Zk3vQ9tLw8XbR2mN" + "c7YpJ5sHd4GfUa1E",
        "0a1b2c3d" * 4,
        "0a1b2c3d-1111-2222-3333-0a1b2c3d4e5f",
        "a1B2c3D4e5F6g7H8i9J0",
    ],
)
def test_the_reason_holds_no_control_characters_or_key(key):
    def refuses(text):
        raise RuntimeError(f"\x1b[2Jno model claude-opus-5-6 for key: {key}")

    reason = _build(CorpusStore.memory(), refuses).incomplete["tea"]
    assert "\x1b" not in reason and key not in reason and key[:8] not in reason
    assert "claude-opus-5-6" in reason


def test_build_and_maintain_say_it(tmp_path, monkeypatch, llm):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    aix = types.ModuleType("aix")
    aix.prompt_func = lambda prompt, **kw: lambda text: llm(text)
    monkeypatch.setitem(sys.modules, "aix", aix)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "tea.md").write_text("green tea")
    registry.register(
        "notes",
        "files",
        root=str(tmp_path / "docs"),
        embedder="light",
        maintenance={"synopsis": {"enabled": True}},
    )
    said = "1 synopsis not written (a later build tries again):\n  tea.md: TimeoutError"
    assert said in cli.build("notes")
    [run] = ir.maintain("notes")
    assert run.ran and said in str(run)
    llm.fails_on = ()
    [run] = ir.maintain("notes")
    assert run.incomplete == {} and "not written" not in str(run)
    assert "not written" not in cli.build("notes")
