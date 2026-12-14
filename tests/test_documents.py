"""``CorpusSource.from_documents``: a folder of PDF and Office files as a corpus (#236).

The documents are synthetic: a hand-built PDF and a DOCX written by ``python-docx``.
"""

import importlib
import os

import pytest

import ir
from ir.documents import DocumentExtractionError, DocumentTexts
from ir.store import CorpusStore


def _pdf(text: str) -> bytes:
    """A one-page PDF whose page shows ``text`` (a minimal, valid file)."""
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1,
        xref,
    )
    return out


@pytest.fixture
def world(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    return tmp_path


def _folder(tmp_path):
    root = tmp_path / "library"
    (root / "papers").mkdir(parents=True)
    (root / "private").mkdir()
    (root / "papers" / "a.pdf").write_bytes(b"%PDF fake")
    (root / "papers" / "b.docx").write_bytes(b"PK fake")
    (root / "private" / "secret.pdf").write_bytes(b"%PDF secret")
    (root / "notes.txt").write_text("not a document extension")
    return root


class Recorder:
    """An ``extract`` that records which files it was asked to read."""

    def __init__(self, fail=()):
        self.seen, self.fail = [], set(fail)

    def __call__(self, path):
        self.seen.append(path.name)
        if path.name in self.fail:
            raise ValueError("password protected")
        return f"text of {path.name}"


def test_only_document_extensions_are_listed_and_hidden_folders_skipped(world):
    root = _folder(world)
    (root / ".hidden").mkdir()
    (root / ".hidden" / "h.pdf").write_bytes(b"x")
    docs = DocumentTexts(root, extract=Recorder(), cache=False)
    assert sorted(docs) == ["papers/a.pdf", "papers/b.docx", "private/secret.pdf"]


def test_an_excluded_folder_is_never_opened(world):
    root = _folder(world)
    extractor = Recorder()
    docs = DocumentTexts(
        root, extract=extractor, cache=False, exclude=lambda rel: rel == "private/"
    )
    assert dict(docs.items()) == {
        "papers/a.pdf": "text of a.pdf",
        "papers/b.docx": "text of b.docx",
    }
    assert "secret.pdf" not in extractor.seen
    with pytest.raises(KeyError):  # by key too, not only by walking
        docs["private/secret.pdf"]


def test_a_second_run_extracts_nothing_and_a_changed_file_is_redone(world):
    root = _folder(world)
    first = DocumentTexts(root, extract=Recorder(), cache=world / "cache-a")
    assert len(dict(first.items())) == 3 and first.extracted == 3
    second = DocumentTexts(root, extract=Recorder(), cache=world / "cache-a")
    assert len(dict(second.items())) == 3 and second.extracted == 0
    (root / "papers" / "a.pdf").write_bytes(b"%PDF a longer, changed file")
    third = DocumentTexts(root, extract=Recorder(), cache=world / "cache-a")
    assert len(dict(third.items())) == 3 and third.extracted == 1


def test_the_default_cache_lives_outside_the_indexed_folder(world):
    root = _folder(world)
    docs = DocumentTexts(root, extract=Recorder())
    dict(docs.items())
    assert not any(p.suffix == ".json" for p in root.rglob("*"))
    assert list((world / "cache" / "documents").rglob("*.json"))


def test_a_file_that_cannot_be_read_is_reported_not_fatal(world):
    root = _folder(world)
    docs = DocumentTexts(root, extract=Recorder(fail={"b.docx"}), cache=False)
    assert sorted(dict(docs.items())) == ["papers/a.pdf", "private/secret.pdf"]
    assert "password protected" in docs.failures["papers/b.docx"]


def test_a_document_without_text_is_reported_and_remembered(world):
    root = _folder(world)
    calls = []

    def scanned_one(path):
        calls.append(path.name)
        return "  \n" if path.name == "a.pdf" else f"text of {path.name}"

    cache = world / "c"
    docs = DocumentTexts(root, extract=scanned_one, cache=cache)
    assert sorted(dict(docs.items())) == ["papers/b.docx", "private/secret.pdf"]
    assert "no text" in docs.failures["papers/a.pdf"]
    list(DocumentTexts(root, extract=scanned_one, cache=cache).items())
    assert calls.count("a.pdf") == 1  # the empty result was cached too


def test_every_document_failing_stops_the_build_instead_of_pruning_an_index(world):
    root = _folder(world)
    docs = DocumentTexts(root, extract=lambda p: "  ", cache=False)
    with pytest.raises(DocumentExtractionError, match="none of the 3 documents"):
        list(docs.items())


def test_a_missing_converter_is_not_a_per_file_failure(world):
    root = _folder(world)

    def missing(path):
        raise ImportError("needs contaix")

    with pytest.raises(ImportError):
        list(DocumentTexts(root, extract=missing, cache=False).items())


def test_a_file_that_fails_keeps_its_earlier_index_records(world):
    root = _folder(world)
    source = ir.CorpusSource.from_documents(root, name="t_held", extract=Recorder())
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light")
    before = {e["artifact_id"] for _k, e in store.ledger_items()}
    assert "papers/b.docx" in before
    flaky = ir.CorpusSource.from_documents(
        root, name="t_held", extract=Recorder(fail={"b.docx"}), cache=False
    )
    ir.build(flaky, store=store, embedder="light")
    assert {e["artifact_id"] for _k, e in store.ledger_items()} == before
    assert "papers/b.docx" in flaky.scope.failures
    (root / "papers" / "b.docx").unlink()  # gone from the folder: now it is pruned
    ir.build(flaky, store=store, embedder="light")
    assert "papers/b.docx" not in {e["artifact_id"] for _k, e in store.ledger_items()}


def test_exclude_sees_folders_with_a_trailing_slash(world):
    root = _folder(world)
    seen = []
    docs = DocumentTexts(
        root, extract=Recorder(), cache=False, exclude=lambda r: seen.append(r) or False
    )
    list(docs)
    assert "papers/" in seen and "private/" in seen and "papers/a.pdf" in seen


def test_a_corrupt_cache_entry_is_a_miss_not_a_failure(world):
    root = _folder(world)
    cache = world / "c2"
    list(DocumentTexts(root, extract=Recorder(), cache=cache).items())
    for entry in cache.glob("*.json"):
        entry.write_text("{not json")
    again = DocumentTexts(root, extract=Recorder(), cache=cache)
    assert len(dict(again.items())) == 3 and again.failures == {}


def test_membership_does_not_extract_and_symlinks_are_not_followed(world):
    root = _folder(world)
    outside = world / "outside.pdf"
    outside.write_bytes(b"%PDF outside")
    (root / "link.pdf").symlink_to(outside)
    (root / "linkdir").symlink_to(world, target_is_directory=True)
    extractor = Recorder()
    docs = DocumentTexts(root, extract=extractor, cache=False)
    assert "papers/a.pdf" in docs and "nope.pdf" not in docs and extractor.seen == []
    assert "link.pdf" not in docs and "linkdir/outside.pdf" not in docs
    assert "link.pdf" not in list(docs)


def test_failures_are_reset_by_each_pass(world):
    root = _folder(world)
    state = {"fail": True}

    def sometimes(path):
        if state["fail"] and path.name == "a.pdf":
            raise OSError("resource busy")
        return "text"

    docs = DocumentTexts(root, extract=sometimes, cache=False)
    list(docs.items())
    assert docs.failures
    state["fail"] = False
    list(docs.items())
    assert docs.failures == {}


def test_an_error_in_the_progress_callback_does_not_stop_the_build(world):
    root = _folder(world)

    def boom(*args):
        raise RuntimeError("ui closed")

    docs = DocumentTexts(root, extract=Recorder(), cache=False, on_progress=boom)
    with pytest.warns(UserWarning, match="ignored"):
        assert len(dict(docs.items())) == 3


def test_progress_is_reported_per_file(world):
    root = _folder(world)
    seen = []
    docs = DocumentTexts(
        root, extract=Recorder(), cache=False, on_progress=lambda *a: seen.append(a)
    )
    list(docs.items())
    assert [s[:2] for s in seen] == [(1, 3), (2, 3), (3, 3)]


def test_from_documents_builds_a_searchable_corpus_and_rebuilds_without_extracting(
    world,
):
    root = _folder(world)
    extractor = Recorder()
    source = ir.CorpusSource.from_documents(
        root, name="t_docs", extract=extractor, exclude=lambda rel: rel == "private/"
    )
    corpus = ir.build(source, store=CorpusStore.memory(), embedder="light")
    hit = ir.search(corpus, "b.docx", mode="lexical", k=2)[0]
    assert hit.artifact_id == "papers/b.docx"
    assert hit.metadata["filename"] == "b.docx"
    seen = len(extractor.seen)
    ir.build(source, store=CorpusStore.memory(), embedder="light")
    assert len(extractor.seen) == seen  # the second build re-extracted nothing


def _need_in_ci(module):
    """``importorskip`` locally; in CI (which installs the ``documents`` extra) a missing
    library is a failure, so the real-document path cannot silently stop being tested."""
    if os.environ.get("CI"):
        return importlib.import_module(module)
    return pytest.importorskip(module)


def test_real_pdf_and_docx_are_found_by_a_phrase_from_each(world):
    need = _need_in_ci
    need("contaix")
    docx = need("docx")
    need("mammoth")
    need("pypdf")
    root = world / "real"
    root.mkdir()
    (root / "report.pdf").write_bytes(_pdf("quasar turbine calibration"))
    document = docx.Document()
    document.add_paragraph("lighthouse maintenance schedule")
    document.save(root / "memo.docx")
    source = ir.CorpusSource.from_documents(root, name="t_real")
    corpus = ir.build(source, store=CorpusStore.memory(), embedder="light")
    assert (
        ir.search(corpus, "quasar", mode="lexical", k=1)[0].artifact_id == "report.pdf"
    )
    assert (
        ir.search(corpus, "lighthouse", mode="lexical", k=1)[0].artifact_id
        == "memo.docx"
    )
    assert source.scope.failures == {}


def test_an_unreadable_or_missing_root_stops_the_build_instead_of_emptying_the_index(
    world,
):
    root = _folder(world)
    source = ir.CorpusSource.from_documents(root, name="t_gone", extract=Recorder())
    store = CorpusStore.memory()
    ir.build(source, store=store, embedder="light")
    before = sorted(e["artifact_id"] for _k, e in store.ledger_items())
    moved = root.rename(world / "moved")
    with pytest.raises(DocumentExtractionError, match="not a folder"):
        ir.build(source, store=store, embedder="light")
    assert sorted(e["artifact_id"] for _k, e in store.ledger_items()) == before
    moved.rename(root)


def test_all_files_failing_leaves_an_existing_index_untouched(world):
    root = _folder(world)
    store = CorpusStore.memory()
    ir.build(
        ir.CorpusSource.from_documents(root, name="t_all", extract=Recorder()),
        store=store,
        embedder="light",
    )
    before = sorted(e["artifact_id"] for _k, e in store.ledger_items())
    broken = ir.CorpusSource.from_documents(
        root,
        name="t_all",
        extract=Recorder(fail={"a.pdf", "b.docx", "secret.pdf"}),
        cache=False,
    )
    with pytest.raises(DocumentExtractionError):
        ir.build(broken, store=store, embedder="light")
    assert sorted(e["artifact_id"] for _k, e in store.ledger_items()) == before


def test_only_one_spelling_of_a_path_names_a_document(world):
    docs = DocumentTexts(_folder(world), extract=Recorder(), cache=False)
    for alias in (
        "./papers/a.pdf",
        "papers//a.pdf",
        "papers\\a.pdf",
        "../library/papers/a.pdf",
    ):
        assert alias not in docs


def test_a_known_suffix_without_its_library_is_a_missing_converter(world, monkeypatch):
    from ir import documents

    monkeypatch.setattr(documents, "_in_process_converters", lambda: {})
    with pytest.raises(ImportError, match="ir\\[documents\\]"):
        documents.default_extract(world / "x.pdf")


def test_a_folder_that_cannot_be_listed_stops_the_build(world):
    root = _folder(world)
    locked = root / "papers"
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):  # running as root: permissions do not bind
            pytest.skip("permissions are not enforced for this user")
        with pytest.raises(DocumentExtractionError, match="cannot read"):
            list(DocumentTexts(root, extract=Recorder(), cache=False))
    finally:
        locked.chmod(0o755)
