"""A corpus that keeps its word index: searched without loading its records, and current."""

import json
import os

import pytest

import ir
from ir import word_index
from ir.find import find
from ir.index import keeps_word_index
from ir.querylog import MissReport
from ir.scopes import Scope
from ir.store import CorpusStore

NOTES = {
    "tides.md": "# Tides\n\nHow the moon pulls the harbour water twice a day.",
    "bread.md": "# Bread\n\nA sourdough starter, fed every morning with rye flour.",
    "kites.md": "# Kites\n\nBox kites lift a camera above the beach.",
}


@pytest.fixture
def notes(tmp_path, monkeypatch):
    """A registered corpus over a folder of notes; returns the folder."""
    for kind in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{kind}_DIR", str(tmp_path / kind.lower()))
    folder = tmp_path / "notes"
    folder.mkdir()
    for name, text in NOTES.items():
        (folder / name).write_text(text)
    ir.register("notes", "files", root=str(folder), pattern=r".*\.md$")
    ir.build_corpus("notes", embedder="light")
    return folder


def _found(query, **kw):
    hits = ir.search(ir.open_corpus("notes"), query, mode="lexical", **kw)
    return [h.artifact_id for h in hits]


@pytest.fixture
def no_loading(monkeypatch):
    """Loading all the records of a corpus is an error."""

    def refuse(self):
        raise AssertionError("the whole corpus was loaded")

    monkeypatch.setattr(CorpusStore, "metas", refuse)
    monkeypatch.setattr(CorpusStore, "matrix", refuse)


def test_a_kept_index_answers_without_loading_the_corpus(notes, no_loading):
    with pytest.raises(AssertionError):
        _found("moon")
    assert ir.keep_word_index("notes")["added"] == 3
    assert _found("moon") == ["tides.md"]
    assert _found("feeds starters") == ["bread.md"]  # words are stemmed
    assert _found("zeppelin") == []


def test_only_the_records_returned_are_read(notes, monkeypatch):
    ir.keep_word_index("notes")
    corpus = ir.open_corpus("notes")
    read = []
    meta = corpus.store.meta

    class Watched(dict):
        def __getitem__(self, k):
            read.append(k)
            return meta[k]

    corpus.store.meta = Watched()
    assert ir.search(corpus, "harbour", mode="lexical")
    assert len(read) == 1


def test_a_build_brings_the_index_up_to_date(notes, no_loading):
    ir.keep_word_index("notes")
    (notes / "bread.md").write_text("# Bread\n\nFlat bread on a griddle.")
    (notes / "tides.md").unlink()
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")
    ir.build_corpus("notes", embedder="light")
    assert _found("griddle") == ["bread.md"]
    assert _found("sourdough") == _found("moon") == []
    assert _found("bronze") == ["bells.md"]


def _rewrite(store, word, text):
    """Replace the record whose text holds ``word``, as something other than a build would."""
    rid = next(r for r in store.record_ids() if word in store.meta[r]["text"])
    record = store.get_record(rid)
    store.put_record(type(record)(**{**record.__dict__, "text": text}))
    return record


def _bytes(store):
    """Everything the corpus's folder holds in its index files."""
    files = store.index_dir.glob("*.sqlite*")
    return b"".join(p.read_bytes() for p in files)


def test_the_next_build_repairs_an_index_that_missed_a_write(notes, no_loading):
    """Records written while no build kept the index: a build that changes nothing mends it."""
    ir.keep_word_index("notes")
    _rewrite(CorpusStore.local("notes"), "Kites", "a zeppelin")
    assert _found("zeppelin") == []  # as the last build left it, and nothing loaded
    ir.build_corpus("notes", embedder="light")
    assert _found("zeppelin") == ["kites.md"]


def test_a_restricted_search_still_applies_its_restriction(notes):
    ir.keep_word_index("notes")
    assert _found("moon", doc_filter=lambda meta: False) == []
    assert _found("moon", surfaces=["no-such-surface"]) == []


def test_it_survives_registering_again_and_can_be_dropped(notes):
    ir.keep_word_index("notes")
    ir.register("notes", "files", root=str(notes), pattern=r".*\.md$")
    store = CorpusStore.local("notes")
    assert keeps_word_index(store)
    ir.keep_word_index("notes", keep=False)
    assert not keeps_word_index(store)
    assert word_index.index_path(store.index_dir) is None
    assert _found("moon") == ["tides.md"]


