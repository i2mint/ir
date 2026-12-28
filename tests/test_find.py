"""``ir find``: scopes, federated search, package/repo merge, query log, misses, eval.

Hermetic: two tiny records corpora built with the ``light`` embedder under a temporary
``IR_*`` directory, and a fake checkout whose git ``origin`` links a package to its repo.
"""

from __future__ import annotations

import json
import os
import threading

import pytest

import ir
from ir import cli
from ir.embed import EmbedderMismatch, EmbedderUnavailable
from ir.find import FindCase, evaluate_find, find, merge_same_thing, FindHit
from ir.querylog import JsonlLog, MemoryLog, log_feedback, misses
from ir.scopes import Scope, load_scopes, resolve_scopes
from ir.tiers import order_by_tiers

REPO_FIELDS = ["url", "local_path"]


_WAKE = threading.Event()  # when set, the engines of ``_slow_for`` sleep no longer


@pytest.fixture
def _threads_end(monkeypatch):
    """``find`` leaves a scope over its budget running: it ends before the test does.

    (``monkeypatch`` is asked for so that it is undone after that.)
    """
    before = set(threading.enumerate())
    _WAKE.clear()
    yield
    _WAKE.set()
    for thread in set(threading.enumerate()) - before:
        thread.join(30)
        assert not thread.is_alive()


@pytest.fixture
def world(tmp_path, monkeypatch, _threads_end):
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
        {
            "id": "widgetlib",
            "text": "widgetlib renders svg widget thumbnails",
            "path": str(pkg),
        },
        {
            "id": "cooking",
            "text": "cooking helpers: recipes and oven timers",
            "path": None,
        },
    ]
    for name, records, keys in (
        ("t_repos", repos, REPO_FIELDS),
        ("t_pkgs", pkgs, ["path"]),
    ):
        ir.registry.register(
            name, "records", fetcher="unused:records", metadata_keys=keys
        )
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
        "svg widget thumbnails",
        scope="repos,packages",
        scopes=world["scopes"],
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
    result = find(
        "cake", scope="repos,ghosts", scopes=world["scopes"], log=world["log"]
    )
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
        "oven recipes",
        scope="repos,packages",
        scopes=world["scopes"],
        log=world["log"],
        caller="tester",
        session="s1",
        k=3,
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
            raise EmbedderUnavailable("model not installed")
        from ir.find import federated_discover

        return federated_discover(corpora, query, k=k, mode=mode)

    result = find(
        "cake", scope="repos", scopes=world["scopes"], log=world["log"], search=flaky
    )
    assert calls == ["hybrid", "lexical"]
    assert result.mode == "lexical" and "lexical only" in result.note
    assert list(world["log"])[0]["mode"] == "lexical"


def test_broken_index_is_an_error_not_a_lexical_fallback(world):
    def mismatched(corpora, query, *, k, mode):
        raise EmbedderMismatch("index built with another model")

    result = find(
        "cake",
        scope="repos",
        scopes=world["scopes"],
        log=world["log"],
        search=mismatched,
    )
    assert result.outcome == "error" and "EmbedderMismatch" in result.error
    assert list(world["log"])[0]["outcome"] == "error"


def test_engine_error_is_logged_and_returned(world):
    def broken(*a, **kw):
        raise RuntimeError("boom")

    result = find(
        "cake", scope="repos", scopes=world["scopes"], log=world["log"], search=broken
    )
    assert result.outcome == "error" and "boom" in result.error
    assert "search failed" in str(result)
    [rec] = list(world["log"])
    assert rec["outcome"] == "error" and "boom" in rec["error"]


def test_a_log_that_cannot_be_written_never_costs_the_search(world, capsys):
    class ReadOnly(MemoryLog):
        def append(self, record):
            raise PermissionError("read-only")

    result = find("cake", scope="repos", scopes=world["scopes"], log=ReadOnly())
    assert result.outcome == "hits" and result.query_id is None
    assert "not logged" in capsys.readouterr().err


