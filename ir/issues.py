"""GitHub issues as records of a corpus, with the relations GitHub itself keeps between them.

An issue says more than its text: GitHub records which issues block it and which issue it
is a sub-issue of. :func:`issue_records` reads both, so that the issues can be searched
like any corpus and :mod:`ir.links` can walk from one to the next::

    source = ir.CorpusSource.from_github_issues(["acme/app", "acme/tool"], name="issues")
    ir.build(source)
    ir.ego("acme/app#12")                  # what blocks it, its parent, what mentions it

or, on the command line, ``ir register issues issues --repos acme/app,acme/tool``.

GitHub is asked through its GraphQL API with the ``gh`` command and the account it is
signed in to. ``ask=`` replaces that: any ``(query, variables) -> data`` callable, such as
one that gives recorded answers.
"""

from __future__ import annotations

import json
import re
import subprocess
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping
from itertools import islice
from typing import Any

#: ``(query, variables) -> the "data" of the answer``; raises when the answer is not whole.
Ask = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]

#: The fields of a record kept as metadata of the indexed issue.
ISSUE_KEYS = (
    "github_issue",
    "repo",
    "number",
    "title",
    "url",
    "state",
    "labels",
    "created_at",
    "blocked_by",
    "blocks",
    "sub_issue_of",
    "sub_issues",
)

#: Issues per question, and how many of each relation are read with an issue.
_PAGE = 50
_MAX_RELATED = 50
#: Seconds to wait for one answer.
_TIMEOUT = 60

_REPO = re.compile(r"[A-Za-z0-9][\w-]{0,99}/[\w.-]{1,100}")

_ISSUE = "number repository { nameWithOwner isPrivate }"
_QUERY = f"""
query($owner: String!, $name: String!, $after: String) {{
  repository(owner: $owner, name: $name) {{
    nameWithOwner
    isPrivate
    hasIssuesEnabled
    issues(first: {_PAGE}, after: $after, orderBy: {{field: CREATED_AT, direction: ASC}}) {{
      totalCount
      pageInfo {{ hasNextPage endCursor }}
      nodes {{
        number title body url state createdAt
        labels(first: 30) {{ nodes {{ name }} }}
        parent {{ {_ISSUE} }}
        subIssues(first: {_MAX_RELATED}) {{ totalCount nodes {{ {_ISSUE} }} }}
        blockedBy(first: {_MAX_RELATED}) {{ totalCount nodes {{ {_ISSUE} }} }}
        blocking(first: {_MAX_RELATED}) {{ totalCount nodes {{ {_ISSUE} }} }}
      }}
    }}
  }}
}}
"""


class Withheld(PermissionError):
    """A repository that a corpus may not hold, or no longer: :func:`ir.registry.source_for` closes the corpus to others."""


class ReadInPart(RuntimeError):
    """An answer that came with errors; ``data`` is what it holds all the same."""

    def __init__(self, message: str, data: Mapping[str, Any]):
        super().__init__(message)
        self.data = data


class CannotBeSeen(LookupError, Withheld):
    """A repository that is not there, or that this account may not see."""


def issue_records(
    repos: str | Iterable[str], *, allow_private: bool = False, ask: Ask | None = None
) -> list[dict[str, Any]]:
    """One record per issue of ``repos`` (``owner/name``; a text may hold several, with commas).

    Open and closed issues, without their comments and without pull requests. The relations
    are lists of ``owner/name#12``: ``blocked_by``, ``blocks``, ``sub_issue_of`` (one at
    most) and ``sub_issues``. The issue of a public repository does not name one of a
    private repository there, as GitHub does not show it to everyone either; the private
    one names both.

    Raises when a repository cannot be read whole: a build drops what is missing from its
    source, so half an answer would empty the index. Raises too for a private repository
    unless ``allow_private`` is true: so one that turns private does not add its new issues to
    a corpus that was opened to others while it was public. Both a private repository and
    one that cannot be seen are :class:`Withheld`, whatever else went wrong, on which :func:`ir.registry.source_for`
    closes the corpus to others; reading them without the registry closes nothing.
    """
    ask = ask or ask_github
    names = [r.strip() for r in (repos.split(",") if isinstance(repos, str) else repos)]
    names = list(dict.fromkeys(name for name in names if name))
    if not names:
        raise ValueError("name at least one repository, as owner/name")
    if wrong := [name for name in names if not _REPO.fullmatch(name)]:
        raise ValueError(f"not a repository's owner/name: {', '.join(wrong)}")
    records, failed = [], None
    for name in names:
        issues = _issues_of(name, ask, allow_private=allow_private)
        try:
            # (after a failure, only whether the others may still be read)
            records += issues if failed is None else [*islice(issues, 1)]
        except Withheld:
            raise
        except (LookupError, RuntimeError) as error:
            failed = failed or error
    if failed is not None:
        raise failed
    # (a renamed repository answers to both its names)
    return list({record["id"].lower(): record for record in records}.values())


