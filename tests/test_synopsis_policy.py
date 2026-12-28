"""The synopsis policy of a registered corpus is applied the same way by every build."""

import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

import ir
from ir import cli, registry
from ir.policy import with_policy_synopsis
from ir.store import CorpusStore


NOW = datetime.now(timezone.utc)


def _days_ago(n):
    return (NOW - timedelta(days=n)).isoformat()


def _turn(name, days):
    return {
        "id": name,
        "user_prompt": f"how do I fly {name}",
        "assistant_summary": f"{name} is up",
        "timestamp": _days_ago(days),
    }


def turns():
    return [_turn("kite", 2), _turn("glider", 45), _turn("balloon", 400)]


@pytest.fixture
def asked(tmp_path, monkeypatch):
    """The texts given to the LLM."""
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    texts = []
    aix = types.ModuleType("aix")

    def prompt_func(prompt, **kw):
        def summarize(text):
            texts.append(text)
            return "a synopsis"

        return summarize

    aix.prompt_func = prompt_func
    monkeypatch.setitem(sys.modules, "aix", aix)
    return texts


def _sessions(**synopsis):
    registry.register(
        "talks",
        "sessions",
        embedder="light",
        fetcher=f"{__name__}:turns",
        maintenance={
            "reindex": {"on": "source-change"},
            "synopsis": {"enabled": True, "downtime_hours": [0, 24], **synopsis},
        },
    )


def _with_synopsis(name="talks"):
    _ids, metas = CorpusStore.local(name).metas()
    return {m["artifact_id"] for m in metas if m["surface_kind"] == "synopsis"}


@pytest.mark.parametrize(
    "synopsis, expected",
    [
        ({}, {"kite"}),  # recent, 30 days
        ({"window_days": 60}, {"kite", "glider"}),
        ({"scope": "all"}, {"kite", "glider", "balloon"}),
    ],
)
def test_only_what_the_policy_names_is_sent_to_the_llm(asked, synopsis, expected):
    _sessions(**synopsis)
    [run] = ir.maintain("talks")
    assert run.ran and run.synopsis
    assert _with_synopsis() == expected and len(asked) == len(expected)


def test_a_build_by_hand_keeps_the_synopses(asked):
    _sessions()
    ir.maintain("talks")
    cli.build("talks")
    assert _with_synopsis() == {"kite"}
    ir.build_corpus("talks")
    ir.maintain("talks")
    assert _with_synopsis() == {"kite"} and len(asked) == 1  # nothing was redone


def _later(monkeypatch, days):
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=days)

    monkeypatch.setattr("ir.synopsis.datetime", Later)


def test_a_synopsis_stays_as_the_days_pass(asked, monkeypatch):
    _sessions()
    ir.maintain("talks")
    _later(monkeypatch, 100)
    ir.maintain("talks")
    assert _with_synopsis() == {"kite"} and len(asked) == 1


@pytest.mark.parametrize("window", [1, 60])
def test_what_is_written_stays_when_the_window_changes(asked, window):
    _sessions()
    ir.maintain("talks")
    asked.clear()
    _sessions(window_days=window)
    ir.maintain("talks")
    assert _with_synopsis() == ({"kite"} if window == 1 else {"kite", "glider"})
    assert len(asked) == (0 if window == 1 else 1)  # only what had none


def test_what_was_written_without_a_window_stays(asked, monkeypatch):
    """As an earlier version wrote them: of everything, whatever the window said."""
    _sessions()
    whole = ir.with_synopsis(
        registry.source_from_entry("talks", registry.get("talks")).indexing_strategy
    )
    with monkeypatch.context() as before:
        before.setattr("ir.policy.with_policy_synopsis", lambda *_: whole)
        ir.build_corpus("talks")
    assert _with_synopsis() == {"kite", "glider", "balloon"}
    asked.clear()
    for _ in range(2):
        ir.maintain("talks")
        assert _with_synopsis() == {"kite", "glider", "balloon"} and not asked


def test_another_embedder_or_synthesizer(asked, monkeypatch):
    _sessions()
    ir.maintain("talks")
    _later(monkeypatch, 100)
    asked.clear()

    def embedder(texts, **kw):
        import numpy as np

        return np.ones((len(texts), 4), dtype="float32")

    ir.build_corpus("talks", embedder=embedder)
    assert _with_synopsis() == {"kite"} and not asked  # the text is the same
    monkeypatch.setattr("ir.synopsis.SYNOPSIS_PROMPT", "Say it otherwise: {text}")
    monkeypatch.setitem(
        ir.synopsis.make_llm_synthesizer.__kwdefaults__, "prompt", "Otherwise: {text}"
    )
    ir.build_corpus("talks", embedder=embedder)
    assert _with_synopsis() == set()  # (too old for the new one to be written)


