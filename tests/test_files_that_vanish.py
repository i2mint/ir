"""What a build could not read keeps its records and is named: reports, links, documents, odd names."""

import os
import shutil
import sys

import pytest

import ir
from ir import registry
from ir.store import CorpusStore

needs_permissions = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs file permissions that bind this user",
)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for var in ("IR_CONFIG_DIR", "IR_DATA_DIR", "IR_CACHE_DIR"):
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    return tmp_path


def _write(root, *names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"all about {name}", encoding="utf-8")
    return root


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("no symbolic links here")


def _artifacts(store) -> set:
    ids = (entry["artifact_id"] for _key, entry in store.ledger_items())
    return {artifact_id.replace(os.sep, "/") for artifact_id in ids}


# ----- reports ---------------------------------------------------------------------- #


@pytest.fixture
def reports(isolated):
    projects = _write(isolated / "proj", "t/pkg/docs/a.md", "t/pkg/docs/b.md")
    extra = _write(isolated / "extra", "c.md", "d.md", "e.md")
    yield projects, extra
    for path in (*projects.rglob("*.md"), *extra.rglob("*.md")):
        path.chmod(0o600)


def _build_reports(projects, extra, store):
    source = ir.CorpusSource.from_md_reports(
        projects_root=projects, extra_roots=[extra]
    )
    return ir.build(source, store=store, embedder="light")


@needs_permissions
def test_a_report_that_cannot_be_opened_is_named_and_keeps_its_records(reports):
    projects, extra = reports
    store = CorpusStore.memory()
    assert _build_reports(projects, extra, store).skipped == {}
    c, d, e = ((extra / f"{name}.md").as_posix() for name in "cde")
    everything = {"t/pkg/docs/a.md", "t/pkg/docs/b.md", c, d, e}
    assert _artifacts(store) == everything

    (projects / "t/pkg/docs/a.md").chmod(0)
    (extra / "c.md").chmod(0)
    (extra / "d.md").unlink()
    corpus = _build_reports(projects, extra, store)
    assert set(corpus.skipped) == {"t/pkg/docs/a.md", c}
    assert "PermissionError" in corpus.skipped[c]
    assert _artifacts(store) == everything - {d}


@needs_permissions
def test_most_reports_unreadable_is_a_failed_run(reports):
    projects, extra = reports
    store = CorpusStore.memory()
    _build_reports(projects, extra, store)
    for name in ("t/pkg/docs/a.md", "t/pkg/docs/b.md"):
        (projects / name).chmod(0)
    (extra / "c.md").chmod(0)
    with pytest.raises(RuntimeError, match="3 of 5 files"):
        _build_reports(projects, extra, store)
    assert len(_artifacts(store)) == 5


def test_a_report_of_other_bytes_is_read_without_them(reports):
    projects, extra = reports
    (extra / "c.md").write_bytes(b"caf\xe9 culture")
    corpus = _build_reports(projects, extra, CorpusStore.memory())
    assert corpus.skipped == {}
    [hit] = ir.search(corpus, "culture", mode="lexical", k=1)
    assert hit.artifact_id == (extra / "c.md").as_posix()


# ----- links ------------------------------------------------------------------------ #


@pytest.mark.parametrize("params", [{}, {"metadata_keys": ["tags"]}])
def test_what_was_indexed_through_a_link_stays_while_the_link_leads_nowhere(
    isolated, params
):
    from ir import cli

    root = _write(isolated / "notes", "a.md", "b.md")
    volume = _write(isolated / "volume", "c.md", "more/d.md")
    _link(root / "c.md", volume / "c.md")
    _link(root / "more", volume / "more")
    registry.register("notes", "files", embedder="light", root=str(root), **params)
    assert "skipped" not in cli.build("notes")
    everything = {"a.md", "b.md", "c.md", "more/d.md"}
    store = CorpusStore.local("notes")
    assert _artifacts(store) == everything

    away = volume.rename(volume.with_name("away"))
    (root / "b.md").unlink()
    for out in (cli.maintain(all=True), cli.build("notes")):
        assert "2 files skipped" in out and out.count("leads nowhere") == 2
    assert _artifacts(CorpusStore.local("notes")) == everything - {"b.md"}

    away.rename(volume)
    (root / "c.md").unlink()
    (root / "more").unlink()
    assert "skipped" not in cli.build("notes")
    assert _artifacts(CorpusStore.local("notes")) == {"a.md"}


