"""What a corpus holds, and credentials kept out of what is indexed."""

import hashlib

import pytest

import ir
from ir.audit import NO_PATH, audit_corpus
from ir.secret_scan import redact_location, redact_secrets, secret_kinds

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


def test_a_docs_slug_that_looks_like_an_openai_key_is_not_redacted():
    """Issue #234: ``sk-learn-pipeline-1-2-...`` is a path segment, not a key."""
    slug = "sk-learn-pipeline-1-2-0-user-guide-for-the-long-running-jobs"
    assert redact_secrets(slug) == slug
    assert secret_kinds(slug) == []
    # the real shapes are still found, lower-case and hyphenated ones too
    for key in (
        "sk-proj-" + "aB3x" * 20,
        "sk-" + "9f" * 16,
        "sk-or-v1-" + "0123456789abcdef" * 4,
        "sk-lf-" + "-".join(["12345678", "9abc", "def0", "1234", "56789abcdef0"]),
        "sk-" + "9f" * 16 + "-tail",
        "sk-" + "9f" * 16 + "-old-key-revoked",  # words after a hex key
        "sk-helicone-3y2dwva-ucdawlq-p2yedly-7d3ypwi",
    ):
        assert "api-key-sk" in secret_kinds(f"key {key} end"), key


def test_paths_and_links_in_metadata_keep_what_only_a_key_heuristic_would_take(world):
    slug = "sk-" + "learn-pipeline-1-2-" * 3  # a docs slug
    slug_path = str(world / "t" / "pkg" / slug / "a.md")
    records = [
        {
            "id": "n",
            "text": "x",
            "path": slug_path,
            "url": "https://example.org/" + slug,
        }
    ]
    ir.registry.register("t_loc", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="t_loc", fetcher=lambda: records, metadata_keys=["path", "url"]
    )
    corpus = ir.build(source, embedder="light")
    _ids, metas = corpus.store.metas()
    stored = metas[0]["metadata"]
    assert (
        stored["path"] == slug_path and stored["url"] == "https://example.org/" + slug
    )
    # a real credential in a link is still taken out
    link = "https://bob:" + "hunter" + "2@example.org/x"
    assert "hunter" not in redact_location(link)


@pytest.mark.parametrize(
    "example",
    [
        "postgres://user:pass@localhost/db",
        "postgres://user:${DB_PASSWORD}@db.example.org:5432/app",
        "mysql://root:<password>@host/db",
        "redis://default:$REDIS_PASSWORD@cache:6379",
        "amqp://guest:xxxxxx@broker/",
    ],
)
def test_url_credential_placeholders_are_documentation_not_secrets(example):
    assert redact_secrets(example) == example


def test_a_real_password_in_a_connection_string_is_still_redacted():
    out = redact_secrets("postgres://app:" + "s3cr3t" + "Pw9@db.example.org/app")
    assert out == "postgres://[redacted url-credentials]@db.example.org/app"


@pytest.mark.parametrize(
    "password",
    [
        "$uper" + "S3cret",
        "YourDog" + "2024",
        "your_s3" + "cret_pw",
        "passw" + "0rd",
        "secret" + "123",
        "xxx" + "1",
    ],
)
def test_a_real_password_that_resembles_a_placeholder_is_still_redacted(password):
    assert "[redacted url-credentials]" in redact_secrets(
        f"postgres://app:{password}@db.example.org/x"
    )


def test_a_key_in_a_links_query_string_is_redacted_but_the_path_is_kept():
    key = "sk-proj-" + "aB3x" * 20
    out = redact_location(
        f"https://api.example.org/sk-learn-pipeline-1-2-0-guide-to-the-long-jobs?key={key}"
    )
    assert "sk-learn-pipeline" in out and key not in out


def test_redaction_stays_linear_on_hostile_text():
    import time

    def seconds(text):
        times = []
        for _ in range(3):  # the best of three: the machine may be busy
            started = time.perf_counter()
            redact_secrets(text)
            redact_location(text)
            times.append(time.perf_counter() - started)
        return min(times)

    for unit in ("://a:{", "sk-", "://a:<", "://a:${", "sk-a-b-c-", "sk-1abc-"):
        small, large = seconds(unit * 5000), seconds(unit * 20000)
        assert large < 5 and large < 12 * max(small, 0.01), (
            unit
        )  # 4x text, nowhere near 16x


