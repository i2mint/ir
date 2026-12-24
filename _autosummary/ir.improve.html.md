# ir.improve

`improve`: turn the query log’s misses into fixes, measured before and after.

`ir find` logs every search and `ir feedback` / `ir misses` say which ones missed
([`ir.querylog`](ir.querylog.html.md#module-ir.querylog)). [`improve()`](#ir.improve.improve) is the maintenance run that acts on that report,
between searches, the way [`ir.synonyms_eval.replay_ledger()`](ir.synonyms_eval.html.md#ir.synonyms_eval.replay_ledger) does for the ledger:
it changes ir’s own data (the synonym ledger, the install’s find cases, a metrics
file) and hands what only a person can fix to a `propose=` seam. It holds no
per-query back-edge: `find` and `discover` stay single-shot (ir/raglab boundary).

One run:

1. **Re-test the ledger**: each entry with provenance is judged again, `improve`’s
   own the way they were admitted (their miss in `find`), the others by
   `synonyms-replay`; an entry that stopped helping is demoted.
2. **Baseline**: score `find` on the case file (`ir eval find local`) with the
   current ledger; a case that ranked worse than in the last run is a *regressed* miss.
3. **Collect misses** from the query log: feedback naming the wanted id, failed
   searches, reformulation chains ([`ir.querylog.misses()`](ir.querylog.html.md#ir.querylog.misses)).
4. **Replay and classify** each miss with a wanted id:
   - `fixed`: the wanted id now ranks at the top (fresher indexes fixed it);
   - `ranked_low`: it is indexed but ranks lower;
   - `stale_alias`: no corpus holds that name, but a close name is indexed (the name
     the searcher had is out of date);
   - `index_gap`: no corpus holds it, under that name or a close one.

   A miss without a wanted id (no feedback) is `unjudged`: replayed and reported for
   the agent running the `search-improve` skill to judge.
5. **Fix what is reversible**: for `ranked_low`, try one-way ledger entries that add
   the item’s name to a query word the item lacks (then to the whole query); keep one
   only if the replay ranks the item higher and MRR and recall@k on the existing cases
   do not drop. Add the miss as a case (the recurrence guard).
6. **Propose the rest**: `index_gap` and `stale_alias` go to `propose=` (default:
   ir’s own JSON-lines file; [`equerry_proposer()`](#ir.improve.equerry_proposer) submits desk Items instead, on
   the desk’s writer of record).
7. **Measure**: append one metrics row (cases, MRR and recall@k before and after,
   zero-result rate, entries, cases, proposals).

It never imports `raglab`, and optional packages (`equerry`) only lazily, inside
the proposer that needs them.

Nothing is written without `apply=True` (`ir improve --apply`); a dry run does
the same measuring and says what it would write.

```pycon
>>> name_of("acme/widgetlib"), name_of("some-skill@parent"), name_of("some-agent.md")
('widgetlib', 'some-skill', 'some-agent')
>>> gap_words("svg avatars from a seed", "widgetlib renders svg widget thumbnails")
['avatars', 'seed']
```

### Module Attributes

| [`FIXED`](#ir.improve.FIXED)       | Miss classes.   |
|--------------------------------------------------------------|-----------------|
| [`RANKED_LOW`](#ir.improve.RANKED_LOW)  | Miss classes.   |
| [`STALE_ALIAS`](#ir.improve.STALE_ALIAS) | Miss classes.   |
| [`INDEX_GAP`](#ir.improve.INDEX_GAP)   | Miss classes.   |
| [`UNJUDGED`](#ir.improve.UNJUDGED)    | Miss classes.   |

### Functions

| [`improve`](#ir.improve.improve)(\*[, since, window, apply, k, mode, ...])   | One improvement run over the misses of the last `since` (see the module doc).                                                                 |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| [`collect_misses`](#ir.improve.collect_misses)(report, \*[, max_misses])            | The misses of a [`MissReport`](ir.querylog.html.md#ir.querylog.MissReport), feedback first, each search once.         |
| [`regressed_misses`](#ir.improve.regressed_misses)(before, previous_ranks)            | Cases that rank worse than in the last run: their fix was lost.                                                                               |
| [`gap_words`](#ir.improve.gap_words)(query, item_text)                         | The query's content words that the wanted item's text lacks, in query order.                                                                  |
| [`name_of`](#ir.improve.name_of)(artifact_id)                                | The plain name of an artifact id: no owner, `@parent`, folder or extension.                                                                   |
| [`log_source`](#ir.improve.log_source)([log, window, max_misses])               | The default miss source: [`ir.querylog.misses()`](ir.querylog.html.md#ir.querylog.misses) over `log` (the install's). |
| [`proposals_path`](#ir.improve.proposals_path)()                                    | Proposals in ir's own words: `$IR_IMPROVE_PROPOSALS` or `<data dir>/improve_proposals.jsonl`.                                                 |
| [`desk_item`](#ir.improve.desk_item)(proposal, \*[, raised_by])                | A proposal as a desk Item (the `equerry` contract's fields), not yet validated.                                                               |
| [`proposal_of`](#ir.improve.proposal_of)(verdict)                                | The proposal a verdict implies, in ir's own words (a plain dict).                                                                             |
| [`jsonl_proposer`](#ir.improve.jsonl_proposer)(path)                                | A proposer that appends each proposal as one JSON line to `path`.                                                                             |
| [`equerry_proposer`](#ir.improve.equerry_proposer)(\*[, rootdir, machine])            | A proposer that submits each proposal to the `equerry` desk as an Item.                                                                       |
| [`default_proposer`](#ir.improve.default_proposer)()                                  | ir's own JSON-lines file of proposals ([`proposals_path()`](#ir.improve.proposals_path)).                                    |
| [`metrics_path`](#ir.improve.metrics_path)()                                      | One JSON line per run: `$IR_IMPROVE_METRICS` or `<data dir>/improve_metrics.jsonl`.                                                           |

### Classes

| [`Miss`](#ir.improve.Miss)(query, signal[, wanted, scope, ...])        | One search that missed: what was asked, and what was wanted when someone said.        |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`Verdict`](#ir.improve.Verdict)(miss, kind[, rank, rank_after, ...])     | What a replay found for one miss, and what was done about it.                         |
| [`ImproveReport`](#ir.improve.ImproveReport)(verdicts, before, after, row, ...) | One run: each miss's verdict, the case-file scores before and after, the metrics row. |
| [`MissBatch`](#ir.improve.MissBatch)(misses[, n_searches, n_zero, ...])     | Misses to handle, with the window's search counts when the source knows them.         |

### ir.improve.FIXED *= 'fixed'*

Miss classes.

### ir.improve.INDEX_GAP *= 'index_gap'*

Miss classes.

### *class* ir.improve.ImproveReport(verdicts, before, after, row, applied, notes=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One run: each miss’s verdict, the case-file scores before and after, the metrics row.

### *class* ir.improve.Miss(query, signal, wanted=(), scope=None, query_ids=(), likely=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One search that missed: what was asked, and what was wanted when someone said.

`signal`: `feedback` | `failed` | `chain` | `regressed`. `wanted`: ids of
the one thing wanted (aliases), empty when nobody said. `likely`: for a chain,
the last search’s top hit (the probable answer, unconfirmed).

### *class* ir.improve.MissBatch(misses, n_searches=None, n_zero=0, cut_short=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Misses to handle, with the window’s search counts when the source knows them.

#### cut_short *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [int](https://docs.python.org/3/builtins/functions.html#int)]*

`{scope: searches}` in which the scope did not answer within its time budget

### ir.improve.RANKED_LOW *= 'ranked_low'*

Miss classes.

### ir.improve.STALE_ALIAS *= 'stale_alias'*

Miss classes.

### ir.improve.UNJUDGED *= 'unjudged'*

Miss classes.

### *class* ir.improve.Verdict(miss, kind, rank=None, rank_after=None, located=(), candidates=(), mentions=(), entry=None, trials=(), case_added=False, proposal=None, detail='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a replay found for one miss, and what was done about it.

### ir.improve.collect_misses(report, `*`, max_misses=50)

The misses of a [`MissReport`](ir.querylog.html.md#ir.querylog.MissReport), feedback first, each search once.

Feedback with `wanted` ids gives one miss per wanted id; a chain gives one miss
(its first query, the last search’s top hit as `likely`); a failed search gives
one miss unless feedback or a chain already covers it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Miss`](#ir.improve.Miss)]

### ir.improve.default_proposer()

ir’s own JSON-lines file of proposals ([`proposals_path()`](#ir.improve.proposals_path)).

A desk reads that file through its own adapter, or a run on the desk’s writer of
record passes `propose=equerry_proposer()` (`ir improve --desk`): only that
machine may submit desk Items.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.improve.desk_item(proposal, `*`, raised_by='ir-improve')

A proposal as a desk Item (the `equerry` contract’s fields), not yet validated.

The `dedupe_key` names the kind and the wanted id, so a miss that recurs every
week merges into the open item instead of adding another; the query ids and the
evidence ride in `ext.ir`.

```pycon
>>> item = desk_item({"kind": "index_gap", "wanted": "acme/widget", "query": "q"})
>>> item["dedupe_key"].startswith("ir-improve:index_gap:"), item["labels"]
(True, ['search-miss', 'index_gap'])
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.improve.equerry_proposer(`*`, rootdir=None, machine=None)

A proposer that submits each proposal to the `equerry` desk as an Item.

Uses equerry’s own verb (`equerry.verbs.submit`), which validates the Item
against equerry’s schema and merges a recurring proposal into its open item.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.improve.gap_words(query, item_text)

The query’s content words that the wanted item’s text lacks, in query order.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.improve.improve(\*, since='7d', window='5m', apply=False, k=10, mode=None, log=None, source=None, ledger=None, cases=None, metrics=None, propose=None, replay=True, fixed_rank=1, max_misses=50, max_word_trials=0, min_cases=3, scopes=None, open_corpus=<function open_built_corpus>, now=None, \*\*find_kw)

One improvement run over the misses of the last `since` (see the module doc).

`apply=False` (default) measures and reports without writing. `source` gives the
misses (default: [`log_source()`](#ir.improve.log_source) over `log`, the install’s query log);
`ledger`, `cases` (default: the install’s `find_cases.jsonl`), `metrics`
and `propose` (default: [`default_proposer()`](#ir.improve.default_proposer)) are where it reads and
writes; `scopes`, `open_corpus`, `mode` and `find_kw` go to every `find`
it runs.

* **Return type:**
  [`ImproveReport`](#ir.improve.ImproveReport)

### ir.improve.jsonl_proposer(path)

A proposer that appends each proposal as one JSON line to `path`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.improve.log_source(log=None, `*`, window='5m', max_misses=50)

The default miss source: [`ir.querylog.misses()`](ir.querylog.html.md#ir.querylog.misses) over `log` (the install’s).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`MissBatch`](#ir.improve.MissBatch)]

### ir.improve.metrics_path()

One JSON line per run: `$IR_IMPROVE_METRICS` or `<data dir>/improve_metrics.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.improve.name_of(artifact_id)

The plain name of an artifact id: no owner, `@parent`, folder or extension.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.improve.proposal_of(verdict)

The proposal a verdict implies, in ir’s own words (a plain dict).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.improve.proposals_path()

Proposals in ir’s own words: `$IR_IMPROVE_PROPOSALS` or `<data dir>/improve_proposals.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.improve.regressed_misses(before, previous_ranks)

Cases that rank worse than in the last run: their fix was lost.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Miss`](#ir.improve.Miss)]