def test_keeping_the_index_of_a_corpus_not_built_is_an_error(notes):
    with pytest.raises(ValueError, match="not built"):
        ir.keep_word_index("elsewhere")


# --- only a build writes the file, and replaces it whole -------------------------- #


def test_no_search_writes_the_index_so_removed_text_cannot_come_back(notes):
    """A process that opened the corpus before a build searches after it."""
    (notes / "bread.md").write_text("# Bread\n\nThe safe opens with xyzzysecret.")
    ir.build_corpus("notes", embedder="light")
    ir.keep_word_index("notes")
    early = ir.open_corpus("notes")
    early.store.matrix()
    (notes / "bread.md").write_text("# Bread\n\nFlat bread on a griddle.")
    ir.build_corpus("notes", embedder="light")
    store = CorpusStore.local("notes")
    before = _bytes(store)
    assert b"xyzzy" not in before
    for how in ({}, {"doc_filter": lambda meta: True}):
        ir.search(early, "xyzzysecret", mode="lexical", **how)
    assert _bytes(store) == before
    ir.build_corpus("notes", embedder="light")
    assert _found("xyzzysecret") == [] and _found("griddle") == ["bread.md"]


def test_removed_text_leaves_the_disk_though_a_search_has_the_file_open(notes):
    (notes / "bread.md").write_text("# Bread\n\nThe safe opens with xyzzysecret.")
    ir.build_corpus("notes", embedder="light")
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    assert b"xyzzy" in _bytes(store)
    path = word_index.index_path(store.index_dir)
    if os.name == "nt":
        pytest.skip(
            "Windows does not replace a file that is open; the build waits for it"
        )
    with word_index._reading(path) as db:
        db.execute("SELECT count(*) FROM rec").fetchone()
        (notes / "bread.md").unlink()
        ir.build_corpus("notes", embedder="light")
        assert b"xyzzy" not in _bytes(store)
    assert {p.name for p in store.index_dir.glob("word_index*")} == {path.name}


def test_a_stopped_refresh_leaves_the_index_there_was(notes, monkeypatch):
    ir.keep_word_index("notes")
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")

    def stop(*a, **kw):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(word_index, "_sign", stop)
        with pytest.raises(KeyboardInterrupt):
            ir.build_corpus("notes", embedder="light")
    assert _found("moon") == ["tides.md"] and _found("bronze") == []
    ir.build_corpus("notes", embedder="light")
    assert _found("bronze") == ["bells.md"]


@pytest.mark.parametrize("damage", [b"not a database at all", b""])
def test_a_damaged_file_is_written_anew_by_the_next_build(notes, damage):
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    path = store.index_dir / word_index.INDEX_FILENAME
    path.write_bytes(damage)
    assert _found("moon") == ["tides.md"]  # from the records
    ir.build_corpus("notes", embedder="light")
    assert word_index.ranked(store.index_dir, "moon", fetch=5)


def test_a_file_that_cannot_be_written_does_not_fail_the_build(notes, monkeypatch):
    ir.keep_word_index("notes")
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")

    def full(*a, **kw):
        raise OSError("no space left")

    with monkeypatch.context() as m:
        m.setattr(word_index.shutil, "copyfile", full)
        with pytest.warns(UserWarning, match="no space left"):
            ir.build_corpus("notes", embedder="light")
    assert _found("bronze") == ["bells.md"]  # from the records
    ir.build_corpus("notes", embedder="light")
    assert word_index.ranked(CorpusStore.local("notes").index_dir, "bronze", fetch=5)


def test_a_record_that_cannot_be_read_is_left_out_and_looked_at_again(notes):
    store = CorpusStore.local("notes")
    texts = {rid: store.meta[rid]["text"] for rid in store.record_ids()}
    torn = next(iter(texts))

    def text_of(rid):
        if rid == torn:
            raise json.JSONDecodeError("half a record", "{", 1)
        return texts[rid]

    known = dict(record_ids=store.record_ids, write_stamp=store.write_stamp)
    assert word_index.refresh(store.index_dir, text_of=text_of, **known)["added"] == 2
    assert word_index.signature(store.index_dir) is None
    done = word_index.refresh(store.index_dir, text_of=texts.__getitem__, **known)
    assert done["added"] == 1
    assert word_index.signature(store.index_dir) == store.write_stamp()


