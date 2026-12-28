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


def test_a_synopsis_stays_as_the_days_pass(asked, monkeypatch):
    _sessions()
    ir.maintain("talks")

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=100)

    monkeypatch.setattr("ir.synopsis.datetime", Later)
    ir.maintain("talks")
    assert _with_synopsis() == {"kite"} and len(asked) == 1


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
    ],
)
def test_what_counts_as_recent(time, is_recent):
    from ir.base import Artifact
    from ir.synopsis import make_recent_predicate

    recent = make_recent_predicate(30)
    assert recent(Artifact("a", {"text": "x", **time})) is is_recent
    assert recent(Artifact("a", "x", metadata=time)) is is_recent