def test_grep_metadata_redacts_credentials_in_paths_but_keeps_slugs():
    from ir.grep import _redacted_user_meta

    meta = {
        "path": "/docs/sk-learn-pipeline-1-2-0-guide-to-the-long-jobs/a.md",
        "url": "https://bob:" + "hunter" + "2@example.org/x",
    }
    out = _redacted_user_meta(meta)
    assert out["path"] == meta["path"] and "hunter" not in out["url"]


# ----- the broad detector (issue #234): what the known patterns do not name ----- #

RANDOM = "Zk3vQ9" + "tLw8XbR2mNc7YpJ5sHd4" + "GfUa1E"  # 32 mixed characters


@pytest.mark.parametrize(
    "text, kind",
    [
        ("db password: " + "hunter" + "2x", "named-value"),
        ('"apiKey": "' + "9f8c2b1d" + '"', "named-value"),
        ("export MY_SECRET_KEY=" + "abc123" + "def", "named-value"),
        (f"see {RANDOM} for access", "random-string"),
        ("MIIEow1BAAKCAQ7A" * 4, "key-line"),
    ],
)
def test_suspects_are_found_where_no_known_pattern_looks(text, kind):
    from ir.secret_scan import suspect_kinds

    assert secret_kinds(text) == []
    assert kind in suspect_kinds(text)


@pytest.mark.parametrize(
    "text",
    [
        "the password is asked for at login, the token expires after 24h",
        "password: ${DB_PASSWORD}  token: <your-token>  secret=changeme",
        "token = config.auth.token2; max_tokens = 4096; key_id: 12",
        "token_url: https://example.org/oauth2/token",
        "commit 31c267e8ab8d14bf8a677f9bb7b7b0fb0718aaaa",  # a hex hash
        "test_the_first_load_of_an_embedder_runs_alone_v2",
        "https://example.org/a/b/2026/12/" + RANDOM[:20],
        "-" * 80,
    ],
)
def test_ordinary_text_is_no_suspect(text):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(text) == []


VALUE = "hunter" + "2xYq"


@pytest.mark.parametrize(
    "form",
    [
        "password: {}",
        "**Password:** {}",
        "**Password**: {}",
        "| password | {} |",
        "API key: {}",
        "secret key: {}",
        "DB_PASS={}",
        "pass: {}",
        "ENCRYPTION_KEY={}",
        'password := "{}"',
        "psql --password {} -h db",
        "<password>{}</password>",
        "Password:\n  {}",
        "`token`: `{}`",
        "password: ${}",
        "secrets:\n  db_password: {}",
        "credentials:\n  token: {}",
        "## Credentials:\npassword: {}",
        "credentials: password={}",
        'password: ""\ntoken: "{}"',
        "passwords: {}",
        "credentials: admin/{}",
    ],
)
def test_the_forms_a_note_gives_a_password_in(form):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(form.format(VALUE)) == ["named-value"]


@pytest.mark.parametrize(
    "text",
    [
        "tokenizer = cl100k_base",
        "password_hash = pbkdf2_sha256",
        "token_path = data/tokens_v2.json",
        '"integrity": "sha512-' + "aB3/xY9+" * 11 + '"',
        "the password x1y2z3w4 is never quoted here",  # no separator: prose
        "misc/docs/Reports2026/SomeLongFolder/Another_One7/file",
        "compass: north25 west",
        "second pass: 1000000 rows",
        "max_tokens: 128000k",
        "row " + "ABCabc123" * 5,  # mixed, but far from random
        "id 3f2b8c1e-9a4d-4c7b-8e21-0d5f6a7b8c9d",
    ],
)
def test_names_and_values_that_are_about_a_secret_are_no_suspects(text):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(text) == []


