"""A file of a ``files`` corpus that cannot be read is skipped and named; the rest is indexed."""

import os
import re
import sys

import pytest

import ir
from ir import registry
from ir.store import CorpusStore

NOT_UTF8 = b"# broken\n\n\xbf\xff\xfe not text"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for var in ("IR_CONFIG_DIR", "IR_DATA_DIR", "IR_CACHE_DIR"):
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    return tmp_path


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "notes"
    (root / "sub").mkdir(parents=True)
    for name in ("apples", "bridges", "candles", "sub/dolphins"):
        (root / f"{name}.md").write_text(f"all about {name}\n", encoding="utf-8")
    return root


def _artifacts(store) -> set:
    """The ids in the index, spelled as on POSIX (they are relative paths of this system)."""
    ids = (entry["artifact_id"] for _key, entry in store.ledger_items())
    return {artifact_id.replace(os.sep, "/") for artifact_id in ids}


def _build(root, store, **kwargs):
    embedder = kwargs.pop("embedder", "light")
    source = ir.CorpusSource.from_files(root, name="notes", **kwargs)
    return ir.build(source, store=store, embedder=embedder)


def _other_embedder(texts, **_kwargs):
    return [[1.0, float(len(text)), 2.0] for text in texts]


# ----- the issue: `ir maintain` over a folder with one file of invalid bytes ------ #


@pytest.mark.parametrize("params", [{}, {"metadata_keys": ["tags"]}])
def test_maintain_indexes_the_rest_names_the_file_and_succeeds(
    isolated, folder, capsys, params
):
    from ir import cli

    (folder / "sub" / "broken.md").write_bytes(NOT_UTF8)
    registry.register("notes", "files", embedder="light", root=str(folder), **params)

    out = cli.maintain(all=True)  # a failed run raises SystemExit

    assert _artifacts(CorpusStore.local("notes")) == {
        "apples.md",
        "bridges.md",
        "candles.md",
        "sub/dolphins.md",
    }
    assert "notes: maintained" in out and "1 file skipped" in out
    assert os.path.join("sub", "broken.md") in out and "UnicodeDecodeError" in out
    assert "FAILED" not in out
    # and the next run is as good
    assert "1 file skipped" in cli.maintain(all=True)


def test_ir_build_names_the_file_too(isolated, folder):
    from ir import cli

    (folder / "broken.md").write_bytes(NOT_UTF8)
    registry.register("notes", "files", embedder="light", root=str(folder))
    out = cli.build("notes")
    assert "4 records" in out and "broken.md" in out


def test_nothing_is_said_when_every_file_is_read(isolated, folder):
    from ir import cli

    registry.register("notes", "files", embedder="light", root=str(folder))
    assert "skipped" not in cli.build("notes")
    assert "file" not in cli.maintain(all=True)


# ----- other ways one file cannot be read ----------------------------------------- #


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs file permissions that bind this user",
)
def test_a_file_without_permission_is_skipped(folder):
    closed = folder / "closed.md"
    closed.write_text("not for you", encoding="utf-8")
    closed.chmod(0)
    try:
        corpus = _build(folder, CorpusStore.memory())
    finally:
        closed.chmod(0o600)
    assert len(corpus) == 4
    assert "PermissionError" in corpus.skipped["closed.md"]


def test_a_file_gone_while_the_folder_is_read_is_skipped(folder):
    source = ir.CorpusSource.from_files(folder, name="notes")
    listing = list(source.scope)
    gone = listing[-1]

    seen = {}
    for artifact_id, text in source.items():
        if not seen:
            (folder / gone).unlink()
        seen[artifact_id] = text
    assert gone not in seen
    # (a folder listed one directory at a time may not have come to it yet)
    assert set(source.scope.failures) <= {gone}
    assert len(seen) == 3


def test_a_broken_link_does_not_stop_the_build(folder):
    try:
        (folder / "dangling.md").symlink_to(folder / "nowhere.md")
    except OSError:
        pytest.skip("no symbolic links here")
    corpus = _build(folder, CorpusStore.memory())
    assert len(corpus) == 4 and corpus.skipped == {}  # it is not listed at all


# ----- a corpus that is broken, not a file ----------------------------------------- #


@pytest.mark.parametrize("params", [{}, {"metadata_keys": ["tags"]}])
def test_most_files_unreadable_is_a_failed_run_that_leaves_the_index(
    isolated, folder, params
):
    from ir import cli

    registry.register("notes", "files", embedder="light", root=str(folder), **params)
    cli.build("notes")
    before = _artifacts(CorpusStore.local("notes"))
    for name in ("apples", "bridges", "candles"):
        (folder / f"{name}.md").write_bytes(NOT_UTF8)

    with pytest.raises(SystemExit) as stopped:
        cli.maintain(all=True)
    assert "1 of 1 corpora failed" in str(stopped.value)
    assert _artifacts(CorpusStore.local("notes")) == before
    [result] = ir.maintain(all=True)
    assert "3 of 4 files" in result.error and "apples.md" in result.error


