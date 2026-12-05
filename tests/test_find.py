"""``ir find``: scopes, federated search, package/repo merge, query log, misses, eval.

Hermetic: two tiny records corpora built with the ``light`` embedder under a temporary
``IR_*`` directory, and a fake checkout whose git ``origin`` links a package to its repo.
"""

from __future__ import annotations

import json

import pytest

import ir
from ir import cli
from ir.embed import EmbedderError
from ir.find import FindCase, evaluate_find, find, merge_same_thing, FindHit
from ir.querylog import JsonlLog, MemoryLog, log_feedback, misses
from ir.scopes import Scope, load_scopes, resolve_scopes

REPO_FIELDS = ["url", "local_path"]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Isolated ir dirs, a package checkout, and built ``t_repos`` / ``t_pkgs`` corpora."""
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    monkeypatch.setenv("IR_QUERY_LOG", str(tmp_path / "querylog.jsonl"))
    monkeypatch.setenv("IR_SCOPES", str(tmp_path / "scopes.toml"))
    monkeypatch.delenv("IR_CALLER", raising=False)

    pkg = tmp_path / "proj" / "widgetlib"
    (pkg / ".git").mkdir(parents=True)
    (pkg / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = git@github.com:acme/widgetlib.git\n'
    )
    repos = [
        {
            "id": "acme/widgetlib",
            "text": "widgetlib: render widgets as svg thumbnails in the browser",
            "url": "https://github.com/acme/widgetlib",
            "local_path": None,
        },
        {
            "id": "acme/bakery",
            "text": "bakery: cake recipes, oven timings and flour ratios",
            "url": "https://github.com/acme/bakery",
            "local_path": None,
        },
    ]
    pkgs = [
        {"id": "widgetlib", "text": "widgetlib renders svg widget thumbnails", "path": str(pkg)},
        {"id": "cooking", "text": "cooking helpers: recipes and oven timers", "path": None},
    ]
    for name, records, keys in (
        ("t_repos", repos, REPO_FIELDS),
        ("t_pkgs", pkgs, ["path"]),
    ):
        ir.registry.register(name, "records", fetcher="unused:records", metadata_keys=keys)
        ir.build(
            ir.CorpusSource.from_records(
                name=name, fetcher=lambda r=records: r, metadata_keys=keys
            ),
            embedder="light",
        )
    scopes = {
        "repos": Scope("repos", ("t_repos",)),
        "packages": Scope("packages", ("t_pkgs",)),
        "ghosts": Scope("ghosts", ("never_built",)),
    }
    return {"scopes": scopes, "log": MemoryLog(), "pkg": pkg, "tmp": tmp_path}


def test_find_merges_a_package_with_its_repository(world):
    result = find(
        "svg widget thumbnails", scope="repos,packages", scopes=world["scopes"],
        log=world["log"],
    )
    top = result.hits[0]
    assert set(top.ids) == {"widgetlib", "acme/widgetlib"}
    assert set(top.kind.split("+")) == {"repos", "packages"}
    assert top.link == "https://github.com/acme/widgetlib"
    assert top.local_path == str(world["pkg"])
    assert sum("widgetlib" in " ".join(h.ids) for h in result.hits) == 1
    assert result.outcome == "hits"


def test_unbuilt_scope_is_skipped_and_named_not_an_error(world):
    result = find("cake", scope="repos,ghosts", scopes=world["scopes"], log=world["log"])
    assert result.skipped_scopes == ["ghosts"]
    assert result.skipped_corpora == ["never_built"]
    assert result.scopes == ["repos"]
    assert "not built here" in str(result)
    assert not (world["tmp"] / "data" / "corpora" / "never_built").exists()


def test_nothing_built_is_a_logged_zero(world):
    result = find("cake", scope="ghosts", scopes=world["scopes"], log=world["log"])
    assert (result.outcome, result.hits) == ("zero", [])
    [rec] = list(world["log"])
    assert rec["outcome"] == "zero" and rec["skipped_scopes"] == ["ghosts"]


def test_find_writes_one_query_log_record(world):
    result = find(
        "oven recipes", scope="repos,packages", scopes=world["scopes"],
        log=world["log"], caller="tester", session="s1", k=3,
    )
    [rec] = list(world["log"])
    assert rec["query_id"] == result.query_id
    assert rec["kind"] == "find"
    assert (rec["caller"], rec["session"], rec["k"]) == ("tester", "s1", 3)
    assert rec["corpora"] == ["t_repos", "t_pkgs"]
    assert rec["hits"] and {"source", "id", "score"} <= set(rec["hits"][0])
    assert rec["latency_ms"] >= 0
    assert result.query_id in str(result)


def test_log_none_writes_nothing(world):
    result = find("cake", scope="repos", scopes=world["scopes"], log=None)
    assert result.query_id is None


def test_default_scopes_are_all_defined_ones(world):
    result = find("cake", scopes=world["scopes"], log=world["log"])
    assert result.scopes == ["repos", "packages"]
    assert result.skipped_scopes == ["ghosts"]


def test_unknown_scope_raises_with_known_names(world):
    with pytest.raises(ValueError, match="known scopes"):
        find("x", scope="nope", scopes=world["scopes"], log=None)


def test_dense_failure_falls_back_to_lexical_and_says_so(world):
    calls = []

    def flaky(corpora, query, *, k, mode):
        calls.append(mode)
        if mode != "lexical":
            raise EmbedderError("model not installed")
        from ir.find import federated_discover

        return federated_discover(corpora, query, k=k, mode=mode)

    result = find("cake", scope="repos", scopes=world["scopes"], log=world["log"], search=flaky)
    assert calls == ["hybrid", "lexical"]
    assert result.mode == "lexical" and "lexical only" in result.note
    assert list(world["log"])[0]["mode"] == "lexical"


def test_engine_error_is_logged_then_raised(world):
    def broken(*a, **kw):
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        find("cake", scope="repos", scopes=world["scopes"], log=world["log"], search=broken)
    [rec] = list(world["log"])
    assert rec["outcome"] == "error" and "boom" in rec["error"]


def test_merge_keeps_unrelated_hits_apart():
    a = FindHit("a", "packages", "a", link="https://github.com/o/a")
    b = FindHit("o/b", "repos", "o/b", link="https://github.com/o/b")
    assert [h.ids for h in merge_same_thing([a, b])] == [("a",), ("o/b",)]


# --------------------------------------------------------------------------- #
# Scopes config
# --------------------------------------------------------------------------- #


def test_shipped_scopes_and_resolution():
    scopes = load_scopes(path=None)
    assert {"repos", "packages", "research", "skills", "sessions"} <= set(scopes)
    assert resolve_scopes("all", scopes=scopes)[0] == "gh_repos"


def test_scopes_toml_overlays_shipped_and_sets_default(world):
    pytest.importorskip("tomllib" if _has_tomllib() else "tomli")
    path = world["tmp"] / "scopes.toml"
    path.write_text(
        'default = ["notes"]\n[scopes.notes]\ncorpora = ["t_pkgs"]\n'
        '[scopes.repos]\ncorpora = ["t_repos"]\n'
    )
    scopes = load_scopes()
    assert scopes["repos"].corpora == ("t_repos",)  # replaced wholesale
    assert "research" in scopes  # shipped ones kept
    result = find("cooking oven", log=None)  # default comes from the file
    assert result.scopes == ["notes"]
    assert result.hits[0].id == "cooking"


def test_scopes_toml_rejects_a_scope_without_corpora(world):
    pytest.importorskip("tomllib" if _has_tomllib() else "tomli")
    (world["tmp"] / "scopes.toml").write_text("[scopes.bad]\ndescription = 'x'\n")
    with pytest.raises(ValueError, match="needs corpora"):
        load_scopes()


def _has_tomllib():
    try:
        import tomllib  # noqa: F401
    except ImportError:
        return False
    return True


# --------------------------------------------------------------------------- #
# Feedback and misses
# --------------------------------------------------------------------------- #


def test_feedback_needs_a_known_query_and_a_signal(world):
    log = world["log"]
    result = find("cake", scope="repos", scopes=world["scopes"], log=log)
    with pytest.raises(LookupError):
        log_feedback(log, "q-unknown", wanted=["x"])
    with pytest.raises(ValueError):
        log_feedback(log, result.query_id)
    rec = log_feedback(log, result.query_id, wanted=["acme/bakery"], found_elsewhere="by hand")
    assert rec["kind"] == "feedback" and rec["wanted"] == ["acme/bakery"]


def test_misses_reports_failed_chains_and_feedback():
    from ir.querylog import log_find

    log = MemoryLog()
    a = log_find(log, query="acme", caller="bot", session="s", hits=[], outcome="zero", now=1000)
    log_find(log, query="acme corp", caller="bot", session="s", hits=[{"id": "x"}], outcome="hits", now=1100)
    log_find(log, query="later", caller="bot", session="s", hits=[{"id": "y"}], outcome="hits", now=5000)
    log_find(log, query="other person", caller="human", hits=[{"id": "z"}], outcome="hits", now=1050)
    log_feedback(log, a["query_id"], wrong=["x"], now=1200)
    report = misses(log, since="1d", window="5m", now=6000)
    assert [r["query"] for r in report.failed] == ["acme"]
    assert [[r["query"] for r in c] for c in report.chains] == [["acme", "acme corp"]]
    assert report.feedback[0]["search"]["query"] == "acme"
    assert report.n_searches == 4 and report.n_misses == 2
    text = str(report)
    assert "reformulation chains (1)" in text and "wrong x" in text


def test_misses_window_excludes_old_records():
    from ir.querylog import log_find

    log = MemoryLog()
    log_find(log, query="old", hits=[], outcome="zero", caller="c", now=0)
    assert misses(log, since="1h", now=10_000).n_searches == 0


def test_jsonl_log_round_trips_and_skips_torn_lines(tmp_path):
    log = JsonlLog(tmp_path / "q.jsonl")
    log.append({"kind": "find", "query_id": "q-1"})
    with (tmp_path / "q.jsonl").open("a") as f:
        f.write('{"torn": \n')
    log.append({"kind": "find", "query_id": "q-2"})
    assert [r["query_id"] for r in log] == ["q-1", "q-2"]


# --------------------------------------------------------------------------- #
# Case file evaluation
# --------------------------------------------------------------------------- #


def test_evaluate_find_counts_a_merged_result_for_every_gold_id(world):
    cases = [
        FindCase("svg widget thumbnails", ("acme/widgetlib", "widgetlib"), "repos,packages"),
        FindCase("cake recipes oven", ("acme/bakery",), "repos"),
    ]
    report = evaluate_find(cases, k=3, scopes=world["scopes"])
    assert report.mrr == 1.0 and report.recall_at_k == 1.0
    assert [r["rank"] for r in report.rows] == [1, 1]
    assert list(world["log"]) == []  # evaluation never logs


def test_shipped_case_file_loads_and_holds_public_ids_only():
    from ir.find import load_find_cases

    cases = load_find_cases("shipped")
    assert cases and all(g.startswith("i2mint/") or "/" not in g for c in cases for g in c.gold)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


@pytest.fixture
def cli_world(world, monkeypatch):
    """The CLI sees the fixture scopes (through the config file)."""
    pytest.importorskip("tomllib" if _has_tomllib() else "tomli")
    (world["tmp"] / "scopes.toml").write_text(
        '[scopes.repos]\ncorpora = ["t_repos"]\n[scopes.packages]\ncorpora = ["t_pkgs"]\n'
    )
    monkeypatch.setattr("ir.scopes.DFLT_SCOPES", {})  # only the file's scopes
    return world


def test_cli_find_json_feedback_misses_and_eval(cli_world):
    out = json.loads(cli.find("svg widget thumbnails", json=True, caller="t"))
    assert set(out["hits"][0]["ids"]) == {"widgetlib", "acme/widgetlib"}
    qid = out["query_id"]
    assert "recorded" in cli.feedback(qid, wanted="acme/widgetlib")
    with pytest.raises(SystemExit):
        cli.feedback("q-nope", wanted="x")
    assert qid in cli.misses(since="1d")
    cases = cli_world["tmp"] / "cases.jsonl"
    cases.write_text(json.dumps({"query": "cake recipes", "gold": ["acme/bakery"]}) + "\n")
    assert "MRR=1.000" in cli.eval("find", str(cases), k=3)


def test_cli_find_unknown_scope_is_a_clean_exit(cli_world):
    with pytest.raises(SystemExit, match="unknown scope"):
        cli.find("x", scope="nope")


def test_cli_discover_logs_only_when_asked(world):
    log_path = world["tmp"] / "querylog.jsonl"
    cli.discover("t_repos", "cake", mode="lexical")
    assert not log_path.exists()
    cli.discover("t_repos", "cake", mode="lexical", log=True)
    [rec] = list(JsonlLog(log_path))
    assert rec["kind"] == "discover" and rec["corpora"] == ["t_repos"]


def test_discover_log_flag_keeps_dash_l_for_lexical():
    """``--log`` shares a first letter with ``--lexical``; ``-l`` must keep its meaning."""
    from ir.__main__ import mk_parser

    args = mk_parser().parse_args(["discover", "n", "q", "-l", "fts5", "--log"])
    assert (args.lexical, args.log) == ("fts5", True)