def test_random_strings_are_told_from_identifiers():
    import random
    import string

    from ir.secret_scan import suspect_kinds

    rnd = random.Random(7)
    alphabets = {
        "mixed": string.ascii_letters + string.digits,
        "base64": string.ascii_letters + string.digits + "+/",
        "lower": string.ascii_lowercase + string.digits,
    }
    for name, alphabet in alphabets.items():
        tokens = ["".join(rnd.choices(alphabet, k=40)) for _ in range(300)]
        found = sum("random-string" in suspect_kinds(f"see {t} ok") for t in tokens)
        assert found >= 270, (name, found)
    words = "load Config Parser from Json File Version2 with Default Settings".split()
    names = ["_".join(rnd.sample(words, 8)) for _ in range(100)]
    assert not any(suspect_kinds(n) for n in names)


def test_the_audit_never_prints_an_id_that_holds_a_secret(world):
    ir.registry.register("t_title", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="t_title",
        fetcher=lambda: [{"id": f"db password: {VALUE}", "text": "a note"}],
    )
    ir.build(source, embedder="light")
    report = audit_corpus("t_title", patterns=[])
    assert list(report.suspects.values()) == [["named-value"]]
    assert VALUE not in str(report) and "(not shown" in str(report)


def test_the_audit_masks_what_looks_secret_in_ids_and_folders():
    import random
    import string

    token = "".join(
        random.Random(1).choices(string.ascii_letters + string.digits, k=40)
    )
    metas = [
        {"artifact_id": f"signing value {token}", "text": f"see {token}"},
        {
            "artifact_id": "kept",
            "text": "plain",
            "metadata": {"path": f"password={VALUE}/repo/f.md"},
        },
    ]

    class Store:
        def metas(self):
            return ["r0", "r1"], metas

    class Held:
        store = Store()

    report = audit_corpus("any", patterns=["password*"], open_corpus=lambda name: Held)
    text = str(report)
    assert token not in text and VALUE not in text
    assert "signing value [random string, sha1 " in text
    assert report.excluded == ["kept"]
    assert report.artifacts == sum(report.folders.values()) == 2


def test_a_redacted_secret_is_no_suspect():
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(redact_secrets(f"token: {KEY}")) == []
    assert suspect_kinds(f"token: {KEY}") == []  # the known patterns report it


def test_audit_lists_suspects_the_build_could_not_redact(world):
    password = "hunter" + "2x"
    ir.registry.register("t_sus", "records", fetcher="unused:records")
    source = ir.CorpusSource.from_records(
        name="t_sus",
        fetcher=lambda: [
            {"id": "a", "text": f"db password: {password}", "url": f"x/{RANDOM}"},
            {"id": "b", "text": "nothing", "url": f"x/{RANDOM}"},
        ],
        metadata_keys=["url"],
    )
    ir.build(source, embedder="light")
    report = audit_corpus("t_sus", projects_root=world, patterns=[])
    assert report.secrets == {} and report.suspects == {"a": ["named-value"]}
    assert "0 with a secret-shaped string (known patterns only)" in str(report)
    assert password not in str(report)
    assert audit_corpus("t_sus", patterns=[], suspect=None).suspects == {}


def test_a_long_list_of_suspects_is_cut_when_printed_only():
    from ir.audit import MAX_SHOWN_SUSPECTS, AuditReport

    n = MAX_SHOWN_SUSPECTS + 5
    report = AuditReport("c", suspects={f"id{i}": ["key-line"] for i in range(n)})
    assert str(report).count("key-line") == MAX_SHOWN_SUSPECTS
    assert "... and 5 more" in str(report)


def test_the_suspect_scan_stays_linear_on_hostile_text():
    import time

    from ir.secret_scan import suspect_kinds

    for unit in ("password", "password=", "secret_key", "aB3" * 20 + "\n", "a=", "# "):
        times = []
        for n in (4000, 16000):
            runs = []
            for _ in range(3):  # the best of three: the machine may be busy
                started = time.perf_counter()
                suspect_kinds(unit * n)
                runs.append(time.perf_counter() - started)
            times.append(min(runs))
        assert times[1] < 5 and times[1] < 12 * max(times[0], 0.01), unit


