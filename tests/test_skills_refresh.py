"""The skills corpus sees the current ``SKILL.md`` files, not priv's cached index.

``priv`` is not installed in CI, so a stand-in with the same cache behaviour is
put in ``sys.modules``.
"""

import sys
import types

import pytest

import ir
from ir.store import CorpusStore


def _fake_priv(monkeypatch, *, disk, cache, scan_error=None):
    """A ``priv.skills_index``: ``refresh`` reads ``disk``, otherwise ``cache``."""

    def skills_index(filter=None, *, refresh=False, egress="summary", cache_path=None):
        if refresh:
            assert cache_path is not None, "a scan must not overwrite priv's cache"
            if scan_error:
                raise scan_error
            return [dict(record) for record in disk]
        return [dict(record) for record in cache]

    module = types.ModuleType("priv.skills_index")
    module.skills_index = skills_index
    monkeypatch.setitem(sys.modules, "priv", types.ModuleType("priv"))
    monkeypatch.setitem(sys.modules, "priv.skills_index", module)


def _skill(name, description):
    return {"name": name, "description": description, "parent": "p"}


def test_rebuild_sees_new_and_changed_skills(monkeypatch):
    disk = [_skill("alpha", "old words")]
    _fake_priv(monkeypatch, disk=disk, cache=[dict(disk[0])])
    store = CorpusStore.memory()
    ir.build(ir.CorpusSource.from_skills(), store=store, embedder="light")

    disk[0]["description"] = "new words"
    disk.append(_skill("beta", "added later"))
    source = ir.CorpusSource.from_skills()
    corpus = ir.build(source, store=store, embedder="light")

    assert source.scope["alpha"]["description"] == "new words"
    assert len(corpus) == 2


def test_refresh_false_reads_the_cache(monkeypatch):
    _fake_priv(monkeypatch, disk=[_skill("new", "d")], cache=[_skill("cached", "d")])
    assert list(ir.CorpusSource.from_skills(refresh=False).scope) == ["cached"]


def test_failed_scan_falls_back_to_cache_and_warns(monkeypatch):
    _fake_priv(
        monkeypatch,
        disk=[],
        cache=[_skill("cached", "d")],
        scan_error=FileNotFoundError("no manifest"),
    )
    with pytest.warns(UserWarning, match="scan failed"):
        source = ir.CorpusSource.from_skills()
    assert list(source.scope) == ["cached"]


def test_a_scan_far_smaller_than_the_cache_is_not_used(monkeypatch):
    cache = [_skill(name, "d") for name in ("a", "b", "c")]
    _fake_priv(monkeypatch, disk=[_skill("a", "d")], cache=cache)
    with pytest.warns(UserWarning, match="found 1 skills"):
        source = ir.CorpusSource.from_skills()
    assert list(source.scope) == ["a", "b", "c"]