def test_a_broken_corpus_is_named_and_the_rest_searched(world):
    from ir.find import open_built_corpus

    def opener(name):
        if name == "t_pkgs":
            raise OSError("corrupt store")
        return open_built_corpus(name)

    result = find(
        "cake",
        scope="repos,packages",
        scopes=world["scopes"],
        log=world["log"],
        open_corpus=opener,
    )
    assert result.corpora == ["t_repos"] and "broken" in result.note
    assert list(world["log"])[0]["broken_corpora"] == {
        "t_pkgs": "OSError: corrupt store"
    }


def test_a_scope_mode_applies_to_its_corpora_and_modes_are_fused(world):
    seen = {}

    def spy(corpora, query, *, k, mode):
        from ir.find import federated_discover

        seen[mode] = [c.name for c in corpora]
        return federated_discover(corpora, query, k=k, mode=mode)

    scopes = {**world["scopes"], "repos": Scope("repos", ("t_repos",), mode="lexical")}
    result = find(
        "svg widget thumbnails",
        scope="repos,packages",
        scopes=scopes,
        log=world["log"],
        search=spy,
    )
    assert seen == {"lexical": ["t_repos"], "hybrid": ["t_pkgs"]}
    assert result.mode == "mixed"
    assert set(result.hits[0].ids) == {"widgetlib", "acme/widgetlib"}
    rec = list(world["log"])[0]
    assert rec["modes"] == {"t_repos": "lexical", "t_pkgs": "hybrid"}
    forced = find(
        "cake", scope="repos", scopes=scopes, log=None, mode="hybrid", search=spy
    )
    assert forced.mode == "hybrid"


def test_injected_scopes_ignore_the_disk_default(world):
    pytest.importorskip("tomllib" if _has_tomllib() else "tomli")
    (world["tmp"] / "scopes.toml").write_text('default = ["not_in_mapping"]\n')
    result = find("cake", scopes={"repos": world["scopes"]["repos"]}, log=None)
    assert result.scopes == ["repos"]


def test_logged_hits_keep_merged_ids(world):
    find(
        "svg widget thumbnails",
        scope="repos,packages",
        scopes=world["scopes"],
        log=world["log"],
    )
    top = list(world["log"])[0]["hits"][0]
    assert set(top["ids"]) == {"widgetlib", "acme/widgetlib"} and "+" in top["kind"]


def test_git_origin_reads_the_origin_remote_only_and_follows_worktrees(tmp_path):
    from ir.find import git_origin

    repo = tmp_path / "pkg"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "config").write_text(
        '[remote "upstream"]\n\turl = https://github.com/other/dol\n'
        '[remote "origin"]\n\turl = git@gitlab.com:me/dol.git\n'
    )
    assert git_origin(repo) is None
    (repo / ".git" / "config").write_text(
        '[remote "upstream"]\n\turl = https://github.com/other/dol\n'
        '[remote "origin"]\n\turl = git@github.com:Me/Dol.git\n'
    )
    assert git_origin(repo) == "me/dol"
    wt_git = repo / ".git" / "worktrees" / "feature"
    wt_git.mkdir(parents=True)
    (wt_git / "commondir").write_text("../..\n")
    worktree = tmp_path / "feature"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {wt_git}\n")
    assert git_origin(worktree) == "me/dol"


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


def test_scopes_default_must_be_a_list(world):
    pytest.importorskip("tomllib" if _has_tomllib() else "tomli")
    from ir.scopes import default_scope_names

    (world["tmp"] / "scopes.toml").write_text('default = "repos"\n')
    with pytest.raises(ValueError, match="must be a list"):
        default_scope_names()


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
    rec = log_feedback(
        log, result.query_id, wanted=["acme/bakery"], found_elsewhere="by hand"
    )
    assert rec["kind"] == "feedback" and rec["wanted"] == ["acme/bakery"]


