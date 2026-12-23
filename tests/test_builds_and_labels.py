"""Builds that overlap, labels that stay, and what a file or a link may still say (#266)."""

import contextlib
import json
import threading

import pytest

import ir
from ir import cli, index, registry
from ir.find import find
from ir.issues import Withheld
from ir.links import link_graph
from ir.links_page import page_data
from ir.scopes import Scope
from ir.select import DFLT_MAX_BODY_CHARS
from ir.store import CorpusStore
from test_issues import GitHub, _issue, world  # noqa: F401
from test_redaction_leaks import GH


@pytest.fixture
def github(world, monkeypatch):  # noqa: F811
    """``acme/app`` with one issue, registered as ``work`` and not built."""
    asked = GitHub(acme__app=[[_issue(1, "Otters", "old words")]])
    monkeypatch.setattr("ir.issues.ask_github", asked)
    registry.register("work", "issues", repos="acme/app", embedder="light")
    return asked


def _texts(name="work"):
    _ids, metas = ir.open_corpus(name).store.metas()
    return " ".join(meta["text"] for meta in metas)


@contextlib.contextmanager
def _while_another_builds(name="work"):
    """A build of ``name`` that starts while another one runs, which ends with the block."""
    failed = []

    def build():
        try:
            ir.build_registered(name)
        except Exception as error:
            failed.append(error)

    late = threading.Thread(target=build)
    with index._one_at_a_time(CorpusStore.local(name)):
        late.start()
        late.join(0.3)
        assert late.is_alive()
        yield failed
    late.join(30)
    assert not late.is_alive()


# --- two builds of one corpus ---------------------------------------------------------------


def test_a_build_reads_once_the_one_before_it_has_ended(github):
    ir.build_corpus("work")
    asked = len(github.asked)
    with _while_another_builds():
        assert len(github.asked) == asked
        github.pages["acme/app"] = [[_issue(1, "Otters", "new words")]]
    assert "new words" in _texts() and "old words" not in _texts()


def test_a_repository_closed_while_a_build_waited_is_not_opened_again(github):
    ir.build_corpus("work")
    registry.set_visibility("work", "public")
    with _while_another_builds() as failed:
        github.private = ["acme/app"]
    assert isinstance(failed[0], Withheld)
    assert registry.awaits_build("work", registry.get("work"))


def test_two_first_builds_at_once_end_on_the_newer_text(github, monkeypatch):
    """The one that read first waits, and the other builds: what it read is old by then."""
    real, turns = index._one_at_a_time, []

    @contextlib.contextmanager
    def the_other_first(store):
        if not turns:
            turns.append("other")
            github.pages["acme/app"] = [[_issue(1, "Otters", "new words")]]
            ir.build_registered("work")
        with real(store) as is_alone:
            yield is_alone

    monkeypatch.setattr(index, "_one_at_a_time", the_other_first)
    ir.build_registered("work")
    assert "new words" in _texts() and "old words" not in _texts()


def test_a_first_build_that_cannot_read_leaves_no_index(github):
    github.private = ["acme/app"]
    registry.register("shown", "issues", repos="acme/app", visibility="public")
    with pytest.raises(Withheld):
        ir.build_registered("shown")
    assert not registry.is_built("shown")
    with pytest.raises(KeyError):
        ir.build_registered("nobody")
    assert not registry.is_built("nobody")


def test_a_store_of_ones_own_is_built_and_the_index_taken_back(github):
    ir.build_corpus("work")
    store = CorpusStore.memory()
    assert len(ir.build_corpus("work", store=store)) and store.record_ids()
    assert len(ir.build_corpus("work", store=CorpusStore.local("work")))
    github.private = ["acme/app"]
    for own in (store, CorpusStore.local("work")):
        with pytest.raises(Withheld):
            ir.build_corpus("work", store=own)
        assert registry.awaits_build("work", registry.get("work"))


# --- one issue in two corpora ---------------------------------------------------------------


def test_an_issue_that_two_corpora_hold_is_one_result(github):
    registry.register("again", "issues", repos="acme/app", embedder="light")
    for name in ("work", "again"):
        ir.build_corpus(name)
    both = {"both": Scope("both", ("work", "again"))}
    (hit,) = find("otters", scope="both", scopes=both, mode="lexical", log=None).hits
    assert set(hit.sources) == {"work", "again"}
    graph = link_graph("work,again")
    assert [node[0] for node in page_data(graph)["nodes"]] == ["again:acme/app#1"]


