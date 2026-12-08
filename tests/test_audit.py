"""What a corpus holds, and credentials kept out of what is indexed."""

import pytest

import ir
from ir.audit import NO_PATH, audit_corpus
from ir.secret_scan import redact_secrets, secret_kinds

# Assembled at run time: a literal would trip a repository's own secret scanning.
KEY = "AKIA" + "Q" * 16


@pytest.fixture
def world(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    projects = tmp_path / "proj"
    (projects / "t" / "pkg").mkdir(parents=True)
    return projects


def _build(projects, **kwargs):
    records = [
        {
            "id": "note",
            "text": f"deploy with {KEY} today",
            "path": str(projects / "t" / "pkg" / "note.md"),
            "owner": f"holder of {KEY}",
        },
        {"id": "loose", "text": "no file behind this one"},
    ]
    ir.registry.register("t_audit", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="t_audit", fetcher=lambda: records, metadata_keys=["path", "owner"]
    )
    return ir.build(source, embedder="light", **kwargs)


def test_build_redacts_text_and_metadata(world):
    _ids, metas = _build(world).store.metas()
    assert KEY not in str(metas)
    assert "[redacted aws-access-key]" in str(metas)
    report = audit_corpus("t_audit", projects_root=world, patterns=[])
    assert report.secrets == {} and report.excluded == []
    assert report.folders == {"t/pkg": 1, NO_PATH: 1}


def test_audit_reports_what_an_unredacted_index_holds(world):
    _build(world, redact=None)
    report = audit_corpus("t_audit", projects_root=world, patterns=["t/pkg"])
    assert report.secrets == {"note": ["aws-access-key"]}
    assert report.excluded == ["note"]
    assert KEY not in str(report)


def test_audit_of_an_unbuilt_corpus_creates_nothing(world, tmp_path):
    assert "not built" in str(audit_corpus("never_built"))
    assert not (tmp_path / "data" / "corpora" / "never_built").exists()


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "a1" * 18,
        "sk-ant-" + "a1B2" * 10,
        "xoxb-" + "1234567890-" * 2,
        "AIza" + "b" * 35,
        "-----BEGIN RSA PRIVATE KEY-----\n"
        + "MIIEow" * 8
        + "\nab==\n-----END RSA PRIVATE KEY-----",
        # held in a string, with escaped newlines
        "-----BEGIN PRIVATE KEY-----\\n"
        + "MIIEow" * 8
        + "\\n-----END PRIVATE KEY-----",
    ],
)
def test_known_formats_are_redacted(secret):
    assert secret_kinds(secret)
    assert redact_secrets(f"before {secret} after").startswith("before [redacted ")
    assert secret not in redact_secrets(secret)


def test_ordinary_text_is_left_alone():
    text = "sk-learn-style-pipelines-for-very-long-slugs and 9f8c2b" * 3
    assert redact_secrets(text) == text


def test_naming_a_key_header_damages_nothing():
    code = (
        'if pem.startswith("-----BEGIN RSA PRIVATE KEY-----"):\n    return parse(pem)'
    )
    assert redact_secrets(code) == code


def test_a_long_run_of_prefixes_is_scanned_quickly():
    import time

    started = time.perf_counter()
    redact_secrets("sk-" * 40_000)
    assert time.perf_counter() - started < 5


def test_a_rebuild_redacts_what_was_indexed_without_it(world):
    _build(world, redact=None)
    _ids, metas = _build(world).store.metas()
    assert KEY not in str(metas)


def test_edges_ids_in_the_audit_and_grep_snippets_hold_no_secret(world, tmp_path):
    seen = []
    ir.registry.register("t_ids", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="t_ids",
        fetcher=lambda: [{"id": f"note-{KEY}", "text": "x", "owner": KEY}],
        metadata_keys=["owner"],
    )
    ir.build(
        source,
        embedder="light",
        edge_extractor=lambda aid, fields: seen.append(dict(fields)) or {},
    )
    assert seen and KEY not in str(seen)
    assert KEY not in str(audit_corpus("t_ids", patterns=[]))
    (tmp_path / "f.md").write_text(f"deploy {KEY}")
    hits = ir.grep_hits("deploy", roots=[tmp_path])
    assert hits and KEY not in hits[0].text


def test_redact_values_keeps_namedtuples_and_cleans_keys():
    from collections import namedtuple

    from ir.secret_scan import redact_values

    Pair = namedtuple("Pair", "a b")
    out = redact_values({KEY: Pair({KEY}, 1)}, redact_secrets)
    assert KEY not in str(out) and isinstance(next(iter(out.values())), Pair)
