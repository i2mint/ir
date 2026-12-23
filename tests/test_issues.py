"""A corpus of GitHub issues with what blocks what, from recorded answers (#241). Invented repositories."""

import json
import subprocess

import pytest

import ir
from ir import cli, registry
from ir.issues import ISSUE_KEYS, ask_github, issue_records
from ir.links import link_graph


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

    def __init__(self, private=(), **pages):
        self.pages = {name.replace("__", "/"): p for name, p in pages.items()}
        self.private, self.asked = private, []

    def __call__(self, query, variables):
        repo = f"{variables['owner']}/{variables['name']}"
        self.asked.append((repo, variables["after"]))
        if repo not in self.pages:
            return {"repository": None}
        n, pages = int(variables["after"] or 0), self.pages[repo]
        more = n + 1 < len(pages)
        page = {"pageInfo": {"hasNextPage": more, "endCursor": str(n + 1)}, "nodes": pages[n]}
        return {"repository": {"nameWithOwner": repo, "isPrivate": repo in self.private, "issues": page}}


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


def test_a_page_that_leads_nowhere_is_not_read_for_ever():
    page = {"pageInfo": {"hasNextPage": True, "endCursor": "x"}, "nodes": []}
    answer = {"repository": {"nameWithOwner": "acme/app", "isPrivate": False, "issues": page}}
    with pytest.raises(RuntimeError, match="twice"):
        issue_records("acme/app", ask=lambda *_: answer)


def test_a_public_issue_does_not_name_a_private_one():
    secret = _end("acme/plans#4", private=True)
    page = [_issue(1, "Public", parent=secret, blockedBy=_many([secret, None, "acme/app#2"]))]
    [public] = issue_records("acme/app", ask=GitHub(acme__app=[page]))
    assert public["sub_issue_of"] == [] and public["blocked_by"] == ["acme/app#2"]
    [private] = issue_records("acme/app", ask=GitHub(private=["acme/app"], acme__app=[page]))
    assert private["sub_issue_of"] == ["acme/plans#4"]


def test_relations_that_were_not_all_read_are_said():
    page = [_issue(1, "Epic", subIssues=_many(["acme/app#2"], totalCount=80))]
    with pytest.warns(UserWarning, match="acme/app#1: only 50 of its 80 subIssues"):
        issue_records("acme/app", ask=GitHub(acme__app=[page]))


def test_a_repository_named_twice_gives_each_issue_once(github):
    renamed = lambda query, v: github(query, {**v, "name": "app"})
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
    assert ("issues:acme/app#2", "blocked_by", "issues:acme/tool#7") in _links(graph)
    assert not any(node["ambiguous"] for node in graph.nodes.values())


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