def test_a_store_without_a_write_stamp_is_searched_and_compared_each_time(tmp_path):
    texts = {"a": "a bronze bell"}
    known = dict(record_ids=lambda: texts, write_stamp=lambda: None)
    word_index.refresh(tmp_path, text_of=texts.__getitem__, **known)
    assert word_index.ranked(tmp_path, "bell", fetch=5)
    texts["a"] = "a tin whistle"
    assert (
        word_index.refresh(tmp_path, text_of=texts.__getitem__, **known)["changed"] == 1
    )
    assert word_index.ranked(tmp_path, "bell", fetch=5) == []


def test_an_index_of_nothing_answers_nothing(tmp_path):
    word_index.refresh(
        tmp_path, record_ids=list, text_of={}.__getitem__, write_stamp=lambda: "s"
    )
    assert word_index.ranked(tmp_path, "bell", fetch=5) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_a_folder_that_cannot_be_written_can_be_searched(notes, no_loading):
    ir.keep_word_index("notes")
    folder = CorpusStore.local("notes").index_dir
    folder.chmod(0o555)
    try:
        assert _found("moon") == ["tides.md"]
    finally:
        folder.chmod(0o755)


def _bread_with_a_secret(notes):
    (notes / "bread.md").write_text("# Bread\n\nThe safe opens with xyzzysecret.")
    ir.build_corpus("notes", embedder="light")
    ir.keep_word_index("notes")
    return CorpusStore.local("notes")


@pytest.mark.parametrize("has_lock", [True, False])
def test_a_write_by_another_during_a_build_is_not_signed_away(
    notes, monkeypatch, has_lock
):
    """The build's own list of changes does not name what another process wrote."""
    from contextlib import nullcontext

    from ir import index

    store = _bread_with_a_secret(notes)
    refresh = index._refresh_word_index_after_build

    def after_another_wrote(*args, **kw):
        _rewrite(CorpusStore.local("notes"), "xyzzysecret", "a zeppelin")
        refresh(*args, **kw)

    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")
    with monkeypatch.context() as m:
        m.setattr(index, "_refresh_word_index_after_build", after_another_wrote)
        if not has_lock:
            m.setattr(index, "_one_at_a_time", lambda store: nullcontext(False))
        ir.build_corpus("notes", embedder="light")
    assert _found("zeppelin") == ["bread.md"] and _found("bronze") == ["bells.md"]
    assert b"xyzzy" not in _bytes(store)


def test_a_write_just_before_the_index_is_refreshed_is_not_signed_away(
    notes, monkeypatch
):
    """After the build asked whether it was alone, and before the refresh reads the stamp."""
    store = _bread_with_a_secret(notes)
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")
    remove_drafts = word_index._remove_drafts

    def and_another_writes(*args, **kw):
        remove_drafts(*args, **kw)
        _rewrite(CorpusStore.local("notes"), "xyzzysecret", "a zeppelin")

    with monkeypatch.context() as m:
        m.setattr(word_index, "_remove_drafts", and_another_writes)
        ir.build_corpus("notes", embedder="light")
    assert _found("zeppelin") == ["bread.md"]
    assert b"xyzzy" not in _bytes(store)


def test_the_store_says_whether_it_was_the_only_one_to_write(notes):
    mine, other = CorpusStore.local("notes"), CorpusStore.local("notes")
    mine.watch_writes()
    _rewrite(mine, "Kites", "Kites again")
    assert mine.is_only_writer()
    _rewrite(other, "Bread", "Bread again")
    assert not mine.is_only_writer()
    _rewrite(mine, "Kites", "Kites once more")  # its own stamp is the last one again
    assert not mine.is_only_writer()
    mine.watch_writes()
    assert mine.is_only_writer()


@pytest.mark.parametrize("keep", [True, False])
def test_the_draft_of_a_killed_build_goes_with_the_next_one_or_the_index(notes, keep):
    store = _bread_with_a_secret(notes)
    left = store.index_dir / f"{word_index.INDEX_FILENAME}.0123.draft"
    left.write_bytes(b"xyzzysecret")
    if keep:
        ir.build_corpus("notes", embedder="light")  # nothing changed
    else:
        ir.keep_word_index("notes", keep=False)
    assert not left.exists()