def test_misses_reports_failed_chains_and_feedback():
    from ir.querylog import log_find

    log = MemoryLog()
    a = log_find(
        log, query="acme", caller="bot", session="s", hits=[], outcome="zero", now=1000
    )
    log_find(
        log,
        query="acme corp",
        caller="bot",
        session="s",
        hits=[{"id": "x"}],
        outcome="hits",
        now=1100,
    )
    log_find(
        log,
        query="later",
        caller="bot",
        session="s",
        hits=[{"id": "y"}],
        outcome="hits",
        now=5000,
    )
    log_find(
        log,
        query="other person",
        caller="human",
        hits=[{"id": "z"}],
        outcome="hits",
        now=1050,
    )
    log_feedback(log, a["query_id"], wrong=["x"], now=1200)
    report = misses(log, since="1d", window="5m", now=6000)
    assert [r["query"] for r in report.failed] == ["acme"]
    assert [[r["query"] for r in c] for c in report.chains] == [["acme", "acme corp"]]
    assert report.feedback[0]["search"]["query"] == "acme"
    assert report.n_searches == 4 and report.n_misses == 2
    text = str(report)
    assert "reformulation chains (1)" in text and "wrong x" in text


def test_unrelated_successful_searches_are_not_a_chain():
    from ir.querylog import log_find

    log = MemoryLog()
    log_find(
        log,
        query="weather api",
        caller="cli",
        hits=[{"id": "a"}],
        outcome="hits",
        now=100,
    )
    log_find(
        log,
        query="pdf merge tool",
        caller="cli",
        hits=[{"id": "b"}],
        outcome="hits",
        now=130,
    )
    log_find(
        log,
        query="pdf merging library",
        caller="cli",
        hits=[{"id": "c"}],
        outcome="hits",
        now=160,
    )
    chains = misses(log, since="1d", now=200).chains
    assert [[r["query"] for r in c] for c in chains] == [
        ["pdf merge tool", "pdf merging library"]
    ]


def test_a_bare_window_is_seconds_and_a_generator_log_works():
    from ir.querylog import log_find

    log = MemoryLog()
    a = log_find(log, query="acme", caller="c", hits=[], outcome="zero", now=0)
    log_find(log, query="acme inc", caller="c", hits=[], outcome="zero", now=400)
    log_feedback(log, a["query_id"], wanted=["x"], now=90_000)
    assert misses(iter(list(log)), since="1d", window="300", now=90_100).chains == []
    report = misses(iter(list(log)), since="1h", window=500, now=90_100)
    assert report.feedback[0]["search"]["query"] == "acme"  # older than --since


def test_misses_window_excludes_old_records():
    from ir.querylog import log_find

    log = MemoryLog()
    log_find(log, query="old", hits=[], outcome="zero", caller="c", now=0)
    assert misses(log, since="1h", now=10_000).n_searches == 0


def test_jsonl_log_round_trips_and_skips_torn_lines(tmp_path):
    import stat

    log = JsonlLog(tmp_path / "private" / "q.jsonl")
    log.append({"kind": "find", "query_id": "q-1"})
    with log.path.open("a") as f:
        f.write('{"torn": ')  # a writer killed mid-line, no newline
    log.append({"kind": "find", "query_id": "q-2"})
    assert [r["query_id"] for r in log] == ["q-1", "q-2"]
    if os.name == "posix":  # Windows has no POSIX permission bits
        assert stat.S_IMODE(log.path.stat().st_mode) == 0o600


# --------------------------------------------------------------------------- #
# Case file evaluation
# --------------------------------------------------------------------------- #


def test_evaluate_find_counts_a_merged_result_for_every_gold_id(world):
    cases = [
        FindCase(
            "svg widget thumbnails", ("acme/widgetlib", "widgetlib"), "repos,packages"
        ),
        FindCase("cake recipes oven", ("acme/bakery",), "repos"),
    ]
    report = evaluate_find(cases, k=3, scopes=world["scopes"])
    assert report.mrr == 1.0 and report.recall_at_k == 1.0
    assert [r["rank"] for r in report.rows] == [1, 1]
    assert list(world["log"]) == []  # evaluation never logs


