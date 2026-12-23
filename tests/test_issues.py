"""A corpus of GitHub issues with what blocks what, from recorded answers (#241). Invented repositories."""

import itertools
import json
import subprocess

import pytest

import ir
from ir import cli, registry
from ir.issues import ISSUE_KEYS, ask_github, issue_records
from ir.links import link_graph
from ir.related import related
from ir.visibility import visibility_of


def _end(name, *, private=False):
    repo, number = name.split("#")
    return {"number": int(number), "repository": {"nameWithOwner": repo, "isPrivate": private}}


def _many(names, **kw):
    ends = [n if n is None or isinstance(n, dict) else _end(n) for n in names]
    return {"totalCount": len(ends), "nodes": ends, **kw}


def _issue(number, title, body="", *, repo="acme/app", state="OPEN", parent=None, labels=(), **related):
    return {
        "number": number, "title": title, "body": body, "state": state,
        "url": f"https://github.com/{repo}/issues/{number}", "createdAt": "2026-01-02T03:04:05Z",
        "labels": {"nodes": [{"name": x} for x in labels]},
        "parent": parent if parent is None or isinstance(parent, dict) else _end(parent),
        **{field: related.get(field, _many([])) for field in ("subIssues", "blockedBy", "blocking")},
    }


class GitHub:
    """Recorded answers: ``{repo: [page of issues, ...]}``."""

    def __init__(self, private=(), disabled=(), **pages):
        self.pages = {name.replace("__", "/"): p for name, p in pages.items()}
        self.private, self.disabled, self.asked = private, disabled, []

    def __call__(self, query, variables):
        repo = f"{variables['owner']}/{variables['name']}"
        self.asked.append((repo, variables["after"]))
        if repo not in self.pages:
            return {"repository": None}
        n, pages = int(variables["after"] or 0), self.pages[repo]
        more = n + 1 < len(pages)
        page = {"pageInfo": {"hasNextPage": more, "endCursor": str(n + 1)}, "nodes": pages[n]}
        page["totalCount"] = sum(map(len, pages))
        flags = {"isPrivate": repo in self.private, "hasIssuesEnabled": repo not in self.disabled}
        return {"repository": {"nameWithOwner": repo, **flags, "issues": page}}