def test_half_of_the_files_is_not_most_of_them(folder):
    for name in ("apples", "bridges"):
        (folder / f"{name}.md").write_bytes(NOT_UTF8)
    corpus = _build(folder, CorpusStore.memory())
    assert len(corpus) == 2 and set(corpus.skipped) == {"apples.md", "bridges.md"}


def test_an_empty_folder_is_not_a_failure(tmp_path):
    (tmp_path / "empty").mkdir()
    corpus = _build(tmp_path / "empty", CorpusStore.memory())
    assert len(corpus) == 0 and corpus.skipped == {}


# ----- what was indexed of a file that can no longer be read ----------------------- #


@pytest.mark.parametrize(
    "params, artifact_id",
    [({}, "apples.md"), ({"id_key": "name"}, "malus")],
)
def test_its_earlier_records_stay_until_it_is_read_again_or_gone(
    folder, params, artifact_id
):
    store = CorpusStore.memory()
    apples = folder / "apples.md"
    apples.write_text("---\nname: malus\n---\nall about apples", encoding="utf-8")
    _build(folder, store, **params)
    assert artifact_id in _artifacts(store)

    apples.write_bytes(NOT_UTF8)
    corpus = _build(folder, store, **params)
    assert artifact_id in _artifacts(store)
    assert ir.search(corpus, "apples", mode="lexical", k=1)[0].artifact_id == (
        artifact_id
    )

    apples.write_text("---\nname: malus\n---\nnow of pears", encoding="utf-8")
    corpus = _build(folder, store, **params)
    assert corpus.skipped == {}
    assert ir.search(corpus, "pears", mode="lexical", k=1)[0].artifact_id == artifact_id

    apples.write_bytes(NOT_UTF8)
    _build(folder, store, **params)
    apples.unlink()
    _build(folder, store, **params)
    assert artifact_id not in _artifacts(store)


def test_they_go_when_the_embedder_is_another(folder):
    # Vectors of two embedders side by side cannot be searched, and this file cannot be
    # embedded again.
    store = CorpusStore.memory()
    _build(folder, store)
    (folder / "apples.md").write_bytes(NOT_UTF8)
    corpus = _build(folder, store, embedder=_other_embedder)
    assert _artifacts(store) == {"bridges.md", "candles.md", "sub/dolphins.md"}
    assert len(ir.search(corpus, "candles", k=3)) == 3


def _killed_at(monkeypatch, method, artifact_id):
    """Stop a build where ``method`` of the store is called to finish ``artifact_id``."""
    real = getattr(CorpusStore, method)

    def killed(store, *args):
        what = args[-1]
        of, version = (
            (what["artifact_id"], what["version"])
            if isinstance(what, dict)
            else (what.artifact_id, "")
        )
        if of == artifact_id and version is not None:
            raise KeyboardInterrupt
        return real(store, *args)

    monkeypatch.setattr(CorpusStore, method, killed)


@pytest.mark.parametrize(
    "killed_at, then",
    [("set_ledger_entry", "light"), ("put_record", _other_embedder)],
    ids=["its record written, back to the first", "not written, on with the second"],
)
def test_they_go_when_a_killed_build_mixed_the_vectors_of_two_embedders(
    folder, monkeypatch, killed_at, then
):
    store = CorpusStore.memory()
    _build(folder, store)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        _killed_at(patch, killed_at, "apples.md")
        _build(folder, store, embedder=_other_embedder)
    (folder / "apples.md").write_bytes(NOT_UTF8)
    corpus = _build(folder, store, embedder=then)
    assert _artifacts(store) == {"bridges.md", "candles.md", "sub/dolphins.md"}
    assert len(ir.search(corpus, "candles", mode="dense", k=3)) == 3


def test_an_artifact_whose_records_a_killed_build_did_not_write_goes(
    folder, monkeypatch
):
    store = CorpusStore.memory()
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        _killed_at(patch, "put_record", "apples.md")
        _build(folder, store)
    assert "apples.md" in _artifacts(store)
    (folder / "apples.md").write_bytes(NOT_UTF8)
    _build(folder, store)
    assert "apples.md" not in _artifacts(store)


def test_what_a_killed_first_build_wrote_of_it_stays(folder, monkeypatch):
    store = CorpusStore.memory()
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        _killed_at(patch, "set_ledger_entry", "apples.md")
        _build(folder, store)
    (folder / "apples.md").write_bytes(NOT_UTF8)
    corpus = _build(folder, store)
    assert "apples.md" in _artifacts(store) and len(corpus) == 4


def _digits_hidden(text):
    return re.sub(r"\d", "#", text)