def _issues_of(repo: str, ask: Ask, *, allow_private: bool) -> Iterator[dict[str, Any]]:
    """The records of one repository, page after page."""
    owner, name = repo.split("/")
    after, more, seen, n_read = None, True, set(), 0
    while more:
        failed = None
        try:
            found = ask(_QUERY, {"owner": owner, "name": name, "after": after})
        except ReadInPart as error:
            found, failed = error.data, error
        found = (found or {}).get("repository")
        if failed and (allow_private or not (found or {}).get("isPrivate")):
            raise failed
        if not found:
            raise CannotBeSeen(
                f"{repo}: no such repository, or this account cannot see it"
            )
        if found["isPrivate"] and not allow_private:
            raise Withheld(
                f"{repo} is private: say that the corpus may hold it, with `ir register "
                "NAME issues --repos ... --allow-private` (allow_private=True in Python)"
            )
        if not found["hasIssuesEnabled"]:
            raise LookupError(f"{repo}: its issues are switched off on GitHub")
        if after is None and found["nameWithOwner"].lower() != repo.lower():
            warnings.warn(
                f"{repo} is now {found['nameWithOwner']}: register that name, since what "
                "names an issue by the old one does not lead to it",
                stacklevel=2,
            )
        issues = found["issues"]
        for issue in issues["nodes"]:
            n_read += 1
            if issue is None:
                warnings.warn(
                    f"{repo}: an issue is hidden from this account", stacklevel=2
                )
            else:
                yield _record(issue, found)
        more, after = issues["pageInfo"]["hasNextPage"], issues["pageInfo"]["endCursor"]
        if more and (after is None or after in seen):
            raise RuntimeError(f"{repo}: GitHub gave the same page of issues twice")
        seen.add(after)
    if n_read < issues["totalCount"]:
        raise RuntimeError(
            f"{repo}: GitHub gave {n_read} of its {issues['totalCount']} issues"
        )


def _record(issue: Mapping[str, Any], repo: Mapping[str, Any]) -> dict[str, Any]:
    """The record of one issue, as GitHub's answer gives it."""
    id_ = f"{repo['nameWithOwner']}#{issue['number']}"

    def related(field: str) -> list[str]:
        ends = issue[field] or {"totalCount": 0, "nodes": []}
        if ends["totalCount"] > _MAX_RELATED:
            warnings.warn(
                f"{id_}: only {_MAX_RELATED} of its {ends['totalCount']} {field} were read",
                stacklevel=2,
            )
        return names(ends["nodes"] or [])

    def names(ends: Iterable[Mapping[str, Any] | None]) -> list[str]:
        return [
            f"{end['repository']['nameWithOwner']}#{end['number']}"
            for end in ends
            if end and end["repository"]  # what this account cannot see is null
            if repo["isPrivate"] or not end["repository"]["isPrivate"]
        ]

    return {
        "id": id_,
        "text": f"# {issue['title']}\n\n{issue['body'] or ''}".strip(),
        "github_issue": id_,
        "repo": repo["nameWithOwner"],
        "number": issue["number"],
        "title": issue["title"],
        "url": issue["url"],
        "state": issue["state"].lower(),
        "labels": [
            label["name"]
            for label in (issue["labels"] or {}).get("nodes") or ()
            if label
        ],
        "created_at": issue["createdAt"],
        "blocked_by": related("blockedBy"),
        "blocks": related("blocking"),
        "sub_issue_of": names([issue["parent"]]),
        "sub_issues": related("subIssues"),
    }


def _is_not_there(said: Mapping[str, Any]) -> bool:
    """Whether GitHub answered that there is no such repository, on which `gh` fails like on any error."""
    return (said.get("data") or {}).get("repository") is None and any(
        error.get("type") == "NOT_FOUND" and error.get("path") == ["repository"]
        for error in said.get("errors") or ()
    )


def ask_github(query: str, variables: Mapping[str, Any]) -> Mapping[str, Any]:
    """The ``data`` of GitHub's answer to a GraphQL ``query``, asked with the ``gh`` command."""
    sent = json.dumps(
        {"query": query, "variables": {k: v for k, v in variables.items() if v}}
    )
    try:
        done = subprocess.run(
            ["gh", "api", "graphql", "--input", "-"],
            input=sent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=_TIMEOUT,
        )
    except FileNotFoundError:
        raise RuntimeError(
            "reading GitHub issues needs the `gh` command, signed in: "
            "https://cli.github.com, then `gh auth login`"
        ) from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"GitHub gave no answer in {_TIMEOUT} s") from None
    try:
        said = json.loads(done.stdout)
        said["data"]  # an answer, not some other page
    except (ValueError, KeyError, TypeError):
        said = {}
    if _is_not_there(said):
        return {"repository": None}
    data = said.get("data") or {}
    if done.returncode or said.get("errors") or not data or None in data.values():
        why = done.stderr.strip()[:500] or "its answer is not whole"
        raise ReadInPart(f"GitHub could not be read: {why}", data)
    return data