@pytest.mark.parametrize(
    "form",
    [
        "DB_PASS={}",
        "export DB_PASS={}",
        "export PASS={}",
        'db_pass: "{}"',
        "pass: {}",
        "db:\n  pass: {}",
        '{{"user": "bob", "pass": "{}"}}',
        "dump --pass {} -h db",
        "DB_PASS_PROD={}",
        "passcode: {}",
    ],
)
def test_a_pass_made_of_digits_is_a_password(form):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(form.format("4815" + "1623")) == ["named-value"]


@pytest.mark.parametrize(
    "text",
    [
        "DB_PASS=4815" + ":1623",
        "DB_PASS=4815" + "-16-2342",
        "DB_PASS=4815" + ".1623",
        "PASSWORD=12" + ".345678",
        "pwd: 12:" + "34:56",
    ],
)
def test_digits_that_only_resemble_a_measure_are_a_password(text):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(text) == ["named-value"]


@pytest.mark.parametrize(
    "text",
    [
        "second pass: 1000000 rows",
        "passed: 1000000",
        "passing: 1000000",
        "passenger: 1000000",
        "pass_rate: 0.9123",
        "| a test | pass | 2026-12-22 |",
        "status: pass | 12:34:56",
    ],
)
def test_a_pass_over_some_data_is_not_a_password(text):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(text) == []


# ----- ids and labels of the report (issue #245) ----- #


def _corpus_of(*ids, text="plain", **metadata):
    """An ``open_corpus`` for a corpus of artifacts that only have an id and a text."""
    metas = [{"artifact_id": i, "text": text, "metadata": metadata} for i in ids]

    class Store:
        def metas(self):
            return [f"r{n}" for n in range(len(metas))], metas

    class Held:
        store = Store()

    return lambda name: Held


#: 64 hexadecimal digits: random to look at, and no secret.
HEX_HASH = hashlib.sha256(b"a").hexdigest()


@pytest.mark.parametrize(
    "form", ["invite-{}", "notes/{}.md", "team/{}/c-d", "key_{}=y"]
)
def test_a_token_joined_to_words_is_masked(form):
    from ir.secret_scan import mask_random_strings

    masked = mask_random_strings(form.format(RANDOM))
    assert RANDOM not in masked and "[random string, sha1 " in masked
    before, after = form.split("{}")
    assert masked.startswith(before) and masked.endswith(after)


@pytest.mark.parametrize(
    "name",
    [
        f"notes/{HEX_HASH}.md",
        f"notes/{HEX_HASH.upper()}.md",
        "a" * 30 + "1b2",  # a digit and letters, of low entropy
        "notes/" + "AbCdEfGhIjKlMnOpQrStUvWxYzabcdefgh",  # no digit
        "misc/docs/Reports2026/SomeLongFolder/Another_One7/file",
        "test_the_first_load_of_an_embedder_runs_alone_v2",
    ],
)
def test_hashes_and_paths_are_not_masked(name):
    from ir.secret_scan import mask_random_strings

    assert mask_random_strings(name) == name


def test_an_id_that_holds_a_wrapped_key_is_not_shown():
    last = "Qx7" + "Zp=="
    key = "\n".join(["MIIEow1BAAKCAQ7A" * 3] * 4 + [last])
    edge = "-----{} PRIVATE" + " KEY-----"
    wrapped = "\n".join([edge.format("BEGIN"), key, edge.format("END")])
    for id_ in (key, wrapped):
        report = audit_corpus("any", patterns=[], open_corpus=_corpus_of(id_))
        assert report.secrets and last not in str(report)
        assert "(not shown" in str(report)


def test_a_secret_that_redacting_another_breaks_up_is_not_shown():
    login = ":".join(["bob", f"{KEY}-tail9Pass"])
    id_ = f"https://{login}@h.org/x"
    report = audit_corpus("any", patterns=[], open_corpus=_corpus_of(id_))
    assert report.secrets and "tail9Pass" not in str(report)