def test_a_source_built_twice_forgets_the_links_of_the_first_time(tmp_path):
    root = _write(tmp_path / "notes", "a.md")
    volume = _write(tmp_path / "volume", "c.md")
    _link(root / "more", volume)
    source = ir.CorpusSource.from_files(root, name="notes")
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light")
    away = volume.rename(volume.with_name("away"))
    assert set(ir.build(source, store=store, embedder="light").skipped) == {"more"}
    away.rename(volume)
    (volume / "c.md").unlink()
    assert ir.build(source, store=store, embedder="light").skipped == {}
    assert _artifacts(store) == {"a.md"}


def test_a_link_that_never_led_to_anything_indexed_is_not_named(tmp_path):
    root = _write(tmp_path / "notes", "a.md")
    for name in ("x.md", "y.md", "folder", "tool.txt"):
        _link(root / name, tmp_path / "nowhere")
    store = CorpusStore.memory()
    source = ir.CorpusSource.from_files(root, name="notes")
    for _ in range(2):  # and it does not count as an unreadable file
        assert ir.build(source, store=store, embedder="light").skipped == {}
    assert _artifacts(store) == {"a.md"}


def test_a_link_in_circles_does_not_stop_the_build(tmp_path):
    root = _write(tmp_path / "notes", "a.md")
    _link(root / "self.md", root / "self.md")
    corpus = ir.build(
        ir.CorpusSource.from_files(root, name="notes"),
        store=CorpusStore.memory(),
        embedder="light",
    )
    assert len(corpus) == 1 and corpus.skipped == {}


@needs_permissions
@pytest.mark.parametrize("link", ["b.md", "more"])
def test_a_link_into_a_closed_folder_keeps_what_was_indexed_through_it(tmp_path, link):
    root = _write(tmp_path / "notes", "a.md")
    closed = _write(tmp_path / "closed", "b.md", "more/c.md")
    _link(root / link, closed / link)
    source = ir.CorpusSource.from_files(root, name="notes")
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light")
    before = _artifacts(store)
    closed.chmod(0)
    try:
        corpus = ir.build(source, store=store, embedder="light")
        anew = ir.build(source, store=CorpusStore.memory(), embedder="light")
    finally:
        closed.chmod(0o700)
    assert "PermissionError" in corpus.skipped[link]
    assert len(before) == 2 and _artifacts(store) == before
    assert len(anew) == 1 and anew.skipped == {}  # as before: such a link is not listed


@needs_permissions
def test_a_link_in_a_folder_that_can_only_be_listed_keeps_it_too(tmp_path):
    root = _write(tmp_path / "notes", "a.md", "sub/b.md")
    volume = _write(tmp_path / "volume", "c.md")
    _link(root / "sub" / "more", volume)
    source = ir.CorpusSource.from_files(root, name="notes")
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light")
    (root / "sub").chmod(0o600)
    try:
        ir.build(source, store=store, embedder="light")
    finally:
        (root / "sub").chmod(0o700)
    assert _artifacts(store) == {"a.md", "sub/b.md", "sub/more/c.md"}


# ----- documents -------------------------------------------------------------------- #


def _build_documents(root, store, *, broken=(), **kwargs):
    def extract(path):
        if path.name in broken:
            raise ValueError("password protected")
        return f"text of {path}"

    source = ir.CorpusSource.from_documents(
        root, name="papers", extract=extract, cache=False
    )
    return ir.build(source, store=store, embedder="light", **kwargs)


