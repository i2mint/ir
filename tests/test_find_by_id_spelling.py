"""``find`` by id: capitals, and a ledger entry whose record is gone."""

from types import SimpleNamespace

from ir.base import ledger_key
from ir.find import find_by_id


def _corpus(*ids, lost=()):
    ledger = {ledger_key(i): {"record_ids": [i]} for i in ids}
    meta = {i: {"artifact_id": i, "metadata": {}} for i in ids if i not in lost}
    return SimpleNamespace(
        store=SimpleNamespace(get_ledger_entry=ledger.get, meta=meta)
    )


def test_an_id_with_capitals_is_found_as_typed():
    hits = find_by_id("acme/WidgetLib", {"c": _corpus("acme/WidgetLib")}, kinds={})
    assert [h.id for h in hits] == ["acme/WidgetLib"]


def test_one_stale_ledger_entry_does_not_lose_the_others():
    corpora = {"a": _corpus("foo/one", lost=("foo/one",)), "b": _corpus("bar/two")}
    hits = find_by_id("foo/one bar/two", corpora, kinds={})
    assert [h.id for h in hits] == ["bar/two"]