@pytest.fixture
def github():
    return GitHub(
        acme__app=[
            [
                _issue(1, "Offline mode", "The epic.", subIssues=_many(["acme/app#2", "acme/app#3"]), labels=["epic"]),
                _issue(2, "Cache the tiles", "Needs #3 and acme/tool#7.", blockedBy=_many(["acme/app#3", "acme/tool#7"])),
            ],
            [_issue(3, "Choose a store", "See [[Offline mode]].", state="CLOSED", parent="acme/app#1")],
        ],
        acme__tool=[[_issue(7, "Export", repo="acme/tool", blocking=_many(["acme/app#2"]))]],
    )


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("DATA", "CONFIG", "CACHE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name))
        monkeypatch.setenv(f"IR_{name}_DIR", str(tmp_path / name / "ir"))
    return tmp_path


def _build(github, repos="acme/app,acme/tool", name="issues"):
    registry.register(name, "issues", repos=repos, embedder="light")
    return ir.build(ir.CorpusSource.from_github_issues(repos, name=name, ask=github, embedder="light"))


def _links(graph):
    return {(x.src, x.type, x.dst) for x in graph.links}


def test_every_page_is_read(github):
    records = issue_records("acme/app, acme/tool", ask=github)
    assert [r["id"] for r in records] == ["acme/app#1", "acme/app#2", "acme/app#3", "acme/tool#7"]
    assert github.asked == [("acme/app", None), ("acme/app", "1"), ("acme/tool", None)]
    first, second, third, _ = records
    assert first["text"] == "# Offline mode\n\nThe epic." and first["labels"] == ["epic"]
    assert first["sub_issues"] == ["acme/app#2", "acme/app#3"] and third["sub_issue_of"] == ["acme/app#1"]
    assert second["blocked_by"] == ["acme/app#3", "acme/tool#7"] and third["state"] == "closed"
    assert set(ISSUE_KEYS) <= set(first)


@pytest.mark.parametrize("repos", ["", [], "acme", "acme/app/issues", "acme/app;x", "../app"])
def test_a_name_that_is_no_repository_is_refused_before_anything_is_asked(github, repos):
    with pytest.raises(ValueError):
        issue_records(repos, ask=github)
    assert github.asked == []


def test_a_repository_that_cannot_be_seen_stops_the_whole_read(github, world):
    corpus = _build(github)
    with pytest.raises(LookupError, match="acme/gone"):
        _build(github, "acme/app,acme/gone")
    assert len(ir.open_corpus("issues")) == len(corpus) > 0  # nothing was dropped


@pytest.mark.parametrize("cursors", ["x", "xy"])
def test_pages_that_lead_nowhere_are_not_read_for_ever(cursors):
    given = itertools.cycle(cursors)

    def ask(query, variables):
        page = {"totalCount": 0, "pageInfo": {"hasNextPage": True, "endCursor": next(given)}, "nodes": []}
        return {"repository": {"nameWithOwner": "acme/app", "isPrivate": False, "hasIssuesEnabled": True, "issues": page}}

    with pytest.raises(RuntimeError, match="twice"):
        issue_records("acme/app", ask=ask)


def test_an_answer_that_only_looks_whole_leaves_the_index_as_it_was(github, world):
    corpus = _build(github)
    github.disabled = ["acme/app"]
    with pytest.raises(LookupError, match="acme/app: its issues are switched off"):
        _build(github)
    github.disabled = []

    def fewer(query, variables):
        answer = github(query, variables)
        answer["repository"]["issues"]["nodes"] = []
        return answer

    with pytest.raises(RuntimeError, match="gave 0 of its 3 issues"):
        _build(fewer)
    assert len(ir.open_corpus("issues")) == len(corpus) > 0


def test_a_repository_that_turned_private_adds_nothing(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app,acme/tool", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")
    github.private = ["acme/app"]
    github.pages["acme/app"][1].append(_issue(4, "Umbrella plan", parent=_end("acme/plans#4", private=True)))
    with pytest.raises(PermissionError, match="--allow-private"):
        cli.build("work")
    ids = [node.partition(":")[2] for node in link_graph("work").nodes]
    assert "acme/app#1" in ids and not {"acme/app#4", "acme/plans#4"} & set(ids)
    cli.register("work", "issues", repos="acme/app,acme/tool", embedder="light", allow_private=True)
    cli.build("work")
    assert "work:acme/app#4" in link_graph("work").nodes
    assert visibility_of("work") == "owner"  # another definition: to be labelled again
    with pytest.raises(ValueError, match="--allow-private"):
        cli.register("other", "files", root=".", allow_private=True)


@pytest.mark.parametrize("gone", ["private", "not to be seen"])
def test_a_repository_that_turned_private_closes_its_corpus(github, world, monkeypatch, gone):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app,acme/tool", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")
    pages = dict(github.pages)
    if gone == "private":
        github.private = ["acme/app"]
    else:
        del github.pages["acme/app"]
    with pytest.raises(PermissionError):
        cli.build("work")
    assert visibility_of("work") == "owner"
    with pytest.raises(LookupError):
        ir.search("work", "offline", mode="lexical", audience="public")
    assert not link_graph(audience="public").nodes
    assert ir.search("work", "offline", mode="lexical")  # its owner's still
    with pytest.raises(ValueError, match="build it"):
        registry.set_visibility("work", "public")
    github.private, github.pages = [], pages
    cli.build("work")
    assert visibility_of("work") == "public"


