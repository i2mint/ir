# ir.cli

Command-line surface for `ir` (dispatched by cw).

Commands operate on **named** corpora from the registry (see
[`ir.registry`](ir.registry.html.md#module-ir.registry)):

```default
ir build skills                 # build/update the skills preset corpus
ir search skills "deploy app"   # rank candidates (retrieval only)
ir discover skills "deploy app" # retrieve -> commit to a high-precision subset
ir discover skills "deploy app" --disclose   # + load each selected item's body
ir ls                           # list corpora + record counts
ir coverage reports             # disk-vs-index coverage (silent-gap detector)
ir info packages                # config + stats for a corpus
ir maintain --all               # run due background work (idempotent)
ir schedule                     # install/inspect the OS job that runs it
ir register notes files --root ~/notes --pattern '.*\.md$'
ir rm notes                     # unregister (keeps built data)
ir eval-gen skills skills_eval.jsonl --k 5        # generate cases (needs aix/LLM)
ir eval skills skills_eval.jsonl --mode hybrid    # score retrieval on a case file
ir eval-select skills skills_eval.jsonl           # score the selection stage
ir sweep-select skills skills_eval.jsonl          # tune max_k/rel for the selector
ir calibrate-min-score skills skills_eval.jsonl --persist  # abstention floor
ir discover skills "deploy app" --min-score auto  # use the calibrated floor
ir synonyms acmecorp            # a term's aliases + a grep regex, from the ledger
ir synonyms-add "acmecorp, acme corp" --note "client nickname"
ir search session_turns "acmecorp invoice" -m lexical --expand
ir find "spaced repetition flashcards"          # scoped federated search + query log
ir find "audio tagging" --scope repos,packages --json
ir feedback q-1a2b3c4d5e --wanted owner/repo    # that search missed: say what was wanted
ir misses --since 7d                            # failed searches, reformulations, feedback
ir improve --apply                              # turn those misses into fixes, measured
ir eval find shipped                            # score `ir find` on a find case file
```

### Functions

| [`audit`](#ir.cli.audit)([name, depth])                               | Show what a corpus holds (every registered one without a name).                       |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`build`](#ir.cli.build)(name, \*[, embedder, full])                  | Build or incrementally update a registered (or preset) corpus.                        |
| [`calibrate_min_score`](#ir.cli.calibrate_min_score)(name, cases, \*[, mode, ...])  | Calibrate the absolute abstention min_score floor for a corpus + mode.                |
| [`coverage`](#ir.cli.coverage)([name])                                   | Report disk-vs-index coverage for a reports or packages corpus (silent-gap detector). |
| [`discover`](#ir.cli.discover)(name, query, \*[, k, mode, ...])          | Search a corpus, commit to a distractor-robust subset, and show it.                   |
| [`eval`](#ir.cli.eval)(name, cases, \*[, mode, k])                   | Score a built corpus's retrieval against a DiscoveryCase JSONL file.                  |
| [`eval_gen`](#ir.cli.eval_gen)(name, out, \*[, k, abstention_frac, ...]) | Generate an eval-case file for a corpus by back-translation (needs aix/LLM).          |
| [`eval_select`](#ir.cli.eval_select)(name, cases, \*[, strategy, ...])      | Score a selector against a DiscoveryCase JSONL file (selection quality).              |
| [`feedback`](#ir.cli.feedback)(query_id, \*[, wanted, wrong, ...])       | Record that search QUERY_ID missed: what was wanted, what was wrong, where it was.    |
| [`find`](#ir.cli.find)(query, \*[, scope, k, caller, session, ...])  | Find QUERY among your things: scoped, federated search, logged for improvement.       |
| [`improve`](#ir.cli.improve)(\*[, since, apply, mode, desk, json])      | Turn logged search misses into fixes: ledger entries, find cases, proposals.          |
| [`info`](#ir.cli.info)(name)                                         | Show a corpus's stored config, stats, policy, and any abstention floors.              |
| [`ls`](#ir.cli.ls)()                                               | List registered corpora with their kind, embedder, and record count.                  |
| [`maintain`](#ir.cli.maintain)([name, all, dry_run])                     | Run due background work: incremental reindex, synopsis in its downtime window.        |
| [`misses`](#ir.cli.misses)(\*[, since, window, json])                  | Report the searches that missed: failed, reformulated, or flagged with feedback.      |
| [`neighbors`](#ir.cli.neighbors)(name, \*[, types, depth, limit, ...])    | Show what NAME links to and what links to it, with the line each link is on.          |
| [`register`](#ir.cli.register)(name, kind, \*[, root, pattern, ...])     | Register a named corpus.                                                              |
| [`related`](#ir.cli.related)(query, \*[, k, seeds, scope, types, ...])  | What is linked to what QUERY finds: the search picks the start, the links go on.      |
| [`rm`](#ir.cli.rm)(name)                                           | Unregister a corpus (does not delete its built data).                                 |
| [`schedule`](#ir.cli.schedule)(\*[, every, status, restart, ...])        | Install, inspect, and operate the job that runs `ir maintain`.                        |
| [`search`](#ir.cli.search)(name, query, \*[, k, mode, fusion, ...])    | Search a built corpus and print the top-k hits.                                       |
| [`sweep_select`](#ir.cli.sweep_select)(name, cases, \*[, strategy, ...])     | Sweep selector knobs (max_k × rel) against a case file; print the grid + best.        |
| [`synonyms`](#ir.cli.synonyms)([term, corpus])                           | Show what the synonym ledger knows: a term's aliases and grep regex, or all entries.  |
| [`synonyms_add`](#ir.cli.synonyms_add)(terms, \*[, note, oneway, ...])       | Record corpus vocabulary in the synonym ledger: comma-separated equivalent terms.     |
| [`synonyms_replay`](#ir.cli.synonyms_replay)(name, \*[, apply, mode])           | Replay the synonym ledger's entries against corpus NAME and say which still help.     |
| [`visibility`](#ir.cli.visibility)([name, level])                          | Show who each corpus is for, or label corpus NAME: owner | relay | public.            |
| [`word_index`](#ir.cli.word_index)(name, \*[, drop])                       | Keep corpus NAME's word index on disk, so a lexical search answers at once.           |

### ir.cli.audit(name=None, `*`, depth=2)

Show what a corpus holds (every registered one without a name).

Artifacts by folder, those under a folder the exclude file names, and those
whose indexed text holds a secret-shaped string (what was found is not printed).
–depth is the number of folder levels shown.

### ir.cli.build(name, `*`, embedder=None, full=True)

Build or incrementally update a registered (or preset) corpus.

With synopses on in its policy, this has the LLM write the missing ones, at any hour.

### ir.cli.calibrate_min_score(name, cases, `*`, mode='hybrid', k=10, sensitivity_weight=0.5, persist=False, fusion=None, rerank=None, rerank_text='surface')

Calibrate the absolute abstention min_score floor for a corpus + mode.

Separates in-scope (gold-bearing) from out-of-scope (empty-gold) query top
scores and reports the floor that best splits them, with sensitivity /
specificity / Youden’s J. `cases` must include BOTH gold-bearing and
abstention cases — generate them with `ir eval-gen` (it adds an abstention
slice). `--persist` stores the floor so `ir discover ... --min-score auto`
will abstain by it. `--sensitivity-weight` (0..1, balanced default);
lower it to abstain more readily (precision-leaning). For hybrid, calibrate
with `--fusion blend` (rank-based RRF barely separates — see ir_08) and
query under the same fusion. mode: dense | lexical | hybrid. fusion (hybrid
only): rrf | blend. `--rerank cross-encoder` calibrates the floor for a
reranked search (its own floor, stored apart from the plain one); query with
the same `--rerank` / `--rerank-text`.

### ir.cli.coverage(name='reports')

Report disk-vs-index coverage for a reports or packages corpus (silent-gap detector).

Independently walks every `*/*/docs` and `*/*/misc/docs` tree on disk and
diffs the includable reports against what is actually indexed, listing any
file that is on disk but missing from the index (rebuild with `ir build` to
fix). Catches the ingestion gaps that back-translation evals structurally
cannot — a doc that was never indexed can never be an eval gold id.

### ir.cli.discover(name, query, `*`, k=10, mode='hybrid', strategy='conservative', disclose=False, min_score=None, fusion=None, rerank=None, rerank_text='surface', expand=False, filter=None, variant_weight=1.0, lexical='bm25', prefix=False, log=False, audience=None)

Search a corpus, commit to a distractor-robust subset, and show it.

Retrieves `k` candidates, then *selects* the few high-precision results an
agent should act on (or abstains). `--disclose` additionally loads each
selected item’s body (SKILL.md / file text) via its stored pointer.
`--min-score auto` turns on absolute abstention using the floor calibrated
by `ir calibrate-min-score` (or pass a float). mode: dense | lexical |
hybrid. fusion (hybrid only): rrf (default) | blend (magnitude-preserving;
pair with –min-score for abstention — see ir_08). strategy: conservative |
top_k | rel_threshold | score_gap. `--rerank cross-encoder` adds the
calibrated cross-encoder precision stage (`--rerank-text` picks what it
reads); with `--min-score auto` it uses the floor calibrated under the same
`--rerank` / `--rerank-text`. `--expand` adds the query’s variants from
the synonym ledger (`ir synonyms`). `--filter` takes the JSON form of the
metadata filter (see `search`). `--lexical fts5` / `--prefix`: see `search`
(`--min-score auto` is refused with it: the floors are calibrated on BM25 scores).
`--log` writes the search to the query log (`ir misses` reads it), as `ir find`
always does. `--audience`: see `search`.

### ir.cli.eval(name, cases, `*`, mode='hybrid', k=10)

Score a built corpus’s retrieval against a DiscoveryCase JSONL file.

cases: path to a JSONL file of cases (see [`ir.eval`](ir.eval.html.md#module-ir.eval)); each line is a
`{"query": ..., "gold": [artifact_id, ...]}` record (empty `gold` = an
abstention case). Prints recall@k / NDCG@k / MRR / MAP plus the failure-mode
taxonomy. mode: dense | lexical | hybrid.

NAME `find` scores the `ir find` pipeline instead: each case line is
`{"query", "gold": [ids in order], "scope"?: "repos,packages"}`, and CASES may be
`shipped` (ir’s public examples) or `local` (`<data dir>/find_cases.jsonl`).
Prints MRR, recall@1 and recall@k, and each case’s first gold rank.

### ir.cli.eval_gen(name, out, `*`, k=5, abstention_frac=0.15, max_artifacts=None)

Generate an eval-case file for a corpus by back-translation (needs aix/LLM).

Writes a DiscoveryCase JSONL set (gold cases + an abstention slice) for the
registered corpus *name* to *out*, stamping a corpus-signature into the
header so the frozen file can be checked against the live corpus later. This
command calls an LLM via aix; scoring it afterwards (`ir eval`) is offline.

### ir.cli.eval_select(name, cases, `*`, strategy='conservative', mode='hybrid', k=10, max_k=3, rel=0.9, min_score=None)

Score a selector against a DiscoveryCase JSONL file (selection quality).

Reports the conditional commit rate (the selection decision isolated from
retrieval) plus selection precision / recall / F1 and abstention accuracy.
strategy: conservative | top_k | rel_threshold | score_gap. mode: dense |
lexical | hybrid. max_k / rel / min_score tune the commit (see `ir.select`);
`ir sweep-select` sweeps them to find good values.

### ir.cli.feedback(query_id, `*`, wanted=None, wrong=None, found_elsewhere=None, caller=None)

Record that search QUERY_ID missed: what was wanted, what was wrong, where it was.

`--wanted ID[,ID]`: what should have come back (an id as `ir find` prints it);
`--wrong ID[,ID]`: what came back and is not it; `--found-elsewhere TEXT`: where
it was found in the end. `ir misses` reports these with their searches.

### ir.cli.find(query, `*`, scope=None, k=8, caller=None, session=None, mode=None, budget=None, audience=None, json=False)

Find QUERY among your things: scoped, federated search, logged for improvement.

`--scope repos,packages` picks named scopes (`all`: every scope); without it,
the configured default scopes (`~/.config/ir/scopes.toml`; shipped: repos,
packages, skills; `research` and `sessions` on request). A scope not built on this machine is skipped
and named, never an error. A package and its GitHub repository come back as one
result. Prints one line per result (kind, ids, description, then link and local
path) and the query id; `--json` prints the same as JSON (id, ids, kind, title,
link, local_path, source, score per hit). `--caller` names who asked (default
`$IR_CALLER` or `cli`); `--session` the session (default `$IR_SESSION` or
Claude Code’s). `--mode` forces dense | lexical | hybrid for every corpus (default:
each scope’s own mode, else hybrid). `--budget 10` is how many seconds to wait
for each scope (default: the scope’s, else 30; 0: no limit); a scope over budget is
named, not waited on. `--audience relay` (or `public`) leaves out every corpus not
open to those who will see the result (see `ir visibility`). Hits under `~/.config/ir/exclude` are never shown. Report a miss with `ir feedback QUERY_ID`.
`(weak)` marks a result found only in corpora whose best match is under their
calibrated floor (`ir calibrate-min-score`); all weak: perhaps nothing fits. The
corpora that could not be judged are named (`--json`: `all_weak`, `strength`).
A failed search exits 1, after printing its result (with `--json`, as JSON).

### ir.cli.improve(`*`, since='7d', apply=False, mode=None, desk=False, json=False)

Turn logged search misses into fixes: ledger entries, find cases, proposals.

Replays each miss of the last `--since` (`ir misses`) with `ir find` and
classifies it: fixed, ranked_low, stale_alias, index_gap, or unjudged (nobody said
what was wanted). For ranked_low it tries synonym-ledger entries and keeps one only
if the miss ranks higher and MRR and [recall@10](mailto:recall@10) on `ir eval find local` do not
drop; each judged miss becomes a find case. Index gaps and stale aliases are
written as proposals to `<data dir>/improve_proposals.jsonl`; `--desk` submits
them to the equerry desk instead (only on the desk’s writer of record). Re-tests
older ledger entries first and appends one metrics row per run. Dry run by
default: `--apply` writes, holding the maintenance lock so no `ir maintain`
rebuilds a corpus mid-run. `--mode` forces one ranking mode (default: each
scope’s).

### ir.cli.info(name)

Show a corpus’s stored config, stats, policy, and any abstention floors.

### ir.cli.ls()

List registered corpora with their kind, embedder, and record count.

### ir.cli.maintain(name=None, `*`, all=False, dry_run=False)

Run due background work: incremental reindex, synopsis in its downtime window.

With a name, maintains that corpus; with –all (or no name), every registered
corpus. Idempotent and safe to schedule (cron/launchd): it no-ops what is not
due. A file that cannot be read is named and skipped, and the run still succeeds; when
most files of a corpus cannot be, that corpus failed. –dry-run reports what would run
without doing it.

### ir.cli.misses(`*`, since='7d', window='5m', json=False)

Report the searches that missed: failed, reformulated, or flagged with feedback.

`--since 7d` (s, m, h, d, w) bounds the report; `--window 5m` is how close two
searches by one caller must be to count as a reformulation chain. Reads the query
log that `ir find` (and `ir discover --log`) write; `--json` for tools.

### ir.cli.neighbors(name, `*`, types=None, depth=1, limit=50, corpora=None, refresh=False, json=False, page=None, audience=None)

Show what NAME links to and what links to it, with the line each link is on.

NAME is an id (`reports:my_repo/docs/x.md`, or without the corpus), a file path, an
issue (`owner/repo#12` or its URL) or a title. Read from what the indexed things
say: Markdown and wiki links, GitHub issues, Supersedes / Amends lines, skill
mentions, package dependencies. `--types supersedes,mentions` keeps those types;
`--depth 2` adds the neighbours’ neighbours; `--limit` is how many to show.
`--corpora reports,skills` reads only those (default: every built one). The first
call after a build takes a few seconds; `--refresh` reads the files again.
`--json` prints a nodes-and-links document. `--page links.html` writes a web page
to look around from NAME instead, over the file if there is one: the 500 nearest items
at most two links away (`--types`, `--depth`, `--limit` and `--json` do not
apply to it). `--audience relay` (or `public`) reads only the corpora open to those
who will see the result (see `ir visibility`).

### ir.cli.register(name, kind, `*`, root=None, pattern=None, records=None, metadata_keys=None, id_key=None, text_key=None, embedder='default', reindex_on=None, every_hours=None, synopsis=False, extra_roots=None, repos=None, allow_private=False, visibility=None, exclude_nested_repos=False)

Register a named corpus. kind: skills | packages | reports | files | records | issues.

A `records` corpus is one a package owns: `--records module:attr` names the
callable yielding its record mappings (e.g. `--records annals.records:records`),
`--metadata-keys a,b` the record fields kept as filterable metadata, and
`--id-key` / `--text-key` the fields holding the id and the text (defaults
`id` / `text`).

For a `files` corpus the same two flags read the front matter of the files (the
fields between two `---` lines): `--metadata-keys "tags,description=about,url=https://example.org/{name}"`
keeps a field, a renamed one and one put into a pattern (which cannot hold a comma
here); `--id-key name` is the field that names a file (default: its path).
`--exclude-nested-repos` leaves out the git repositories and worktrees inside the
folder; each run says how many.

An `issues` corpus holds the issues of GitHub repositories, named with `--repos
acme/app,acme/tool`, and which of them block or are part of which. Its builds ask
GitHub with the `gh` command. `--allow-private` lets it hold those of private repositories:
without it, a build stops at one, also when it was public before.

`--extra-roots dir1,dir2` (kind `reports`) also indexes the reports in
those folders, outside the repos’ docs/ trees.

Background-work policy (optional; smart per-kind defaults otherwise — see
`ir.policy`): reindex_on (source-change | interval | manual), every_hours (for
interval), synopsis (enable LLM synopses, run only in the policy’s downtime
window by `ir maintain`).

`--visibility relay` (owner | relay | public) is the widest audience the corpus is
for, which `ir find --audience` goes by (see `ir visibility`).

### ir.cli.related(query, `*`, k=10, seeds=5, scope=None, types=None, caller=None, json=False, audience=None)

What is linked to what QUERY finds: the search picks the start, the links go on.

Runs `ir find` for the first `--seeds` hits, then ranks what their links reach
(see `ir neighbors`), nearest and best connected first, each with the links that lead
to it. For “what is related”, “what replaced this”, “what else touches it”; for a plain
lookup use `ir find`, whose results this does not change. `--scope` is where the
search looks (as in `ir find`; the links go anywhere); `--types supersedes,amends`
follows those links only. `--audience relay` (or `public`) searches, and follows
links into, only the corpora open to those who will see the result (see `ir
visibility`); without it the links go to every built corpus. `--json` prints a
nodes-and-links document. The search is logged like any other. Exits 1 when it fails.

### ir.cli.rm(name)

Unregister a corpus (does not delete its built data).

### ir.cli.schedule(`*`, every=None, status=False, restart=False, remove=False, dry_run=False, backend=None, asked_by=None, quote=None)

Install, inspect, and operate the job that runs `ir maintain`.

Bare `ir schedule` is idempotent: it creates the schedule when there is
none, and when there already is one it reports it (interval, definition,
whether the OS has it loaded, last run) plus how to operate it, rather than
silently reinstalling over a schedule you tuned.

An existing definition’s environment is carried forward by every operation,
so operating a working schedule from a shell that happens to lack $PP never
silently re-points it at a different corpus store.

every: interval as 15m / 2h / 1d, or a plain number of minutes.
status: report only; never mutates.
restart: reload the definition and re-pin it to this interpreter.
remove: stop the schedule and delete its definition.
dry_run: print the definition that would be written, and write nothing.
backend: whenthen | launchd | cron (default: whenthen when it is installed, else whichever this machine provides).
asked_by: whenthen: who asked (a session or tool name).
quote: whenthen: the request, in the words it was made.

### ir.cli.search(name, query, `*`, k=10, mode='dense', fusion=None, rerank=None, rerank_text='surface', expand=False, filter=None, variant_weight=1.0, lexical='bm25', prefix=False, audience=None)

Search a built corpus and print the top-k hits.

mode: dense (cosine) | lexical (BM25) | hybrid (dense + BM25 fused). fusion
(hybrid only): rrf (rank-based, default unless the corpus sets its own) | blend
(magnitude-preserving; better abstention separability — see ir_08).
`--rerank cross-encoder` adds the cross-encoder precision stage (needs the
`ir[rerank]` extra; without it the search warns and keeps the first-stage ranking); `--rerank-text`
picks what it reads: surface (default) | artifact. Reranked scores are on the
reranker’s own scale. `--expand` also searches the query’s variants from the
synonym ledger (`ir synonyms`) and fuses them (best score per artifact across
the variants; the original query is always one of them; `--variant-weight 0.5`
demotes the variants against the query itself, to keep the original on top; 0
keeps variant-only hits at the tail; a `--rerank` stage replaces the weighted scores). `--filter` is a
JSON metadata filter in the Mongo-style form of `ir.search(filter=...)`,
e.g. `--filter '{"project": "dol"}'` or `'{"source": {"$in": ["a", "b"]}}'`;
operators: $eq $ne $in $nin $gt $gte $lt $lte $exists, plus $and/$or/$not.
`--lexical fts5` ranks the lexical leg (mode lexical / hybrid) with the persisted
SQLite FTS5 index (Porter-stemmed; scores on its own scale) instead of in-memory
BM25; `--prefix` then also matches the last query word as a prefix.
`--audience relay` (or `public`) refuses a corpus not open to those who will see
the result (see `ir visibility`), and `--mode grep`, which reads files as they are now.

### ir.cli.sweep_select(name, cases, `*`, strategy='conservative', mode='hybrid', k=10, objective='selection_f1')

Sweep selector knobs (max_k × rel) against a case file; print the grid + best.

Retrieves once per case and reuses the candidates across the whole grid, so
the sweep is cheap. Prints a table (one row per setting, best objective first)
and the winning max_k / rel. Use it to pick `ir.select` defaults empirically.
objective: selection_f1 | selection_precision | selection_recall |
conditional_commit_rate | mean_selected_size. mode: dense | lexical | hybrid.

### ir.cli.synonyms(term=None, `*`, corpus=None)

Show what the synonym ledger knows: a term’s aliases and grep regex, or all entries.

The ledger (`$IR_SYNONYMS` or `<config dir>/synonyms.jsonl`) holds a corpus’s
private vocabulary (nicknames, renamed packages, jargon) learned from misses. Use
the printed regex in `rg` / `astern grep`; `ir search --expand` uses the
same entries. Add with `ir synonyms-add`.

### ir.cli.synonyms_add(terms, `*`, note='', oneway=False, corpus=None, miss_query=None, found=None)

Record corpus vocabulary in the synonym ledger: comma-separated equivalent terms.

`ir synonyms-add "acmecorp, acme corp, ac" --note "client nickname"`. Add only
after a verified find that the word made possible; `--oneway` makes the first
term expand to the others but not back; `--corpus` scopes the entry.
`--miss-query "the query that missed" --found "id1,id2"` records the miss and
what the word found, so the entry can later be replayed through `ir.eval`
(`ir.synonyms_eval.replay_ledger`) and demoted if it does not help.

### ir.cli.synonyms_replay(name, `*`, apply=False, mode='lexical')

Replay the synonym ledger’s entries against corpus NAME and say which still help.

Each entry recorded with `--miss-query` / `--found` is searched with and without
its expansion through `ir.eval`: `helps`, `no_effect`, `hurts` or
`unverifiable` (no provenance, its ids are not in this corpus, or vd missing).
Dry run by default; `--apply` bumps `verified` on a win and demotes a `hurts`
(or a `no_effect` that never won). Demoted entries stay in the file but stop
expanding searches.

### ir.cli.visibility(name=None, level=None)

Show who each corpus is for, or label corpus NAME: owner | relay | public.

`owner`: its owner only (what an unlabelled corpus is). `relay`: also an assistant
that may pass on what it finds. `public`: anyone. `ir find --audience relay` then
searches only what is open to that audience. A scope’s `visibility` in scopes.toml
counts too, and the strictest holds. A corpus with a label of its own that is
registered with another definition becomes its owner’s: build it, then label it.
One that awaits a build of its definition is its owner’s until then, and marked so,
with the files that no build can open it without, if there are any.

### ir.cli.word_index(name, `*`, drop=False)

Keep corpus NAME’s word index on disk, so a lexical search answers at once.

For a corpus of many thousand records: without it, every new process reads them all
before its first lexical search (minutes for a few hundred thousand), and `ir find`
reports the scope as not searched. Built once here, then brought up to date at the end
of each build. Takes disk: about twice the corpus’s text. `--drop` deletes it
and goes back to indexing in memory. See [`ir.keep_word_index()`](ir.html.md#ir.keep_word_index).
