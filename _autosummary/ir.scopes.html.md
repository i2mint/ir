# ir.scopes

Named search scopes: the words a person or an assistant uses instead of corpus names.

`ir find` asks “find X among my things” without naming corpora. A **scope** maps a
plain word (`repos`, `packages`, `research`) to the corpora that answer it. The
mapping is per-install configuration, with defaults shipped here:

> shipped defaults ([`DFLT_SCOPES`](#ir.scopes.DFLT_SCOPES))  <  `<config dir>/scopes.toml`

The config file (`~/.config/ir/scopes.toml`, or `$IR_SCOPES`) adds scopes or
replaces a shipped one wholesale, and may set which scopes a scope-less `find`
searches:

```default
default = ["repos", "packages", "research", "skills"]

[scopes.repos]
corpora = ["gh_repos"]
description = "GitHub repositories (ghir)"

[scopes.notes]
corpora = ["notes"]
mode = "lexical"            # optional: this scope's ranking mode (default hybrid)
budget_s = 10               # optional: seconds to wait for it (default 30; 0: no limit)
```

`all` means every *defined* scope (a built corpus that no scope names is not
searched: name it in a scope). A scope whose corpora are not built on this machine is
**skipped and named**, never an error: an install that has no session index still answers `find` over the rest. To
add a scope, register a corpus (`ir register notes records --records mod:attr`),
build it, and name it in the config.

```pycon
>>> scopes = load_scopes(path=None)
>>> scopes["repos"].corpora
('gh_repos',)
>>> resolve_scopes(["packages", "repos"], scopes=scopes)
['packages', 'gh_repos']
```

### Module Attributes

| [`ALL`](#ir.scopes.ALL)                 | The scope name that means "every defined scope".   |
|----------------------------------------------------------------------|----------------------------------------------------|
| [`DFLT_SCOPES`](#ir.scopes.DFLT_SCOPES)         | Shipped scopes.                                    |
| [`DFLT_DEFAULT_SCOPES`](#ir.scopes.DFLT_DEFAULT_SCOPES) | the small, fast ones.                              |

### Functions

| [`corpus_kinds`](#ir.scopes.corpus_kinds)(scopes, scope_names)                | `{corpus: scope}`: the first requested scope naming each corpus (its "kind").       |
|---------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`default_scope_names`](#ir.scopes.default_scope_names)(\*[, scopes, path])          | The scopes a scope-less `find` searches.                                            |
| [`expand_scope_names`](#ir.scopes.expand_scope_names)(names, \*, scopes[, default]) | Scope names with `all` expanded and an empty request replaced by `default`.         |
| [`load_config`](#ir.scopes.load_config)([path])                              | The raw scopes config (`{}` when the file is absent; `path=None` skips it).         |
| [`load_scopes`](#ir.scopes.load_scopes)(\*[, path])                          | Shipped scopes overlaid with the config file's (`path=None`: shipped only).         |
| [`resolve_scopes`](#ir.scopes.resolve_scopes)(names, \*[, scopes, default])     | The corpora of the named scopes, deduplicated, in scope then corpus order.          |
| [`scopes_path`](#ir.scopes.scopes_path)()                                    | Where the per-install scopes config lives (`$IR_SCOPES` or `<config>/scopes.toml`). |
| [`split_names`](#ir.scopes.split_names)(names)                               | `"a, b"` or `["a", "b"]` -> `["a", "b"]` (`None` -> `[]`).                          |

### Classes

| [`Scope`](#ir.scopes.Scope)(name, corpora[, description, mode, ...])   | A named set of corpora (`corpora` in priority order, used for rank ties).   |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|

### ir.scopes.ALL *= 'all'*

The scope name that means “every defined scope”.

### ir.scopes.DFLT_DEFAULT_SCOPES *= ('repos', 'packages', 'skills')*

the
small, fast ones. Research and sessions are large and hold working notes; ask for
them by name (`--scope research`).

* **Type:**
  The scopes a scope-less `find` searches when the config sets no `default`

### ir.scopes.DFLT_SCOPES *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Scope](#ir.scopes.Scope)]* *= {'packages': Scope(name='packages', corpora=('packages',), description='local packages and repos on disk', mode=None, budget_s=None, visibility=None), 'repos': Scope(name='repos', corpora=('gh_repos',), description='GitHub repositories, cloned or not (ghir)', mode=None, budget_s=None, visibility=None), 'research': Scope(name='research', corpora=('reports', 'agent_work'), description='reports and research notes', mode='lexical', budget_s=None, visibility=None), 'sessions': Scope(name='sessions', corpora=('session_synopses',), description='past agent sessions', mode='lexical', budget_s=None, visibility=None), 'skills': Scope(name='skills', corpora=('skills', 'agents'), description='agent skills and subagents', mode=None, budget_s=None, visibility=None)}*

Shipped scopes. Corpus names are the ones ir’s presets and its known record
providers register (`gh_repos` is registered by `ghir refresh`); a corpus this
install has not built is skipped at search time.

### *class* ir.scopes.Scope(name, corpora, description='', mode=None, budget_s=None, visibility=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A named set of corpora (`corpora` in priority order, used for rank ties).

`mode` is the ranking mode for its corpora (`None`: the caller’s, else hybrid),
e.g. `"lexical"` for a scope served where no embedding model is installed.
`visibility` is the widest audience its corpora are for ([`ir.visibility`](ir.visibility.html.md#module-ir.visibility)).

### ir.scopes.corpus_kinds(scopes, scope_names)

`{corpus: scope}`: the first requested scope naming each corpus (its “kind”).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.scopes.default_scope_names(`*`, scopes=None, path=Ellipsis)

The scopes a scope-less `find` searches.

The config’s `default`; else the shipped [`DFLT_DEFAULT_SCOPES`](#ir.scopes.DFLT_DEFAULT_SCOPES) that are
defined; else every scope.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.scopes.expand_scope_names(names, `*`, scopes, default=None)

Scope names with `all` expanded and an empty request replaced by `default`.

Raises `ValueError` on an unknown scope, listing the known ones.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.scopes.load_config(path=Ellipsis)

The raw scopes config (`{}` when the file is absent; `path=None` skips it).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.scopes.load_scopes(`*`, path=Ellipsis)

Shipped scopes overlaid with the config file’s (`path=None`: shipped only).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Scope`](#ir.scopes.Scope)]

### ir.scopes.resolve_scopes(names, `*`, scopes=None, default=None)

The corpora of the named scopes, deduplicated, in scope then corpus order.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.scopes.scopes_path()

Where the per-install scopes config lives (`$IR_SCOPES` or `<config>/scopes.toml`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.scopes.split_names(names)

`"a, b"` or `["a", "b"]` -> `["a", "b"]` (`None` -> `[]`).

```pycon
>>> split_names("repos, packages")
['repos', 'packages']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