# --- registering again ----------------------------------------------------------------------


def test_the_label_stays_while_what_is_read_does(github):
    ir.build_corpus("work")
    registry.set_visibility("work", "relay")

    def again(repos="acme/app", **kw):
        return registry.register("work", "issues", repos=repos, **kw)["visibility"]

    assert again(embedder="light", search_defaults={"fusion": "rrf"}) == "relay"
    assert again(maintenance={"reindex": {"on": "manual"}}) == "relay"
    assert again("acme/app,acme/tool") == "owner"
    assert again() == "owner"  # and does not come back by itself


# --- a key in the file ----------------------------------------------------------------------


@pytest.fixture
def notes(world):  # noqa: F811
    """A folder whose one note holds a key, across the place where a body is cut."""
    folder = world / "notes"
    folder.mkdir()
    start = "zebra "
    filler = "x " * ((DFLT_MAX_BODY_CHARS - len(start)) // 2 - 5)
    (folder / "a.md").write_text(f"{start}{GH} {filler}"[:-60] + f" {GH} end")
    registry.register("notes", "files", root=str(folder), embedder="light")
    return folder


def _bodies(corpora, **kw):
    found = ir.discover(corpora, "zebra", mode="lexical", disclose_level="body", **kw)
    return [(hit.body, hit.metadata.get("disclosure")) for hit in found.results]


@pytest.mark.parametrize("corpora", ["notes", ["notes"]])
def test_a_body_is_redacted_as_its_index_was(notes, corpora):
    ir.build_corpus("notes")
    [(body, _)] = _bodies(corpora)
    assert body.startswith("zebra") and "ghp_" not in body
    assert len(body) <= DFLT_MAX_BODY_CHARS
    assert "ghp_" not in cli.discover("notes", "zebra", mode="lexical", disclose=True)
    [(own, _)] = _bodies(corpora, loader=lambda metadata: GH)
    assert own == GH


@pytest.mark.parametrize("corpora", ["notes", ["notes"]])
def test_a_body_follows_a_build_without_redaction_or_with_ones_own(notes, corpora):
    ir.build_corpus("notes", redact=None)
    assert GH in _bodies(corpora)[0][0]
    ir.build_corpus("notes", redact=lambda text: text.replace("ghp_", ""))
    assert _bodies(corpora) == [(None, "file_not_read")]


# --- a key in a stored link -----------------------------------------------------------------


def _linked(records, *, extract=True, **kw):
    """Built with links made of each record's ``about``; the links that are stored."""
    source = ir.CorpusSource.from_records(
        name="linked", fetcher=lambda: records, metadata_keys=["about"]
    )
    if extract:
        kw["edge_extractor"] = lambda id_, fields: {"about": [fields["about"]]}
    store = ir.build(source, embedder="light", **kw).store
    return json.dumps({r["id"]: store.get_links(r["id"]) for r in records})


@pytest.fixture
def records(world):  # noqa: F811
    return [{"id": "a", "text": "tea", "about": f"the {GH}"}]


@pytest.mark.parametrize("extract", [True, False])
def test_a_redacted_build_redacts_the_links_too(records, extract):
    assert GH in _linked(records, redact=None)
    said = _linked(records, extract=extract)
    assert "the " in said and GH not in said


def test_a_build_without_redaction_leaves_the_links_of_what_it_leaves(records):
    _linked(records)
    assert GH not in _linked(records, redact=None)
    records[0]["text"] = "tea, again"
    assert GH in _linked(records, redact=None)


def test_links_of_ones_own_redaction_stay(records):
    _linked(records, redact=lambda text: text.replace("ghp_", "GONE"))
    said = _linked(records, redact=None)
    assert "GONE" in said and GH not in said


def test_a_stopped_build_leaves_no_link_that_the_next_one_misses(records):
    def fails(texts, **kw):
        raise RuntimeError("stopped")

    records.append({"id": "b", "text": "milk", "about": GH})
    source = ir.CorpusSource.from_records(
        name="linked", fetcher=lambda: records, metadata_keys=["about"]
    )
    extract = lambda id_, fields: {"about": [fields["about"]]}  # noqa: E731
    with pytest.raises(RuntimeError):
        ir.build(source, embedder=fails, redact=None, edge_extractor=extract)
    CorpusStore.local("linked").set_links("b", {"about": [GH]})  # as an older ir did
    assert GH not in _linked(records, extract=False)
