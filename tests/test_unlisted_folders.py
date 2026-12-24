"""A folder of a ``files`` corpus that is missing or cannot be listed is not an empty one."""

import os
import sys

import pytest

import ir
from ir import registry
from ir.secret_scan import redact_secrets
from ir.store import CorpusStore
from ir.text_files import describe_skipped

needs_permissions = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs folder permissions that bind this user",
)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for var in ("IR_CONFIG_DIR", "IR_DATA_DIR", "IR_CACHE_DIR"):
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    return tmp_path


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "notes"
    (root / "sub" / "deep").mkdir(parents=True)
    for name in ("apples", "bridges", "sub/candles", "sub/deep/dolphins"):
        (root / f"{name}.md").write_text(f"all about {name}\n", encoding="utf-8")
    yield root
    for path in (root, root / "sub"):
        if path.is_dir():
            path.chmod(0o700)


def _artifacts(store) -> set:
    ids = (entry["artifact_id"] for _key, entry in store.ledger_items())
    return {artifact_id.replace(os.sep, "/") for artifact_id in ids}


def _build(root, store, *, redact=redact_secrets, embedder="light", **kwargs):
    source = ir.CorpusSource.from_files(root, name="notes", **kwargs)
    return ir.build(source, store=store, embedder=embedder, redact=redact)


ALL = {"apples.md", "bridges.md", "sub/candles.md", "sub/deep/dolphins.md"}
FRONT_MATTER = [{}, {"metadata_keys": ["tags"]}]


# ----- the folder of the corpus ----------------------------------------------------- #


@pytest.mark.parametrize("params", FRONT_MATTER)
def test_a_missing_folder_fails_the_run_and_leaves_the_index(isolated, folder, params):
    from ir import cli

    registry.register("notes", "files", embedder="light", root=str(folder), **params)
    cli.build("notes")
    away = folder.rename(folder.with_name("away"))
    for _ in range(2):
        with pytest.raises(RuntimeError, match="no such folder"):
            ir.maintain("notes")
        assert _artifacts(CorpusStore.local("notes")) == ALL
    [result] = ir.maintain(all=True)
    assert "no such folder" in result.error and str(folder) in result.error

    away.rename(folder)
    (folder / "apples.md").unlink()
    cli.build("notes")
    assert _artifacts(CorpusStore.local("notes")) == ALL - {"apples.md"}


@pytest.mark.parametrize("params", FRONT_MATTER)
def test_a_missing_folder_of_an_empty_index_is_said_and_no_failure(
    isolated, folder, params
):
    from ir import cli

    nowhere = folder.with_name("nowhere")
    registry.register("notes", "files", embedder="light", root=str(nowhere), **params)
    for out in (cli.build("notes"), cli.maintain(all=True), cli.maintain(all=True)):
        assert "1 folder skipped" in out and "no such folder" in out
        assert str(nowhere) in out and "FAILED" not in out

    folder.rename(nowhere)
    assert "skipped" not in cli.build("notes")
    assert _artifacts(CorpusStore.local("notes")) == ALL