def test_they_stay_when_the_path_is_stored_redacted(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    for n in range(1, 6):
        (root / f"day{n}.md").write_text(f"day {n}", encoding="utf-8")
    source = ir.CorpusSource.from_files(root, name="notes")
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light", redact=_digits_hidden)
    (root / "day1.md").unlink()  # stored under the same path as the next, but gone
    (root / "day2.md").write_bytes(NOT_UTF8)
    ir.build(source, store=store, embedder="light", redact=_digits_hidden)
    assert _artifacts(store) == {"day2.md", "day3.md", "day4.md", "day5.md"}


def test_a_redactor_that_changes_every_string_does_not_stop_the_build(folder):
    # (it changes the names of the fields too)
    source = ir.CorpusSource.from_files(folder, name="notes")
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light", redact=str.upper)
    (folder / "apples.md").write_bytes(NOT_UTF8)
    corpus = ir.build(source, store=store, embedder="light", redact=str.upper)
    assert set(corpus.skipped) == {"apples.md"}
    assert {"bridges.md", "candles.md"} <= _artifacts(store)


def test_a_source_built_twice_reports_its_last_pass(folder):
    source = ir.CorpusSource.from_files(folder, name="notes")
    store = CorpusStore.memory()
    (folder / "apples.md").write_bytes(NOT_UTF8)
    assert ir.build(source, store=store, embedder="light").skipped
    (folder / "apples.md").write_text("apples again", encoding="utf-8")
    assert ir.build(source, store=store, embedder="light").skipped == {}


def test_they_go_when_the_corpus_reads_another_folder(isolated, folder):
    # The same name under another root is another file: nothing of the old one may pass
    # for what the new definition reads.
    from ir import cli

    other = isolated / "other"
    other.mkdir()
    for name in ("apples", "bridges", "candles"):
        (other / f"{name}.md").write_text(f"other {name}", encoding="utf-8")
    registry.register("notes", "files", embedder="light", root=str(folder))
    cli.build("notes")
    (other / "apples.md").write_bytes(NOT_UTF8)
    registry.register("notes", "files", embedder="light", root=str(other))
    cli.build("notes")
    assert _artifacts(CorpusStore.local("notes")) == {"bridges.md", "candles.md"}
    assert not registry.awaits_build("notes", registry.get("notes"))


def test_kept_from_an_earlier_definition_they_keep_the_corpus_closed(isolated, folder):
    # They hold what that definition kept (a field, say), which this one may not.
    from ir import cli

    apples = folder / "apples.md"
    apples.write_text("---\nclient: acme\n---\nall about apples", encoding="utf-8")
    options = dict(embedder="light", root=str(folder))
    registry.register("notes", "files", metadata_keys=["client"], **options)
    cli.build("notes")
    assert not registry.awaits_build("notes", registry.get("notes"))

    apples.write_bytes(NOT_UTF8)
    registry.register("notes", "files", **options)
    for _ in range(2):  # and it does not open by itself at the next build
        cli.build("notes")
        assert "apples.md" in _artifacts(CorpusStore.local("notes"))
        assert registry.awaits_build("notes", registry.get("notes"))

    apples.write_text("all about apples", encoding="utf-8")
    cli.build("notes")
    assert not registry.awaits_build("notes", registry.get("notes"))


def test_kept_from_another_redaction_they_keep_the_corpus_closed(isolated, folder):
    from ir import cli
    from ir.index import build_registered

    def earlier(text):
        return text

    earlier.redact_id = "secrets-earlier"
    registry.register("notes", "files", embedder="light", root=str(folder))
    build_registered("notes", redact=earlier)
    apples = (folder / "apples.md").read_bytes()
    (folder / "apples.md").write_bytes(NOT_UTF8)
    for _ in range(2):
        cli.build("notes")
        assert "apples.md" in _artifacts(CorpusStore.local("notes"))
        assert registry.awaits_build("notes", registry.get("notes"))
    (folder / "apples.md").write_bytes(apples)
    cli.build("notes")
    assert not registry.awaits_build("notes", registry.get("notes"))


def test_a_document_that_fails_is_reported_like_a_text_file(isolated, tmp_path):
    root = tmp_path / "papers"
    root.mkdir()
    for name in ("a.pdf", "b.pdf"):
        (root / name).write_bytes(b"%PDF")

    def extract(path):
        if path.name == "b.pdf":
            raise ValueError("password protected")
        return "text of a"

    source = ir.CorpusSource.from_documents(root, name="papers", extract=extract)
    corpus = ir.build(source, store=CorpusStore.memory(), embedder="light")
    assert corpus.skipped == {"b.pdf": "ValueError: password protected"}


def test_a_long_list_is_cut_and_counted():
    from ir.maintenance import MaintenanceResult

    skipped = {f"{i:03}.md": "OSError: x" for i in range(25)}
    text = str(MaintenanceResult("notes", True, "reindexed", skipped=skipped))
    assert "25 files skipped" in text and "000.md" in text
    assert "024.md" not in text and "15 more" in text


@pytest.mark.parametrize("command", [["maintain", "--all"], ["build", "notes"]])
def test_a_name_that_the_output_cannot_encode_is_reported(
    isolated, folder, monkeypatch, command
):
    import io

    from ir.__main__ import main

    (folder / "\u65e5\u672c.md").write_bytes(NOT_UTF8)
    registry.register("notes", "files", embedder="light", root=str(folder))
    written = io.BytesIO()
    out = io.TextIOWrapper(written, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "argv", ["ir", *command])
    assert not main()
    out.flush()
    assert b"1 file skipped" in written.getvalue()
    assert rb"\u65e5\u672c.md: UnicodeDecodeError" in written.getvalue()