def test_an_answer_that_fails_for_another_reason_closes_nothing(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")

    def down(*_):
        raise RuntimeError("GitHub does not answer")

    monkeypatch.setattr("ir.issues.ask_github", down)
    with pytest.raises(RuntimeError, match="does not answer"):
        cli.build("work")
    assert visibility_of("work") == "public"


@pytest.mark.parametrize("first", [LookupError("switched off"), RuntimeError("HTTP 502")])
def test_a_private_repository_after_one_that_fails_closes_the_corpus(github, world, monkeypatch, first):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app,acme/tool", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")

    def ask(query, variables):
        if variables["name"] == "app":
            raise first
        return github(query, variables)

    monkeypatch.setattr("ir.issues.ask_github", ask)
    with pytest.raises(type(first), match=str(first)):
        cli.build("work")
    assert visibility_of("work") == "public"
    github.private = ["acme/tool"]
    with pytest.raises(PermissionError, match="acme/tool is private"):
        cli.build("work")
    assert visibility_of("work") == "owner"


def test_a_private_repository_in_an_answer_with_errors_closes_the_corpus(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")
    answer = {
        "data": {"repository": {"nameWithOwner": "acme/app", "isPrivate": False}},
        "errors": [{"type": "FORBIDDEN", "path": ["repository", "issues", "nodes", 0, "parent"], "message": "no"}],
    }

    def run(command, **kw):
        return subprocess.CompletedProcess(command, 1, stdout=json.dumps(answer), stderr="gh: no")

    monkeypatch.setattr("ir.issues.ask_github", ask_github)
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="gh: no"):
        cli.build("work")
    assert visibility_of("work") == "public"
    answer["data"]["repository"]["isPrivate"] = True
    with pytest.raises(PermissionError, match="acme/app is private"):
        cli.build("work")
    assert visibility_of("work") == "owner"
    with pytest.raises(RuntimeError, match="gh: no"):  # half of what it may hold is not read as all
        issue_records("acme/app", allow_private=True)


def test_a_repository_that_gh_does_not_find_closes_its_corpus(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")
    monkeypatch.setattr("ir.issues.ask_github", ask_github)
    error = {"type": "RATE_LIMITED", "path": ["repository"], "message": "Slow down"}
    answer = {"data": {"repository": None}, "errors": [error]}

    def run(command, **kw):  # as gh does: the answer, a message, and a failure
        return subprocess.CompletedProcess(command, 1, stdout=json.dumps(answer), stderr="gh: " + error["message"])

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="Slow down"):
        cli.build("work")
    assert visibility_of("work") == "public"
    error.update(type="NOT_FOUND", message="Could not resolve to a Repository with the name 'acme/app'.")
    with pytest.raises(LookupError, match="acme/app: no such repository"):
        cli.build("work")
    assert visibility_of("work") == "owner"