def test_the_way_back_is_mentioned_only_when_something_is_masked():
    open_corpus = _corpus_of("plain id", text=f"password: {VALUE}")
    report = audit_corpus("any", patterns=[], open_corpus=open_corpus)
    assert "plain id" in str(report) and ".ids" not in str(report)


def test_an_id_only_a_custom_scan_flags_is_not_shown():
    def scan(text):
        return ["badge"] if "badge-77" in text else []

    open_corpus = _corpus_of("about badge-77", "about nothing")
    report = audit_corpus("any", patterns=[], open_corpus=open_corpus, scan=scan)
    assert list(report.secrets.values()) == [["badge"]]
    assert "badge-77" not in str(report) and "badge-77" not in repr(report)


def test_what_redacting_breaks_up_is_not_shown():
    """A scan sees the id as it is: a redacted part must not hide the rest from it."""
    import re

    def scan(text):
        return ["acme"] if re.search(r"acme:\w+:pin\d+", text) else []

    open_corpus = _corpus_of(f"acme:{KEY}:pin998877")
    report = audit_corpus("any", patterns=[], open_corpus=open_corpus, scan=scan)
    assert "pin998877" not in str(report) and "(not shown" in str(report)


def test_ids_that_mask_alike_are_counted_apart_and_can_be_found_again():
    ids = [f"note {KEY[:-1]}{c}" for c in "RST"]
    report = audit_corpus("any", patterns=[], open_corpus=_corpus_of(*ids))
    assert len(report.secrets) == 3 and "3 with a secret-shaped string" in str(report)
    assert all(i.startswith("note [redacted aws-access-key] (") for i in report.secrets)
    assert sorted(report.ids[shown] for shown in report.secrets) == ids
    assert KEY[:-1] not in str(report) and KEY[:-1] not in repr(report)
    assert "audit_corpus('any').ids" in str(report)
    # the labels that carry a hash do not move when another id appears
    more = audit_corpus("any", patterns=[], open_corpus=_corpus_of("a " + ids[0], *ids))
    assert set(report.secrets) < set(more.secrets)


def test_most_tokens_joined_to_a_word_are_masked():
    import random
    import string

    from ir.secret_scan import mask_random_strings

    rnd = random.Random(3)
    for alphabet in (
        string.ascii_letters + string.digits,
        string.ascii_lowercase + string.digits,
        string.ascii_uppercase + "234567",
    ):
        tokens = ["".join(rnd.choices(alphabet, k=32)) for _ in range(500)]
        shown = sum(t in mask_random_strings(f"invite-{t}") for t in tokens)
        assert shown <= 15, (alphabet, shown)  # one without a digit is not seen


def test_a_report_leads_from_every_label_to_its_id():
    ids = [f"doc-{RANDOM}", "plain id"]
    open_corpus = _corpus_of(*ids, text=f"password: {VALUE}", path="private/x/f.md")
    report = audit_corpus("any", patterns=["private"], open_corpus=open_corpus)
    assert set(report.excluded) == set(report.suspects) == set(report.ids)
    assert sorted(report.ids.values()) == sorted(ids)
    assert report.ids["plain id"] == "plain id" and RANDOM not in repr(report)


@pytest.mark.parametrize("measure", ["2024-01-15.", "12:34:56."])
def test_a_date_or_a_time_that_ends_a_sentence_is_not_a_password(measure):
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(f"pass: {measure}") == []


@pytest.mark.parametrize(
    "text",
    [
        "password: " + "ab12x",  # under 6 characters
        f"secrets: {VALUE}",
        f"passwords:\n  - {VALUE}",
        f"credentials:\n  bob: {VALUE}",
        f"see notes/{RANDOM}.md",
        f"session={RANDOM}",
        f"tokens: {VALUE}",
        f"token:\n  - {VALUE}",
    ],
)
def test_the_gaps_the_docstring_states(text):
    """Not wanted, only stated: a rule that closes one updates the docstring."""
    from ir.secret_scan import suspect_kinds

    assert suspect_kinds(text) == []
