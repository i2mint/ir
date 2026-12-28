# ir.registry

Named-corpus registry — persistent, reusable corpus definitions.

A registry entry records *how* to (re)build a corpus — its `kind` (a source
preset), parameters, and embedder spec — so a corpus becomes a stable name you
can build once and query across sessions. The registry is a single JSON file
under the config dir (`~/.config/ir/corpora.json`).

Presets map to [`CorpusSource`](ir.sources.html.md#ir.sources.CorpusSource) constructors:

- `skills`   → `CorpusSource.from_skills()`
- `packages` → `CorpusSource.from_packages()`
- `reports`  → `CorpusSource.from_md_reports()`
- `sessions` → `CorpusSource.from_claude_sessions()`
- `files`    → `CorpusSource.from_files()` (needs `root`; optional
  `pattern` / `metadata_keys` / `id_key` / `exclude_nested_repos`)
- `records`  → `CorpusSource.from_records()` (needs `fetcher`, a
  `"module:attr"` reference; optional `metadata_keys` / `id_key` /
  `text_key`) — the seam for a corpus whose records another package owns
- `issues`   → `CorpusSource.from_github_issues()` (needs `repos`; `allow_private` when one of them is private)

Unregistered preset names (`skills`/`packages`/`reports`/`sessions`) are
auto-registered with defaults on first use, so `ir build skills` just works.

### Module Attributes

| [`PARAMETRIC_KINDS`](#ir.registry.PARAMETRIC_KINDS)   | Kinds that need parameters, so they are never auto-registered from a bare name.   |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### Functions

| [`awaits_build`](#ir.registry.awaits_build)(name, entry)                 | Whether the index of `name` is not known to hold only what `entry` defines.                                                                            |
|--------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`built_presets`](#ir.registry.built_presets)()                           | The presets with a built corpus on this machine, registered or not.                                                                                    |
| [`closed_by`](#ir.registry.closed_by)(name, entry)                    | The files that keep `name` awaiting a build (the first, and how many more).                                                                            |
| [`definition_id`](#ir.registry.definition_id)(entry)                      | What `entry` says a build is to read, as a digest that a full build leaves in its index.                                                               |
| [`get`](#ir.registry.get)(name)                                 | The registry entry for *name*, or `None`.                                                                                                              |
| [`is_built`](#ir.registry.is_built)(name)                            | Whether a build of `name` has left an index here ([`ir.store.holds_an_index()`](ir.store.html.md#ir.store.holds_an_index)). |
| [`policy_for`](#ir.registry.policy_for)(name)                          | The effective [`ir.policy.MaintenancePolicy`](ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.              |
| [`register`](#ir.registry.register)(name, kind, \*[, embedder, ...]) | Register (or overwrite) a named corpus definition.                                                                                                     |
| [`registered`](#ir.registry.registered)()                              | All registered corpus definitions, keyed by name.                                                                                                      |
| [`retriever_for`](#ir.registry.retriever_for)(name, \*\*search_defaults)  | A [`Retriever`](ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.                              |
| [`retrievers`](#ir.registry.retrievers)(\*\*search_defaults)           | A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).                                                                                   |
| [`set_visibility`](#ir.registry.set_visibility)(name, visibility)          | Label the corpus `name` with the widest audience it is for.                                                                                            |
| [`source_for`](#ir.registry.source_for)(name, \*[, withdraw])          | Resolve *name* to a source, auto-registering a preset if needed.                                                                                       |
| [`source_from_entry`](#ir.registry.source_from_entry)(name, entry)            | Reconstruct a `CorpusSource` from a registry entry.                                                                                                    |
| [`unregister`](#ir.registry.unregister)(name)                          | Remove *name* from the registry (does not delete built data).                                                                                          |

### ir.registry.PARAMETRIC_KINDS *= ('files', 'records', 'issues')*

Kinds that need parameters, so they are never auto-registered from a bare name.

### ir.registry.awaits_build(name, entry)

Whether the index of `name` is not known to hold only what `entry` defines.

It is known when the last full build that ended read this very definition, as
[`source_for()`](#ir.registry.source_for) gives it. So an index of an earlier definition, one that Python code
built from a source of its own, and one that cannot be read all await a build.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.registry.built_presets()

The presets with a built corpus on this machine, registered or not.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.registry.closed_by(name, entry)

The files that keep `name` awaiting a build (the first, and how many more).

They could not be read by the last build of this definition, which kept what an
earlier one had indexed of them: building again opens nothing until each can be read
or is gone. Empty when a build is what it takes.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.registry.definition_id(entry)

What `entry` says a build is to read, as a digest that a full build leaves in its index.

A relative folder in an entry from an older ir is another one in every working folder,
and so is the digest.

```pycon
>>> notes = {"kind": "files", "params": {"root": "notes"}}
>>> definition_id(notes) == definition_id({**notes, "visibility": "relay"})
True
>>> definition_id(notes) == definition_id({**notes, "params": {"root": "blog"}})
False
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.registry.get(name)

The registry entry for *name*, or `None`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.registry.is_built(name)

Whether a build of `name` has left an index here ([`ir.store.holds_an_index()`](ir.store.html.md#ir.store.holds_an_index)).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.registry.policy_for(name)

The effective [`ir.policy.MaintenancePolicy`](ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.

Resolves the registered entry’s `maintenance` over its kind’s smart default
over the global default (see [`ir.policy.resolve_policy()`](ir.policy.html.md#ir.policy.resolve_policy)). An unregistered
name resolves to the global default policy.

### ir.registry.register(name, kind, `*`, embedder='default', strategy=None, maintenance=None, storage=None, search_defaults=None, visibility=None, \*\*params)

Register (or overwrite) a named corpus definition.

Beyond the v1 `kind` / `embedder` / `params`, an entry may now carry
(all optional, with smart per-kind defaults applied at resolution time — see
[`ir.policy`](ir.policy.html.md#module-ir.policy)):

- `strategy` — an [`IndexingStrategy`](ir.strategy.html.md#ir.strategy.IndexingStrategy) (or a
  `{"name", "params"}` spec) persisted so the corpus’s *segmentation* is
  stable across rebuilds. `None` keeps the preset’s default strategy.
- `maintenance` — the background-work policy dict (`reindex` / `synopsis`;
  validated here, see [`ir.policy.MaintenancePolicy`](ir.policy.html.md#ir.policy.MaintenancePolicy)).
- `storage` — the persistence backend (default `{"backend": "local"}`).
- `search_defaults` — this user’s preferred `search` keywords for the corpus
  (`fusion`, `surface_weights`), used when a caller passes none; unknown keys
  are rejected here (see [`ir.search_defaults`](ir.search_defaults.html.md#module-ir.search_defaults)).
- `visibility` — the widest audience the corpus is for (`owner`, `relay` or
  `public`; see [`ir.visibility`](ir.visibility.html.md#module-ir.visibility)). Registering a corpus again without it keeps
  the label if what is read stays the same (`kind`, `params`, `strategy`, `storage`); a labelled corpus
  that is redefined becomes its owner’s until it is labelled again. A corpus that has an index already is opened
  by [`set_visibility()`](#ir.registry.set_visibility) only: build, then label.

Entries written by older `ir` (none of these keys) keep working unchanged.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.registry.registered()

All registered corpus definitions, keyed by name.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.registry.retriever_for(name, \*\*search_defaults)

A [`Retriever`](ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.

Opens the corpus (it must have been built) and wraps it with
[`ir.as_retriever()`](ir.html.md#ir.as_retriever); `search_defaults` (e.g. `mode="hybrid"`) bind to
every call.

### ir.registry.retrievers(\*\*search_defaults)

A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).

The query-time projection of the build-recipe registry: each value is a
ready-to-call [`Retriever`](ir.retrieve.html.md#ir.retrieve.Retriever). This is the source-registry
facade an orchestration layer (`raglab`) consumes — it never opens a corpus
until the key is accessed, and always reflects the current [`registered()`](#ir.registry.registered)
set. `search_defaults` apply to every source.

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.registry.set_visibility(name, visibility)

Label the corpus `name` with the widest audience it is for.

A preset that was built and never registered is registered, as one that is only built
by hand: a label must not start background work. Any other unregistered name is a
`KeyError`. The label holds for the index as it is: after a change of definition,
build before labelling.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.registry.source_for(name, `*`, withdraw=None)

Resolve *name* to a source, auto-registering a preset if needed.

When the corpus may no longer hold what it reads ([`ir.issues.Withheld`](ir.issues.html.md#ir.issues.Withheld): a
repository that has turned private), the index made of it stays, and is its owner’s
until a full build of it succeeds, whatever its label. `withdraw` is what says so
of the index (default: [`ir.index.withdraw()`](ir.index.html.md#ir.index.withdraw), which waits for a build that runs).

Its strategy writes the synopses that the corpus’s policy asks for (with an LLM, when
the source is built). To build it, [`ir.index.build_registered()`](ir.index.html.md#ir.index.build_registered) reads it at the
right time.

* **Return type:**
  [`CorpusSource`](ir.sources.html.md#ir.sources.CorpusSource)

### ir.registry.source_from_entry(name, entry)

Reconstruct a `CorpusSource` from a registry entry.

A persisted `strategy` spec (registry v2) is reconstructed and passed to
the preset constructor, so a corpus’s segmentation survives across rebuilds.
A v1 entry (no `strategy`) passes `strategy=None` and keeps the preset’s
default — unchanged behavior.

* **Return type:**
  [`CorpusSource`](ir.sources.html.md#ir.sources.CorpusSource)

### ir.registry.unregister(name)

Remove *name* from the registry (does not delete built data).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)
