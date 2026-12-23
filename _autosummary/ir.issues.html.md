# ir.issues

GitHub issues as records of a corpus, with the relations GitHub itself keeps between them.

An issue says more than its text: GitHub records which issues block it and which issue it
is a sub-issue of. [`issue_records()`](#ir.issues.issue_records) reads both, so that the issues can be searched
like any corpus and [`ir.links`](ir.links.html.md#module-ir.links) can walk from one to the next:

```default
source = ir.CorpusSource.from_github_issues(["acme/app", "acme/tool"], name="issues")
ir.build(source)
ir.ego("acme/app#12")                  # what blocks it, its parent, what mentions it
```

or, on the command line, `ir register issues issues --repos acme/app,acme/tool`.

GitHub is asked through its GraphQL API with the `gh` command and the account it is
signed in to. `ask=` replaces that: any `(query, variables) -> data` callable, such as
one that gives recorded answers.

### Module Attributes

| [`Ask`](#ir.issues.Ask)        | `(query, variables) -> the "data" of the answer`; raises when the answer is not whole.   |
|-------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`ISSUE_KEYS`](#ir.issues.ISSUE_KEYS) | The fields of a record kept as metadata of the indexed issue.                            |

### Functions

| [`ask_github`](#ir.issues.ask_github)(query, variables)                   | The `data` of GitHub's answer to a GraphQL `query`, asked with the `gh` command.      |
|-------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`issue_records`](#ir.issues.issue_records)(repos, \*[, allow_private, ask]) | One record per issue of `repos` (`owner/name`; a text may hold several, with commas). |

### Exceptions

| [`CannotBeSeen`](#ir.issues.CannotBeSeen)              | A repository that is not there, or that this account may not see.                                                                                                                    |
|----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`ReadInPart`](#ir.issues.ReadInPart)(message, data) | An answer that came with errors; `data` is what it holds all the same.                                                                                                               |
| [`Withheld`](#ir.issues.Withheld)                  | A repository that a corpus may not hold, or no longer: [`ir.registry.source_for()`](ir.registry.html.md#ir.registry.source_for) closes the corpus to others. |

### ir.issues.Ask

`(query, variables) -> the "data" of the answer`; raises when the answer is not whole.

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### *exception* ir.issues.CannotBeSeen

Bases: [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError), [`Withheld`](#ir.issues.Withheld)

A repository that is not there, or that this account may not see.

### ir.issues.ISSUE_KEYS *= ('github_issue', 'repo', 'number', 'title', 'url', 'state', 'labels', 'created_at', 'blocked_by', 'blocks', 'sub_issue_of', 'sub_issues')*

The fields of a record kept as metadata of the indexed issue.

### *exception* ir.issues.ReadInPart(message, data)

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

An answer that came with errors; `data` is what it holds all the same.

### *exception* ir.issues.Withheld

Bases: [`PermissionError`](https://docs.python.org/3/builtins/exceptions.html#PermissionError)

A repository that a corpus may not hold, or no longer: [`ir.registry.source_for()`](ir.registry.html.md#ir.registry.source_for) closes the corpus to others.

### ir.issues.ask_github(query, variables)

The `data` of GitHub’s answer to a GraphQL `query`, asked with the `gh` command.

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.issues.issue_records(repos, `*`, allow_private=False, ask=None)

One record per issue of `repos` (`owner/name`; a text may hold several, with commas).

Open and closed issues, without their comments and without pull requests. The relations
are lists of `owner/name#12`: `blocked_by`, `blocks`, `sub_issue_of` (one at
most) and `sub_issues`. The issue of a public repository does not name one of a
private repository there, as GitHub does not show it to everyone either; the private
one names both.

Raises when a repository cannot be read whole: a build drops what is missing from its
source, so half an answer would empty the index. Raises too for a private repository
unless `allow_private` is true: so one that turns private does not add its new issues to
a corpus that was opened to others while it was public. Both a private repository and
one that cannot be seen are [`Withheld`](#ir.issues.Withheld), whatever else went wrong, on which [`ir.registry.source_for()`](ir.registry.html.md#ir.registry.source_for)
closes the corpus to others; reading them without the registry closes nothing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]