def test_alias_targets_score_once_and_unbuilt_cases_are_unscored(world):
    cases = [
        FindCase("cake recipes oven", (("acme/bakery", "bakery"),), "repos"),
        FindCase(
            "svg widget thumbnails", (("acme/widgetlib", "widgetlib"),), "packages"
        ),
        FindCase("cake", (("x",),), "ghosts"),
        FindCase("nothing expected", (), "repos"),
    ]
    report = evaluate_find(cases, k=3, scopes=world["scopes"])
    assert report.n_scored == 2
    assert report.mrr == 1.0 and report.recall_at_1 == 1.0
    assert [r["unscored"] for r in report.rows][2:] == [
        "not built here: ghosts",
        "no gold",
    ]


def test_shipped_case_file_loads_and_holds_public_ids_only():
    from ir.find import load_find_cases

    cases = load_find_cases("shipped")
    ids = [i for c in cases for t in c.gold for i in t]
    assert cases and all(len(t) == 2 for c in cases for t in c.gold)
    assert all(i.startswith("i2mint/") or "/" not in i for i in ids)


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
    cases.write_text(
        json.dumps({"query": "cake recipes", "gold": ["acme/bakery"]}) + "\n"
    )
    assert "MRR=1.000" in cli.eval("find", str(cases), k=3)


def test_cli_find_error_prints_json_and_exits_nonzero(cli_world, monkeypatch, capsys):
    def broken(*a, **kw):
        raise RuntimeError("boom")

    import ir.find  # the engine default is bound at definition: swap it there

    defaults = {**ir.find.find.__kwdefaults__, "search": broken}
    monkeypatch.setattr(ir.find.find, "__kwdefaults__", defaults)
    with pytest.raises(SystemExit) as exit_:
        cli.find("cake", json=True)
    assert exit_.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["outcome"] == "error" and out["query_id"]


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


# --------------------------------------------------------------------------- #
# Time budgets, exclusion, shipped defaults
# --------------------------------------------------------------------------- #


def _slow_for(slow_corpora, delay):
    """An engine that sleeps on the named corpora and answers the rest at once."""
    from ir.find import federated_discover

    def engine(corpora, query, *, k, mode):
        if {c.name for c in corpora} & set(slow_corpora):
            _WAKE.wait(delay)
        return federated_discover(corpora, query, k=k, mode=mode)

    return engine


def test_a_scope_over_budget_is_named_not_waited_on(world):
    import time as _time

    t0 = _time.monotonic()
    result = find(
        "cake",
        scope="repos,packages",
        scopes=world["scopes"],
        log=world["log"],
        search=_slow_for(["t_pkgs"], 5),
        budget_s=1.5,
    )
    assert _time.monotonic() - t0 < 4.5
    assert result.timed_out == ["packages"] and result.outcome == "hits"
    assert "over time budget" in result.note
    assert list(world["log"])[0]["timed_out"] == ["packages"]


def test_every_scope_over_budget_is_a_timeout_miss(world):
    result = find(
        "cake",
        scope="repos",
        scopes=world["scopes"],
        log=world["log"],
        search=_slow_for(["t_repos"], 3),
        budget_s=0.5,
    )
    assert result.outcome == "timeout" and result.hits == []
    assert misses(world["log"], since="1d").failed[0]["outcome"] == "timeout"


def test_a_scope_budget_applies_and_zero_means_no_limit(world):
    scopes = {**world["scopes"], "repos": Scope("repos", ("t_repos",), budget_s=0.3)}
    slow = _slow_for(["t_repos"], 1)
    assert find("cake", scope="repos", scopes=scopes, log=None, search=slow).timed_out
    assert not find(
        "cake", scope="repos", scopes=scopes, log=None, search=slow, budget_s=0
    ).timed_out


def test_one_failing_scope_does_not_cost_the_others(world):
    from ir.find import federated_discover

    def engine(corpora, query, *, k, mode):
        if corpora[0].name == "t_pkgs":
            raise RuntimeError("pkgs down")
        return federated_discover(corpora, query, k=k, mode=mode)

    result = find(
        "cake", scope="repos,packages", scopes=world["scopes"], log=None, search=engine
    )
    assert result.outcome == "hits" and "packages failed" in result.note