def test_a_draft_that_may_be_in_use_is_left_alone(tmp_path):
    draft = tmp_path / f"{word_index.INDEX_FILENAME}.0123.draft"
    draft.write_bytes(b"")
    word_index.drop(tmp_path)
    assert draft.exists()
    os.utime(draft, (0, 0))
    word_index.drop(tmp_path)
    assert not draft.exists()


def test_removed_records_do_not_crowd_out_those_there(notes):
    """Records a stopped build deleted are still in the index, and rank first."""
    for i in range(12):
        (notes / f"m{i}.md").write_text("moon moon moon")
    ir.build_corpus("notes", embedder="light")
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    for rid in list(store.record_ids()):
        if store.meta[rid]["artifact_id"].startswith("m"):
            store.delete_record(rid)
    assert _found("moon", k=2, fetch_k=2) == ["tides.md"]


def test_damage_inside_the_file_is_found_and_repaired(notes):
    """The words are damaged, the signature is not."""
    import sqlite3

    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    path = word_index.index_path(store.index_dir)
    db = sqlite3.connect(path)
    with db:
        db.execute("UPDATE fts_data SET block = zeroblob(8) WHERE id > 10")
    db.close()
    assert word_index.signature(store.index_dir) == store.write_stamp()
    ir.keep_word_index("notes")
    assert word_index.ranked(store.index_dir, "moon", fetch=5)


def test_a_build_ends_well_though_the_old_index_can_be_neither_written_nor_dropped(
    notes, monkeypatch
):
    ir.keep_word_index("notes")
    (notes / "bells.md").write_text("# Bells\n\nCasting a bronze bell.")

    def refuse(*a, **kw):
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(word_index, "refresh", refuse)
        m.setattr(word_index, "drop", refuse)
        with pytest.warns(UserWarning, match="in use"):
            ir.build_corpus("notes", embedder="light")
    assert not CorpusStore.local("notes").get_config().get("unfinished")
    ir.build_corpus("notes", embedder="light")
    assert _found("bronze") == ["bells.md"]


# --- what else a kept index must not change --------------------------------------- #


def test_a_search_that_names_a_backend_or_its_options_gets_that_backend(notes):
    ways = [
        {"lexical": "bm25"},
        {"bm25": {"k1": 1.0}},
        {"lexical_options": {"k1": 1.0}},
    ]

    def scores(how):
        hits = ir.search(ir.open_corpus("notes"), "moon", mode="lexical", **how)
        return [(h.artifact_id, h.score) for h in hits]

    before = [scores(how) for how in ways]
    ir.keep_word_index("notes")
    assert [scores(how) for how in ways] == before


def test_the_choice_is_not_in_what_an_older_version_reads(notes):
    before = CorpusStore.local("notes").get_config()
    ir.keep_word_index("notes")
    store = CorpusStore.local("notes")
    assert store.get_config() == before and store.get_search_defaults() == {}


@pytest.mark.parametrize("corpora", ["notes", ["notes"]])
def test_a_calibrated_floor_judges_the_scores_it_was_calibrated_on(notes, corpora):
    from ir.eval import (
        DiscoveryCase,
        _on_the_scale_of_floors,
        _retrieve_for_cases,
    )

    corpus = ir.open_corpus("notes")
    before = ir.search(corpus, "moon", mode="lexical")[0].score
    ir.keep_word_index("notes")
    corpus = ir.open_corpus("notes")
    assert ir.search(corpus, "moon", mode="lexical")[0].score != before
    floor = {"notes": before} if isinstance(corpora, list) else before
    assert ir.discover(corpora, "moon", mode="lexical", min_score=floor).results
    case = DiscoveryCase(query="moon", gold=("tides.md",))
    on_scale = _on_the_scale_of_floors({}, mode="lexical", floors=[None, 1.0])
    assert on_scale == {"lexical": "bm25"}
    assert _on_the_scale_of_floors({}, mode="lexical", floors=[None]) == {}
    assert _on_the_scale_of_floors({}, mode="hybrid", floors=[1.0]) == {}
    ((_, hits),) = _retrieve_for_cases(
        corpus, [case], mode="lexical", k=3, surfaces=None, **on_scale
    )
    assert hits[0].score == before


# --- the words of a question that say nothing ------------------------------------- #