def test_a_build_that_removes_nothing_names_a_missing_folder(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    away = folder.rename(folder.with_name("away"))
    source = ir.CorpusSource.from_files(folder, name="notes")
    corpus = ir.build(source, store=store, embedder="light", full=False)
    assert list(corpus.skipped.values()) == ["no such folder"]
    assert _artifacts(store) == ALL and away.is_dir()


@needs_permissions
def test_a_folder_that_cannot_be_listed_fails_the_run_too(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    folder.chmod(0)
    with pytest.raises(RuntimeError, match="PermissionError"):
        _build(folder, store)
    assert _artifacts(store) == ALL


def test_a_file_in_the_place_of_the_folder_fails_the_run_too(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    folder.rename(folder.with_name("away"))
    folder.write_text("a file", encoding="utf-8")
    with pytest.raises(RuntimeError, match="nothing is removed from the index"):
        _build(folder, store)
    assert _artifacts(store) == ALL


def test_a_folder_that_is_there_and_empty_empties_the_index(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    folder.rename(folder.with_name("away"))
    folder.mkdir()
    assert _build(folder, store).skipped == {}
    assert _artifacts(store) == set()


# ----- a folder in it --------------------------------------------------------------- #


@needs_permissions
@pytest.mark.parametrize("params", FRONT_MATTER)
def test_a_sub_folder_that_cannot_be_listed_is_named_and_keeps_its_records(
    isolated, folder, params
):
    from ir import cli

    registry.register("notes", "files", embedder="light", root=str(folder), **params)
    cli.build("notes")
    (folder / "apples.md").unlink()
    (folder / "sub").chmod(0)
    for out in (cli.maintain(all=True), cli.build("notes")):
        assert "1 folder skipped" in out and "PermissionError" in out
        assert os.path.join("sub", "") in out and "FAILED" not in out
    assert _artifacts(CorpusStore.local("notes")) == ALL - {"apples.md"}

    (folder / "sub").chmod(0o700)
    (folder / "sub" / "candles.md").unlink()
    assert "skipped" not in cli.build("notes")
    assert _artifacts(CorpusStore.local("notes")) == {
        "bridges.md",
        "sub/deep/dolphins.md",
    }


@needs_permissions
def test_a_sub_folder_that_is_gone_or_beside_it_loses_its_records(folder):
    store = CorpusStore.memory()
    (folder / "sub2").mkdir()
    (folder / "sub2" / "ferries.md").write_text("ferries", encoding="utf-8")
    _build(folder, store)
    (folder / "sub").chmod(0)
    (folder / "sub2" / "ferries.md").unlink()
    _build(folder, store)
    assert _artifacts(store) == ALL
    (folder / "sub").chmod(0o700)
    (folder / "sub").rename(folder.with_name("away"))
    _build(folder, store)
    assert _artifacts(store) == {"apples.md", "bridges.md"}


@needs_permissions
def test_what_the_corpus_no_longer_takes_goes_from_it_too(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    (folder / "sub").chmod(0)
    _build(folder, store, exclude=lambda name: "candles" in name)
    assert _artifacts(store) == ALL - {"sub/candles.md"}


@needs_permissions
def test_its_records_stay_when_their_path_is_stored_redacted(folder):
    def hidden(text):
        return text.replace("sub", "***")

    store = CorpusStore.memory()
    _build(folder, store, redact=hidden)
    (folder / "sub").chmod(0)
    _build(folder, store, redact=hidden)
    assert _artifacts(store) == ALL


@needs_permissions
def test_the_files_of_a_folder_that_can_only_be_listed_are_named(folder):
    store = CorpusStore.memory()
    _build(folder, store)
    (folder / "sub").chmod(0o600)  # the names are given, the files are not
    corpus = _build(folder, store)
    assert set(corpus.skipped) == {
        os.path.join("sub", "candles.md"),
        os.path.join("sub", "deep", ""),
    }
    assert _artifacts(store) == ALL


@needs_permissions
def test_a_source_built_twice_reports_its_last_listing(folder):
    source = ir.CorpusSource.from_files(folder, name="notes")
    store = CorpusStore.memory()
    (folder / "sub").chmod(0)
    assert ir.build(source, store=store, embedder="light").skipped
    (folder / "sub").chmod(0o700)
    assert ir.build(source, store=store, embedder="light").skipped == {}
    assert _artifacts(store) == ALL


@needs_permissions
def test_a_folder_is_not_counted_among_the_unreadable_files(folder):
    # one file left to read, two folders that cannot be
    (folder / "apples.md").unlink()
    (folder / "other").mkdir()
    (folder / "other").chmod(0)
    (folder / "sub").chmod(0)
    try:
        corpus = _build(folder, CorpusStore.memory())
    finally:
        (folder / "other").chmod(0o700)
    assert len(corpus) == 1 and len(corpus.skipped) == 2


# ----- the listing ------------------------------------------------------------------ #


def test_the_listing_is_that_of_the_folder(folder):
    (folder / ".hidden").mkdir()
    (folder / ".hidden" / "x.md").write_text("x", encoding="utf-8")
    (folder / ".x.md").write_text("x", encoding="utf-8")
    (folder / "x.txt").write_text("x", encoding="utf-8")
    from ir.text_files import TextFolder

    texts = TextFolder(folder, keep=lambda name: name.endswith(".md"))
    assert {name.replace(os.sep, "/") for name in texts} == ALL
    assert len(texts) == 4 and texts.unlisted == {}
    assert "apples.md" in texts and texts["apples.md"] == "all about apples\n"
    assert "x.txt" not in texts and "nowhere.md" not in texts
    with pytest.raises(KeyError):
        texts["x.txt"]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_what_is_no_file_is_not_listed(folder):
    os.mkfifo(folder / "pipe.md")  # reading it would wait for ever
    source = ir.CorpusSource.from_files(folder, name="notes")
    assert len(source.scope) == 4 and "pipe.md" not in list(source.scope)


def _say_nothing_of(monkeypatch, *names, error):
    """Listings as of a file system that gives only the name, where asking for more fails."""
    scandir = os.scandir

    class Mute:
        def __init__(self, entry):
            self.name, self.path = entry.name, entry.path

        def _fail(self):
            raise error

        is_dir = is_file = is_symlink = _fail

    class Listing(list):
        __enter__ = list.__iter__

        def __exit__(self, *_):
            return None

    def listing(path):
        with scandir(path) as entries:
            return Listing(Mute(e) if e.name in names else e for e in entries)

    monkeypatch.setattr("ir.text_files.os.scandir", listing)


@pytest.mark.parametrize("error", [OSError(5, "Input/output error"), PermissionError()])
def test_a_file_that_the_system_says_nothing_of_is_named(folder, monkeypatch, error):
    store = CorpusStore.memory()
    _build(folder, store)
    _say_nothing_of(monkeypatch, "apples.md", error=error)
    (folder / "apples.md").write_bytes(b"\xff")
    corpus = _build(folder, store)
    assert set(corpus.skipped) == {"apples.md"} and _artifacts(store) == ALL


@pytest.mark.parametrize("pattern", [r".*\.md$", ".*"])
def test_a_folder_that_the_system_says_nothing_of_keeps_its_records(
    folder, monkeypatch, pattern
):
    store = CorpusStore.memory()
    _build(folder, store, pattern=pattern)
    _say_nothing_of(monkeypatch, "deep", error=PermissionError())
    (folder / "sub" / "candles.md").unlink()
    corpus = _build(folder, store, pattern=pattern)
    [name] = corpus.skipped
    assert name.rstrip(os.sep) == os.path.join("sub", "deep")
    assert _artifacts(store) == ALL - {"sub/candles.md"}


def test_a_linked_folder_is_entered(folder, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "eagles.md").write_text("eagles", encoding="utf-8")
    try:
        (folder / "link").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    store = CorpusStore.memory()
    _build(folder, store)
    assert _artifacts(store) == ALL | {"link/eagles.md"}


def test_files_and_folders_are_counted_apart():
    failures = {"a.md": "OSError: x", os.path.join("b", ""): "OSError: y"}
    assert describe_skipped(failures).startswith("1 file and 1 folder skipped (they")