def test_a_text_that_changed_has_no_synopsis_of_the_old_one(asked, monkeypatch):
    _sessions()
    ir.maintain("talks")
    _later(monkeypatch, 100)
    changed = [{**t, "user_prompt": "another question"} for t in turns()]
    monkeypatch.setattr(sys.modules[__name__], "turns", lambda: changed)
    ir.maintain("talks")
    assert _with_synopsis() == set()


def test_refreshing_links_asks_the_llm_for_nothing(asked):
    _sessions()
    for to in ("a", "b"):
        ir.build_corpus("talks", edge_extractor=lambda _id, _fields, to=to: {"r": [to]})
        assert CorpusStore.local("talks").get_links("kite") == {"r": [to]}
    assert _with_synopsis() == {"kite"} and len(asked) == 1


def test_an_offline_eval_of_a_registered_corpus_calls_no_llm(asked):
    from ir.eval import DiscoveryCase, distractor_curve_from_cases

    _sessions()
    case = DiscoveryCase(query="fly kite", gold=("kite",))
    curve = distractor_curve_from_cases(
        registry.source_for("talks"), [case], sizes=(1, 2), trials=2
    )
    assert curve and not asked


def test_a_kind_without_a_time_is_synthesized_whole_under_the_same_id(asked, tmp_path):
    from ir.index import _strategy_id

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "tea.md").write_text("green tea")
    maintenance = {"synopsis": {"enabled": True}}  # its scope is "recent" by default
    registry.register(
        "notes",
        "files",
        root=str(tmp_path / "docs"),
        embedder="light",
        maintenance=maintenance,
    )
    ir.build_corpus("notes")
    assert _with_synopsis("notes") == {"tea.md"}
    # what was written before the policy had a gate is not written again
    strategy = registry.source_for("notes").indexing_strategy
    assert _strategy_id(strategy) == _strategy_id(ir.with_synopsis(strategy.strategy))


@pytest.mark.parametrize("kind", ["sessions", "records", "issues"])
def test_the_kinds_whose_artifacts_have_a_time_get_the_window(kind):
    policy = {"synopsis": {"enabled": True, "window_days": 7}}
    entry = {"kind": kind, "maintenance": policy}
    assert with_policy_synopsis(ir.WholeText(), entry).when_id == "recent:7d"


def test_without_a_policy_the_strategy_is_the_one_given(asked):
    strategy = ir.WholeText()
    assert with_policy_synopsis(strategy, {"kind": "sessions"}) is strategy
    assert with_policy_synopsis(strategy, None) is strategy


@pytest.mark.parametrize(
    "time, is_recent",
    [
        ({"timestamp": _days_ago(1)}, True),
        ({"time": _days_ago(40)}, False),
        ({"created_at": "2001-01-01"}, False),
        ({"timestamp": "", "time": "2001-01-01T10:00:00Z"}, False),
        ({"timestamp": "yesterday"}, True),
        ({}, True),
        ({"timestamp": 1798123112345}, True),  # a number is no ISO text
        ({"time": "20010101"}, True),
        ({"time": datetime(2001, 1, 1)}, False),
        ({"time": "0001-01-01T00:00:00+14:00"}, False),
    ],
)
def test_what_counts_as_recent(time, is_recent):
    from ir.base import Artifact
    from ir.synopsis import make_recent_predicate

    recent = make_recent_predicate(30)
    assert recent(Artifact("a", {"text": "x", **time})) is is_recent
    assert recent(Artifact("a", "x", metadata=time)) is is_recent


def test_a_window_longer_than_the_calendar(asked):
    _sessions(window_days=9_999_999)
    ir.maintain("talks")
    assert _with_synopsis() == {"kite", "glider", "balloon"}


# ----- what is written is kept for the text it was written of ------------------------- #


