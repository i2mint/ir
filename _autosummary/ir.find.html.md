# ir.find

`find`: scoped, federated search for people and assistants, with a query log.

`ir.select.discover()` is the engine an agent calls when it already knows which
corpora to search. People and assistants ask “find X among my things”, name no corpora,
and need to be told when a search failed. [`find()`](#ir.find.find) is that facade:

1. resolve **scopes** (`repos`, `packages`, …) to corpora ([`ir.scopes`](ir.scopes.html.md#module-ir.scopes)),
   skipping, and naming, those not built on this machine;
2. run federated `discover` over the built ones (rank fusion across sources);
3. **merge** hits that are the same thing seen from two corpora (a package and its
   GitHub repository) into one result carrying both ids;
4. **order** them in tiers ([`ir.tiers`](ir.tiers.html.md#module-ir.tiers)): the thing whose id was typed first;
5. write one **query-log** record ([`ir.query log`](ir.querylog.html.md#module-ir.querylog)), whose id the
   output prints so a miss can be reported with `ir feedback`.

Each step is a keyword seam with a working default: `open_corpus=` (which corpora
are built), `search=` (the federated engine), `formulate=` (query variants: the
synonym ledger, identity while it is empty), `merge=` (what counts as the same
thing), `order=` (what goes first), `log=` (where records go; `None` logs nothing).

[`evaluate_find()`](#ir.find.evaluate_find) scores `find` on a case file (`query`, optional `scope`,
`gold` ids in order) with MRR and recall@k, so each fix to scopes, synonyms or
indexes is measured before and after. `ir eval find CASES` runs it.

### Module Attributes

| [`DFLT_K`](#ir.find.DFLT_K)                 | few enough to read on a phone, enough to see a near miss.                             |
|-------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`DFLT_FETCH_FACTOR`](#ir.find.DFLT_FETCH_FACTOR)      | merging a package with its repository frees slots, which deeper candidates then fill. |
| [`MIN_FETCH`](#ir.find.MIN_FETCH)              | Candidates fetched per corpus at least, however few results are asked for.            |
| [`LOCAL_PATH_KEYS`](#ir.find.LOCAL_PATH_KEYS)        | Metadata keys naming a local filesystem location for a hit.                           |
| [`LINK_KEYS`](#ir.find.LINK_KEYS)              | Metadata keys naming a web link for a hit.                                            |
| [`DFLT_BUDGET_S`](#ir.find.DFLT_BUDGET_S)          | no limit).                                                                            |
| [`DFLT_MODE`](#ir.find.DFLT_MODE)              | Ranking mode for a corpus whose scope names none.                                     |
| [`DFLT_DESCRIPTION_CHARS`](#ir.find.DFLT_DESCRIPTION_CHARS) | Longest one-line description printed per hit.                                         |
| [`FRONTMATTER_HEAD_BYTES`](#ir.find.FRONTMATTER_HEAD_BYTES) | Bytes read from the head of a file to find its frontmatter.                           |
| [`SHIPPED_CASES`](#ir.find.SHIPPED_CASES)          | public examples only.                                                                 |

### Functions

| [`add_find_case`](#ir.find.add_find_case)(path, query, gold, \*[, scope, ...])   | Append a case (one target: `gold`'s aliases) unless `query` is one already.                                                                                       |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`cases_path`](#ir.find.cases_path)(cases)                                    | `"shipped"` / `"local"` or a path, as a path.                                                                                                                     |
| [`corpus_modes`](#ir.find.corpus_modes)(corpora, \*, scopes, kinds[, mode])     | `{corpus: mode}`: `mode` when given, else its scope's `mode`, else hybrid.                                                                                        |
| [`drop_excluded`](#ir.find.drop_excluded)(hits, patterns)                        | Hits whose local path is not under an excluded pattern, and how many were dropped.                                                                                |
| [`evaluate_find`](#ir.find.evaluate_find)(cases, \*[, k, find])                  | Score `find` on `cases` (MRR, recall@1, recall@k over targets); nothing is logged.                                                                                |
| [`federated_discover`](#ir.find.federated_discover)(corpora, query, \*, k, ...)       | The default engine: federated `ir.select.discover()`, a ranked top-k commit.                                                                                      |
| [`find`](#ir.find.find)(query, \*[, scope, k, caller, session, ...])    | Find `query` among the corpora of `scope` (default: the configured scopes).                                                                                       |
| [`find_by_id`](#ir.find.find_by_id)(query, corpora, \*, kinds[, ...])         | The things of `corpora` whose full id was typed.                                                                                                                  |
| [`frontmatter_description`](#ir.find.frontmatter_description)(text)                        | The `description` of a Markdown file's YAML frontmatter (`""` if none).                                                                                           |
| [`git_origin`](#ir.find.git_origin)(path)                                     | `owner/name` (lowercased) of a checkout's `origin` remote, if it is on GitHub.                                                                                    |
| [`has_find_case`](#ir.find.has_find_case)(path, query, \*[, scope])              | Whether the case file at `path` already holds `query` (in `scope`).                                                                                               |
| [`identity_keys`](#ir.find.identity_keys)(hit)                                   | Keys under which two hits are the same thing: a local directory, a GitHub repo or issue.                                                                          |
| [`live_redactor`](#ir.find.live_redactor)(corpus)                                | What to apply to text read from a source file of `corpus` before showing it.                                                                                      |
| [`load_find_cases`](#ir.find.load_find_cases)(cases)                               | Read a find case file (JSON lines: `{"query", "gold", "scope"?, "note"?}`).                                                                                       |
| [`local_cases_path`](#ir.find.local_cases_path)()                                   | An install's own find cases: `<data dir>/find_cases.jsonl`.                                                                                                       |
| [`merge_same_thing`](#ir.find.merge_same_thing)(hits, \*[, keys])                   | Collapse hits that share an identity key; each result keeps its best rank.                                                                                        |
| [`open_built_corpus`](#ir.find.open_built_corpus)(name)                              | The built corpus `name`, or `None` when it is not registered or not built.                                                                                        |
| [`target_ranks`](#ir.find.target_ranks)(hits, gold)                             | The 1-based rank of the first result holding any alias of each target (or None).                                                                                  |
| [`to_find_hit`](#ir.find.to_find_hit)(disclosure, \*, kinds[, redact, ...])    | A [`Disclosure`](ir.html.md#ir.Disclosure) as a [`FindHit`](#ir.find.FindHit) (kind from its corpus). |

### Classes

| [`FindCase`](#ir.find.FindCase)(query, gold[, scope, note])            | A query, its scope (`None`: the default scopes) and its gold targets in order.                                          |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| [`FindEvalReport`](#ir.find.FindEvalReport)(k, mrr, recall_at_1, ...)        | MRR and recall@k of `find` over the scored cases, with each case's first rank.                                          |
| [`FindHit`](#ir.find.FindHit)(id, kind, title[, description, ...])    | One result: possibly several hits (one per corpus) for the same thing.                                                  |
| [`FindResult`](#ir.find.FindResult)(query, query_id, hits, outcome, ...) | What [`find()`](#ir.find.find) returns; `str()` is the human rendering, `to_dict()` JSON. |

### ir.find.DFLT_BUDGET_S *= 30.0*

no limit).
A person asking “where is X” needs an answer in seconds; a scope that is slow here
(a large index, a model still loading) is named, not waited on.

* **Type:**
  Seconds `find` waits for a scope before reporting it over budget (`0`

### ir.find.DFLT_DESCRIPTION_CHARS *= 110*

Longest one-line description printed per hit.

### ir.find.DFLT_FETCH_FACTOR *= 2*

merging a package with its
repository frees slots, which deeper candidates then fill.

* **Type:**
  Candidates fetched per corpus, as a multiple of `k`

### ir.find.DFLT_K *= 8*

few enough to read on a phone, enough to see a near miss.

* **Type:**
  Results shown by default

### ir.find.DFLT_MODE *= 'hybrid'*

Ranking mode for a corpus whose scope names none.

### ir.find.FRONTMATTER_HEAD_BYTES *= 16384*

Bytes read from the head of a file to find its frontmatter.

### *class* ir.find.FindCase(query, gold, scope=None, note='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A query, its scope (`None`: the default scopes) and its gold targets in order.

Each target is a tuple of **aliases**, ids of one thing as different corpora name
it (`("i2mint/dol", "dol")`): any alias found counts for the target.

### *class* ir.find.FindEvalReport(k, mrr, recall_at_1, recall_at_k, rows)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

MRR and recall@k of `find` over the scored cases, with each case’s first rank.

A case is *unscored* when it has no gold, or when none of its corpora is built here:
the metrics measure retrieval, not what this machine happens to have built.

### *class* ir.find.FindHit(id, kind, title, description='', link=None, local_path=None, score=0.0, source=None, ids=(), sources=(), state=None, time=None, parts=(), weak=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One result: possibly several hits (one per corpus) for the same thing.

`id` is the best-ranked hit’s id; `ids` every id merged into this result,
best first (a package name and its `owner/repo`); `kind` the scope(s) it came
from (`"packages+repos"`); `link` a web URL and `local_path` where it is on
this machine, when known. `parts` are the `(source, id)` pairs merged into this
result. `state` and `time` come from the corpus metadata of
the same names, for corpora that record them. `weak`: each corpus it was found in
has a calibrated floor and matched the query under it (`FindResult.strength`).

### *class* ir.find.FindResult(query, query_id, hits, outcome, scopes, corpora, skipped_scopes=list(), skipped_corpora=list(), mode='hybrid', latency_ms=0.0, note='', error=None, timed_out=list(), strength=dict(), all_weak=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`find()`](#ir.find.find) returns; `str()` is the human rendering, `to_dict()` JSON.

`strength` says, for each corpus where something was found, whether its best match is
good enough: `{corpus: {"weak": bool or None, "top_score": float or None, "floor":
float or None}}`. `weak` is `None` when there is no telling, which is not the same
as good: the corpus has no floor for its scores ([`ir.eval.calibrate_min_score()`](ir.eval.html.md#ir.eval.calibrate_min_score)),
or they are not those of a plain search. `all_weak`: only weak matches were found,
counting those that `k` left no room for. Never so when a corpus could not be opened,
or its search failed or ran out of time: the good match may be there.

### ir.find.LINK_KEYS *= ('url', 'html_url', 'link')*

Metadata keys naming a web link for a hit.

### ir.find.LOCAL_PATH_KEYS *= ('local_path', 'path', 'skill_path')*

Metadata keys naming a local filesystem location for a hit.

### ir.find.MIN_FETCH *= 24*

Candidates fetched per corpus at least, however few results are asked for. The order
is settled among the candidates (a title match goes first), so a depth that followed a
small `k` would change which results there are, not only how many. (With the default
factor that holds up to `k=12`; a larger `k` reads deeper.)

### ir.find.SHIPPED_CASES *= PosixPath('/home/runner/work/ir/ir/ir/data/find_cases.jsonl')*

public examples only.

* **Type:**
  The case file shipped with ir

### ir.find.add_find_case(path, query, gold, `*`, scope=None, note='')

Append a case (one target: `gold`’s aliases) unless `query` is one already.

The file holds people’s queries, so it is written private (see
[`ir.querylog.JsonlLog`](ir.querylog.html.md#ir.querylog.JsonlLog)). Returns whether a case was added.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.find.cases_path(cases)

`"shipped"` / `"local"` or a path, as a path.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.find.corpus_modes(corpora, `*`, scopes, kinds, mode=None)

`{corpus: mode}`: `mode` when given, else its scope’s `mode`, else hybrid.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.find.drop_excluded(hits, patterns)

Hits whose local path is not under an excluded pattern, and how many were dropped.

Patterns are `fnmatch` patterns over the path, absolute or relative to the
projects folder (`~/.config/ir/exclude`, [`ir.config.excluded_patterns()`](ir.config.html.md#ir.config.excluded_patterns)):
what must never be indexed must not be shown either, even from a stale index.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](#ir.find.FindHit)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### ir.find.evaluate_find(cases, \*, k=8, find=<function find>, \*\*find_kw)

Score `find` on `cases` (MRR, recall@1, recall@k over targets); nothing is logged.

A result counts for a target when it carries any of the target’s aliases, so a
package and its repository, merged or not, are one target found once. Scopes get
no time budget unless `budget_s` is passed: an eval measures ranking, not load.
Queries are not expanded from the synonym ledger unless `formulate` is passed,
so the numbers do not depend on an install’s ledger. A case naming an unknown
scope is listed as unscored, not raised.

* **Return type:**
  [`FindEvalReport`](#ir.find.FindEvalReport)

### ir.find.federated_discover(corpora, query, `*`, k, mode, \*\*kw)

The default engine: federated `ir.select.discover()`, a ranked top-k commit.

### ir.find.find(query, \*, scope=None, k=8, caller=None, session=None, mode=None, log=Ellipsis, scopes=None, default_scopes=None, open_corpus=<function open_built_corpus>, search=<function federated_discover>, merge=<function merge_same_thing>, fetch_factor=2, order=<function order_by_tiers>, budget_s=None, lookup=<function find_by_id>, exclude=None, formulate=Ellipsis, audience=None, verb=None)

Find `query` among the corpora of `scope` (default: the configured scopes).

Scopes not built here are skipped and named in the result, never an error; a
corpus whose store cannot be opened is reported as broken. `mode` forces one
ranking mode; by default each corpus uses its scope’s `mode` (else hybrid), and
corpora searched in different modes are rank-fused. When a dense embedder cannot
load here, those corpora fall back to lexical and `note` says so.

Scopes are searched in parallel, each within a time budget (`budget_s`; default:
the scope’s `budget_s`, else [`DFLT_BUDGET_S`](#ir.find.DFLT_BUDGET_S); `0`: no limit). A scope
over its budget is named in `timed_out` and not waited on. Hits whose local path
matches `exclude` (default: `~/.config/ir/exclude`) are never shown.

`formulate` turns the query into the queries actually searched (fused, the
original first). The default expands it from the synonym ledger
([`ir.synonyms.make_synonym_formulator()`](ir.synonyms.html.md#ir.synonyms.make_synonym_formulator), re-read on each call): the query
alone while the ledger is empty or names none of its words, so the default changes
nothing until an entry exists. `None` searches the query alone. Variants used are
named in `note` and logged.

`lookup(query, corpora, kinds=...)` adds the things whose id was typed that
retrieval did not return ([`find_by_id()`](#ir.find.find_by_id)), from the corpora that answered;
`order` then puts them first. `None` adds nothing.

`order(query, hits)` reorders the merged results before the cut to `k`. The
default ([`ir.tiers.order_by_tiers()`](ir.tiers.html.md#ir.tiers.order_by_tiers)) puts first the result whose id the
query names or starts, then title matches, and leaves the rest in fused order.
`None` keeps the fused order throughout.

`audience` (`"owner"`, `"relay"` or `"public"`) says who will see the
result, and leaves out every corpus not open to them ([`ir.visibility`](ir.visibility.html.md#module-ir.visibility): a corpus
nobody labelled is the owner’s). `None` leaves out none. For an audience other than
the owner the result says how many corpora were left out, not which, and gives no
detail of a failure or of the query variants; the log has them. It still names the
scopes it searched and gives the local paths of its hits.

Nothing is left out for being a weak match, it is marked: a result is `weak`, and
`strength` says of which corpora, when the best score is under the floor calibrated
for that corpus and mode. A corpus that cannot be judged is named.

`fetch_factor` times `k` candidates are read of each corpus, and at least
[`MIN_FETCH`](#ir.find.MIN_FETCH).

`verb` names what the search is a step of (`"related"`), for the log: such a search
is not taken for a reformulation of the one before it.

A failed search is returned (`outcome="error"`, `error`), not raised. One record
goes to `log` (default: the install’s query log; `None`: no record); its id is
`result.query_id`. A log that cannot be written never costs the search: it warns
and `query_id` is `None`.

* **Return type:**
  [`FindResult`](#ir.find.FindResult)

### ir.find.find_by_id(query, corpora, `*`, kinds, read_files=True)

The things of `corpora` whose full id was typed.

Retrieval can leave out the very thing that was typed (a short name matches
little text). Only a one-word query, or a word shaped like an identifier, is
looked up, so “time budget” does not fetch a thing called `time`. One ledger
read per word and corpus: no scan.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](#ir.find.FindHit)]

### ir.find.frontmatter_description(text)

The `description` of a Markdown file’s YAML frontmatter (`""` if none).

Reads a plain, quoted, folded (`>-`) or literal (`|`) value, on one line or
continued on indented lines, without a YAML parser. `text` must start at the
top of the file: a chunk from the middle that opens with a `---` rule is not
frontmatter, which is why [`to_find_hit()`](#ir.find.to_find_hit) reads the file itself first.

```pycon
>>> frontmatter_description("---\nname: x\ndescription: >-\n  Finds\n  things.\n---\nbody")
'Finds things.'
>>> frontmatter_description("---\ndescription: 'It''s here'\n---")
"It's here"
>>> frontmatter_description('---\ndescription: say "hi"\n---')
'say "hi"'
>>> frontmatter_description("---\ndescription: first line\n  and the second\n---")
'first line and the second'
>>> frontmatter_description("no frontmatter")
''
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.find.git_origin(path)

`owner/name` (lowercased) of a checkout’s `origin` remote, if it is on GitHub.

Only the `[remote "origin"]` section counts: an `upstream` remote is someone
else’s repository.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.find.has_find_case(path, query, `*`, scope=None)

Whether the case file at `path` already holds `query` (in `scope`).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.find.identity_keys(hit)

Keys under which two hits are the same thing: a local directory, a GitHub repo or issue.

A package hit (its `path`) and a repository hit (its `local_path`, or its URL)
share a key when the package directory is the repository’s clone, or when the
package directory’s git `origin` is that repository.

* **Return type:**
  [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.find.live_redactor(corpus)

What to apply to text read from a source file of `corpus` before showing it.

The redaction its build used (read in the ledger when the config does not say): the
default one, nothing for a corpus built with `redact=None`. A custom callable cannot be reopened
from the store, so its corpus’s files are not quoted (`""`): the indexed text, which
did go through it, is shown instead.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.find.load_find_cases(cases)

Read a find case file (JSON lines: `{"query", "gold", "scope"?, "note"?}`).

`gold` lists targets in order; a target is an id or a list of aliases of one thing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindCase`](#ir.find.FindCase)]

### ir.find.local_cases_path()

An install’s own find cases: `<data dir>/find_cases.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.find.merge_same_thing(hits, \*, keys=<function identity_keys>)

Collapse hits that share an identity key; each result keeps its best rank.

```pycon
>>> a = FindHit("pkg", "packages", "pkg", link="https://github.com/o/pkg", source="p")
>>> b = FindHit("o/pkg", "repos", "o/pkg", link="https://github.com/o/pkg", source="r")
>>> [(h.ids, h.kind) for h in merge_same_thing([a, b])]
[(('pkg', 'o/pkg'), 'packages+repos')]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](#ir.find.FindHit)]

### ir.find.open_built_corpus(name)

The built corpus `name`, or `None` when it is not registered or not built.

Never creates anything: an unregistered or never-built name returns `None`
without touching the store. A
store that exists but cannot be opened raises: it is broken, not absent, and
[`find()`](#ir.find.find) reports it as such.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.find.target_ranks(hits, gold)

The 1-based rank of the first result holding any alias of each target (or None).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)

### ir.find.to_find_hit(disclosure, \*, kinds, redact=<function redact_secrets>, read_files=True)

A [`Disclosure`](ir.html.md#ir.Disclosure) as a [`FindHit`](#ir.find.FindHit) (kind from its corpus).

`redact` is applied to a description read from the file itself, which never went
through the build’s redaction (see [`live_redactor()`](#ir.find.live_redactor)). `read_files=False` reads
none: the description is then what was indexed.

* **Return type:**
  [`FindHit`](#ir.find.FindHit)