def test_a_long_question_is_not_answered_by_the_records_that_share_its_grammar(notes):
    (notes / "log.md").write_text(
        "# Log\n\nHow well are my days? These are what I do, and how are they over time."
    )
    (notes / "bees.md").write_text("# Bees\n\nCounting the hives each spring.")
    ir.build_corpus("notes", embedder="light")
    ir.keep_word_index("notes")
    assert _found("how are my hives and what do they do")[0] == "bees.md"
    assert _found("how are they")[0] == "log.md"  # nothing else to go by


# --- saying that a scope did not answer ------------------------------------------- #


def _slow_find(budget_s):
    import time

    from ir.find import federated_discover

    def search(corpora, query, **kw):
        if corpora[0].name == "slow":
            time.sleep(1)
        return federated_discover(corpora, query, **kw)

    def open_corpus(name):
        corpus = ir.open_corpus("notes")
        corpus.name = name
        return corpus

    scopes = {
        "notes": Scope("notes", ("notes",), mode="lexical"),
        "attic": Scope("attic", ("slow",), mode="lexical", budget_s=budget_s),
    }
    return find(
        "moon", scope="all", scopes=scopes, search=search, open_corpus=open_corpus,
        log=None,
    )  # fmt: skip


def test_a_scope_cut_off_is_said_in_the_first_line(notes):
    result = _slow_find(0.05)
    assert [h.id for h in result.hits] == ["tides.md"]
    first = str(result).splitlines()[0]
    assert "attic" in first and "NOT searched" in first
    assert "NOT searched" not in str(_slow_find(30))


def test_searches_cut_short_are_counted_though_they_had_hits(tmp_path):
    from datetime import datetime, timezone

    from ir.querylog import JsonlLog, misses

    path = tmp_path / "log.jsonl"
    now = datetime.now(timezone.utc).isoformat()
    row = dict(kind="find", ts=now, query="moon", outcome="hits", hits=[{"id": "x"}])
    rows = [
        {**row, "query_id": "q-1", "timed_out": ["attic"]},
        {**row, "query_id": "q-2", "query": "bread", "timed_out": None},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report = misses(JsonlLog(path), since="1d")
    assert isinstance(report, MissReport)
    assert report.cut_short == {"attic": 1} and not report.failed


# --- which scope goes first ------------------------------------------------------- #


def _result(source, *scores, fused=False):
    from types import SimpleNamespace as NS

    return NS(
        results=[
            NS(
                source=source,
                artifact_id=f"{source}{i}",
                score=0.01 if fused else s,
                metadata={"source_score": s} if fused else {},
            )
            for i, s in enumerate(scores, 1)
        ]
    )


def test_the_strongest_scope_goes_first_and_every_scope_keeps_its_turn():
    from ir.find import _fuse_results

    results = [_result("a", 5.0, 4.0), _result("b", 9.0, 1.0, fused=True)]
    ids = lambda **kw: [d.artifact_id for d in _fuse_results(results, k=9, **kw)]  # noqa: E731
    assert ids() == ["a1", "b1", "a2", "b2"]
    assert ids(by_strength=True) == ["b1", "a1", "a2", "b2"]


@pytest.mark.parametrize("mode, by_strength", [("lexical", True), ("hybrid", False)])
def test_strength_decides_only_among_word_scores(notes, monkeypatch, mode, by_strength):
    from ir import find as module

    asked = []

    def fuse(results, *, k, by_strength=False):
        asked.append(by_strength)
        return []

    monkeypatch.setattr(module, "_fuse_results", fuse)
    scopes = {"notes": Scope("notes", ("notes",))}
    find("moon", scope="notes", scopes=scopes, mode=mode, log=None)
    assert asked == [by_strength]


def test_strengths_on_two_scales_are_not_compared(notes, monkeypatch):
    """One corpus keeps its index and the other does not: their scores are not alike."""
    from ir import find as module

    ir.register("more", "files", root=str(notes), pattern=r".*\.md$")
    ir.build_corpus("more", embedder="light")
    asked = []

    def fuse(results, *, k, by_strength=False):
        asked.append(by_strength)
        return []

    monkeypatch.setattr(module, "_fuse_results", fuse)
    scopes = {n: Scope(n, (n,), mode="lexical") for n in ("notes", "more")}
    for name in ("notes", "more"):
        ir.keep_word_index(name)
        find("moon", scope="all", scopes=scopes, log=None)
    assert asked == [False, True]
    word_index.drop(CorpusStore.local("more").index_dir)  # kept, but not there
    find("moon", scope="all", scopes=scopes, log=None)
    assert asked[-1] is False
