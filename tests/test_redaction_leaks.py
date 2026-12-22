"""Credentials that used to pass index-time redaction (issue #230): one test per case.

Every secret is assembled at run time, so a literal never trips secret scanning.
"""

import base64
import random
import time

import pytest

import ir
from ir.audit import audit_corpus
from ir.secret_scan import redact_secrets, secret_kinds

GH = "ghp_" + "Ab3" * 13  # 39 chars after the prefix


def _pem_body(lines=24, seed=3):
    rnd = random.Random(seed)
    raw = bytes(rnd.randrange(256) for _ in range(48 * lines))
    b64 = base64.b64encode(raw).decode()
    return [b64[i : i + 64] for i in range(0, len(b64), 64)]


def _pem(header=True):
    body = "\n".join(_pem_body())
    if not header:
        return body
    return f"-----BEGIN RSA PRIVATE KEY-----\n{body}\n-----END RSA PRIVATE KEY-----"


@pytest.fixture
def world(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    return tmp_path


def _build(name, records, **kwargs):
    ir.registry.register(name, "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name=name, fetcher=lambda: records, metadata_keys=kwargs.pop("keys", [])
    )
    return ir.build(source, embedder="light", **kwargs)


def _stored_text(corpus):
    _ids, metas = corpus.store.metas()
    return "\n".join(m.get("text", "") for m in metas)


def test_long_pem_key_is_redacted_whole_not_chunk_by_chunk(world):
    body = _pem_body()
    corpus = _build("t_pem", [{"id": "k", "text": "notes\n" + _pem()}])
    stored = _stored_text(corpus)
    assert all(line not in stored for line in body)
    assert stored.count("[redacted private-key]") == 1
    assert "pem-body" not in stored  # redacted whole, not chunk by chunk


def test_token_cut_at_a_chunk_edge_is_redacted(world):
    filler = "word " * 600
    for pad in range(1000, 1300):  # the chunk edge lies in here, whatever the strategy
        text = filler[:pad] + f" {GH} " + filler
        stored = _stored_text(_build("t_edge", [{"id": "e", "text": text}]))
        assert GH[:10] not in stored and GH[-10:] not in stored, pad


def test_headerless_pem_body_is_redacted():
    body = "\n".join(_pem_body(6))
    assert "private" not in redact_secrets("x\n" + body + "\ny").lower()
    assert "pem-body" in secret_kinds(body)


def test_quoted_pem_body_is_redacted():
    body = "\n".join("> " + line for line in _pem_body(6))
    assert "pem-body" in secret_kinds(body)


def test_hex_hash_lines_are_not_a_key():
    hashes = "\n".join(("ab12" * 16) for _ in range(5))
    assert secret_kinds(hashes) == []


def test_private_key_scan_is_linear():
    header = "-----BEGIN RSA PRIVATE KEY-----\n"
    times = []
    for n in (4000, 16000):
        text = header + "Proc-Type: 4,ENCRYPTED" + " " * n + "\nA: " + " " * n
        t0 = time.perf_counter()
        redact_secrets(text)
        times.append(time.perf_counter() - t0)
    assert times[1] < 2.0, times  # 16 KB took about 8 s when it was quadratic


def test_pgp_private_block_is_redacted():
    body = "\n".join(_pem_body(4))
    text = f"-----BEGIN PGP PRIVATE KEY BLOCK-----\n\n{body}\n-----END PGP PRIVATE KEY BLOCK-----"
    assert redact_secrets(text) == "[redacted private-key]"


@pytest.mark.parametrize(
    "kind, secret",
    [
        ("github-token", "my_" + GH),
        ("npm-token", "npm_" + "aB3" * 12),
        ("gitlab-token", "glpat-" + "x1" * 12),
        ("jwt", "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12),
        ("age-secret-key", "AGE-SECRET-KEY-1" + "Q" * 58),
        ("elevenlabs-key", "sk_" + "0a" * 24),
        (
            "slack-webhook",
            "https://hooks.slack.com/services/T"
            + "0" * 8
            + "/B"
            + "1" * 8
            + "/"
            + "x" * 24,
        ),
    ],
)
def test_more_token_formats(kind, secret):
    assert kind in secret_kinds(f"see {secret} here")


def test_url_credentials_keep_the_host():
    out = redact_secrets("clone https://bob:" + "hunter" + "2@example.org/repo.git")
    assert out == "clone https://[redacted url-credentials]@example.org/repo.git"
    assert secret_kinds("https://example.org:8080/path") == []


def test_unredacted_records_are_redone_by_the_next_build(world):
    key = "AKIA" + "Q" * 16
    records = [{"id": "n", "text": f"deploy with {key} today"}]
    assert key in _stored_text(_build("t_redo", records, redact=None))
    assert key not in _stored_text(
        _build("t_redo", records)
    )  # same text, new redaction


def test_fts5_file_holds_no_old_secret_after_a_redacting_rebuild(world):
    key = "AKIA" + "Q" * 16
    records = [{"id": "n", "text": f"deploy with {key} today {'filler ' * 20}"}]
    corpus = _build("t_fts", records, redact=None)
    ir.search(corpus, "deploy", mode="lexical", lexical="fts5")  # writes the file
    path = corpus.store.index_dir / "lexical_fts5.sqlite"
    assert path.exists() and key.encode() in path.read_bytes()
    _build("t_fts", records)  # default redaction rewrites the record
    assert not path.exists() or key.encode() not in path.read_bytes()
    again = _build("t_fts", records)  # nothing changed: the next search starts afresh
    ir.search(again, "deploy", mode="lexical", lexical="fts5")
    assert key.encode() not in path.read_bytes()


def test_find_description_read_from_disk_is_redacted(tmp_path):
    from types import SimpleNamespace

    from ir.find import to_find_hit

    md = tmp_path / "SKILL.md"
    md.write_text(f"---\ndescription: use {GH} to deploy\n---\nbody\n")
    d = SimpleNamespace(
        artifact_id="s",
        name="s",
        source="skills",
        metadata={"path": str(md)},
        summary="",
        score=1.0,
    )
    hit = to_find_hit(d, kinds={})
    assert GH not in hit.description


def test_grep_metadata_is_redacted(tmp_path):
    from ir.grep import grep_hits

    (tmp_path / "a.md").write_text("needle here\n")
    hits = grep_hits(
        "needle",
        paths=None,
        roots=[tmp_path],
        metadata_of=lambda f: {"owner": f"holder of {GH}"},
    )
    assert hits and GH not in str(hits[0].metadata)


def test_audit_counts_ids_that_redact_alike_apart(world):
    records = [{"id": f"{GH[:-1]}{c}", "text": "text"} for c in "XY"]
    _build("t_dup", records)
    kinds = {"X": ["aws-access-key"], "Y": ["jwt"]}
    report = audit_corpus(
        "t_dup",
        scan=lambda t: next((k for c, k in kinds.items() if GH[:-1] + c in t), []),
    )
    # each id keeps its own line and kinds: the second does not overwrite the first
    label = "[redacted github-token]"
    assert report.secrets == {label: ["aws-access-key"], f"{label} (2)": ["jwt"]}


def test_scans_are_linear_on_adversarial_runs():
    for text in ("eyJ-" * 16000, ("Ab3" * 20 + "\r\n") * 1000):
        t0 = time.perf_counter()
        redact_secrets(text)
        assert time.perf_counter() - t0 < 2.0


def test_crlf_pem_body_is_redacted():
    body = "\r\n".join(_pem_body(6)) + "\r\n"
    assert redact_secrets(body).strip() == "[redacted pem-body]"


def test_identifiers_that_start_like_a_token_are_left_alone():
    for name in (
        "load_hf_AutoModelForSequenceClassificationPipeline",
        "cfg.npm_PackageConfigurationResolverForWorkspacesA",
    ):
        assert redact_secrets(name) == name


def test_drop_index_scrubs_in_place_when_the_file_cannot_be_deleted(
    tmp_path, monkeypatch
):
    """Windows refuses to delete a file another connection holds open."""
    from pathlib import Path

    from ir.lexical_fts5 import INDEX_FILENAME, _connect, drop_index, sync

    secret = "supersecretword" + "x" * 30
    db = _connect(str(tmp_path / INDEX_FILENAME))
    sync(db, ["a"], [{"text": f"alpha {secret}"}])

    def refuse(self, missing_ok=False):
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    drop_index(tmp_path)
    db.close()
    assert secret.encode() not in (tmp_path / INDEX_FILENAME).read_bytes()


def test_header_loop_is_linear_on_crlf_headers():
    head = "-----BEGIN RSA PRIVATE KEY-----"
    for eol in ("\r\n", "\\r\\n", "\n"):
        t0 = time.perf_counter()
        redact_secrets(head + eol + ("A: x" + eol) * 40)
        assert time.perf_counter() - t0 < 2.0, repr(eol)


def test_huggingface_token_of_letters_only_is_redacted():
    token = "hf_" + "aBcDeFgHiJ" * 3 + "kLmN"  # 34 letters, no digit
    assert secret_kinds(token) == ["huggingface-token"]


def test_a_secret_longer_than_a_chunk_overlap_in_an_old_index_is_redone(world):
    secret = "Zq7" * 100  # 300 characters: no chunk holds all of it
    records = [{"id": "s", "text": "word " * 250 + secret + " tail " * 250}]
    assert secret[:50] in _stored_text(_build("t_split", records, redact=None))

    def redact_long(text):
        return text.replace(secret, "[x]")

    rebuilt = _build("t_split", records, redact=redact_long)
    stored = _stored_text(rebuilt)
    assert secret[:50] not in stored and secret[-50:] not in stored


def test_private_key_scan_is_linear_on_whitespace_after_the_header():
    head = "-----BEGIN RSA PRIVATE KEY-----"
    for tail in (" ", "\n", "\r\n", "\\n"):
        t0 = time.perf_counter()
        redact_secrets(head + tail * 16000)
        assert time.perf_counter() - t0 < 2.0, repr(tail)


def test_fts5_file_is_scrubbed_when_the_leaking_file_was_edited_too(world):
    key = "AKIA" + "Q" * 16
    first = [{"id": "n", "text": f"deploy with {key} today {'filler ' * 20}"}]
    corpus = _build("t_edit", first, redact=None)
    ir.search(corpus, "deploy", mode="lexical", lexical="fts5")
    path = corpus.store.index_dir / "lexical_fts5.sqlite"
    assert key.lower().encode() in path.read_bytes()
    edited = [{"id": "n", "text": f"deploy again with {key} today {'filler ' * 20}"}]
    again = _build("t_edit", edited)  # edited and redacted in one build
    ir.search(again, "deploy", mode="lexical", lexical="fts5")
    assert key.lower().encode() not in path.read_bytes()


def _fts_words(corpus):
    return (corpus.store.index_dir / "lexical_fts5.sqlite").read_bytes()


@pytest.mark.parametrize("how", ["pruned", "edited"])
def test_the_fts5_file_forgets_a_document_as_soon_as_the_build_does(world, how):
    word = "zq7" + "hunterpassword"  # no known pattern: only the owner knows
    keep = {"id": "keep", "text": "deploy with care"}
    corpus = _build("t_prune", [keep, {"id": "n", "text": f"deploy with {word}"}])
    ir.search(corpus, "deploy", mode="lexical", lexical="fts5")  # writes the file
    assert word.encode() in _fts_words(corpus)
    after = [keep] + ([{"id": "n", "text": "deploy"}] if how == "edited" else [])
    rebuilt = _build("t_prune", after)  # no search in between
    assert word[3:].encode() not in _fts_words(rebuilt)
    hits = ir.search(rebuilt, "deploy", mode="lexical", lexical="fts5")
    assert {h.artifact_id for h in hits} == {r["id"] for r in after}


def test_an_fts5_sync_leaves_no_word_of_a_deleted_record(tmp_path):
    from ir.lexical_fts5 import INDEX_FILENAME, _connect, sync

    word = "zq7" + "hunterpassword"
    db = _connect(str(tmp_path / INDEX_FILENAME))
    sync(db, ["a", "b"], [{"text": f"alpha {word}"}, {"text": "beta"}])
    sync(db, ["b"], [{"text": "beta"}])
    db.close()
    assert word[3:].encode() not in (tmp_path / INDEX_FILENAME).read_bytes()


def test_an_untouched_build_leaves_the_fts5_file_alone(world):
    records = [{"id": "n", "text": "deploy with care"}]
    corpus = _build("t_same", records)
    ir.search(corpus, "deploy", mode="lexical", lexical="fts5")
    before = _fts_words(corpus)
    assert _fts_words(_build("t_same", records)) == before


def test_an_unreadable_fts5_file_is_dropped_not_kept(tmp_path):
    from ir.lexical_fts5 import INDEX_FILENAME, apply_changes

    (tmp_path / INDEX_FILENAME).write_bytes(b"not a database, holds a password" * 50)
    apply_changes(tmp_path, {"a"}, text_of={}.__getitem__)
    assert not (tmp_path / INDEX_FILENAME).exists()


def test_a_locked_fts5_file_is_left_to_the_next_search(tmp_path, monkeypatch):
    import sqlite3

    from ir import lexical_fts5 as fts

    db = fts._connect(str(tmp_path / fts.INDEX_FILENAME))
    fts.sync(db, ["a"], [{"text": "alpha"}])
    connect = sqlite3.connect
    monkeypatch.setattr(
        sqlite3, "connect", lambda *a, **kw: connect(*a, **{**kw, "timeout": 0.05})
    )
    db.execute("BEGIN IMMEDIATE")  # another process is writing
    fts.apply_changes(tmp_path, {"a"}, text_of={}.__getitem__)
    db.execute("COMMIT")
    assert (tmp_path / fts.INDEX_FILENAME).exists()
    assert db.execute("SELECT count(*) FROM rec").fetchone() == (1,)


@pytest.mark.parametrize("change", ["metadata", "text"])
def test_a_corpus_opened_before_a_build_keeps_finding_what_is_still_there(
    world, change
):
    def records(n):
        text = f" version {n}" if change == "text" else ""
        return [
            {"id": f"d{i}", "text": f"deploy with care{text}", "owner": f"o{n}"}
            for i in range(6)
        ]

    def found(corpus):
        hits = ir.search(corpus, "deploy", mode="lexical", lexical="fts5")
        return {h.artifact_id for h in hits}

    _build("t_held", records(1), keys=["owner"])
    held = ir.open_corpus("t_held")
    ir.search(held, "deploy", mode="dense")  # it holds its records from here on
    everything = {f"d{i}" for i in range(6)}
    assert found(held) == everything  # its index connection is open from here on
    rebuilt = _build("t_held", records(2), keys=["owner"])
    assert found(held) == everything
    assert found(rebuilt) == everything


@pytest.mark.parametrize(
    "redact, shown",
    [
        (redact_secrets, "use [redacted github-token] to deploy"),
        (None, f"use {GH} to deploy"),
        (lambda text: text.replace("Acme", "[client]"), "for [client]"),
    ],
    ids=["default", "none", "custom"],
)
def test_find_shows_a_file_description_as_the_build_redacted_it(world, redact, shown):
    from ir.find import find, find_by_id
    from ir.scopes import Scope

    md = world / "SKILL.md"
    md.write_text(f"---\ndescription: use {GH} to deploy\n---\nbody\n")
    corpus = _build(
        "t_desc",
        [{"id": "s", "text": "for Acme", "path": str(md)}],
        keys=["path"],
        redact=redact,
    )
    reopened = ir.open_corpus("t_desc")
    for c in (corpus, reopened):
        (hit,) = find_by_id("s", {"t_desc": c}, kinds={})
        assert hit.description == shown
    # ... and through the facade, where the hit comes from the search
    result = find(
        "client" if shown == "for [client]" else "Acme",
        scopes={"notes": Scope("notes", ("t_desc",))},
        scope="notes",
        log=None,
        lookup=None,
        mode="lexical",
    )
    assert [h.description for h in result.hits] == [shown]


def test_an_index_redacted_earlier_is_not_shown_unredacted(world):
    from ir.find import live_redactor

    records = [{"id": "s", "text": f"deploy with {GH}"}]
    _build("t_mix", records)
    corpus = _build("t_mix", records, redact=None)  # unchanged: stays redacted
    assert GH not in _stored_text(corpus)
    assert GH not in live_redactor(corpus)(f"use {GH}")


# ----- a new redaction id repairs in both directions (issue #238) ----- #


def _greedy(text):
    """An older default redaction that took too much: every ``sk-`` slug."""
    import re

    return re.sub(r"sk-[a-z0-9-]{8,}", "[redacted api-key-sk]", text)


_greedy.redact_id = "secrets-0"


def _counting(monkeypatch):
    """The texts embedded from now on (the build's embedder still runs)."""
    from ir import index

    texts, embed = [], index._embed

    def spy(emb, batch, input_type):
        texts.extend(batch)
        return embed(emb, batch, input_type)

    monkeypatch.setattr(index, "_embed", spy)
    return texts


SLUG = "sk-" + "learn-pipeline-guide"


def test_a_rebuild_restores_what_an_older_redaction_took_too_much_of(
    world, monkeypatch
):
    records = [
        {"id": "over", "text": f"see {SLUG} for more", "owner": SLUG},
        {"id": "plain", "text": "nothing here"},
        {"id": "real", "text": f"deploy with {GH} today"},
    ]
    corpus = _build(
        "t_over",
        records,
        keys=["owner"],
        redact=lambda t: _greedy(redact_secrets(t)),
    )
    # as the default redaction of an earlier version would have recorded it
    for key, entry in list(corpus.store.ledger_items()):
        corpus.store.set_ledger_entry(key, {**entry, "redact_id": "secrets-0"})
    assert SLUG not in _stored_text(corpus)

    embedded = _counting(monkeypatch)
    rebuilt = _build("t_over", records, keys=["owner"])
    stored = _stored_text(rebuilt)
    assert f"see {SLUG} for more" in stored and GH not in stored
    ids = {e["artifact_id"]: e["redact_id"] for _k, e in rebuilt.store.ledger_items()}
    assert set(ids.values()) == {redact_secrets.redact_id}
    # only the artifact that differs is embedded again
    assert embedded and all(SLUG in text for text in embedded)

    embedded.clear()
    _build("t_over", records, keys=["owner"])
    assert embedded == []  # looked at once


def test_over_redacted_metadata_alone_is_repaired(world):
    records = [{"id": "m", "text": "plain", "owner": SLUG}]
    _build("t_meta", records, keys=["owner"], redact=_greedy)
    _ids, metas = _build("t_meta", records, keys=["owner"]).store.metas()
    assert metas[0]["metadata"]["owner"] == SLUG


def test_a_custom_redaction_is_undone_by_the_default_one(world):
    def initials(text):  # leaves no mark
        return text.replace("Ada Lovelace", "A.L.")

    records = [{"id": "c", "text": "written by Ada Lovelace"}]
    assert "A.L." in _stored_text(_build("t_custom", records, redact=initials))
    assert "Ada Lovelace" in _stored_text(_build("t_custom", records))


def test_a_new_redaction_id_does_not_synthesize_again_where_nothing_is_redacted(world):
    calls = []

    def synthesize(artifact):
        calls.append(artifact.id)
        return "a synopsis"

    texts = {"clean": "nothing to hide", "keyed": f"deploy with {GH}"}

    def build(redact):
        strategy = ir.with_synopsis(
            ir.WholeText(), synthesize=synthesize, synthesizer_id="test"
        )
        source = ir.CorpusSource.from_mapping(texts, name="t_syn", strategy=strategy)
        return ir.build(source, embedder="light", redact=redact)

    build(_greedy)
    calls.clear()
    build(redact_secrets)
    assert calls == ["keyed"]


def test_a_repair_killed_half_way_is_done_again(world, monkeypatch):
    from ir.store import CorpusStore

    words = " ".join(f"word{i}" for i in range(900))
    records = [{"id": "d", "text": f"{SLUG} {words} {SLUG}"}]

    def swallow(text):  # takes the slug and most of the text with it
        return text if SLUG not in text else "see [redacted api-key-sk] end"

    swallow.redact_id = "secrets-0"
    _build("t_kill", records, redact=swallow)

    put, n = CorpusStore.put_record, []

    def dying(self, record):
        if len(n) == 2:
            raise KeyboardInterrupt
        n.append(record.id)
        put(self, record)

    monkeypatch.setattr(CorpusStore, "put_record", dying)
    with pytest.raises(KeyboardInterrupt):
        _build("t_kill", records)
    monkeypatch.setattr(CorpusStore, "put_record", put)
    repaired = _build("t_kill", records)
    fresh = _build("t_fresh", records)
    assert set(repaired.store.record_ids()) == set(fresh.store.record_ids())
    assert set(_stored_text(repaired).split()) >= set(words.split())
    # ... and no record is left behind when the document goes
    assert len(_build("t_kill", [{"id": "other", "text": "x"}])) == 1


@pytest.mark.parametrize("then", ["same", "removed", "shortened", "reverted"])
def test_a_build_stopped_at_any_write_leaves_nothing_wrong_behind(world, then):
    from ir.retrieve import records_for_artifact
    from ir.store import CorpusStore

    class Stopping:
        """A store that raises at its ``left``-th write."""

        def __init__(self, store, left):
            self._store, self.left = store, left

        def __getattr__(self, name):
            method = getattr(self._store, name)
            if name not in ("put_record", "delete_record", "set_ledger_entry"):
                return method

            def write(*args):
                if not self.left:
                    raise KeyboardInterrupt
                self.left -= 1
                return method(*args)

            return write

    def build(store, text):
        docs = {"other": "stays"} | ({} if text is None else {"d": text})
        source = ir.CorpusSource.from_mapping(
            docs, name="t", strategy=ir.Chunked(chunk_size=80, overlap=0)
        )
        return ir.build(source, store=store, embedder="light")

    def stored(store):
        ledger = {e["artifact_id"]: e for _k, e in store.ledger_items()}
        return {rid: store.meta[rid] for rid in store.record_ids()}, ledger

    def text(word, n):
        return " ".join(f"{word}{i}" for i in range(n))

    for old, new in ((text("old", 30), text("new", 60)), (text("old", 60), "tiny")):
        after = {"same": new, "removed": None, "shortened": "short", "reverted": old}
        fresh = CorpusStore.memory()
        build(fresh, after[then])
        for left in range(100):
            store = CorpusStore.memory()
            build(store, old)
            try:
                build(Stopping(store, left), new)
            except KeyboardInterrupt:
                assert records_for_artifact(store, "d")  # still readable
                build(store, after[then])
                assert stored(store) == stored(fresh), left
            else:
                break
        assert 3 < left < 99


def test_a_new_artifact_not_written_yet_reads_as_unknown(world):
    from ir.base import ledger_key
    from ir.retrieve import NoLedgerEntry, records_for_artifact

    corpus = _build("t_new", [{"id": "a", "text": "x"}])
    entry = {"artifact_id": "b", "version": None, "strategy_id": None}
    corpus.store.set_ledger_entry(ledger_key("b"), {**entry, "record_ids": ["r1"]})
    with pytest.raises(NoLedgerEntry):
        records_for_artifact(corpus, "b")


def test_a_redaction_mark_cut_by_a_chunk_edge_is_found(world):
    def build(redact=redact_secrets):
        source = ir.CorpusSource.from_mapping(
            {"e": "x" * 194 + f" {SLUG} " + "tail " * 60},
            name="t_edge",
            strategy=ir.Chunked(chunk_size=200, overlap=0),
        )
        return ir.build(source, embedder="light", redact=redact)

    corpus = build(_greedy)
    _ids, metas = corpus.store.metas()
    assert not any("redacted" in m["text"] for m in metas)
    build()
    assert "[red" not in _stored_text(build())


@pytest.mark.parametrize("redact_id", [7, 0, "", None])
def test_a_custom_redaction_may_have_any_id(world, redact_id):
    def custom(text):
        return text.replace("Ada", "A.")

    custom.redact_id = redact_id
    records = [{"id": "s", "text": "by Ada"}]
    _build("t_seven", records, redact=custom)
    assert "by Ada" in _stored_text(_build("t_seven", records))


def _as_indexed_before(corpus):
    """Mark ``corpus`` as indexed by an earlier default redaction."""
    for key, entry in list(corpus.store.ledger_items()):
        corpus.store.set_ledger_entry(key, {**entry, "redact_id": "secrets-0"})


def test_a_secret_no_stored_chunk_shows_whole_is_redone(world):
    def build(redact):
        source = ir.CorpusSource.from_mapping(
            {"e": "x" * 185 + f" {GH} " + "tail " * 60},
            name="t_cut",
            strategy=ir.Chunked(chunk_size=200, overlap=0),
        )
        return ir.build(source, embedder="light", redact=redact)

    corpus = build(None)
    assert GH not in _stored_text(corpus) and GH[-12:] in _stored_text(corpus)
    _as_indexed_before(corpus)
    assert GH[-12:] not in _stored_text(build(redact_secrets))


def test_a_secret_in_stored_metadata_only_is_redone(world):
    source = ir.CorpusSource.from_mapping(
        {"m": "plain text"}, name="t_only", metadata_of=lambda aid, raw: {"owner": GH}
    )
    _as_indexed_before(ir.build(source, embedder="light", redact=None))
    _ids, metas = ir.build(source, embedder="light").store.metas()
    assert GH not in str(metas)


def test_an_over_redacted_text_is_found_without_its_brackets(world):
    corpus = _build("t_mark", [{"id": "m", "text": f"see {SLUG}"}])
    _as_indexed_before(corpus)
    (rid,) = corpus.store.record_ids()  # as a normalizer would have folded it
    corpus.store.meta[rid] = {
        **corpus.store.meta[rid],
        "text": "see Redacted api key sk",
    }
    assert SLUG in _stored_text(_build("t_mark", [{"id": "m", "text": f"see {SLUG}"}]))