def test_excluded_paths_are_never_shown(world):
    result = find(
        "svg widget thumbnails",
        scope="packages",
        scopes=world["scopes"],
        log=world["log"],
        exclude=[str(world["pkg"])],
    )
    assert "widgetlib" not in [i for h in result.hits for i in h.ids]
    assert list(world["log"])[0]["n_excluded"] == 1


def test_exclude_defaults_to_the_install_exclude_file(world):
    (world["tmp"] / "config").mkdir(exist_ok=True)
    (world["tmp"] / "config" / "exclude").write_text(f"{world['pkg']}\n")
    result = find(
        "svg widget thumbnails", scope="packages", scopes=world["scopes"], log=None
    )
    assert "widgetlib" not in [i for h in result.hits for i in h.ids]


def test_shipped_default_scopes_leave_the_large_corpora_out():
    from ir.scopes import default_scope_names

    shipped = load_scopes(path=None)
    assert default_scope_names(scopes=shipped, path=None) == [
        "repos",
        "packages",
        "skills",
    ]
    assert shipped["research"].mode == "lexical"


def test_the_first_load_of_an_embedder_runs_alone(world, monkeypatch):
    """Two scopes on one model: the first search (the model load) is not concurrent."""
    import time as _time

    from ir import find as find_module
    from ir.find import federated_discover

    monkeypatch.setattr(find_module, "_WARM", set())
    active, peak, lock = [0], [0], threading.Lock()

    def engine(corpora, query, *, k, mode):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        _time.sleep(0.3)
        with lock:
            active[0] -= 1
        return federated_discover(corpora, query, k=k, mode=mode)

    result = find(
        "cake",
        scope="repos,packages",
        scopes=world["scopes"],
        log=None,
        search=engine,
        mode="hybrid",
    )
    assert result.outcome == "hits" and peak[0] == 1
    assert find_module._WARM  # later searches on this model run in parallel


def test_the_ledger_expands_find_only_once_it_names_a_query_word(world):
    from ir.synonyms import add_synonyms

    ledger = world["tmp"] / "config" / "synonyms.jsonl"
    scopes = {"repos": Scope("repos", ("t_repos",), mode="lexical")}
    plain = find("pastry", scope="repos", scopes=scopes, log=world["log"])
    assert "variants" not in plain.note and plain.outcome == "zero"
    add_synonyms(["pastry", "cake"], oneway=True, path=ledger)
    expanded = find("pastry", scope="repos", scopes=scopes, log=world["log"])
    assert expanded.hits[0].id == "acme/bakery"
    assert "'cake'" in expanded.note
    assert list(world["log"])[-1]["variants"] == ["cake"]
    off = find("pastry", scope="repos", scopes=scopes, log=None, formulate=None)
    assert off.outcome == "zero"


def test_a_markdown_hit_shows_its_frontmatter_description(world, tmp_path):
    agent = tmp_path / "reviewer.md"
    agent.write_text(
        "---\nname: reviewer\ndescription: >-\n  Reviews a built page from\n"
        "  phone and desktop screenshots.\n---\n\nStray body line about pixels.\n"
    )
    records = [
        {
            "id": "reviewer.md",
            "text": "Stray body line about pixels.",
            "path": str(agent),
        }
    ]
    ir.registry.register(
        "t_agents", "records", fetcher="unused:records", metadata_keys=["path"]
    )
    ir.build(
        ir.CorpusSource.from_records(
            name="t_agents", fetcher=lambda: records, metadata_keys=["path"]
        ),
        embedder="light",
    )
    scopes = {"agents": Scope("agents", ("t_agents",))}
    hit = find("pixels", scope="agents", scopes=scopes, log=None).hits[0]
    assert hit.description == "Reviews a built page from phone and desktop screenshots."


