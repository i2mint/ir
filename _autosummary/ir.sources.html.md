# ir.sources

Defining a corpus source — an abstract strategy plus parameters.

A [`CorpusSource`](#ir.sources.CorpusSource) says *what* a corpus is and *how to keep it current*,
independent of how it is indexed or stored:

- `scope`            — a `Mapping[id -> raw]` enumerating the corpus (a dict,
  a `dol` file store, or any mapping). This is the “what is in the corpus” slot.
- `change_signal`    — `(id, raw) -> version_str`; default is the content
  hash. This is the “what counts as stale” slot, driving incremental reindex.
- `indexing_strategy`— how a raw item becomes filter fields + surfaces.
- `embedder`         — embedder spec (default: the decent local model).
- `metadata_of`      — optional `(id, raw) -> dict` of extra filter metadata.

Smart-default constructors cover the common ways to define a source:
`from_mapping()`, `from_files()`, `from_md_reports()`,
`from_skills()`, `from_packages()`, `from_records()`,
`from_mcp_tools()`, `from_github_issues()`.

### Module Attributes

| [`DFLT_EXCLUDE_DIRS`](#ir.sources.DFLT_EXCLUDE_DIRS)        | Directory names never descended into when walking a docs tree for reports.                                                                                                       |
|---------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_SESSIONS_SINCE_DAYS`](#ir.sources.DFLT_SESSIONS_SINCE_DAYS) | Default look-back window (days) for [`CorpusSource.from_claude_sessions()`](#ir.sources.CorpusSource.from_claude_sessions).                                                        |
| [`MIN_SCAN_FRACTION`](#ir.sources.MIN_SCAN_FRACTION)        | A skill re-scan finding less than this share of the cached index is incomplete.                                                                                                  |
| [`RESERVED_FIELDS`](#ir.sources.RESERVED_FIELDS)          | they say where a file is, what it holds.                                                                                                                                         |
| [`MCP_TOOL_PARAM_KEYS`](#ir.sources.MCP_TOOL_PARAM_KEYS)      | Fields a tool record may carry its parameter schema under, in lookup order: fastmcp's `parameters`, the MCP wire format's `inputSchema`, and the Anthropic API's `input_schema`. |
| [`REPORT_DOC_GLOBS`](#ir.sources.REPORT_DOC_GLOBS)         | The two per-project doc-tree roots reports are drawn from (relative globs).                                                                                                      |
| [`REPO_DOC_SUBDIRS`](#ir.sources.REPO_DOC_SUBDIRS)         | The doc-tree roots inside a repo (relative to the repo folder).                                                                                                                  |
| [`COMPANION_PREFIX`](#ir.sources.COMPANION_PREFIX)         | Folder-name prefix of a private companion repository at the projects root.                                                                                                       |
| [`DFLT_REPORT_PATTERN`](#ir.sources.DFLT_REPORT_PATTERN)      | File pattern of an extra report root that names none.                                                                                                                            |

### Functions

| [`check_front_matter_keys`](#ir.sources.check_front_matter_keys)(metadata_keys)          | The names `metadata_keys` keep fields under; raises when one cannot be used.      |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`content_hash_signal`](#ir.sources.content_hash_signal)(artifact_id, raw)           | Default change signal: a content hash of the raw payload.                         |
| [`iter_companion_repos`](#ir.sources.iter_companion_repos)(root)                      | Yield private companion repos `<root>/_name`: git repos named with a leading `_`. |
| [`iter_extra_report_files`](#ir.sources.iter_extra_report_files)(extra_roots, \*[, ...]) | Yield `(path, folder)` for the report files of the extra roots.                   |
| [`iter_pocket_repos`](#ir.sources.iter_pocket_repos)(root)                         | Yield repos one level deeper than usual: `<letter>/<pocket>/<repo>`.              |
| [`iter_report_doc_folders`](#ir.sources.iter_report_doc_folders)(root)                   | Yield each existing report doc folder under *root*.                               |
| [`mcp_tool_record`](#ir.sources.mcp_tool_record)(tool)                           | Normalize one duck-typed tool to `{name, description, parameters}`.               |
| [`mcp_tool_signal`](#ir.sources.mcp_tool_signal)(artifact_id, raw)               | Change signal for a tool: SHA-256 over `(name, description, parameters)`.         |
| [`package_repo_dirs`](#ir.sources.package_repo_dirs)([manifest])                   | Manifest package directories, then fleet repos the manifest does not name.        |
| [`records_change_signal`](#ir.sources.records_change_signal)(\*[, text_key, ...])      | Change signal for record dicts: covers the text **and** the stored metadata.      |
| [`report_exclude_reason`](#ir.sources.report_exclude_reason)(path, folder, \*[, ...])  | Why a `*.md` under *folder* is excluded from the reports corpus.                  |
| [`report_id`](#ir.sources.report_id)(path, root)                           | A report's id: relative to the projects root, else its absolute path.             |
| [`resolve_fetcher`](#ir.sources.resolve_fetcher)(fetcher)                        | Resolve a fetcher spec to a zero-argument callable returning records.             |

### Classes

| [`CorpusSource`](#ir.sources.CorpusSource)(name, scope[, ...])   | A corpus definition: scope + change signal + strategy + embedder.   |
|-------------------------------------------------------------------------------------|---------------------------------------------------------------------|

### ir.sources.COMPANION_PREFIX *= '_'*

Folder-name prefix of a private companion repository at the projects root.

### *class* ir.sources.CorpusSource(name, scope, indexing_strategy=WholeText(), change_signal=<function content_hash_signal>, embedder='default', metadata_of=None, definition=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A corpus definition: scope + change signal + strategy + embedder.

#### change_signal(raw)

Default change signal: a content hash of the raw payload.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### definition *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Which registered definition this is ([`ir.registry.definition_id()`](ir.registry.html.md#ir.registry.definition_id)), if it is one.
An index built from it can be opened to others, so a source that `dataclasses.replace`
makes of it with another scope or strategy needs `definition=None`.

#### *classmethod* from_claude_sessions(`*`, name='sessions', since=90, projects=None, include_full=False, include_session_title=True, max_sessions=None, root=None, fetcher=None, strategy=None, \*\*kwargs)

The user’s Claude Code session transcripts as a corpus (turn pairs).

Each artifact is one user→assistant turn pair; the default
[`ClaudeTurn`](ir.strategy.html.md#ir.strategy.ClaudeTurn) strategy indexes the user prompt and the
assistant’s end-of-turn summary as separate surfaces (target either with
`surfaces={"user_prompt"}` / `{"assistant_summary"}`). `include_full`
adds the full assistant text surface (off by default — the summary is the
signal). `include_session_title` (default on) also indexes one record per
session whose surface is the session’s persisted custom/AI title — a cheap
“what was this session about” surface. Scope defaults to the last `since`
days (a full-history build is heavy); narrow with `projects` (a cwd
substring or list) and `max_sessions`.

`fetcher` overrides the record source (each a mapping with
`user_prompt` / `assistant_summary` / … ) — a callable (inject a
test double to avoid the `priv` dependency) or a `"module:attr"`
reference ([`resolve_fetcher()`](#ir.sources.resolve_fetcher)), the form a registry entry can carry,
so another package can own the transcripts this corpus indexes. Otherwise
records come from `priv.claude_transcripts.turn_pair_records()`.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_documents(root, `*`, name=None, extensions=None, exclude=None, extract=None, cache=True, on_progress=None, strategy=None, \*\*kwargs)

A folder of PDF and Office documents as a corpus (text extracted, cached).

The counterpart of [`from_files()`](#ir.sources.CorpusSource.from_files) for binary documents: `extract` (default
the in-process converters of `contaix`/`dn`, no OCR, no LLM) turns each file into text; the text is
cached outside the folder by path, size and modification time, so a rebuild
re-extracts only changed files. `exclude` (`relative_path -> bool`) is
applied to folders and files before anything is opened. A file that cannot be
read is skipped, not fatal: see [`ir.documents.DocumentTexts`](ir.documents.html.md#ir.documents.DocumentTexts) (kept as
`source.scope`) and its `failures`.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_files(root, `*`, name=None, pattern='.\*\\\\.md$', exclude=None, strategy=None, metadata_keys=None, id_key=None, exclude_nested_repos=False, \*\*kwargs)

A directory tree of text files as a corpus (lazy `dol` scope).

A file that cannot be read (not UTF-8, no permission) or a sub-folder that cannot
be listed is skipped, not fatal, and what was indexed of it before stays: see
[`ir.text_files.ReadableTexts`](ir.text_files.html.md#ir.text_files.ReadableTexts) (kept as `source.scope`) and its
`failures`. When most files cannot be read, the build fails. So it does when
`root` is missing or cannot be listed, unless nothing is indexed yet.

`exclude_nested_repos` leaves out each folder under `root` that is a git
repository or a worktree of one (`root` itself may be one).

`metadata_keys` names the fields of each file’s front matter to keep as
metadata a search can filter on: `"tags"`, `"description=about"` (renamed)
or `"url=https://example.org/{name}"` (a pattern); see
[`ir.front_matter`](ir.front_matter.html.md#module-ir.front_matter). `id_key` names the one that is the artifact’s id
(default, and for a file without it: its path under `root`). Two files of one
id are an error. With either, the files are read when the source is made, and a
`strategy` such as [`Fields`](ir.strategy.html.md#ir.strategy.Fields) reads by name the fields kept,
and the whole file as `text`.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_github_issues(repos, `*`, name='issues', allow_private=False, ask=None, \*\*kwargs)

The issues of GitHub repositories, with what blocks what and which is part of which.

`repos` are `owner/name`. The text is the title and the body, without the
comments; an issue is read again when these, its labels, its state or its relations
change. A private repository needs `allow_private=True`. [`ir.links`](ir.links.html.md#module-ir.links) follows the relations. Asks GitHub with the `gh` command
unless `ask` answers instead (see [`ir.issues`](ir.issues.html.md#module-ir.issues)).

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_mapping(mapping, `*`, name, strategy=None, \*\*kwargs)

Any mapping `{id -> raw}` (dict, `dol` store) as a corpus.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_mcp_tools(tools, `*`, name='tools', strategy=None, \*\*kwargs)

A catalogue of MCP tools as a corpus, for tool search.

Each tool is indexed on `name + description` only, through the
[`Skill`](ir.strategy.html.md#ir.strategy.Skill) strategy: its parameter schema never enters
the embedded text (ir_02 §4, “the body carries no retrieval
responsibility”). The schema still drives invalidation, through
[`mcp_tool_signal()`](#ir.sources.mcp_tool_signal), so a changed schema re-embeds the tool. Its
top-level argument names ride along as the `param_names` metadata of
every hit, so a caller can see what a tool takes without loading it.

`tools` is an iterable of tool records, a `{name: tool}` mapping (the
key names a record that has no `name`; a record’s own name wins), or
a fetcher (a zero-argument callable or a `"module:attr"` reference,
see [`resolve_fetcher()`](#ir.sources.resolve_fetcher)). A record is duck-typed (see
[`mcp_tool_record()`](#ir.sources.mcp_tool_record)), so `ir` takes no MCP dependency; an adapter
for a specific client lives with the consumer. Tool names are the
artifact ids and must be unique: namespace them (`"server.tool"`)
before merging several servers’ catalogues.

```pycon
>>> src = CorpusSource.from_mcp_tools(
...     [{"name": "ping", "description": "Check the server is up"}]
... )
>>> plan = src.indexing_strategy.decompose("ping", src.scope["ping"])
>>> print(plan.surfaces[0].text)
ping

Check the server is up
```

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_md_reports(`*`, name='reports', projects_root=None, strategy=None, recursive=True, exclude_dirs=None, extra_roots=None, \*\*kwargs)

Markdown reports under projects’ `docs/` and `misc/docs/` trees.

Walks each `*/*/docs` and `*/*/misc/docs` folder, and those of
pocket repos (`i/_zodals/<repo>/docs`, see [`iter_pocket_repos()`](#ir.sources.iter_pocket_repos)) and
root-level private companions (`_name/docs`, see [`iter_companion_repos()`](#ir.sources.iter_companion_repos)), **recursively**
(`recursive=True`, default) so reports nested one or more levels deep —
`docs/research/…`, `docs/decisions/…`, `docs/adr/…` — are indexed,
not just files sitting directly in the folder. Pass `recursive=False`
for the old shallow (top-level-only) behavior.

Excludes ALL-CAPS filenames (README/CLAUDE/MEMORY/SKILL…) and any file
under a vendored/hidden directory (`exclude_dirs`, default
[`DFLT_EXCLUDE_DIRS`](#ir.sources.DFLT_EXCLUDE_DIRS); a dotted directory is always skipped). Each
record is a project-tagged document; ids are paths relative to the
projects root.

Folders named in the local `ir` exclude file are left out.

`extra_roots` adds folders outside the doc trees (a root that is missing or
cannot be listed fails the build; see
[`iter_extra_report_files()`](#ir.sources.iter_extra_report_files)). The same filename and folder rules apply,
plus the local `ir` exclude file; a file under the projects root keeps
its relative id, any other is known by its absolute path, and its project
is the root’s folder name.

A report that cannot be opened is skipped and what was indexed of it stays, as in
[`from_files()`](#ir.sources.CorpusSource.from_files) (bytes that are not UTF-8 are left out of its text). Not so a
folder under the projects root that is missing or cannot be listed: its reports
leave the index. When it is the root itself, the build fails and the index stays.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_packages(`*`, name='packages', manifest=None, repos=None, exclude=None, readme_chars=20000, strategy=None, \*\*kwargs)

The local repos: the `.pth` manifest plus every fleet repo on disk.

`repos` overrides where the repo directories come from — a
zero-argument callable yielding directory paths, or a `"module:attr"`
reference ([`resolve_fetcher()`](#ir.sources.resolve_fetcher)). The default is
[`package_repo_dirs()`](#ir.sources.package_repo_dirs): manifest packages first, then the repos
`priv.layout.scan_fleet` finds under the letter dirs (JS/TS apps,
data repos), so a repo is findable whether or not it is a Python package.

`exclude` is a list of `fnmatch` patterns for repos never to read
(see [`ir.config.exclude_path()`](ir.config.html.md#ir.config.exclude_path)); the default is that local file’s
patterns, applied to every directory whatever `repos` yields.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_records(`*`, name, fetcher, strategy=None, metadata_keys=None, id_key='id', text_key='text', \*\*kwargs)

Records produced by a **named callable** as a corpus.

The generic, *persistable* counterpart of [`from_mapping()`](#ir.sources.CorpusSource.from_mapping): where
`from_mapping` takes an in-process object (so a registry entry cannot
name it), this takes a `fetcher` — a callable **or** a
`"module:attr"` import reference (see [`resolve_fetcher()`](#ir.sources.resolve_fetcher)) — so a
corpus owned by another package round-trips through
`~/.config/ir/corpora.json` and rebuilds in a fresh process.

Each record is a mapping; its `id_key` is the artifact id (falling back
to `<name>_<i>` so no record is silently dropped). `metadata_keys`
names the record fields lifted into the strategy’s **filter fields** —
the JSON-friendly stand-in for a `metadata_of` callable, which no
registry entry could carry. The default strategy chunks `text_key`.

```pycon
>>> src = CorpusSource.from_records(
...     name="notes",
...     fetcher=lambda: [{"id": "a", "text": "hi", "project": "p"}],
...     metadata_keys=["project"],
... )
>>> src.scope["a"]["text"], src.metadata_of("a", src.scope["a"])
('hi', {'project': 'p'})
```

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### *classmethod* from_skills(`*`, name='skills', filter=None, fetcher=None, strategy=None, refresh=True, \*\*kwargs)

The agent-skills corpus, via `priv.skills_index`.

`refresh` (default) re-scans the `SKILL.md` files, so a new skill or
a changed description is seen by this build. `priv` caches its index
and rewrites it only on request. `refresh=False` reads that cache. A
scan that fails or looks incomplete falls back to the cache, with a warning.

`fetcher` overrides the source of skill records (each a mapping with
`name`/`description`/`parent`) — a callable (inject a test double
to avoid the `priv` dependency) or a `"module:attr"` reference
([`resolve_fetcher()`](#ir.sources.resolve_fetcher)), which is the form a registry entry can carry.

* **Return type:**
  [`CorpusSource`](#ir.sources.CorpusSource)

#### items()

Iterate `(artifact_id, raw)` pairs over the corpus scope.

### ir.sources.DFLT_EXCLUDE_DIRS *= frozenset({'.git', '.hg', '.ipynb_checkpoints', '.obsidian', '.svn', '.tox', '.venv', '_\_pycache_\_', 'build', 'dist', 'node_modules', 'site-packages', 'venv'})*

Directory names never descended into when walking a docs tree for reports.
Vendored / build / hidden noise — kept as an SSOT so ingestion and any
coverage diagnostic exclude exactly the same set (see `_md_in()`).

### ir.sources.DFLT_REPORT_PATTERN *= '\*.md'*

File pattern of an extra report root that names none.

### ir.sources.DFLT_SESSIONS_SINCE_DAYS *= 90*

Default look-back window (days) for [`CorpusSource.from_claude_sessions()`](#ir.sources.CorpusSource.from_claude_sessions).

### ir.sources.MCP_TOOL_PARAM_KEYS *= ('parameters', 'inputSchema', 'input_schema')*

Fields a tool record may carry its parameter schema under, in lookup order:
fastmcp’s `parameters`, the MCP wire format’s `inputSchema`, and the
Anthropic API’s `input_schema`.

### ir.sources.MIN_SCAN_FRACTION *= 0.5*

A skill re-scan finding less than this share of the cached index is incomplete.

### ir.sources.REPORT_DOC_GLOBS *= ('\*/\*/docs', '\*/\*/misc/docs')*

The two per-project doc-tree roots reports are drawn from (relative globs).

### ir.sources.REPO_DOC_SUBDIRS *= ('docs', 'misc/docs')*

The doc-tree roots inside a repo (relative to the repo folder).

### ir.sources.RESERVED_FIELDS *= frozenset({'filename', 'local_path', 'path', 'skill_path', 'text'})*

they say where a file is, what it holds.

* **Type:**
  Names a front matter field cannot be kept under

### ir.sources.check_front_matter_keys(metadata_keys)

The names `metadata_keys` keep fields under; raises when one cannot be used.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.sources.content_hash_signal(artifact_id, raw)

Default change signal: a content hash of the raw payload.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.sources.iter_companion_repos(root)

Yield private companion repos `<root>/_name`: git repos named with a leading `_`.

A `_name` repository beside `name` holds that project’s private design
documents. Only a folder whose `.git` is a **directory** counts, so working
folders like `_agent_work` or `_tmp` (no repo) and worktrees (a `.git` file,
docs duplicated elsewhere) stay out, as for [`iter_pocket_repos()`](#ir.sources.iter_pocket_repos).

### ir.sources.iter_extra_report_files(extra_roots, `*`, recursive=True, missing_ok=False)

Yield `(path, folder)` for the report files of the extra roots.

An extra root is a folder holding reports outside the repos’ doc trees: an
absolute path (`~` and `$VAR` expanded), or `{"path": ..., "pattern":
"*.txt"}` to choose the files (default `*.md`). A symlink pointing outside
its root is skipped.

A root that is not there, or cannot be listed, raises: a build would otherwise prune
its reports (a disk that is gone, a scheduled job without `$PP`). To index an open
folder of a closed one, give that folder as the root. With `missing_ok` a root that
is not there is warned about and skipped.

### ir.sources.iter_pocket_repos(root)

Yield repos one level deeper than usual: `<letter>/<pocket>/<repo>`.

A *pocket* is a `*/*` folder that is not itself a git repo but holds repos
(`i/_zodals/zodal-groups`, `i/o/<repo>`, `i/dols/<repo>`). A child counts
as a repo only when its `.git` is a **directory**: a `.git` *file* marks a
worktree or submodule, whose docs duplicate a checkout indexed elsewhere.

### ir.sources.iter_report_doc_folders(root)

Yield each existing report doc folder under *root*.

`*/*/docs` and `*/*/misc/docs` (a repo at `<letter>/<repo>`), plus the
same two folders of every pocket repo ([`iter_pocket_repos()`](#ir.sources.iter_pocket_repos)) and of every
root-level private companion ([`iter_companion_repos()`](#ir.sources.iter_companion_repos)). The single
enumeration both ingestion and [`ir.coverage.reports_coverage()`](ir.coverage.html.md#ir.coverage.reports_coverage) use.

### ir.sources.mcp_tool_record(tool)

Normalize one duck-typed tool to `{name, description, parameters}`.

`tool` is a mapping or an object (a fastmcp or `mcp.types` tool, say)
with a `name`, an optional `description`, and an optional parameter
schema under any of [`MCP_TOOL_PARAM_KEYS`](#ir.sources.MCP_TOOL_PARAM_KEYS). Every other field is
dropped, so it neither reaches the index nor invalidates it.

```pycon
>>> mcp_tool_record({"name": "ping", "inputSchema": {"type": "object"}})
{'name': 'ping', 'description': '', 'parameters': {'type': 'object'}}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.sources.mcp_tool_signal(artifact_id, raw)

Change signal for a tool: SHA-256 over `(name, description, parameters)`.

The parameter schema takes part in the hash even though it is never
embedded, so a schema change re-embeds the tool on the next build (ir_02
§6). The schema is serialized as canonical JSON (sorted keys), so key order
does not count as a change. `raw` is a tool record in any form
[`mcp_tool_record()`](#ir.sources.mcp_tool_record) accepts.

```pycon
>>> len(mcp_tool_signal("ping", {"name": "ping"}))
64
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.sources.package_repo_dirs(manifest=None)

Manifest package directories, then fleet repos the manifest does not name.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### ir.sources.records_change_signal(`*`, text_key='text', metadata_keys=(), read_keys=())

Change signal for record dicts: covers the text **and** the stored metadata.

`ef.content_hash` of a record with a `text` field hashes the text only, so a
record whose filter metadata changed upstream (same text) would never be
rebuilt and stay filterable under the old value. With the default
`text_key` this adds `metadata_keys` through `ef`’s `content_keys` (and
is identical to the old signal when there are none). With another
`text_key` the whole record is hashed, so no field a strategy may read goes
stale. `read_keys` (a strategy’s `reads`, e.g. [`Fields`](ir.html.md#ir.Fields)) join
the hash as well.

```pycon
>>> sig = records_change_signal(metadata_keys=["pages"])
>>> a = sig("x", {"text": "t", "pages": "p.1"})
>>> a == sig("x", {"text": "t", "pages": "p.1", "other": 1})
True
>>> a == sig("x", {"text": "t", "pages": "p.2"})
False
>>> body = records_change_signal(text_key="body")
>>> body("x", {"body": "t", "title": "a"}) == body("x", {"body": "t", "title": "b"})
False
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.sources.report_exclude_reason(path, folder, `*`, exclude_dirs=frozenset({'.git', '.hg', '.ipynb_checkpoints', '.obsidian', '.svn', '.tox', '.venv', '_\_pycache_\_', 'build', 'dist', 'node_modules', 'site-packages', 'venv'}))

Why a `*.md` under *folder* is excluded from the reports corpus.

The **SSOT** for “does this report file get indexed” — consumed by both the
ingestion walk (`_md_in()`) and the coverage diagnostic
([`ir.coverage.reports_coverage()`](ir.coverage.html.md#ir.coverage.reports_coverage)) so the two can never drift. Returns
`None` when the file *should* be indexed, else a short reason tag:
`"allcaps"` (a README/CLAUDE/… metadata file) or `"excluded_dir"` (under a
vendored/hidden subtree).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.sources.report_id(path, root)

A report’s id: relative to the projects root, else its absolute path.

POSIX-normalized, so an id is the same on every platform.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.sources.resolve_fetcher(fetcher)

Resolve a fetcher spec to a zero-argument callable returning records.

A callable passes through; a **string** is an import reference —
`"package.module:attribute"` (preferred) or `"package.module.attribute"`
— imported and returned. The string form is what makes a fetcher-backed
corpus *persistable*: a registry entry is JSON, so a corpus whose records
come from another package (`ir.register("mine", "records",
fetcher="mypkg.recall:turn_records")`) can only survive a rebuild if the
seam accepts a name rather than an object.

```pycon
>>> resolve_fetcher(lambda: [])()
[]
>>> resolve_fetcher("ir.sources:DFLT_EXCLUDE_DIRS") is DFLT_EXCLUDE_DIRS
True
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]