@pytest.fixture
def notes(asked, monkeypatch):
    """Registers and builds the corpus ``notes`` of one old or new record."""
    module = types.ModuleType("some_notes")
    monkeypatch.setitem(sys.modules, "some_notes", module)

    def build(record, *, days=1, redact=(), build=True, **params):
        when = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        module.fetch = lambda: [{"id": "1", "timestamp": when, **record}]
        registry.register(
            "notes",
            "records",
            fetcher="some_notes:fetch",
            embedder="light",
            maintenance={"synopsis": {"enabled": True, "window_days": 30}},
            **params,
        )
        if build:
            asked.clear()
            ir.build_corpus("notes", **dict(redact))
        return [
            m["text"]
            for m in CorpusStore.local("notes").metas()[1]
            if m["surface_kind"] == "synopsis"
        ]

    return build


def test_other_metadata_drops_no_synopsis(notes, asked):
    assert notes({"text": "tea", "state": "open"}, metadata_keys=["state"])
    assert notes({"text": "tea", "state": "closed"}, days=60, metadata_keys=["state"])
    assert notes({"text": "tea", "state": "closed"}, days=60)
    assert not asked


def test_a_field_that_is_read_and_that_the_signal_does_not_cover(notes, asked):
    body = ir.strategy.WholeText(text_key="body")
    assert notes({"text": "same", "body": "tea, a secret"}, strategy=body)
    now = {"text": "same", "body": "tea, open"}
    assert notes(now, strategy=body, days=60, metadata_keys=["state"]) == []
    assert not asked


def test_no_synopsis_of_what_is_redacted_now(notes, asked):
    record = {"text": "tea, ghp_" + "a1B2" * 9}
    assert notes(record, redact={"redact": None}) and "ghp_" in asked[0]
    assert notes(record, days=60) == []


def test_a_record_that_is_gone_stops_no_build(notes, asked):
    assert notes({"text": "tea"}, redact={"redact": None})
    store = CorpusStore.local("notes")
    for rid in list(store.meta):
        del store.meta[rid]
    assert notes({"text": "tea"}) and asked == ["tea"]


def test_one_of_an_earlier_ir_stays_unless_something_else_changed(notes, asked):
    def forget(**ledgered):
        store = CorpusStore.local("notes")
        for rid in list(store.meta):
            meta = store.meta[rid]
            meta["metadata"].pop("synopsis_of", None)
            store.meta[rid] = meta
        for key, entry in list(store.ledger_items()):
            gate = ', "when_id": "recent:30d"'
            assert gate in entry["strategy_id"]
            entry["strategy_id"] = entry["strategy_id"].replace(gate, "")
            store.set_ledger_entry(key, {**entry, **ledgered})

    record = {"text": "tea"}
    notes(record)
    forget()
    assert notes(record) and not asked
    forget()
    assert notes({"text": "black tea"}, days=60) == []
    assert notes(record)
    forget()
    assert notes(record, days=60, metadata_keys=["state"]) == []
    another = {"text": "green tea"}
    assert notes(another)
    forget(redact_id="of an earlier one")
    assert notes(another, days=60) == []


def test_a_build_that_was_stopped_loses_no_synopsis(notes, asked, monkeypatch):
    assert notes({"text": "tea", "state": "open"}, metadata_keys=["state"])
    with monkeypatch.context() as stopped:
        stopped.setattr(CorpusStore, "put_record", lambda *_: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            notes({"text": "tea", "state": "closed"}, days=60, metadata_keys=["state"])
    assert notes({"text": "tea", "state": "closed"}, days=60, metadata_keys=["state"])
    assert not asked


def test_what_a_synopsis_was_written_of(asked):
    def digest(text, **folded):
        strategy = ir.with_synopsis(ir.strategy.Fields(["a"], **folded))
        [synopsis] = [
            s
            for s in strategy.decompose("1", {"a": text}).surfaces
            if s.kind == "synopsis"
        ]
        return synopsis.metadata["synopsis_of"]

    assert digest("tea") == digest("tea") != digest("soup")
    assert digest("tea") != digest("tea", normalize="ir.strategy:fold_text")


def test_another_synthesizer_writes_its_own(notes, asked, monkeypatch):
    assert notes({"text": "tea"})
    monkeypatch.setitem(
        ir.synopsis.make_llm_synthesizer.__kwdefaults__, "prompt", "Otherwise: {text}"
    )
    assert notes({"text": "tea"}) and asked == ["tea"]


def test_a_scope_that_is_none_is_refused():
    policy = {"synopsis": {"enabled": True, "scope": "Recent"}}
    with pytest.raises(ValueError, match="Recent"):
        with_policy_synopsis(ir.WholeText(), {"kind": "files", "maintenance": policy})