# --------------------------------------------------------------------------- #
# tiers: the thing whose id was typed comes first
# --------------------------------------------------------------------------- #


def _hits(*ids, **extra):
    return [FindHit(i, "k", i, **extra) for i in ids]


def _ordered(query, hits):
    return [h.id for h in order_by_tiers(query, hits)]


@pytest.mark.parametrize(
    "query, ids, expected",
    [
        # exact short id beats a longer id that fused higher
        ("dol", ["acme/dolphin", "acme/dol"], ["acme/dol", "acme/dolphin"]),
        # a unique prefix goes first
        ("bake", ["cooking", "bakery"], ["bakery", "cooking"]),
        # an ambiguous prefix promotes nothing by id; the title tier lists both
        ("widg", ["x", "widget-a", "widget-b"], ["widget-a", "widget-b", "x"]),
        # a sentence is not a lookup: the thing called ``run`` stays put
        ("how to run tests", ["pytest-notes", "run"], ["pytest-notes", "run"]),
        # ... unless a word in it is shaped like an identifier
        ("notes about py2mcp please", ["mcp", "py2mcp"], ["py2mcp", "mcp"]),
        ("", ["b", "a"], ["b", "a"]),
        # common file names and issue numbers are not short forms
        (
            "ir roadmap",
            ["t/ir/docs/plan.md", "t/z/docs/roadmap.md"],
            ["t/ir/docs/plan.md", "t/z/docs/roadmap.md"],
        ),
        # a short word must be a whole title word
        (
            "cli",
            ["argh", "client helpers", "a cli tool"],
            ["a cli tool", "argh", "client helpers"],
        ),
    ],
)
def test_order_by_tiers(query, ids, expected):
    assert _ordered(query, _hits(*ids)) == expected


def test_inside_a_tier_open_comes_before_closed_then_newest():
    hits = [
        FindHit("a/x", "k", "x", state="closed", time="2026-03-01"),
        FindHit("b/x", "k", "x", state="open", time="2026-01-01"),
        FindHit("c/x", "k", "x", state="open", time="2026-02-01"),
    ]
    assert _ordered("x", hits) == ["c/x", "b/x", "a/x"]


def test_an_undated_hit_is_not_taken_for_the_oldest():
    hits = [FindHit("x", "k", "x"), FindHit("a/x", "k", "x", time="2020-01-01")]
    assert _ordered("x", hits) == ["x", "a/x"]


def test_find_orders_the_merged_results_before_the_cut(world):
    def put_last_first(query, hits):
        return list(hits)[::-1]

    fused = find(
        "recipes oven", scope="repos", scopes=world["scopes"], log=None, order=None
    )
    cut = find(
        "recipes oven",
        scope="repos",
        scopes=world["scopes"],
        k=1,
        log=None,
        order=put_last_first,
    )
    assert len(fused.hits) > 1
    assert [h.id for h in cut.hits] == [fused.hits[-1].id]


def test_a_typed_id_is_found_even_when_retrieval_misses_it(world):
    def nothing_relevant(corpora, query, **kw):
        return ir.discover(
            list(corpora),
            "cake recipes flour",
            strategy="top_k",
            max_k=1,
            k=1,
            mode="lexical",
        )

    def ids(query="acme/widgetlib", **kw):
        result = find(
            query,
            scope="repos",
            scopes=world["scopes"],
            log=None,
            search=nothing_relevant,
            **kw,
        )
        return [h.id for h in result.hits]

    assert "acme/widgetlib" not in ids(lookup=None)
    assert ids()[0] == "acme/widgetlib"
    assert ids("where is acme/widgetlib please")[0] == "acme/widgetlib"
    assert "acme/widgetlib" not in ids("acme/widg")  # no prefix guessing


def test_a_failing_lookup_keeps_the_search_results(world):
    def broken(query, corpora, **kw):
        raise OSError("disk")

    result = find(
        "recipes oven", scope="repos", scopes=world["scopes"], log=None, lookup=broken
    )
    assert result.outcome == "hits" and "id lookup failed" in result.note
