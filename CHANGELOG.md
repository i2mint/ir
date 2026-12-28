# Changelog

All notable changes to this project are documented in this file.

The format is inspired by [Keep a Changelog](https://keepachangelog.com/);
each section corresponds to a git version tag (which is also the release
published to PyPI). Entries are commit subjects and PR titles, verbatim.

## [Unreleased]

### Added

- GitHub issues as a corpus, with which issue blocks which and which is a sub-issue of which: `ir register NAME issues --repos acme/app,acme/tool`, `CorpusSource.from_github_issues` and `ir.issues`. `ir neighbors` and `ir related` follow these links (`blocked_by`, `part_of`), and a document that names an indexed issue leads to it ([#241](https://github.com/i2mint/ir/issues/241))
- `ir neighbors NAME --page links.html` and `ir.links_page.page(focus=None)`: one self-contained web page to look around the links: an item by its title, what links to it and what it links to, each link with where it was read, a tap to move and a search box. It fetches nothing; Cytoscape.js 3.35.0 (MIT) is shipped in the package to draw it ([#241](https://github.com/i2mint/ir/issues/241))
- `ir related QUERY` and `ir.related`: what the typed links lead to from the first hits of a search, ranked by a personalised PageRank, each with the links that lead to it. What `ir find` returns is unchanged ([#241](https://github.com/i2mint/ir/issues/241))
- Who may see a corpus: `ir visibility NAME owner|relay|public` (also `register(visibility=)`, and `visibility` on a scope in `scopes.toml`), and `ir find --audience relay|public` / `find(audience=)`, which leaves out every corpus not open to that audience. A corpus nobody labelled is its owner's. Without an audience nothing changes ([#215](https://github.com/i2mint/ir/issues/215))
- `audience` beyond `ir find`: `ir related` and `ir neighbors` (and `related(audience=)`, `link_graph(audience=)`) read only the corpora open to it, and leave out links to files that are in none of them; `ir search` and `ir discover` (and `ir.search`, `ir.discover`, `ir.tools.search`, `make_search`) refuse a corpus that is not, in the same words as one that does not exist. For an audience only what was indexed is shown, never a file as it is now, by `ir find` too, and `mode="grep"`, which reads files, is refused. Without an audience the searches are as before ([#215](https://github.com/i2mint/ir/issues/215))
- Links read from the indexed text (an item with no readable file) come from its chunks in their order, with what two of them share taken once: a block of code no longer hides the links after it
- A link to a file that holds several records of one corpus is no longer given to the first of them: it is marked `ambiguous`, as a name that several things answer to is ([#257](https://github.com/i2mint/ir/issues/257))
- `ir neighbors NAME` and `ir.links`: the typed links around one artifact, read with no model from what the indexed things already say (Markdown and wiki links, GitHub issues, Supersedes / Amends lines, skill mentions, package dependencies), each with its file, its line and how certain it is. `from ir.links import ego` returns the same as a nodes-and-links document. Search results are unchanged ([#241](https://github.com/i2mint/ir/issues/241))
- `ir audit` masks tokens joined to a word in ids and folder names, hides an id a custom `scan` flags, and lists ids that mask alike apart; `AuditReport.ids` gives the real id behind each label ([#245](https://github.com/i2mint/ir/issues/245))
- `ir audit` also lists what may be a secret that no known pattern names, for a person to look at (`AuditReport.suspects`, `ir.secret_scan.suspect_kinds`: a value given to something called a password, token or key; a long random string; a base64 key line), and says that its count of secret-shaped strings covers known patterns only ([#234](https://github.com/i2mint/ir/issues/234))
- `fuse_hits(ties="min")`: a source's equal raw scores share their best rank (1, 1, 3) instead of being numbered in list order, so a source that ties often no longer decides the order by input position. The default, `"ordinal"`, is unchanged ([#242](https://github.com/i2mint/ir/issues/242))
- `ir improve [--since 7d] [--apply]`: the search-improvement loop. Replays logged misses with `ir find`, classifies them (fixed, ranked low, stale alias, index gap, unjudged), keeps synonym-ledger entries only when the miss ranks higher and `ir eval find local` does not drop, adds the misses as cases, writes index gaps and stale aliases as proposals to a JSON-lines file (`--desk`: to an equerry desk), re-tests older entries, and appends a metrics row per run. Shipped skill `search-improve` ([#218](https://github.com/i2mint/ir/issues/218))
- `find(formulate=...)`: `ir find` searches the synonym ledger's variants of the query too (identity while the ledger is empty) and names them; `add_synonyms(verified=...)` ([#218](https://github.com/i2mint/ir/issues/218))

- `ir find QUERY [--scope a,b] [-k 8] [--caller NAME] [--json]`: scoped, federated search for people and assistants over named scopes (`~/.config/ir/scopes.toml`, defaults shipped); unbuilt scopes are skipped and named; a package and its repository merge into one result; every query is logged. `ir feedback`, `ir misses`, `ir discover --log`, and `ir eval find CASES` (a find case file, MRR / recall@k) ([#213](https://github.com/i2mint/ir/issues/213))

- `ir.search(corpus, pattern, mode="grep")`: grep the files a corpus indexed, live, under its artifact ids (file-backed corpora; `k`, `filter` and `grep={...}` options apply). `ir.corpus_paths(corpus)` gives the `{artifact_id: file}` map, and `grep_hits(paths=...)` takes one in place of `roots` ([#152](https://github.com/i2mint/ir/issues/152))
- `grep_hits(score_line=...)`: per-line scores, so a title or heading match outranks a body mention; ships `ir.markdown_heading_score` and `ir.json_field_score` (field weights for JSONL records) ([#152](https://github.com/i2mint/ir/issues/152))
- `ir.with_synopsis(..., when=...)` — conditional synopsis: synthesize only where a predicate holds; ships `ir.thin_description_predicate` / `ir.make_thin_description_predicate` and an opt-in `TOPICAL_SYNOPSIS_PROMPT` ([#63](https://github.com/i2mint/ir/issues/63))
- `ir schedule` — install, inspect and operate the OS job that runs `ir maintain` (launchd on macOS, cron elsewhere) ([#75](https://github.com/i2mint/ir/issues/75))

### Changed

- `ir.build` embeds and writes every few batches instead of holding every changed artifact until the end: a build that is killed, or whose source raises part-way, keeps what it did and is continued by the next one, and a large folder does not fill the memory (a change of embedder or normalizer still writes at the end, so searches keep working). During a long build a search from a new process reads the records anew after each write. The FTS5 file is dropped by the build after a stopped one. A full pass over a document folder drops the extraction cache's entries for files that are gone or changed ([#240](https://github.com/i2mint/ir/issues/240))
- The next build after a change of the default redaction repairs what an earlier version redacted too much, not only too little: an artifact that something was redacted in is compared with a fresh plan and embedded again only if it differs (with a synopsis strategy, those artifacts are summarised again). The redaction id is now `secrets-4`, so every index is looked at once. An index built with a custom `redact` has every artifact compared; one that a default build has already gone over since keeps the custom redaction until it is built anew ([#238](https://github.com/i2mint/ir/issues/238))
- The old words of a document that was pruned or edited leave the FTS5 file during the build, and no longer linger in it after a sync (a process that still holds the earlier corpus open can write them back until it reopens it); `ir find` applies to a description read from a file the redaction its corpus was built with ([#234](https://github.com/i2mint/ir/issues/234))
- `ir find` expands each query from the synonym ledger by default (identity while the ledger is empty or names none of its words; `formulate=None` turns it off). `ir eval find` does not, unless given `formulate=`, so its numbers stay reproducible ([#218](https://github.com/i2mint/ir/issues/218))
- `ir find` shows a Markdown hit's frontmatter `description` (agents, skills) instead of the line its matched chunk starts with ([#218](https://github.com/i2mint/ir/issues/218))

- A corpus folds its queries with the normalizer its strategy applied to the indexed text (`Fields(normalize=...)`), in every mode: `ir.build` records it (a `"module:attr"` reference is persisted and reopened by `open_corpus`; a callable warns on reopening, and `open_corpus(query_normalize=...)` hands it back). Folded text is no longer missed by an unfolded query ([#146](https://github.com/i2mint/ir/issues/146))
- Lexical and hybrid search use vd's `bm25s` engine when the `bm25s` package is installed (the new `ir[bm25s]` extra): the same top-50 as the pure-Python engine, scores equal to float32 rounding, lexical queries 5x to 16x faster. `ir.retrieve.BM25_ENGINE = "python"` restores bit-identical scores ([#171](https://github.com/i2mint/ir/issues/171))

- `ir.with_synopsis(ir.Package())` no longer sends every string field of a Package record (including its local `path`) to the LLM: strategies declare `synopsis_fields` (`Package`: name, description, readme) and `make_llm_synthesizer(text_fields=...)` sends only those. The fields fold into the default `synthesizer_id`, so Package synopses built before this re-synthesize (unless you pass your own `synthesizer_id`) ([#101](https://github.com/i2mint/ir/issues/101))
- `ir maintain --all` is fault-isolated per corpus and exits non-zero when any corpus fails; a named `ir.maintain(name)` still raises ([#75](https://github.com/i2mint/ir/issues/75))
- `ir maintain` (CLI) takes a single-run lock so a scheduled sweep and a manual one cannot interleave writes to a corpus store ([#77](https://github.com/i2mint/ir/issues/77))

### Added

- `ir find` marks the results of a corpus whose best match is under its calibrated floor (`(weak)`, and a first line when all are), and names the corpora it could not judge: those without a floor for the mode or with one that separates nothing, and those whose scores are not of a plain search (a kept word index, a query widened with synonyms, a word search restricted to an audience). In `--json`: `all_weak`, `strength` per corpus and `weak` per hit ([#278](https://github.com/i2mint/ir/issues/278))

### Fixed

- A synopsis that the LLM failed to write is reported by `ir build` and `ir maintain` (and in `Corpus.incomplete`), and tried again: by each of the next builds up to three tries, then once a day at most (a change of the artifact starts the count anew). The artifact passed for complete until it changed. (One that failed under an earlier version left no trace, so it is written when its artifact changes)
- A corpus kept open reads its records once for lexical searches, until one is written, and `lexical="fts5"` compares its index with them once; both happened on every search of a corpus that is only searched by words
- The synopsis policy of a registered corpus holds for every build of it. `scope = "recent"` with `window_days` now limits which sessions, records or issues are sent to the LLM (it was shown by `ir info` and not applied), and `ir build NAME` writes and keeps the same synopses as `ir maintain` (it dropped them, and the next run wrote them again). A synopsis stays while the text given to the LLM does, also when the window has moved on or other metadata changed. `ir build` calls the LLM for the missing ones at any hour; `downtime_hours` is for `ir maintain`
- Refreshing the links of a corpus (`edge_extractor=`) no longer has the synopses of unchanged artifacts written again
- A corpus counts as built when a build has left something in its folder, not when the folder is there, and opening a corpus no longer makes one: after `ir ls`, a corpus that was never built can be given its visibility, and a preset is not listed as built
- `ir.tools.search` and the tools of `ir.make_search` return up to `k` results, as they say; they never returned more than 3. Those that score much less than the best one are still left out, which in hybrid mode (scores from ranks) leaves about seven of each corpus
- `ir.discover` over several corpora refuses `min_score="auto"` with another word engine than BM25 (`lexical="fts5"`), as it does over one: the floors are calibrated on BM25 scores
- `ir find` puts the same results first whether 3 or 12 are asked for: it reads at least 24 candidates of each corpus, where the depth followed `k` and a small one could miss a title match ([#280](https://github.com/i2mint/ir/issues/280))
- `search(formulate=...)` with several queries reads each as deep as a single query (`fetch_k`, else `max(k*5, 50)` when hits are collapsed per artifact), so a document of many chunks no longer crowds the others out; with `per_artifact=False` a surface that several queries find is one hit ([#280](https://github.com/i2mint/ir/issues/280))
- A build of a `reports` corpus whose projects folder is not there or cannot be listed fails and keeps the index, as with a missing extra root (and now one that cannot be listed); it read it as a folder without reports
- Two builds of one corpus at once end on what was read last: `ir build`, `ir maintain` and `build_corpus` (through the new `ir.build_registered`) read the source once no other build runs, so an older text, or a repository since turned private, does not come back ([#266](https://github.com/i2mint/ir/issues/266))
- An issue that two corpora hold is one result of `ir find`, and one item on a page of links ([#266](https://github.com/i2mint/ir/issues/266))
- Registering a corpus again keeps its visibility when what it reads is the same, even if its search defaults change ([#266](https://github.com/i2mint/ir/issues/266))
- `ir discover --disclose` redacts what it reads from a file as the index of that corpus was ([#266](https://github.com/i2mint/ir/issues/266))
- A build with a redaction also redacts the links stored by an earlier one without it ([#266](https://github.com/i2mint/ir/issues/266))
- `search(lexical="fts5")` restricted by a `doc_filter`, a `filter` or `surfaces` scores the records left as an index of those records alone would: what was rejected no longer counts in the word statistics. Those scores change; an unrestricted search is as before ([#262](https://github.com/i2mint/ir/issues/262))
- A corpus is open to others (by `ir visibility`, or a scope's `visibility`) only when the last full build of its index read the definition that is registered now. So one that was defined otherwise, or whose index an older ir made or Python code built from a source of its own, is its owner's until `ir build NAME` has ended; `ir visibility` marks it
- What the exclude file names is not shown by `ir search` and `ir discover` to an `audience`, even from an index made before it was excluded; and `ir find` leaves it out before it ranks
- `ir discover --audience … --disclose` shows no text of a file as it is now, as `ir.discover` did not
- A corpus that is defined otherwise and built again keeps nothing of the old definition for an artifact of the same name and words: no path in another folder, no field that `metadata_keys` no longer names, and no text of a field that the change signal does not cover (`text_key="body"` beside a `text`)
- Two builds of one corpus at the same time no longer mix what they write: the second waits for the first, also from another process
- A relative folder given to `ir register` (`--root`) is kept as an absolute path, so that a scheduled build, which runs from another folder, reads the same one
- A corpus built by an older ir with a redaction of its own: `ir find` and `ir neighbors` no longer quote its files with the default redaction only; and the link graph kept in the cache is read again after a change of redaction
- One item whose path is no possible file name, or is in a folder that is closed, no longer stops `ir find`, `ir neighbors` and `ir related`
- The link graph kept in the cache can be read by its owner only

## [0.1.163] - 2026-12-28

- ir find marks what is found only under a calibrated floor ([#291](https://github.com/i2mint/ir/pull/291))

## [0.1.162] - 2026-12-28

- A synopsis that could not be written is reported and tried again ([#290](https://github.com/i2mint/ir/pull/290))

## [0.1.161] - 2026-12-28

- A corpus kept open reads its records once for lexical searches ([#288](https://github.com/i2mint/ir/pull/288))

## [0.1.160] - 2026-12-28

- The tests of find over its time budget end the threads they start ([#289](https://github.com/i2mint/ir/pull/289))

## [0.1.159] - 2026-12-28

- The synopsis policy of a corpus holds for every build of it ([#286](https://github.com/i2mint/ir/pull/286))

## [0.1.158] - 2026-12-28

- A corpus is built when a build has left something, not when its folder is there ([#284](https://github.com/i2mint/ir/pull/284))

## [0.1.157] - 2026-12-28

- A search tool returns as many results as asked for; federated auto floors are for BM25 scores ([#287](https://github.com/i2mint/ir/pull/287))

## [0.1.156] - 2026-12-28

- ir find and formulated searches read as deep whatever k is ([#285](https://github.com/i2mint/ir/pull/285))

## [0.1.155] - 2026-12-28

- A reports build without its projects folder fails and keeps the index ([#283](https://github.com/i2mint/ir/pull/283))

## [0.1.154] - 2026-12-27

- ir-search skill: description within the 1024 characters agents read ([#282](https://github.com/i2mint/ir/pull/282))

## [0.1.153] - 2026-12-24

- A large corpus keeps its word index on disk; find says first what it did not search ([#279](https://github.com/i2mint/ir/pull/279))

## [0.1.152] - 2026-12-24

- files corpus: an option to leave out nested git repositories ([#273](https://github.com/i2mint/ir/issues/273)) ([#277](https://github.com/i2mint/ir/pull/277))

## [0.1.151] - 2026-12-24

- ir visibility names the files that keep a corpus closed ([#276](https://github.com/i2mint/ir/pull/276))

## [0.1.150] - 2026-12-24

- What a build could not read is not deleted: folders, links, reports, documents, odd names ([#274](https://github.com/i2mint/ir/pull/274))

## [0.1.149] - 2026-12-23

- A file that cannot be read is skipped and named, and the rest of the corpus is indexed ([#272](https://github.com/i2mint/ir/pull/272))

## [0.1.148] - 2026-12-23

- Builds read their source in turn, and labels, copies and stored links hold ([#269](https://github.com/i2mint/ir/pull/269))

## [0.1.147] - 2026-12-23

- files corpora: fields of the front matter as metadata to filter on ([#267](https://github.com/i2mint/ir/pull/267))

## [0.1.146] - 2026-12-23

- A corpus closes to others when its source turns private, or when text is stored without redaction ([#265](https://github.com/i2mint/ir/pull/265))

## [0.1.145] - 2026-12-23

- GitHub issues as a corpus, with what blocks what ([#241](https://github.com/i2mint/ir/issues/241)) ([#264](https://github.com/i2mint/ir/pull/264))

## [0.1.144] - 2026-12-23

- fts5: a restricted search returns what a corpus without the rejected records would ([#262](https://github.com/i2mint/ir/issues/262)) ([#263](https://github.com/i2mint/ir/pull/263))

## [0.1.143] - 2026-12-22

- A corpus is open to others only when its index was built from the definition registered now, and other faults of audiences and links ([#254](https://github.com/i2mint/ir/issues/254)) ([#261](https://github.com/i2mint/ir/pull/261))

## [0.1.142] - 2026-12-22

- links: a link to a file of several records is to none of them in particular ([#257](https://github.com/i2mint/ir/issues/257)) ([#260](https://github.com/i2mint/ir/pull/260))

## [0.1.141] - 2026-12-22

- audience on related, neighbors, search and discover ([#215](https://github.com/i2mint/ir/issues/215)) ([#259](https://github.com/i2mint/ir/pull/259))

## [0.1.140] - 2026-12-22

- ir neighbors --page: one HTML file to look around from an item ([#241](https://github.com/i2mint/ir/issues/241)) ([#258](https://github.com/i2mint/ir/pull/258))

## [0.1.139] - 2026-12-22

- ir related: what a search's first hits lead to, over their links ([#241](https://github.com/i2mint/ir/issues/241)) ([#256](https://github.com/i2mint/ir/pull/256))

## [0.1.138] - 2026-12-22

- ir audit: mask tokens joined to words, tell apart ids that mask alike ([#245](https://github.com/i2mint/ir/issues/245)) ([#255](https://github.com/i2mint/ir/pull/255))

## [0.1.137] - 2026-12-22

- ir audit: see a pass made of digits ([#245](https://github.com/i2mint/ir/issues/245), row 3) ([#253](https://github.com/i2mint/ir/pull/253))

## [0.1.136] - 2026-12-22

- ir search follows the corpus's own search defaults ([#251](https://github.com/i2mint/ir/issues/251)) ([#252](https://github.com/i2mint/ir/pull/252))

## [0.1.135] - 2026-12-22

- Preset search defaults, measured: no preset changes, blend is a trade for skills ([#183](https://github.com/i2mint/ir/issues/183)) ([#250](https://github.com/i2mint/ir/pull/250))

## [0.1.134] - 2026-12-22

- ir neighbors and ir.links: typed links around an artifact, read from the documents ([#241](https://github.com/i2mint/ir/issues/241)) ([#247](https://github.com/i2mint/ir/pull/247))

## [0.1.133] - 2026-12-22

- Who may see a corpus: visibility labels, and ir find for an audience (first slice of [#215](https://github.com/i2mint/ir/issues/215)) ([#249](https://github.com/i2mint/ir/pull/249))

## [0.1.132] - 2026-12-22

- ir.build embeds and writes in batches; a document pass prunes the extraction cache ([#240](https://github.com/i2mint/ir/issues/240)) ([#248](https://github.com/i2mint/ir/pull/248))

## [0.1.131] - 2026-12-22

- A new redaction id repairs over-redacted records too ([#238](https://github.com/i2mint/ir/issues/238)) ([#246](https://github.com/i2mint/ir/pull/246))

## [0.1.130] - 2026-12-22

- ir audit: a broader detector; find follows the redaction of the build; FTS5 forgets at once ([#234](https://github.com/i2mint/ir/issues/234)) ([#244](https://github.com/i2mint/ir/pull/244))

## [0.1.129] - 2026-12-22

- fuse_hits(ties="min"): equal raw scores share their best rank ([#242](https://github.com/i2mint/ir/issues/242)) ([#243](https://github.com/i2mint/ir/pull/243))

## [0.1.128] - 2026-12-14

- CorpusSource.from_documents: PDF and Office folders, cached extraction ([#236](https://github.com/i2mint/ir/issues/236)) ([#239](https://github.com/i2mint/ir/pull/239))

## [0.1.127] - 2026-12-14

- Audit follow-ups: sk- slugs, path/URL keys, URL placeholders ([#234](https://github.com/i2mint/ir/issues/234)) ([#237](https://github.com/i2mint/ir/pull/237))

## [0.1.25] - 2026-06-18

- Add opt-in embedded deps surface to ir.strategy.Package ([#62](https://github.com/i2mint/ir/pull/62)) ([#69](https://github.com/i2mint/ir/pull/69))

## [0.1.24] - 2026-06-18

- Add graded package-relevance eval harness to ir.eval ([#66](https://github.com/i2mint/ir/pull/66)) ([#67](https://github.com/i2mint/ir/pull/67))

## [0.1.23] - 2026-06-16

- Search perf + sessions corpus + background-work policy + oa→aix ([#60](https://github.com/i2mint/ir/pull/60))

## [0.1.22] - 2026-06-13

- with_synopsis — LLM-derived synopsis surfaces as collapsed-tree routing fuel ([#48](https://github.com/i2mint/ir/pull/48))

## [0.1.21] - 2026-06-13

- traverse(query, store, policy) — query-time graph traversal with operator-enforced safety ([#47](https://github.com/i2mint/ir/pull/47))

## [0.1.20] - 2026-06-13

- links: typed-edge view on CorpusStore + GraphStore protocol ([#46](https://github.com/i2mint/ir/pull/46)) ([#53](https://github.com/i2mint/ir/pull/53))

## [0.1.19] - 2026-06-12

- expand(hit) — retrieval-time context expansion operator + neighborhood policies ([#45](https://github.com/i2mint/ir/pull/45)) ([#52](https://github.com/i2mint/ir/pull/52))

## [0.1.18] - 2026-06-12

### Fixed

- fix(strategy): _split never emits blank chunks ([#50](https://github.com/i2mint/ir/pull/50)) ([#51](https://github.com/i2mint/ir/pull/51))

## [0.1.17] - 2026-06-12

- Expansion prereq: SearchHit.surface_index + ledger-backed sibling addressing ([#44](https://github.com/i2mint/ir/pull/44)) ([#49](https://github.com/i2mint/ir/pull/49))

## [0.1.16] - 2026-06-12

- Cross-source fusion: SearchHit.source provenance, fuse_hits, federated discover ([#42](https://github.com/i2mint/ir/pull/42))

## [0.1.15] - 2026-06-11

### Added

- feat(retrieve): injectable query-formulation seam — formulate= + make_llm_formulator ([#32](https://github.com/i2mint/ir/pull/32)) ([#41](https://github.com/i2mint/ir/pull/41))

## [0.1.14] - 2026-06-11

### Added

- feat: registry.retrievers() Mapping view + Selection.sufficient signal ([#40](https://github.com/i2mint/ir/pull/40))

## [0.1.13] - 2026-06-11

### Added

- feat: agent-ready retrieval seams — as_retriever, SearchHit.to_dict, disclose(store=) ([#39](https://github.com/i2mint/ir/pull/39))

## [0.1.12] - 2026-06-11

### Added

- feat(retrieve): magnitude-preserving "blend" hybrid fusion (opt-in) ([#31](https://github.com/i2mint/ir/pull/31))

## [0.1.11] - 2026-06-11

- test+refactor: consume ef RETRIEVAL_METRICS (SSOT); frozen real fixture; guard tests ([#27](https://github.com/i2mint/ir/pull/27))

## [0.1.10] - 2026-06-11

- chore: production hardening — real lint, surfaced-defect fixes, API docs ([#26](https://github.com/i2mint/ir/pull/26))

## [0.1.9] - 2026-06-11

### Added

- feat(eval): min_score calibration — abstention floors via score separability ([#25](https://github.com/i2mint/ir/pull/25))

## [0.1.8] - 2026-06-07

### Added

- feat(eval): selector tuning — sweep_selector + tuned conservative defaults ([#24](https://github.com/i2mint/ir/pull/24))

## [0.1.7] - 2026-06-06

### Added

- feat(select): selection stage + progressive disclosure + discover tool ([#11](https://github.com/i2mint/ir/pull/11)) ([#23](https://github.com/i2mint/ir/pull/23))

## [0.1.6] - 2026-06-06

- perf(retrieve): cache BM25 index per corpus (lexical/hybrid no longer rebuild per query) ([#22](https://github.com/i2mint/ir/pull/22))

## [0.1.5] - 2026-06-06

### Docs

- docs(eval): ir_05 capability-discovery eval run findings ([#20](https://github.com/i2mint/ir/pull/20))

## [0.1.4] - 2026-06-06

### Added

- feat(eval): LLM-backed case generation (ir.eval_gen) for the eval harness ([#19](https://github.com/i2mint/ir/pull/19))

## [0.1.3] - 2026-06-06

### Added

- feat(eval): retrieval-centric capability-discovery eval harness (ir.eval)

## [0.1.2] - 2026-06-05

- Add hybrid retrieval: BM25 + RRF + optional rerank hook ([#17](https://github.com/i2mint/ir/pull/17))

## [0.1.1] - 2026-06-05

- CLI + named-corpus registry; bump to 0.1.0 ([#15](https://github.com/i2mint/ir/pull/15))
- Foundation: corpus-source substrate, persistence, retrieval (3 corpora live) ([#14](https://github.com/i2mint/ir/pull/14))
- Initial commit