def test_a_corpus_that_was_never_built_gets_no_index_when_it_is_refused(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    github.private = ["acme/app"]
    cli.register("work", "issues", repos="acme/app", embedder="light")
    with pytest.raises(PermissionError):
        cli.build("work")
    assert not [path for path in world.rglob("*") if path.name == "work"]


def test_a_file_that_may_not_be_read_closes_nothing(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app", embedder="light")
    cli.build("work")
    registry.set_visibility("work", "public")

    def refused(*_):
        raise PermissionError("gh")

    monkeypatch.setattr("ir.issues.ask_github", refused)
    with pytest.raises(PermissionError):
        cli.build("work")
    assert visibility_of("work") == "public"


def test_what_github_leaves_out_is_said_or_passed_over():
    odd = _issue(1, "Odd", None, blockedBy={"totalCount": 0, "nodes": None}, blocking=None, parent={"number": 3, "repository": None})
    odd["labels"] = {"nodes": [None, {"name": "bug"}]}
    bare = {**_issue(2, "Bare"), "labels": None}
    with pytest.warns(UserWarning, match="an issue is hidden"):
        first, second = issue_records("acme/app", ask=GitHub(acme__app=[[odd, None, bare]]))
    assert first["text"] == "# Odd" and first["labels"] == ["bug"] and second["labels"] == []
    assert first["blocked_by"] == first["blocks"] == first["sub_issue_of"] == []
    with pytest.raises(LookupError, match="acme/app"):
        issue_records("acme/app", ask=lambda *_: None)


def test_the_case_of_a_name_does_not_make_two_issues(world):
    page = [_issue(1, "One", blockedBy=_many(["ACME/App#2"])), _issue(2, "Two"), _issue(3, "Three", "After Acme/APP#1.")]
    both = GitHub(acme__app=[page], ACME__App=[page])
    assert len(issue_records("acme/app,ACME/App", ask=both)) == 3
    _build(both, "ACME/App")
    assert _links(link_graph("issues")) == {
        ("issues:ACME/App#1", "blocked_by", "issues:ACME/App#2"),
        ("issues:ACME/App#3", "mentions", "issues:ACME/App#1"),
    }


def test_a_public_issue_does_not_name_a_private_one():
    secret = _end("acme/plans#4", private=True)
    ends = _many([secret, None, "acme/app#2"])
    page = [_issue(1, "Public", parent=secret, blockedBy=ends, blocking=ends, subIssues=ends)]
    [public] = issue_records("acme/app", ask=GitHub(acme__app=[page]))
    assert public["sub_issue_of"] == []
    assert public["blocked_by"] == public["blocks"] == public["sub_issues"] == ["acme/app#2"]
    [private] = issue_records("acme/app", allow_private=True, ask=GitHub(private=["acme/app"], acme__app=[page]))
    assert private["sub_issue_of"] == ["acme/plans#4"]


def test_relations_that_were_not_all_read_are_said():
    page = [_issue(1, "Epic", subIssues=_many(["acme/app#2"], totalCount=80))]
    with pytest.warns(UserWarning, match="acme/app#1: only 50 of its 80 subIssues"):
        issue_records("acme/app", ask=GitHub(acme__app=[page]))


def test_a_repository_named_twice_gives_each_issue_once(github):
    renamed = lambda query, v: github(query, {**v, "name": "app"})
    with pytest.warns(UserWarning, match="acme/old-app is now acme/app"):
        assert len(issue_records(["acme/app", "acme/old-app", "acme/app"], ask=renamed)) == 3


def test_the_graph_has_what_github_records(github, world):
    _build(github)
    graph = link_graph("issues")
    a, t = "issues:acme/app#", "issues:acme/tool#7"
    assert _links(graph) == {
        (f"{a}2", "part_of", f"{a}1"),
        (f"{a}3", "part_of", f"{a}1"),  # said by both ends, kept once
        (f"{a}2", "blocked_by", f"{a}3"),
        (f"{a}2", "blocked_by", t),  # "Needs #3" in the text adds no second link
        (f"{a}3", "mentions", "wiki:Offline mode"),  # an issue is no page of a wiki
    }
    assert graph.nodes[f"{a}1"]["kind"] == "issue" and graph.nodes[f"{a}1"]["title"] == "Offline mode"
    for name in ("acme/app#2", "ACME/App#2", "https://github.com/acme/app/issues/2", "Cache the tiles"):
        assert graph.resolve(name) == f"{a}2"


def test_one_end_is_enough(github, world):
    _build(github, "acme/tool")
    assert _links(link_graph("issues")) == {("github:acme/app#2", "blocked_by", "issues:acme/tool#7")}


def test_a_document_that_names_an_issue_leads_to_it(github, world):
    _build(github)
    notes = ir.CorpusSource.from_mapping({"plan": "# Plan\n\nAfter Acme/App#2, see [[Export]]."}, name="notes", embedder="light")
    registry.register("notes", "files", root=str(world))
    ir.build(notes)
    graph = link_graph("issues,notes")
    assert ("notes:plan", "mentions", "issues:acme/app#2") in _links(graph)
    assert ("notes:plan", "mentions", "wiki:Export") in _links(graph)
    found = graph.ego("acme/app#2")
    assert {n["id"] for n in found["nodes"]} >= {"notes:plan", "issues:acme/app#3", "issues:acme/tool#7"}


def test_an_issue_in_two_corpora_is_one_thing(github, world):
    _build(github)
    _build(github, "acme/tool", name="tools")
    graph = link_graph("issues,tools")
    assert _links(graph) == _links(link_graph("issues"))  # none twice, none from the other corpus
    assert not any(node["ambiguous"] for node in graph.nodes.values())
    for name in ("acme/tool#7", "tools:acme/tool#7", "Export", "https://github.com/acme/tool/issues/7"):
        assert graph.resolve(name) == "issues:acme/tool#7"
    found = related("Export", graph=graph)
    assert "Export" not in [item["title"] for item in found["related"]]


def test_a_bare_number_in_an_issue_is_of_its_own_repository(world):
    page = [_issue(1, "One", "After #2, `#3` and #1.")]
    _build(GitHub(acme__app=[page]), "acme/app")
    assert _links(link_graph("issues")) == {("issues:acme/app#1", "mentions", "github:acme/app#2")}


def test_an_issue_is_read_again_when_what_blocks_it_changes(github, world):
    _build(github)
    github.pages["acme/app"][0][1]["blockedBy"] = _many(["acme/tool#7"])
    _build(github)
    assert ("issues:acme/app#2", "blocked_by", "issues:acme/app#3") not in _links(link_graph("issues"))


def test_a_corpus_of_issues_is_registered_by_name(github, world, monkeypatch):
    monkeypatch.setattr("ir.issues.ask_github", github)
    cli.register("work", "issues", repos="acme/app, acme/tool", embedder="light")
    assert registry.get("work")["params"] == {"repos": ["acme/app", "acme/tool"]}
    assert cli.build("work").startswith("built 'work'")
    assert "Choose a store" in cli.neighbors("acme/app#2", types="blocked_by")
    assert registry.policy_for("work").reindex.on == "interval"
    for kind, repos in (("issues", None), ("files", "acme/app")):
        with pytest.raises(ValueError, match="--repos"):
            cli.register("other", kind, repos=repos, root=".")


def test_github_is_asked_with_gh(monkeypatch):
    calls = []

    def run(command, *, input, **kw):
        calls.append((command, json.loads(input)))
        return subprocess.CompletedProcess(command, 0, stdout='{"data": {"x": 1}}', stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert ask_github("query", {"owner": "acme", "after": None}) == {"x": 1}
    assert calls == [(["gh", "api", "graphql", "--input", "-"], {"query": "query", "variables": {"owner": "acme"}})]


@pytest.mark.parametrize(
    "outcome, says",
    [
        (FileNotFoundError(), "needs the `gh` command"),
        (subprocess.TimeoutExpired("gh", 60), "no answer in 60 s"),
        (subprocess.CompletedProcess("gh", 1, stdout='{"data": {}}', stderr="gh: HTTP 502"), "HTTP 502"),
        (subprocess.CompletedProcess("gh", 1, stdout="<html>", stderr="gh: HTTP 504"), "HTTP 504"),
        (subprocess.CompletedProcess("gh", 0, stdout='{"data": null}', stderr=""), "not whole"),
        (subprocess.CompletedProcess("gh", 0, stdout='{"data": {"repository": null}}', stderr=""), "not whole"),
        (
            subprocess.CompletedProcess("gh", 0, stdout='{"data": {"x": 1}, "errors": [{"message": "no"}]}', stderr=""),
            "not whole",
        ),
    ],
)
def test_half_an_answer_is_none(monkeypatch, outcome, says):
    def run(*args, **kw):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match=says):
        ask_github("query", {})
