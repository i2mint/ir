"""``ir.build`` embeds and writes in batches, so a killed build is continued (#240)."""

import numpy as np
import pytest

import ir
from ir import index
from ir.store import CorpusStore

N = 40


class Embedder:
    """A tiny embedder that logs its calls and can fail after some texts."""

    def __init__(self, log=None, dim=4, fail_after=None):
        self.log = [] if log is None else log
        self.dim, self.fail_after, self.n = dim, fail_after, 0

    def __call__(self, texts, **_):
        if self.fail_after is not None and self.n + len(texts) > self.fail_after:
            raise KeyboardInterrupt  # what a killed run looks like from inside
        self.n += len(texts)
        self.log += [("embed", t) for t in texts]
        return np.ones((len(texts), self.dim), dtype=np.float32)


class Docs(dict):
    """A mapping that logs which document the build reads."""

    def __init__(self, docs, log):
        super().__init__(docs)
        self.log = log

    def items(self):
        for key, text in super().items():
            self.log.append(("read", key))
            yield key, text


@pytest.fixture(autouse=True)
def pinned_ids(monkeypatch):
    """Embedders are told apart by their dimension, as real ones are by their name."""
    monkeypatch.setattr(index, "make_embedder", lambda e: (e, f"test-{e.dim}"))


def _build(docs, store, embedder, **kwargs):
    source = ir.CorpusSource.from_mapping(docs, name="t", strategy=ir.WholeText())
    return ir.build(source, store=store, embedder=embedder, batch_size=2, **kwargs)


def _docs(n=N):
    return {f"d{i:02}": f"document number {i}" for i in range(n)}


def _embedded(embedder):
    return [text for _, text in embedder.log]


def test_what_was_read_is_embedded_before_the_rest_is_read():
    log = []
    _build(Docs(_docs(), log), CorpusStore.memory(), Embedder(log))
    waiting = most = 0
    for event, _ in log:
        waiting += 1 if event == "read" else -1
        most = max(most, waiting)
    assert waiting == 0 and most <= 2 * index._BATCHES_PER_WRITE < N


def test_a_killed_first_build_is_continued_not_started_again():
    store, docs = CorpusStore.memory(), _docs()
    killed = Embedder(fail_after=20)
    with pytest.raises(KeyboardInterrupt):
        _build(docs, store, killed)
    done = {e["artifact_id"] for _k, e in store.ledger_items()}
    assert 0 < len(done) < N and len(list(store.record_ids())) == len(done)
    assert store.get_config()["embedder_id"] == "test-4"  # it reopens with its model

    second = Embedder()
    corpus = _build(docs, store, second)
    assert len(corpus) == N
    assert set(_embedded(second)) == {docs[i] for i in docs if i not in done}


def test_the_result_is_the_same_as_in_one_go(monkeypatch):
    def stored(corpus):
        store = corpus.store
        ledger = {e["artifact_id"]: e for _k, e in store.ledger_items()}
        return {rid: store.meta[rid] for rid in store.record_ids()}, ledger

    batched = stored(_build(_docs(), CorpusStore.memory(), Embedder()))
    monkeypatch.setattr(index, "_BATCHES_PER_WRITE", 10**6)
    assert batched == stored(_build(_docs(), CorpusStore.memory(), Embedder()))


def test_a_killed_change_of_embedder_leaves_the_old_index_whole():
    store, docs = CorpusStore.memory(), _docs()
    _build(docs, store, Embedder(dim=4))
    with pytest.raises(KeyboardInterrupt):
        _build(docs, store, Embedder(dim=8, fail_after=20))
    assert store.get_config()["embedder_id"] == "test-4"
    assert store.matrix()[1].shape == (N, 4)  # no vector of the new size among them
    assert _build(docs, store, Embedder(dim=8)).store.matrix()[1].shape == (N, 8)


def test_edits_and_removals_across_batches():
    store, docs = CorpusStore.memory(), _docs()
    _build(docs, store, Embedder())
    docs = {k: v for k, v in docs.items() if k != "d00"}
    docs |= {k: v + " edited" for k, v in docs.items() if k >= "d10"}
    second = Embedder()
    _build(docs, store, second)
    assert {store.meta[r]["text"] for r in store.record_ids()} == set(docs.values())
    assert len(_embedded(second)) == N - 10


class Stops(dict):
    """A mapping whose reading raises after ``at`` documents."""

    def __init__(self, docs, at):
        super().__init__(docs)
        self.at = at

    def items(self):
        for i, item in enumerate(super().items()):
            if i == self.at:
                raise OSError("the source went away")
            yield item


def test_words_removed_by_a_stopped_build_leave_the_fts5_file(tmp_path, monkeypatch):
    from ir.lexical_fts5 import INDEX_FILENAME

    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    store = CorpusStore.local("t_stop")
    docs = _docs() | {"d00": "the word xylophone"}
    corpus = _build(docs, store, Embedder())
    assert ir.search(corpus, "xylophone", mode="lexical", lexical="fts5")

    def on_disk():  # the file and its journals
        files = tmp_path.rglob(INDEX_FILENAME + "*")
        return b"".join(f.read_bytes() for f in files)

    assert b"xylophone" in on_disk()
    docs = {k: f"edited {k}" for k in docs}  # enough to write before the stop
    with pytest.raises(OSError):
        _build(Stops(docs, 30), CorpusStore.local("t_stop"), Embedder())
    corpus = _build(docs, CorpusStore.local("t_stop"), Embedder())
    assert b"xylophone" not in on_disk()
    assert "unfinished" not in corpus.store.get_config()
    assert not ir.search(corpus, "xylophone", mode="lexical", lexical="fts5")