def test_a_document_of_another_folder_keeps_nothing_of_its_namesake(tmp_path):
    old = _write(tmp_path / "old", "a.pdf", "b.pdf")
    new = _write(tmp_path / "new", "a.pdf", "b.pdf")
    store = CorpusStore.memory()
    _build_documents(old, store)
    corpus = _build_documents(new, store, broken=["a.pdf"])
    assert set(corpus.skipped) == {"a.pdf"} and _artifacts(store) == {"b.pdf"}


@pytest.mark.parametrize("hide", [False, True])
def test_a_document_that_cannot_be_read_keeps_its_own(tmp_path, hide):
    def hidden(text):
        return text.replace("papers", "***")

    options = {"redact": hidden} if hide else {}
    root = _write(tmp_path / "papers", "a.pdf", "b.pdf")
    store = CorpusStore.memory()
    _build_documents(root, store, **options)
    _build_documents(root, store, broken=["a.pdf"], **options)
    assert _artifacts(store) == {"a.pdf", "b.pdf"}


class _Held(dict):
    """A scope that tells what it could not read by id only."""

    held = frozenset({"a"})


def test_a_scope_that_holds_by_id_alone_still_does():
    store = CorpusStore.memory()

    def build(scope, **kwargs):
        source = ir.CorpusSource.from_mapping(scope, name="x", **kwargs)
        return ir.build(source, store=store, embedder="light")

    has_path = {"metadata_of": lambda aid, raw: {"path": f"/x/{aid}"}}
    build({"a": "about a", "b": "about b", "c": "about c"}, **has_path)
    build(_Held(b="about b"), **has_path)
    assert _artifacts(store) == {"a", "b"}


def test_records_without_a_path_are_held_by_id():
    class Held(_Held):
        held_paths = frozenset()

    store = CorpusStore.memory()
    for scope in ({"a": "about a", "b": "about b"}, Held(b="about b")):
        source = ir.CorpusSource.from_mapping(scope, name="x")
        ir.build(source, store=store, embedder="light")
    assert _artifacts(store) == {"a", "b"}


def test_metadata_of_any_kind_does_not_stop_a_removal():
    class Scope(dict):
        def root(self):  # its own business
            raise NotImplementedError

    store = CorpusStore.memory()
    for scope in (Scope(a="about a", b="about b"), Scope(a="about a")):
        source = ir.CorpusSource.from_mapping(
            scope, name="x", metadata_of=lambda aid, raw: {"path": ["x", aid]}
        )
        ir.build(source, store=store, embedder="light")
    assert _artifacts(store) == {"a"}


# ----- a file name that is not text --------------------------------------------------- #


@pytest.mark.parametrize("id_key", [None, "name"])
def test_a_file_whose_name_is_not_utf8_is_named_and_the_rest_indexed(
    tmp_path, id_key, monkeypatch
):
    from ir import cli
    from ir.text_files import TextFolder, describe_skipped

    odd = os.fsdecode(b"caf\xe9.md") if sys.platform != "win32" else "caf\udce9.md"
    root = _write(tmp_path / "notes", "a.md", "b.md")
    listed = TextFolder.__iter__
    # (not every file system takes such a name, so the listing gives it)
    monkeypatch.setattr(TextFolder, "__iter__", lambda self: iter([odd, *listed(self)]))
    monkeypatch.setattr(TextFolder, "__getitem__", lambda self, name: f"on {name[0]}")
    source = ir.CorpusSource.from_files(root, name="notes", id_key=id_key)
    store = CorpusStore.memory()
    corpus = ir.build(source, store=store, embedder="light")
    assert _artifacts(store) == {"a.md", "b.md"} and set(corpus.skipped) == {odd}
    assert r"caf\udce9.md" in cli._printable(describe_skipped(corpus.skipped))


def test_the_tree_is_listed_like_a_plain_walk(tmp_path):
    root = _write(tmp_path / "n", "a.md", "x/b.md", "x/y/c.md", "x/.h/d.md", "x/e.txt")
    shutil.copytree(root / "x", root / "z")
    source = ir.CorpusSource.from_files(root, name="n")
    expected = {"a.md", *(f"{x}/{n}" for x in "xz" for n in ("b.md", "y/c.md"))}
    assert {name.replace(os.sep, "/") for name in source.scope} == expected