@pytest.mark.parametrize("off_by", [-1, 1])
def test_a_wrong_number_of_vectors_is_an_error_and_writes_nothing(monkeypatch, off_by):
    store = CorpusStore.memory()
    right = index._embed_batched

    def wrong(emb, texts, *args):
        return np.resize(right(emb, texts, *args), (len(texts) + off_by, 4))

    monkeypatch.setattr(index, "_embed_batched", wrong)
    with pytest.raises(ValueError, match="vectors for"):
        _build(_docs(), store, Embedder())
    assert not list(store.record_ids())


def test_a_stopped_change_of_normalizer_leaves_the_old_index_whole():
    def build(docs, normalize):
        source = ir.CorpusSource.from_mapping(
            docs, name="t", strategy=ir.Fields(["text"], normalize=normalize)
        )
        return ir.build(source, store=store, embedder=Embedder(), batch_size=2)

    store = CorpusStore.memory()
    docs = {k: {"text": f"Num\u00e9ro {k}"} for k in _docs()}
    build(docs, None)
    with pytest.raises(OSError):
        build(Stops(docs, 30), "ir.strategy:fold_text")
    assert all("Num\u00e9ro" in store.meta[r]["text"] for r in store.record_ids())
    assert "numero" in str(build(docs, "ir.strategy:fold_text").store.metas()[1])


def test_what_a_stopped_first_build_leaves_says_how_it_was_made():
    from types import SimpleNamespace

    from ir.find import live_redactor

    store = CorpusStore.memory()

    def custom(text):
        return text.replace("ACME", "[client]")

    put, n = store.put_record, []

    def dying(record):
        if len(n) == 3:
            raise KeyboardInterrupt
        n.append(record.id)
        put(record)

    store.put_record = dying
    with pytest.raises(KeyboardInterrupt):  # in its only write
        _build(_docs(5), store, Embedder(), redact=custom)
    config = store.get_config()
    assert config["embedder_id"] == "test-4" and config["redact"] == "custom"
    assert live_redactor(SimpleNamespace(store=store))("ACME") == ""


def test_words_of_a_document_pruned_by_a_stopped_build_leave_too(tmp_path, monkeypatch):
    from ir.lexical_fts5 import INDEX_FILENAME

    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    docs = _docs(4) | {"gone": "the word xylophone"}
    corpus = _build(docs, CorpusStore.local("t_prune"), Embedder())
    assert ir.search(corpus, "xylophone", mode="lexical", lexical="fts5")
    del docs["gone"]

    def dying(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:  # its records and its entry are gone
        patched.setattr(index, "apply_lexical_changes", dying)
        with pytest.raises(KeyboardInterrupt):
            _build(docs, CorpusStore.local("t_prune"), Embedder())
    _build(docs, CorpusStore.local("t_prune"), Embedder())
    left = b"".join(f.read_bytes() for f in tmp_path.rglob(INDEX_FILENAME + "*"))
    assert b"xylophone" not in left


@pytest.mark.parametrize(
    "first, second", [("custom", "default"), ("default", "custom")]
)
def test_a_stopped_rebuild_records_the_stricter_redaction(first, second):
    from ir.secret_scan import redact_secrets

    ways = {
        "default": redact_secrets,
        "custom": lambda text: text.replace("7", "seven"),
    }
    store = CorpusStore.memory()
    _build(_docs(), store, Embedder(), redact=ways[first])
    with pytest.raises(OSError):
        _build(Stops(_docs(), 30), store, Embedder(), redact=ways[second])
    assert store.get_config()["redact"] == "custom"


def test_a_change_of_redaction_is_marked_before_the_ledger_says_it():
    store = CorpusStore.memory()
    _build(_docs(), store, Embedder(), redact=None)
    with pytest.raises(OSError):  # nothing to redact, so only the ledger was touched
        _build(Stops(_docs(), 3), store, Embedder())
    assert store.get_config()["unfinished"]


def test_a_callable_normalizer_inside_a_wrapper_is_told_apart():
    def build(docs, normalize):
        fields = ir.Fields(["text"], normalize=normalize)
        strategy = ir.with_synopsis(fields, synthesize=lambda *a, **k: "")
        source = ir.CorpusSource.from_mapping(docs, name="t", strategy=strategy)
        return ir.build(source, store=store, embedder=Embedder(), batch_size=2)

    store = CorpusStore.memory()
    docs = {k: {"text": f"Word {k}"} for k in _docs()}
    build(docs, str.upper)
    with pytest.raises(OSError):
        build(Stops(docs, 30), str.lower)
    assert all("WORD" in store.meta[r]["text"] for r in store.record_ids())
