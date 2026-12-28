> built 2026-12-28 10:13 UTC from f4d9049 (master) · ir 0.1.162. Details: build_info.json

# index.html.md

# ir

`ir` is an information-retrieval substrate for agentic systems: one “find the relevant things in this corpus” contract over skills, packages, documents, sessions, MCP tools or any mapping. It retrieves candidates, commits to a small high-precision subset (or abstains), and loads each committed item’s payload only when asked.

[For developers with a pulse →]()

## Quickstart

```bash
pip install ir
```

```python
import ir

# Define a corpus, build the index (incremental), then discover.
source = ir.CorpusSource.from_skills()  # your agent skills (read through `priv`)
# Other sources: from_packages(), from_md_reports(), from_claude_sessions(),
# from_github_issues(repos), from_files(root),
# from_documents(root)  # PDF/Office folders (pip install ir[documents]),
# from_mapping(docs, name=...), from_mcp_tools(tools),
# from_records(fetcher="mypkg.recall:records")  # records another package owns
corpus = ir.build(source)  # embed + persist under XDG dirs
result = ir.discover(corpus, "how do I deploy the app to the server")

for item in result.results:
    print(item.score, item.name)  # the committed few (or result.abstained)
print(result.to_dict())  # JSON-serializable (qh / HTTP ready)
```

## Install

`ir` is **light by default** — `numpy` + [`dol`](https://github.com/i2mint/dol) for storage, plus [`ef`](https://github.com/thorwhalen/ef) / [`vd`](https://github.com/i2mint/vd) for embedding and lexical/hybrid retrieval. Python ≥ 3.10.

Notes for the default (semantic) path:

- The default embedder is `all-MiniLM-L6-v2` (384-dim, via `sentence-transformers`), **downloaded on first build** (needs network) and cached under `~/.cache/ir`. For a fast, offline, dependency-light run — tests, CI, quick experiments — pass `embedder="light"` (a numpy-only hashing embedder): `ir.build(source, embedder="light")`.
- `ir` sets `USE_TF=0` on import so `transformers` does not pull in TensorFlow (which crashes on some numpy ABIs); import `ir` before anything that imports `transformers`.
- Case generation (`ir.eval_gen`) and the optional LLM selector need an LLM via [`aix`](https://github.com/thorwhalen/aix) — install the extra, `pip install "ir[llm]"`. Scoring and evaluation themselves stay offline. The LLM is an *injected callable* at every seam, so it can run on a Claude subscription instead of a metered key — see [`ir_10`](misc/docs/ir_10%20--%20LLM%20Routing%20--%20Running%20Agentic%20Search%20on%20a%20Claude%20Subscription%20instead%20of%20pay-as-you-go.md) (MCP sampling for connectors / the Agent SDK for Claude Code).

## For agents: the agentic layer

**Skills.** `ir` ships three [Agent Skills](https://agentskills.io):

| Skill             | Use it to                                                                   | Real files                                                |
|-------------------|-----------------------------------------------------------------------------|-----------------------------------------------------------|
| `ir-search`       | search a user’s `ir` corpora and review the hits for real relevance         | `ir/data/skills/ir-search/` (ships with `pip install ir`) |
| `search-improve`  | run `ir improve` and judge the search misses code cannot                    | `ir/data/skills/search-improve/` (ships with the package) |
| `ir-dev-workflow` | work on `ir` itself: module map, tests, conventions, the ir/raglab boundary | `skills/ir-dev-workflow/` (repository only)               |
```bash
gh skill install i2mint/ir ir-search --agent claude-code        # GitHub CLI with the `skill` command
npx skills add i2mint/ir --skill ir-search                       # or the skills CLI
```

The consumer skills also travel inside the installed package. Find them with `python -c "import ir, os; print(os.path.join(ir.__path__[0], 'data', 'skills'))"`, then link it with the [`skill`](https://github.com/thorwhalen/skill) package (`skill link-skills <that path>`) or copy the folder into `~/.claude/skills/`. In a clone of this repository, Claude Code finds all three through the relative symlinks in `.claude/skills/` (on Windows, clone with `git config core.symlinks true` and symlink permission, or install the skills as above).

**Subagent and instructions.** `.claude/agents/ir-discover-agent.md` is a reviewing search subagent: it writes several queries, reads and grades the candidates, reformulates, and returns only the verified few. `.claude/CLAUDE.md` holds the project instructions a coding agent needs, including the ir/raglab boundary.

**What an agent can do with `ir`:**

- Give itself one search tool over a large catalogue (skills, MCP tools, packages, documents) instead of loading every schema into context.
- Commit to the few results worth acting on, or abstain when nothing fits (`min_score=`, or `min_score="auto"` with a calibrated floor).
- Search several corpora in one call (`ir.discover(["skills", "packages"], query)`) and get JSON-ready results (`.to_dict()`, `ir.tools.search`).

**Compared with the Claude API’s tool search tool.** The API’s built-in tool search (regex or BM25 over the tool definitions sent in the same request) is the zero-infrastructure choice for one Claude agent with a modest toolset. `ir` covers what it cannot see: several corpora at once (skills, packages, documents, sessions as well as MCP tools), dense, lexical and hybrid retrieval, and a calibrated floor to abstain when nothing fits. The two compose: `ir` can sit behind the API tool as its custom search, returning its selection as `tool_reference` blocks.

A minimal runnable example, offline and with no model download (the `light` embedder is a numpy-only hashing embedder):

```python
import ir
from ir.store import CorpusStore

tools = [
    {
        "name": "fetch_url",
        "description": "Fetch a web page over HTTP and return its text",
    },
    {"name": "send_email", "description": "Send an email message to a recipient"},
    {"name": "list_files", "description": "List the files in a directory"},
]
source = ir.CorpusSource.from_mcp_tools(tools)  # embeds name + description only
corpus = ir.build(source, store=CorpusStore.memory(), embedder="light")

result = ir.discover(corpus, "fetch the text of a web page", mode="dense")
assert [item.name for item in result.results] == ["fetch_url"]

nothing = ir.discover(corpus, "bake a chocolate cake", mode="dense", min_score=0.3)
assert nothing.abstained  # no tool clears the floor, so the agent is told so
```

> ### Looking for a search *agent*?

> **`ir` is a retrieval *substrate*, not a search agent — it has no agent of its own.** `ir.discover` is a deterministic, single-shot `retrieve → select → disclose` pipeline: it embeds your query *verbatim* (no LLM query rewriting) and commits via a score rule (no LLM reviewing the results). There is no planner and no *back-edge* (evaluate → reformulate → search again) — and that back-edge is precisely what makes a system an agent.

> If you want the **agent** — a planner, an LLM formulator that rewrites queries, and the evaluator→reformulate loop over one or more `ir` corpora — reach for **[`raglab`](https://github.com/thorwhalen/raglab)**, which is **built on top of `ir`** (`raglab` imports `ir`; `ir` never imports `raglab`, so it stays installable-light and offline-by-default).

> Prefer to drive it from **Claude Code** instead of a coded agent? `ir` ships a reviewing **search subagent** and an `ir-search` **skill** (see [the agentic layer]()) — a lightweight “raglab-in-instructions” that formulates queries, *reads and judges* candidates against your real intent, filters, and reformulates, all on your Claude subscription (see [`ir_10`](misc/docs/ir_10%20--%20LLM%20Routing%20--%20Running%20Agentic%20Search%20on%20a%20Claude%20Subscription%20instead%20of%20pay-as-you-go.md)).

## Install on a fresh server

A machine with only a system `python3` cannot run `ir` (no `numpy`, `dol`, `ef`, `vd`, `cw`). One command gives you an `ir` on `PATH`, in its own isolated environment:

```bash
uv tool install ir          # puts `ir` on PATH (~/.local/bin)
ir discover packages "cache"
```

Or install into an environment you own: `uv pip install --python <env>/bin/python ir` (a distro-managed system Python refuses this; use `uv tool install`). If you run `ir` where its dependencies are missing, it now says which ones and prints these commands, instead of a bare `ModuleNotFoundError` from `ir/base.py`.

**Where the index comes from.** Nothing is shipped or synced: each machine builds its own indexes from what is on that machine. The first `ir discover` on a machine that never built one prints `corpus 'packages' is empty; build it first: ir build packages`. Run it once (`ir build skills`, `ir build packages`, …); later builds are incremental, and `ir maintain --all` (or `ir schedule`) keeps them fresh. Indexes live under `~/.local/share/ir`.

**What the `packages` corpus covers.** Every repo on disk, not only Python packages: the `.pth` manifest’s packages first, then every checkout `priv.layout.scan_fleet` finds under the letter dirs (JS/TS apps, data repos), with `package.json` supplying the description when there is no `pyproject.toml` one. Without `priv` installed it is the manifest alone. `CorpusSource.from_packages(repos=...)` replaces the enumeration. To keep a repo out of the index on one machine, add an `fnmatch` pattern for its path (relative to the projects folder, e.g. `q/some-private-repo`) to `~/.config/ir/exclude`, one per line; the next build drops its records.

**How long a first build takes.** With the light embedder (no model download), `ir build packages` over about 2,800 records took 12 s on a small server. With the default MiniLM embedder the first build also downloads the model (about 90 MB) and embeds on CPU, which measured 64 s over 494 records on a 2026 Mac with the model already cached (about 0.13 s per record, so roughly 6 minutes at the 2,800 records above; the one-off model download is extra and was not timed); `uv pip install --python <python> 'ef[sentence-transformers]'` enables it. Without that package `ir build` warns and builds with the light embedder.

A corpus is pinned to the embedder it was built with (its `embedder_id`, shown by `ir info`), so installing or removing `sentence-transformers` later does not break querying. To switch embedders, re-embed with `ir build NAME`.

## The pipeline

`ir` is a six-stage pipeline, each stage a small, swappable seam:

| Stage        | Entry point    | What it does                                                                                                     |
|--------------|----------------|------------------------------------------------------------------------------------------------------------------|
| **source**   | `CorpusSource` | what is in the corpus + what counts as stale                                                                     |
| **index**    | `ir.build`     | decompose artifacts into embeddable *surfaces*, embed, persist (incremental, idempotent)                         |
| **retrieve** | `ir.search`    | hard metadata filter + `dense` / `lexical` / `hybrid` ranking                                                    |
| **expand**   | `ir.expand`    | stitch a hit’s stored neighborhood (sentence window / whole artifact) into the passage downstream reads — opt-in |
| **select**   | `ir.select`    | commit to a distractor-robust subset, or abstain                                                                 |
| **disclose** | `ir.disclose`  | load the heavy payload (SKILL.md body, package pointer, file text) for committed items — append-only             |

`ir.discover` chains retrieve → select → disclose into the single agent-callable (and `qh`-exposable) tool. Pass a **list** of corpus names for single-shot *federated* discovery across several corpora:

```python
ir.discover(["skills", "packages"], "deploy the app")  # fan-out → fuse → select
ir.discover(
    ["skills", "packages"], q, min_score="auto"
)  # gate each source on its own floor
```

Each source is searched and gated on its **own** calibrated abstention floor *before* any merging; the survivors then rank-fuse (weighted RRF via `ir.fuse_hits`) — raw scores never cross a source boundary, because scores from different corpora / embedders / modes live on incommensurable scales. Every hit carries its corpus name as `hit.source`, so same-id artifacts from different corpora stay distinct, attributable results. The caller names the sources; `ir` never chooses the set (source planning belongs to the agent layer — see [`raglab`](https://github.com/thorwhalen/raglab)).

### Retrieve

```python
hits = ir.search(corpus, "deploy app", mode="hybrid")  # dense | lexical | hybrid (RRF)
```

Dense is exact brute-force cosine; `lexical` is Okapi BM25; `hybrid` fuses both by Reciprocal Rank Fusion (the strongest default for short, identifier-heavy capability text). Lexical/hybrid reuse [`vd`](https://github.com/i2mint/vd); dense needs only numpy.

Hybrid has a second fusion, `fusion="blend"` — a magnitude-preserving score blend instead of rank-RRF. RRF discards score magnitude, which is exactly what abstention calibration needs, so `blend` separates in-scope from out-of-scope queries far better (and even beats dense); the tradeoff is lower lexical recall on terse corpora, so RRF stays the default. Use `blend` when abstention matters — see [`ir_08`](misc/docs/ir_08%20--%20Magnitude-Preserving%20Hybrid%20Fusion%20--%20Trading%20rank-RRF%20for%20abstention%20separability.md).

`surface_weights={"deps": 2.0}` multiplies each surface-hit’s first-stage (fused) score by its kind’s weight before the per-artifact collapse, so a high-precision surface such as `Package(embed_deps=True)`’s `deps` can outrank prose chunks. The default weighs every surface equally. Weighted scores need their own abstention floor. To sweep weights on one corpus, map it under several labels in `ir.eval.compare_indexings(..., search_kw_by_label={"deps x2": {"surface_weights": {"deps": 2.0}}})`.

#### Precision stage: cross-encoder rerank (opt-in)

First-stage retrieval is tuned for recall; a cross-encoder re-scores the top `fetch_k` candidates against the query *jointly*, which suppresses jargon-sharing distractors. Single-shot and agent-free (the evaluator back-edge stays in `raglab`):

```python
hits = ir.search(
    corpus,
    "audio DAG pipelines",
    mode="hybrid",
    rerank="cross-encoder",  # ef's cross-encoder, loaded lazily
    rerank_text="artifact",
)  # read the whole artifact, not the matched surface
```

`pip install 'ir[rerank]'` brings `sentence-transformers`; without it the search warns once and returns the first-stage ranking. `rerank=` also takes any `ef.Reranker` callable (a stub, a hosted model), and `rerank_text=` a `(corpus, meta) -> str` callable. The `"cross-encoder"` spec squashes the model’s raw logits through a sigmoid into (0, 1), so relative selectors keep working. A reranked hit’s score is the reranker’s, on its own scale, so its abstention floor is calibrated and stored separately (a callable you pass needs a stable `rerank_id` attribute for that): pass the same `rerank=` / `rerank_text=` to `ir.eval.calibrate_min_score` and `ir.discover(..., min_score="auto")` (see `ir.rerank`).

`pip install 'ir[bm25s]'` makes lexical and hybrid search faster: with `bm25s` installed, ir scores BM25 through vd’s `bm25s` engine (same top-50, scores equal to float32 rounding; lexical queries measured 14x to 16x faster on 5k and 16k-record corpora, `misc/bench/bm25_engines.py`). Set `ir.retrieve.BM25_ENGINE = "python"` for bit-identical scores across machines.

### Expand

```python
passage = ir.expand(hit, corpus)  # ±1 chunk window (default)
passage = ir.expand(hit, corpus, policy=ir.parent_policy())  # the whole artifact
```

The matched chunk is rarely the unit you want to read, and the whole document is usually too much. `ir.expand` stitches a hit’s *stored sibling segments* into a mid-granularity `Passage` (retrieve → expand → rerank), with chunker overlap deduped and the hit’s identity and score untouched. Policies are injectable (`NeighborhoodPolicy`); `sentence_window_policy(k)` and `parent_policy()` ship. It also works through the disclosure seam:

```python
ir.disclose(sel, expand=ir.sentence_window_policy(2), corpus=corpus)
ir.discover(
    "skills", q, expand=ir.sentence_window_policy()
)  # passages on committed items
```

Each `Disclosure` then carries the stitched text as `.passage` (additive; `summary` stays the matched surface, `body` stays the pointer’s payload).

### Select

```python
sel = ir.select(hits)  # conservative default: stay within rel of top, cap at max_k
sel = ir.select(hits, min_score=0.4)  # opt in to abstention ("nothing applies")
sel = ir.select(
    hits, strategy="score_gap"
)  # elbow cut, or "top_k" / "rel_threshold" / a callable
```

The abstention floor is mode-specific (dense cosine, BM25, and RRF live on different scales), so rather than guess `min_score`, **calibrate** it from a case file and let `discover` load it:

```python
ev.calibrate_min_score(
    corpus, cases, mode="dense", persist=True
)  # learn + store the floor
ir.discover(
    corpus, query, mode="dense", min_score="auto"
)  # abstain by the calibrated floor
```

Calibration separates in-scope from out-of-scope query top-scores and picks the floor that best splits them — see [`ir_07`](misc/docs/ir_07%20--%20Min-Score%20Calibration%20--%20Abstention%20floors%20from%20score-distribution%20separability.md); it works best on `dense` / `lexical` (hybrid’s RRF scores barely separate). `min_score` defaults to `None` (never abstain), so abstention stays fully opt-in.

The conservative defaults (`max_k=3`, `rel=0.9`) are tuned, not guessed — see [`ir_06`](misc/docs/ir_06%20--%20Selector%20Tuning%20--%20Picking%20conservative-selector%20defaults%20from%20the%20data.md); re-tune for your own corpus with `ev.sweep_selector` / `ir sweep-select`.

Selection is *relative* (ratios to the top score), so one selector works across `dense` / `hybrid` / `lexical` whose absolute scales differ by orders of magnitude. The result carries auditable `signals` and a `reason` — no opaque “confidence” float. An optional LLM selector (`make_llm_selector`, lazy on [`aix`](https://github.com/thorwhalen/aix), injectable for tests) falls back to the heuristic on any failure.

### Disclose

```python
payloads = ir.disclose(sel, level="body")  # "metadata" (no I/O) | "body" | "bundled"
```

Disclosure is a *pure* read that follows the pointer already stored on each hit (`skill_path` / `path`); it never mutates the ranked hits and tolerates a stale pointer. Keeping the agent’s context append-only (to protect the prompt cache) is then the caller’s discipline — `ir` hands back additive payloads.

### What is around this: `ir neighbors`

Once one thing is found, ask what it links to and what links to it:

```bash
ir neighbors my_repo/docs/adr/0012-storage.md            # an id, a path, a title, owner/repo#12
ir neighbors dol --types depends_on --limit 10           # one type of link
ir neighbors my_repo/docs/adr/0012-storage.md --json     # nodes and links, for tools
```

The links are read from the indexed things themselves, with no model: Markdown and `[[wiki links]]`, GitHub issues, `Supersedes` / `Amends` lines, skill mentions, package dependencies. Each keeps the file and the line it is on, and `how` it was read: `recorded` (written as a link), `observed` (named in the text) or `inferred` (a bare `#12`, read in the document’s own repository). A target that nothing answers to, or several things do, is shown as such. In Python, `from ir.links import ego` and `ego(name)` give the same document; `link_graph()` there is the whole graph, and `make_graph(docs, extractors=...)` takes your own extractors. The graph is kept in the cache folder until a build changes a corpus; `--refresh` reads the files again. It does not change what a search returns.

When what you want is around the answer rather than the answer (what replaced it, what else touches it, what two hits share), start from a query:

```bash
ir related "where do we keep uploads"                    # the first hits, then what their links lead to
ir related "storage decisions" --types supersedes,amends --scope research
```

The search picks the starting points and a personalised PageRank over the same links ranks the rest: near to several hits comes first, and something everything links to passes little on. Each result shows the links that lead to it. The links go to every built corpus, whatever its `ir visibility` label; with `--audience relay`, only to those open to that audience. In Python, `ir.related.related(query)` gives the nodes-and-links document. For a plain lookup use `ir find`; its results do not change.

**GitHub issues** can be a corpus of their own, with what GitHub records between them: which issue blocks which, and which is a sub-issue of which.

```bash
ir register work issues --repos acme/app,acme/tool       # their issues, open and closed, without the comments
ir build work                                            # asks GitHub, with the `gh` command you are signed in to
ir neighbors acme/app#12 --types blocked_by,part_of      # what blocks it, what it blocks, its parent, its sub-issues
```

A document that names `acme/app#12` then leads to that issue. A private repository needs `--allow-private`: without it the build stops, also when a repository was public and no longer is, so a corpus that you opened to others (`ir visibility`) never takes in what has become private. From that build on it is yours alone, with what it already holds, until a full build succeeds again. An issue of a public repository does not name one of a private repository. In Python, `ir.CorpusSource.from_github_issues(["acme/app"])`; its `ask=` takes recorded answers instead of asking GitHub.

To look around by hand, make a page:

```bash
ir neighbors my_repo/docs/adr/0012-storage.md --page links.html
```

It shows what links to the item and what the item links to; tap one to move there. The file holds everything it needs and fetches nothing. It holds the 500 nearest items, at most two links away; in Python, `ir.links_page.page()` without a `focus` holds the whole graph and opens on a search box. It shows titles and paths of your files, so it is as private as they are.

### Graph & traverse (opt-in)

Artifacts refer to each other — a package depends on packages, a skill has a parent. `ir` models those as a **semantic link graph**: a typed-edge `links` view on the store, populated at build time by an `EdgeExtractor`.

```python
corpus = ir.build(
    source, edge_extractor=ir.default_edge_extractor
)  # deps→REF, parent→PARENT
graph = ir.CorpusGraph(corpus)
graph.neighbors("contaix", edge_type="REF")  # the package's dependencies
```

`ir.traverse` walks that structure at query time under a pluggable `WalkPolicy` (*score frontier → select → expand → stop*). **Safety is the operator’s**: a visited-set, depth cap, and node budget live in `traverse` itself, so even a cyclic graph and a never-stopping policy terminate. The shipped `collapsed_tree_policy` is pure-vector — it routes a query that matches an artifact’s *summary* down to that artifact’s best *chunk*:

```python
hits = ir.traverse(query, corpus, policy=ir.collapsed_tree_policy())
```

Dependencies are also a ranking signal, seeded by the caller. `graph.reverse_neighbors("networkx")` lists a library’s dependents and `graph.fan_in(...)` counts them. `ir.reverse_dependency_policy(seeds=[...])` walks those reverse edges, so a package that depends on a domain library but never says so in prose is still found. At ranking time, `ir.search(..., dep_boost=ir.dependency_evidence_boost({"networkx"}, weight=0.02))` adds score to candidates whose `deps` include a listed library. `ir` never chooses the libraries: that is the agent layer’s planning decision.

```python
policy = ir.reverse_dependency_policy(seeds=["networkx"], fan_in_weight=0.1)
walked = ir.traverse(query, corpus, policy=policy)
hits = ir.fuse_hits({"flat": ir.search(corpus, query, mode="hybrid"), "deps": walked})
```

The *summary* a query routes on can be an artifact’s own short field — or an **LLM-authored synopsis**. `ir.with_synopsis` wraps any indexing strategy to add one `synopsis` surface per artifact at build time (the document-summary-index pattern: build-time cost, ≈free at query time), and that synopsis becomes the collapsed-tree router:

```python
strat = ir.with_synopsis(
    ir.Chunked(), synthesize=my_summarizer
)  # or default (lazy aix)
corpus = ir.build(ir.CorpusSource.from_mapping(docs, name="d", strategy=strat))
hits = ir.traverse(
    q, corpus, policy=ir.collapsed_tree_policy()
)  # routes via the synopsis
```

`synthesize` is injectable (a test double or your own summarizer); omitted, it is built lazily on [`aix`](https://github.com/thorwhalen/aix) so `import ir` stays offline. Synopses are derived state with a stamped synthesizer identity, so a prompt/model change re-synthesizes only the affected artifacts on the next incremental `build` — no silent staleness.

**Pay only where it helps.** `when=` gates synthesis per artifact (default `"always"`). `ir.thin_description_predicate` selects packages whose description is empty or short — their README is the only topical signal — so the LLM runs on those few and is never called for the well-described rest:

```python
strat = ir.with_synopsis(ir.Package(), when=ir.thin_description_predicate)
# threshold: when=ir.make_thin_description_predicate(min_chars=80)
```

The predicate’s identity (`when_id`) is part of the strategy id, so changing it re-processes the corpus and re-synthesizes every artifact the new gate selects.

**Flat top-k stays the default** — `traverse` is opt-in, and a policy earns its keep only by beating flat+rerank on your eval set (a strong flat retriever wins simple lookup; graph methods cost far more). Results are ordinary `SearchHit`s with additive `metadata["walk_depth"]` / `["seed"]` provenance, so `select` / `disclose` compose unchanged. This is the **semantic link graph** (cyclic, query-time) — distinct from `ef.artifact_graph` (the acyclic build-time derivation DAG).

## Evaluation

`ir.eval` scores discovery quality offline (reusing [`ef`](https://github.com/thorwhalen/ef)’s retrieval metrics):

```python
from ir import eval as ev

cases = ev.load_cases("skills_eval.jsonl")  # query + gold artifact_id(s)
ev.evaluate_discovery(
    corpus, cases, mode="hybrid"
)  # recall@k / NDCG@k / MRR / MAP + failure taxonomy
ev.evaluate_selection(
    corpus, cases, strategy="conservative"
)  # conditional commit rate + selection P/R/F1
ev.sweep_selector(corpus, cases)  # tune max_k × rel; .best() / .frontier() / .table()
ev.distractor_robustness_curve(source.scope, probes)  # accuracy vs catalog size
```

`evaluate_selection`’s headline is the **conditional commit rate** — the selection decision *isolated* from retrieval (did the selector keep the gold, *given* retrieval surfaced it?). `sweep_selector` scores a whole `max_k × rel` grid against the cases off **one** retrieval pass, so the selector defaults can be read off the data (`.best()`) rather than guessed. Generate cases by back-translation with `ir.eval_gen` (needs an LLM; scoring stays offline).

## CLI

```bash
ir build skills                          # build/update a preset corpus
ir search skills "deploy the app"        # rank candidates (retrieval only)
ir search skills "deploy the app" --rerank cross-encoder  # + cross-encoder precision stage (ir[rerank])
ir discover skills "deploy the app"      # retrieve -> select
ir discover skills "deploy the app" --disclose       # + load bodies
ir discover skills "deploy the app" --min-score auto # + calibrated abstention
ir build sessions                        # index recent Claude Code sessions (turn pairs)
ir search sessions "numpy abi error" --mode lexical   # find past sessions
ir ls                                    # list corpora + record counts
ir coverage reports                      # disk-vs-index coverage (silent-gap detector)
ir info skills                           # config, stats, policy, calibrated floors
ir maintain --all                        # run due background work (idempotent; cron-friendly)
ir schedule                              # install/inspect the OS job that runs it
ir register notes files --root ~/notes --pattern '.*\.md$'  # register a custom corpus
ir register recipes files --root ~/recipes --id-key name --metadata-keys 'tags,description=about,url=https://example.org/{name}'  # front matter as fields to filter on
ir register work files --root ~/work --exclude-nested-repos  # leave out the git repositories inside the folder
ir rm notes                              # unregister (keeps built data)
ir eval-gen skills skills_eval.jsonl     # generate eval cases (needs aix/LLM)
ir eval skills skills_eval.jsonl         # score retrieval on a case file
ir eval-select skills skills_eval.jsonl  # score the selection stage
ir sweep-select skills skills_eval.jsonl # tune the selector (max_k × rel) on your corpus
ir calibrate-min-score skills skills_eval.jsonl --persist  # calibrate the abstention floor
```

## Finding things without naming corpora: `ir find`

People and assistants ask “find X among my things”. `ir find` answers that over named **scopes** instead of corpora, and keeps a record of every query so misses can be found and fixed:

```bash
ir find "spaced repetition flashcards"                 # the default scopes
ir find "audio tagging" --scope repos,packages --json  # chosen scopes, JSON for tools
ir feedback q-1a2b3c4d5e --wanted owner/repo           # that search missed: say what was wanted
ir misses --since 7d                                   # failed searches, reformulations, feedback
ir improve --apply                                     # turn those misses into fixes, measured
ir eval find shipped                                   # MRR / recall@k on a find case file
```

- **Scopes** map a word to corpora. Shipped: `repos` (`gh_repos`, filled by [ghir](https://github.com/i2mint/ghir)), `packages`, `skills` (`skills`, `agents`), and, ranked lexically because they are large, `research` (`reports`, `agent_work`) and `sessions` (`session_synopses`). A bare `ir find` searches `repos`, `packages` and `skills`; ask for the others by name. `all` means every defined scope (a built corpus that no scope names is not searched). `~/.config/ir/scopes.toml` (or `$IR_SCOPES`) adds or replaces scopes, gives a scope its own ranking `mode` (e.g. `lexical`, which needs no model and answers in about a second where hybrid first loads one; corpora in different modes are rank-fused), and sets `default = [...]`, the scopes a bare `ir find` searches. A scope whose corpora are not built here is skipped and named, never an error; one whose store cannot be opened is reported as broken.
- **Answers in seconds**: scopes are searched in parallel, each within a time budget (`--budget`, a scope’s `budget_s`, default 30 s; `0` for no limit). A scope over budget is not waited on: the first line of the answer says it was not searched, and `ir improve` counts how often that happens.
- **Large corpora keep their word index**: `ir word-index NAME` writes it to disk once and every build then keeps it current. Without it, each process reads all the records before its first lexical search, which for a few hundred thousand takes minutes, so the scope is cut off every time; with it, a lexical search reads the index and the records it shows (497,000 records: from about four minutes to about a second). It takes about twice the text on disk, and as much again while a build writes it. Words are stemmed (“metrics” finds “metric”) and function words (“how do I…”) do not count. A restricted search (a filter, `--audience` with an exclude file) and one with a score floor still load the records. `--drop` removes it.
- **Never shows what must not be indexed**: hits whose local path matches `~/.config/ir/exclude` are dropped at find time, even from an index built before the pattern was added.
- **Searches only what an audience may see, when told who it is**: `ir find --audience relay` (an assistant that may pass on what it finds) or `public` leaves out every corpus not open to that audience. Label a corpus with `ir visibility NAME relay`, or a scope with `visibility = "relay"` in `scopes.toml`; the strictest label holds, and an unlabelled or unregistered corpus is its owner’s, as is one with a label of its own that was registered with another definition since. The result says how many corpora were left out, not which. Without `--audience` everything is searched, as before. The label is per corpus, not per item. `ir related` and `ir neighbors` take `--audience` too and leave out the same corpora; `ir search` and `ir discover`, which name their corpus, refuse one that is not open. What they show then comes from the index, never from a file as it is now, and links are followed only between things in open corpora; `ir ls`, `ir info` and `ir audit` name every corpus and are for you alone.
- **One result per thing**: a package hit and its GitHub repository’s hit (same local path, or the package checkout’s git `origin`) merge into one result carrying both ids, the link and the local path.
- **Weak matches are marked, not hidden**: when the best score of a corpus is under the floor calibrated for it (`ir calibrate-min-score NAME CASES --mode MODE --persist`, in the mode its scope is searched in), its results say `(weak)`, and when all are, the first line says that perhaps nothing fits (`--json`: `all_weak`, and `strength` per corpus). Calibrate on queries like those that are asked: a floor learned from whole questions calls the answer to a one-word query weak. Ranks that are fused (the default of `hybrid`) separate good from bad poorly; a floor made with `--fusion blend` is used when `blend` is the corpus’s search default. A corpus is named as not judged when it has no floor for that mode or one that separates nothing, and when its scores are not those of a plain search: it answers from its word index, the query was widened with synonyms, or an audience restricts a word search.
- **Query log**: one JSON line per `find` (and per `discover --log`) in `<data dir>/querylog.jsonl` (`$IR_QUERY_LOG`; a private file in a private folder, never pruned by ir): query id, time, caller, session, query, scopes, corpora, hits (with merged ids), outcome (`hits`, `abstained`, `zero`, `timeout`, `error`), each source’s retrieved count and top score, skipped scopes, latency; and, when it was asked for an audience, that audience and the corpora withheld from it. `find` shows its top k whenever anything was retrieved, so a weak top score, not the outcome, is what marks a probable miss (the log says `weak` where the corpus has a floor). A log that cannot be written warns and never costs the search. `ir feedback` appends the explicit signal; `ir misses` reports failed searches, reformulation chains (one caller asking again within `--window`, after a miss or with a shared word) and feedback. ir records and reports; deciding what to change (a synonym, an eval case, an index gap) is the job of whatever consumes the report.
- **Case file**: JSON lines of `{"query", "gold": [targets], "scope"?}`, where a target is an id or a list of aliases of one thing (`["i2mint/dol", "dol"]`); `ir eval find shipped` runs ir’s public examples, `ir eval find local` an install’s own (`<data dir>/find_cases.jsonl`). Cases with no gold, or whose scopes are not built here, are listed but not scored.
- **The improvement loop**: `ir improve` turns logged misses into fixes and measures each one. It replays every miss of the last `--since` with `find` and sorts it:
  - `fixed`: the wanted item now ranks first;
  - `ranked_low`: it is indexed but ranks lower. The loop tries a one-way synonym-ledger entry that adds the item’s name to that query, and keeps it only if the miss ranks higher, MRR and recall@10 on `ir eval find local` do not drop, and no case ranks worse (it keeps none until at least 3 cases are scored);
  - `stale_alias` (no item by that name, a close name is indexed) and `index_gap` (no corpus holds it): a person must act, so these become proposals in `<data dir>/improve_proposals.jsonl`; on the machine that holds an [equerry](https://github.com/addaix/equerry) desk (a task inbox), `--desk` submits them there instead;
  - `unjudged`: nobody said what was wanted; left to whoever runs the shipped `search-improve` skill.

  Each judged miss becomes a case, so a fix that is later lost reopens. A run re-tests older ledger entries first (its own the way they were admitted, so an entry is never admitted and demoted in turn) and appends one metrics row (`<data dir>/improve_metrics.jsonl`). It is a dry run by default; `--apply` writes, under the same lock as `ir maintain`. Misses come from the query log by default; `improve(source=...)` takes another source.
- **Synonym ledger**: `find` also searches the query’s variants from the synonym ledger (`ir synonyms`), which `ir improve` fills and you can edit by hand, fused with the query itself and named in its note and the log. While the ledger is empty, or names none of the query’s words, nothing changes; `formulate=None` turns it off.

In Python: `ir.find.find(query, scope=..., log=None)`; its seams (`open_corpus=`, `search=`, `formulate=`, `merge=`, `log=`) are keyword arguments. `ir.improve.improve(apply=..., propose=...)` runs the loop.

## Keeping an index fresh

`ir maintain` does the work that a corpus’s policy says is due — an incremental rebuild when reindex is due, LLM synopses inside their downtime window — and no-ops everything that is not. It is idempotent, so it is safe to run as often as you like. A file that cannot be read (not UTF-8, no permission), and in a `files` corpus a sub-folder that cannot be listed or a link that leads nowhere any more, is skipped and named in the report, what was indexed of it before stays, and the run succeeds. When most files of a corpus cannot be read, or the folder of a `files` corpus is missing, that corpus is reported as failed and nothing is removed from its index (a missing folder of which nothing is indexed yet is only named).

Something has to *call* it, though, and a corpus that nobody rebuilds keeps answering searches confidently from months-old content. `ir schedule` installs that caller — a [whenthen](https://github.com/thorwhalen/whenthen) job when whenthen is installed (the fleet’s scheduler: run records, a time limit, `whenthen status`), else a launchd agent on macOS or a crontab block elsewhere — and then lets you operate it. Installing the whenthen job removes this package’s own launchd agent or cron line first, so two schedulers never run it; `--backend launchd|cron` opts out:

```bash
ir schedule                # ensure a schedule exists (creates one if there is none)
ir schedule --status       # what is scheduled, when it last ran, and whether the OS loaded it
ir schedule --every 30m    # change the interval (15m / 2h / 1d, or plain minutes)
ir schedule --restart      # reload it after upgrading ir or switching interpreter
ir schedule --remove       # stop it and delete the definition
ir schedule --dry-run      # print the plist/crontab that would be written
```

Bare `ir schedule` is idempotent in the way that matters: it creates a schedule when there is none, and when one already exists it reports it and the commands above rather than silently reinstalling over an interval you tuned.

The job is pinned to the absolute interpreter that installed it, because neither launchd nor cron resolves `ir` on your shell’s `PATH`, and it carries the environment ir reads (`$PP`, `$PTH_FILEPATH`, `IR_*`, `XDG_*`) — launchd starts jobs with a near-empty environment, and without those the `packages` and `reports` corpora fail every time the job fires while it still exits 0.

**An existing definition is data, not a template.** Only a fresh install snapshots your shell; `--every` and `--restart` carry the stored environment forward untouched, so operating a working schedule from a shell that happens to lack `$PP` never silently re-points it at a different corpus store. To re-snapshot deliberately: `ir schedule --remove && ir schedule`.

`--status` is the health check. It reports the last run and the last log line, and flags three failures that otherwise look like success: an interpreter that no longer exists (a rebuilt pyenv version or recreated venv leaves a job that fires on time and does nothing), a job whose environment is missing something your shell has, and a non-zero exit status from the last run. `--restart` re-pins the interpreter.

**`ir` still does not run a scheduler.** It writes a definition, hands it to the OS, and exits: no daemon, no in-process timer. launchd/cron remain the executor, exactly as `ir.policy` describes.

## For developers with a pulse

**Set up and run the tests.** The suite is hermetic (light embedder, in-memory stores, no network) and doctests count:

```bash
git clone https://github.com/i2mint/ir && cd ir
uv venv -q .venv && . .venv/bin/activate
uv pip install -q -e ".[dev]"
python -m pytest -q --doctest-modules ir tests
ruff check ir && ruff format --check ir
```

**Contributing.** The `ir-dev-workflow` skill (`skills/ir-dev-workflow/SKILL.md`) is also the human contributor guide: the module map, the CLI grammar golden, the conventions review enforces, and the ir/raglab boundary. New arguments default to today’s behaviour. Don’t bump the version: CI does that when a pull request merges to `master`, and the merge publishes to PyPI. `thorwhalen/raglab` depends on `ir`, so keep its tests green.

**Design.** The design is grounded in a set of capability-discovery research reports and eval-run findings under `misc/docs/` (`ir_01`–`ir_10`): the single-search-tool pattern, indexing & embedding strategy, evaluation, the `ef` + `vd` reuse analysis, the dense-vs-lexical-vs-hybrid eval, selector tuning, abstention-floor calibration, magnitude-preserving fusion, the composable search-agent architecture (`ir_09`) and LLM routing (`ir_10`). `ir` is light by default (numpy / `dol`) and reuses the ecosystem (`ef`, `vd`, and `aix` for the opt-in LLM seams) only where it composes cleanly.

**Where to ask.** Open an issue on [i2mint/ir](https://github.com/i2mint/ir/issues). Issue #1 is the roadmap and epic #38 tracks the agentic-search direction.


# api.html.md

# API reference

| [`ir`](_autosummary/ir.html.md#module-ir)   | `ir` — an information-retrieval substrate for agentic systems.   |
|-----------------------------------------------------------------|------------------------------------------------------------------|


# _autosummary/ir.html.md

# ir

`ir` — an information-retrieval substrate for agentic systems.

One uniform “find the relevant things in this corpus” contract that scales from
an ad-hoc search over an ephemeral list to a maintained search engine. Retrieval
is the core; selection/expansion/reranking/generation are layered on top.

Quick start:

```default
import ir

# Define a corpus source (abstract strategy + parameters, smart defaults):
source = ir.CorpusSource.from_md_reports()          # project docs/ reports
corpus = ir.build(source)                            # index (incremental)
hits = ir.search(corpus, "how do I deploy the app")  # ranked SearchHits

# Light, dependency-free embedding for fast tests:
corpus = ir.build(source, embedder="light")
```

A corpus source is defined by a `scope` (what is in the corpus), a
`change_signal` (what counts as stale), an `indexing_strategy` (how a raw
item becomes filter fields + embeddable surfaces), and an `embedder`. The
default embedder is a decent *local* model (`all-MiniLM-L6-v2`); `"light"`
selects a numpy-only hashing embedder. Data persists under XDG dirs through a
`dol` repository layer.

`ir` is a retrieval **substrate, not a search agent** — it has no agent of its
own. [`ir.discover()`](_autosummary/ir.html.md#ir.discover) is a deterministic single-shot `retrieve → select →
disclose` pipeline: the query is embedded verbatim (no LLM query rewriting) and
committed by a score rule (no LLM reviewing results), with no planner and no
*back-edge* (evaluate → reformulate → search again). The agent layer — planner,
LLM query formulator, and the evaluator→reformulate loop — lives in **raglab**
([https://github.com/thorwhalen/raglab](https://github.com/thorwhalen/raglab)), which is built *on top of* `ir`:
`raglab` imports `ir`; `ir` never imports `raglab`. To drive an agentic
search from Claude Code instead of a coded agent, see the `ir-search` skill and
the reviewing search subagent shipped under `.claude/`.

### Functions

| [`resolve_reranker`](_autosummary/ir.html.md#ir.resolve_reranker)(spec)                             | The reranker `spec` names, or `None` when there is none to apply.                                                                               |
|-----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|
| [`calibration_key`](_autosummary/ir.html.md#ir.calibration_key)(mode[, tag, fusion, weights])      | The key an abstention floor is stored and loaded under.                                                                                         |
| [`search_tool`](_autosummary/ir.html.md#ir.search_tool)(query, \*, corpus[, k, mode, ...])     | Search a named `ir` corpus and return a JSON-serializable result dict.                                                                          |
| [`make_search`](_autosummary/ir.html.md#ir.make_search)(corpus, \*[, name, description, ...])  | Return a **corpus-bound** `search(query, k=...) -> dict` tool.                                                                                  |
| [`with_synopsis`](_autosummary/ir.html.md#ir.with_synopsis)(strategy, \*[, synthesize, ...])     | Wrap *strategy* to add one LLM-derived `synopsis` surface per artifact.                                                                         |
| [`make_thin_description_predicate`](_autosummary/ir.html.md#ir.make_thin_description_predicate)(\*[, ...])         | A `Predicate` true when the artifact's `field` is empty or thin.                                                                                |
| `thin_description_predicate`(artifact)                                                              | Ready-made gate: synthesize only for packages with an empty / short description.                                                                |
| [`make_llm_synthesizer`](_autosummary/ir.html.md#ir.make_llm_synthesizer)(\*[, summarize, prompt, ...]) | An LLM-backed `Synthesizer` ([`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → synopsis).                            |
| [`build`](_autosummary/ir.html.md#ir.build)(source, \*[, store, embedder, full, ...])    | Build or incrementally update *source* into a [`Corpus`](_autosummary/ir.html.md#ir.Corpus).                                          |
| [`keep_word_index`](_autosummary/ir.html.md#ir.keep_word_index)(name, \*[, keep])                  | Keep the word (lexical) index of corpus `name` on disk, up to date after each build.                                                            |
| [`open_corpus`](_autosummary/ir.html.md#ir.open_corpus)(name, \*[, embedder, query_normalize]) | Reopen a previously built corpus by name.                                                                                                       |
| [`reports_coverage`](_autosummary/ir.html.md#ir.reports_coverage)([name, projects_root, ...])       | Diff the reports docs tree on disk against the built `name` corpus.                                                                             |
| [`search`](_autosummary/ir.html.md#ir.search)(corpus, query, \*[, audience])              | Search a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) (or a corpus *name*, reopened lazily).                         |
| [`as_retriever`](_autosummary/ir.html.md#ir.as_retriever)(corpus_or_name, \*\*search_defaults)  | Bind ONE corpus to the uniform `Retriever` contract.                                                                                            |
| [`retrievers`](_autosummary/ir.html.md#ir.retrievers)(\*\*search_defaults)                    | A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).                                                                            |
| [`retriever_for`](_autosummary/ir.html.md#ir.retriever_for)(name, \*\*search_defaults)           | A [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.                       |
| [`fuse_hits`](_autosummary/ir.html.md#ir.fuse_hits)(hits_by_source, \*[, rrf_k, ...])        | Merge per-source ranked hit lists into one ranking — by rank, not score.                                                                        |
| [`dependency_evidence_boost`](_autosummary/ir.html.md#ir.dependency_evidence_boost)(relevant_libs, \*, ...)  | A `dep_boost` for [`search()`](_autosummary/ir.html.md#ir.search): reward dependencies on *relevant_libs*.                            |
| [`records_for_artifact`](_autosummary/ir.html.md#ir.records_for_artifact)(store_or_corpus, ...[, ...])  | All stored records of *artifact_id*, ordered by `surface_index`.                                                                                |
| [`default_edge_extractor`](_autosummary/ir.html.md#ir.default_edge_extractor)(artifact_id, ...)           | Edges latent in the standard filter fields: `deps` → REF, `parent` → PARENT.                                                                    |
| [`canonical_node_id`](_autosummary/ir.html.md#ir.canonical_node_id)(target, \*, source)              | Canonicalize a neighbor *target* to a `(source, artifact_id)` node id.                                                                          |
| [`traverse`](_autosummary/ir.html.md#ir.traverse)(query, store, \*, policy[, ...])          | Walk *store* from *query* under *policy*, returning the top-*k* hits.                                                                           |
| [`collapsed_tree_policy`](_autosummary/ir.html.md#ir.collapsed_tree_policy)(\*[, summary_kinds, ...])    | The pure-vector summary-routing / collapsed-tree [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy).                                   |
| [`reverse_dependency_policy`](_autosummary/ir.html.md#ir.reverse_dependency_policy)(\*, seeds[, ...])        | A [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy) that walks dependency edges backwards from *seeds*.                               |
| [`expand`](_autosummary/ir.html.md#ir.expand)(hit, corpus, \*[, policy])                  | Expand *hit* into a [`Passage`](_autosummary/ir.html.md#ir.Passage) of its neighborhood in *corpus*.                                   |
| [`sentence_window_policy`](_autosummary/ir.html.md#ir.sentence_window_policy)([k])                        | ±\*k\* same-kind neighbors around the seed (NEXT/PREV expansion).                                                                               |
| [`parent_policy`](_autosummary/ir.html.md#ir.parent_policy)()                                    | The whole artifact (small-to-big): every stored surface, plan order.                                                                            |
| [`tag_source`](_autosummary/ir.html.md#ir.tag_source)(hits, source)                           | Stamp *source* on every hit that doesn't already carry one.                                                                                     |
| [`make_llm_formulator`](_autosummary/ir.html.md#ir.make_llm_formulator)(\*[, rewriter, prompt, ...])   | An LLM-backed `Formulator` (rewrite / expand / multi-query).                                                                                    |
| [`make_keyword_formulator`](_autosummary/ir.html.md#ir.make_keyword_formulator)(\*[, rewriter, n, ...])    | An LLM `Formulator` that writes **keyword** queries for BM25 / grep.                                                                            |
| [`lexical_miss`](_autosummary/ir.html.md#ir.lexical_miss)(hits, \*[, required, candidates])     | Miss signals for the committed `hits`; `{"miss": bool, ...}`.                                                                                   |
| [`grep_hits`](_autosummary/ir.html.md#ir.grep_hits)(pattern, \*[, roots, paths, glob, ...])  | The top-`k` files under `roots` whose lines match `pattern`, as hits.                                                                           |
| [`recency_weight`](_autosummary/ir.html.md#ir.recency_weight)(half_life_days, \*[, now])          | A composable `weight_of` seam: a file's weight halves per `half_life_days` of age.                                                              |
| [`make_grep_retriever`](_autosummary/ir.html.md#ir.make_grep_retriever)(roots, \*\*grep_defaults)      | Bind roots (and defaults) to the uniform [`ir.retrieve.Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract. |
| [`markdown_heading_score`](_autosummary/ir.html.md#ir.markdown_heading_score)([heading, body])            | A `score_line` seam: a match on a markdown heading line counts `heading`.                                                                       |
| [`json_field_score`](_autosummary/ir.html.md#ir.json_field_score)(weights, \*[, default, ...])      | A `score_line` seam for JSONL records: field weights, for title-over-body.                                                                      |
| [`corpus_paths`](_autosummary/ir.html.md#ir.corpus_paths)(corpus)                               | `{artifact_id: file}` for the artifacts of a built corpus that are files.                                                                       |
| [`select`](_autosummary/ir.html.md#ir.select)(hits, \*[, strategy, max_k, rel, ...])      | Commit to a subset of ranked `hits` — the selection stage.                                                                                      |
| [`disclose`](_autosummary/ir.html.md#ir.disclose)(selection, \*[, level, loader, ...])      | Reveal the payload of each selected hit at `level` — append-only, pure.                                                                         |
| [`package_body_loader`](_autosummary/ir.html.md#ir.package_body_loader)(\*[, parts, max_chars])        | A `BodyLoader` for a package hit: description, dependencies and README.                                                                         |
| [`discover`](_autosummary/ir.html.md#ir.discover)(corpus, query, \*[, k, mode, ...])        | Find and commit to the capabilities for `query` — the one search tool.                                                                          |
| [`register`](_autosummary/ir.html.md#ir.register)(name, kind, \*[, embedder, ...])          | Register (or overwrite) a named corpus definition.                                                                                              |
| [`corpora`](_autosummary/ir.html.md#ir.corpora)()                                          | All registered corpus definitions, keyed by name.                                                                                               |
| [`build_corpus`](_autosummary/ir.html.md#ir.build_corpus)(name, \*\*kwargs)                     | Build (or update) a registered/preset corpus by *name*; returns a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus).      |
| [`maintain`](_autosummary/ir.html.md#ir.maintain)([name, all, now, dry_run, progress])      | Run due background work for one corpus (*name*) or every registered one (*all*).                                                                |
| [`maintain_corpus`](_autosummary/ir.html.md#ir.maintain_corpus)(name, \*[, now, dry_run, full])    | Do the due background work for one corpus (idempotent).                                                                                         |
| [`resolve_policy`](_autosummary/ir.html.md#ir.resolve_policy)(entry)                              | The effective policy for a registry `entry`: entry over kind over global.                                                                       |
| [`default_policy_for_kind`](_autosummary/ir.html.md#ir.default_policy_for_kind)(kind)                      | The smart-default [`MaintenancePolicy`](_autosummary/ir.html.md#ir.MaintenancePolicy) for a corpus `kind`.                                       |
| [`policy_for`](_autosummary/ir.html.md#ir.policy_for)(name)                                   | The effective [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.       |

### Classes

| [`Artifact`](_autosummary/ir.html.md#ir.Artifact)(id, raw[, metadata])                      | A logical corpus item before decomposition into surfaces.                                                                    |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| [`Surface`](_autosummary/ir.html.md#ir.Surface)(artifact_id, kind, text[, ...])            | One embeddable unit derived from an artifact.                                                                                |
| [`Record`](_autosummary/ir.html.md#ir.Record)(id, artifact_id, surface_kind, ...[, ...])  | A stored, embedded surface — one row of the index.                                                                           |
| [`SearchHit`](_autosummary/ir.html.md#ir.SearchHit)(artifact_id, surface_kind, score, text)  | A scored record returned by retrieval (higher score = closer).                                                               |
| [`IndexPlan`](_autosummary/ir.html.md#ir.IndexPlan)([filter_fields, surfaces, incomplete])   | An [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)'s output for one artifact. |
| [`IndexingStrategy`](_autosummary/ir.html.md#ir.IndexingStrategy)(\*args, \*\*kwargs)               | Decompose one artifact into filter fields + embeddable surfaces.                                                             |
| [`WholeText`](_autosummary/ir.html.md#ir.WholeText)(\*[, text_key, kind])                    | One surface = the entire text.                                                                                               |
| [`Chunked`](_autosummary/ir.html.md#ir.Chunked)(\*[, chunk_size, overlap, text_key, ...])  | Split the artifact's text into overlapping chunk surfaces.                                                                   |
| [`Fields`](_autosummary/ir.html.md#ir.Fields)(fields, \*[, head, layout, normalize, ...]) | Index a record's named text fields (a catalogue item: name, place, prose...).                                                |
| [`Skill`](_autosummary/ir.html.md#ir.Skill)()                                            | Capability strategy: embed `name + description` only.                                                                        |
| [`Package`](_autosummary/ir.html.md#ir.Package)(\*[, chunk_size, overlap, ...])            | Package strategy: `name + description` surface plus README chunks.                                                           |
| [`ClaudeTurn`](_autosummary/ir.html.md#ir.ClaudeTurn)(\*[, include_full])                     | Index a Claude Code session turn-pair: user prompt + assistant summary.                                                      |
| [`CorpusSource`](_autosummary/ir.html.md#ir.CorpusSource)(name, scope[, ...])                   | A corpus definition: scope + change signal + strategy + embedder.                                                            |
| [`CorpusStore`](_autosummary/ir.html.md#ir.CorpusStore)(meta, vectors, ledger, config[, ...])  | Repository bundling the meta/vectors/ledger/config views of one corpus.                                                      |
| [`Corpus`](_autosummary/ir.html.md#ir.Corpus)(name, store, embedder, embedder_id[, ...])  | A built, queryable corpus: a store plus its embedder.                                                                        |
| [`CoverageReport`](_autosummary/ir.html.md#ir.CoverageReport)(name, on_disk, indexed, excluded)   | Disk-vs-index coverage for a filesystem-backed corpus.                                                                       |
| [`GraphStore`](_autosummary/ir.html.md#ir.GraphStore)(\*args, \*\*kwargs)                     | Structural contract a traversal operator binds to — node + neighbors.                                                        |
| [`CorpusGraph`](_autosummary/ir.html.md#ir.CorpusGraph)(store_or_corpus)                       | A [`GraphStore`](_autosummary/ir.html.md#ir.GraphStore) over one corpus — artifact nodes, `links` edges.               |
| [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy)(\*args, \*\*kwargs)                     | The pluggable strategy of a walk — graph semantics, not safety.                                                              |
| [`WalkState`](_autosummary/ir.html.md#ir.WalkState)(query, max_depth, budget[, ...])         | The operator-owned state of one [`traverse()`](_autosummary/ir.html.md#ir.traverse) call — the safety home.          |
| [`Passage`](_autosummary/ir.html.md#ir.Passage)(artifact_id, surface_kind, score, text)    | An expanded hit: the seed's identity + the stitched neighborhood text.                                                       |
| [`Selection`](_autosummary/ir.html.md#ir.Selection)(selected, candidates, abstained, ...)    | A selector's commitment: the chosen subset of a ranked candidate list.                                                       |
| [`Disclosure`](_autosummary/ir.html.md#ir.Disclosure)(artifact_id, level, name, score, ...)   | The progressively-disclosed payload for one selected artifact.                                                               |
| [`DiscoveryResult`](_autosummary/ir.html.md#ir.DiscoveryResult)(query, mode, strategy, ...)        | The result of [`discover()`](_autosummary/ir.html.md#ir.discover) — retrieve → select → (optional) disclose.         |
| [`MaintenanceResult`](_autosummary/ir.html.md#ir.MaintenanceResult)(name, ran, reason[, ...])        | What [`maintain_corpus()`](_autosummary/ir.html.md#ir.maintain_corpus) did (or would do) for one corpus.                    |
| [`MaintenancePolicy`](_autosummary/ir.html.md#ir.MaintenancePolicy)([reindex, synopsis])             | The background-work policy for one corpus (reindex + synopsis).                                                              |
| [`ReindexPolicy`](_autosummary/ir.html.md#ir.ReindexPolicy)([on, every_hours])                   | When to (incrementally) rebuild a corpus.                                                                                    |
| [`SynopsisPolicy`](_autosummary/ir.html.md#ir.SynopsisPolicy)([enabled, scope, ...])              | Whether/when to attach (expensive, LLM-generated) synopses.                                                                  |

### *class* ir.Artifact(id, raw, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A logical corpus item before decomposition into surfaces.

### *class* ir.Chunked(`*`, chunk_size=1200, overlap=200, text_key=None, kind='chunk', max_tokens=None, token_model=None, split=None, split_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Split the artifact’s text into overlapping chunk surfaces.

By default chunks are packed to ~\`\`chunk_size\`\` **characters**. Set
`max_tokens` to chunk by **tokens** instead — each chunk is bounded to
`max_tokens` tokens of `token_model` (default: the default embedding
model), so no chunk overflows the embedder’s sequence limit and is silently
truncated. Token mode degrades to char mode with a warning if the tokenizer
is unavailable. The char `chunk_size` / `overlap` still set the overlap
*ratio* used in token mode.

`split` swaps the character splitter for a `(text, *, size, overlap) ->
list[str]` callable or `"module:attr"` reference, e.g.
`balanced_windows()` (equal-sized windows, no short tail) or
`word_windows()` (word-aligned cuts), with `size=chunk_size`. It is
exclusive with `max_tokens`. `split_id` names a lambda/closure for
re-indexing, as for [`Fields`](_autosummary/ir.html.md#ir.Fields).

### *class* ir.ClaudeTurn(`*`, include_full=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Index a Claude Code session turn-pair: user prompt + assistant summary.

Two surfaces by default — `user_prompt` (what the human asked) and
`assistant_summary` (the assistant’s *final* end-of-turn text, the
highest-signal “here’s what I did”; the deliberation before it is mostly
noise) — so a query can target either side via `surfaces={"user_prompt"}` /
`{"assistant_summary"}`. With `include_full=True` a third
`assistant_full` surface (all the turn’s assistant natural-language text)
trades noise for recall — off by default. Session / project / time / model /
tool-use become hard-filter fields.

The raw artifact is a turn-pair record (see
`priv.claude_transcripts.turn_pair_records()`): a mapping with
`user_prompt` / `assistant_summary` / `assistant_full` plus metadata.

### *class* ir.Corpus(name, store, embedder, embedder_id, query_normalize=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A built, queryable corpus: a store plus its embedder.

`query_normalize` is the `str -> str` function the corpus’s indexing
strategy applied to the indexed text (e.g. `Fields(normalize=fold_text)`),
or `None`. [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) applies it to every query, so folded
text is matched by a folded query.

`skipped` is `{name: reason}` for the files that the build which made this object
could not read (empty for a corpus that was opened, not built), and `left_out` names
the nested git repositories it was told to leave out. `incomplete` is
`{artifact_id: reason}` for those that lack a surface which could not be had this
time (a synopsis that the LLM failed to write): a later build tries again.

#### search(query, \*\*kwargs)

Search this corpus for *query*.

`**kwargs` (`k` / `mode` / `filter` / `surfaces` /
`per_artifact` / …) are forwarded to [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).

### *class* ir.CorpusGraph(store_or_corpus)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A [`GraphStore`](_autosummary/ir.html.md#ir.GraphStore) over one corpus — artifact nodes, `links` edges.

`node_id` is an `artifact_id`. `graph[aid]` is the artifact’s stored
records (its scorable surfaces, in plan order); `graph.neighbors(aid,
edge_type=...)` reads the corpus store’s `links` view. Single-corpus, so
it resolves **intra-corpus** targets; cross-corpus `[source, artifact_id]`
targets are returned by [`neighbors()`](_autosummary/ir.html.md#ir.CorpusGraph.neighbors) verbatim but `__getitem__` only
dereferences ids in *this* corpus (federated traversal is a follow-up).

#### edge_types(node_id)

The edge types present on *node_id* (`[]` if none).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### fan_in(node_id, `*`, edge_type='REF')

How many artifacts point at *node_id* by *edge_type* (its in-degree).

With `REF` dependency edges this is the number of dependents, a
PageRank-style centrality prior: a widely depended-on library is central
to the corpus.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### max_fan_in(`*`, edge_type='REF')

The largest [`fan_in()`](_autosummary/ir.html.md#ir.CorpusGraph.fan_in) over all targets (`0` without edges).

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### neighbors(node_id, `*`, edge_type=None)

Outgoing neighbor ids of *node_id*, optionally of one *edge_type*.

Returns target ids in stored form (a bare `artifact_id`, whose source
is *this* graph’s [`source`](_autosummary/ir.html.md#ir.CorpusGraph.source); or a `[source, artifact_id]` list
for a cross-corpus edge), de-duplicated with first-seen order
preserved. An artifact with no edges — or a store without a links view —
yields `[]`. Pass a canonical `(source, artifact_id)` to
[`canonical_node_id()`](_autosummary/ir.html.md#ir.canonical_node_id) for a traversal’s visited-set.

*node_id* is an intra-corpus `artifact_id` (a `str`); a cross-corpus
target fetched from another graph is out of contract here (it has no
edges *in this corpus*).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)

#### resolve(node_id, `*`, edge_type='REF')

The node id *node_id* names here, as [`reverse_neighbors()`](_autosummary/ir.html.md#ir.CorpusGraph.reverse_neighbors) keys it.

A `(source, artifact_id)` pair whose *source* is this graph’s
[`source`](_autosummary/ir.html.md#ir.CorpusGraph.source) is read as its bare `artifact_id`. An id naming an artifact
of this corpus (through the *edge_type* reverse-index key, so for `REF`
case and `-`/`_`/`.` are ignored) resolves to that artifact’s id;
anything else (a third-party library, another corpus’s pair) resolves to its
own reverse-index key. When several artifacts share a key (`My_Lib` and
`my-lib`), an exact match wins, else the first in sorted order, whatever
the backend’s ledger order. A bare store (no [`source`](_autosummary/ir.html.md#ir.CorpusGraph.source)) cannot tell
its own `(source, artifact_id)` pairs from foreign ones, so every pair
resolves as foreign (itself); name the corpus to resolve its own pairs.

```pycon
>>> CorpusGraph({}).resolve("Scikit_Learn")
'scikit-learn'
>>> CorpusGraph({}).resolve(["other", "Meshed"])
('other', 'Meshed')
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

#### reverse_neighbors(node_id, `*`, edge_type='REF')

The artifact ids whose *edge_type* edges point **at** *node_id*.

The reverse of [`neighbors()`](_autosummary/ir.html.md#ir.CorpusGraph.neighbors): with the default `REF` edges of
[`default_edge_extractor()`](_autosummary/ir.html.md#ir.default_edge_extractor) (`package -> its deps`), this lists a
library’s dependents. *node_id* may name an artifact of this corpus or a
target outside it (a third-party dependency). For `REF` edges, string
ids match through `normalize_dist_name()` (case, and `-`/`_`/`.`,
are ignored), so `"scikit_learn"` finds the dependents of
`"scikit-learn"`; other edge types match ids exactly. A cross-corpus
target is a `(source, artifact_id)` pair, matched exactly. Order is
first-seen over the links view, de-duplicated.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### source

The corpus name, when known — the `source` half of this graph’s
node identities (`None` for a bare store).

### *class* ir.CorpusSource(name, scope, indexing_strategy=WholeText(), change_signal=<function content_hash_signal>, embedder='default', metadata_of=None, definition=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A corpus definition: scope + change signal + strategy + embedder.

#### change_signal(raw)

Default change signal: a content hash of the raw payload.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### definition *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Which registered definition this is ([`ir.registry.definition_id()`](_autosummary/ir.registry.html.md#ir.registry.definition_id)), if it is one.
An index built from it can be opened to others, so a source that `dataclasses.replace`
makes of it with another scope or strategy needs `definition=None`.

#### *classmethod* from_claude_sessions(`*`, name='sessions', since=90, projects=None, include_full=False, include_session_title=True, max_sessions=None, root=None, fetcher=None, strategy=None, \*\*kwargs)

The user’s Claude Code session transcripts as a corpus (turn pairs).

Each artifact is one user→assistant turn pair; the default
[`ClaudeTurn`](_autosummary/ir.strategy.html.md#ir.strategy.ClaudeTurn) strategy indexes the user prompt and the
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
reference (`resolve_fetcher()`), the form a registry entry can carry,
so another package can own the transcripts this corpus indexes. Otherwise
records come from `priv.claude_transcripts.turn_pair_records()`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_documents(root, `*`, name=None, extensions=None, exclude=None, extract=None, cache=True, on_progress=None, strategy=None, \*\*kwargs)

A folder of PDF and Office documents as a corpus (text extracted, cached).

The counterpart of [`from_files()`](_autosummary/ir.html.md#ir.CorpusSource.from_files) for binary documents: `extract` (default
the in-process converters of `contaix`/`dn`, no OCR, no LLM) turns each file into text; the text is
cached outside the folder by path, size and modification time, so a rebuild
re-extracts only changed files. `exclude` (`relative_path -> bool`) is
applied to folders and files before anything is opened. A file that cannot be
read is skipped, not fatal: see [`ir.documents.DocumentTexts`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts) (kept as
`source.scope`) and its `failures`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_files(root, `*`, name=None, pattern='.\*\\\\.md$', exclude=None, strategy=None, metadata_keys=None, id_key=None, exclude_nested_repos=False, \*\*kwargs)

A directory tree of text files as a corpus (lazy `dol` scope).

A file that cannot be read (not UTF-8, no permission) or a sub-folder that cannot
be listed is skipped, not fatal, and what was indexed of it before stays: see
[`ir.text_files.ReadableTexts`](_autosummary/ir.text_files.html.md#ir.text_files.ReadableTexts) (kept as `source.scope`) and its
`failures`. When most files cannot be read, the build fails. So it does when
`root` is missing or cannot be listed, unless nothing is indexed yet.

`exclude_nested_repos` leaves out each folder under `root` that is a git
repository or a worktree of one (`root` itself may be one).

`metadata_keys` names the fields of each file’s front matter to keep as
metadata a search can filter on: `"tags"`, `"description=about"` (renamed)
or `"url=https://example.org/{name}"` (a pattern); see
[`ir.front_matter`](_autosummary/ir.front_matter.html.md#module-ir.front_matter). `id_key` names the one that is the artifact’s id
(default, and for a file without it: its path under `root`). Two files of one
id are an error. With either, the files are read when the source is made, and a
`strategy` such as [`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields) reads by name the fields kept,
and the whole file as `text`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_github_issues(repos, `*`, name='issues', allow_private=False, ask=None, \*\*kwargs)

The issues of GitHub repositories, with what blocks what and which is part of which.

`repos` are `owner/name`. The text is the title and the body, without the
comments; an issue is read again when these, its labels, its state or its relations
change. A private repository needs `allow_private=True`. [`ir.links`](_autosummary/ir.links.html.md#module-ir.links) follows the relations. Asks GitHub with the `gh` command
unless `ask` answers instead (see [`ir.issues`](_autosummary/ir.issues.html.md#module-ir.issues)).

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_mapping(mapping, `*`, name, strategy=None, \*\*kwargs)

Any mapping `{id -> raw}` (dict, `dol` store) as a corpus.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_mcp_tools(tools, `*`, name='tools', strategy=None, \*\*kwargs)

A catalogue of MCP tools as a corpus, for tool search.

Each tool is indexed on `name + description` only, through the
[`Skill`](_autosummary/ir.strategy.html.md#ir.strategy.Skill) strategy: its parameter schema never enters
the embedded text (ir_02 §4, “the body carries no retrieval
responsibility”). The schema still drives invalidation, through
`mcp_tool_signal()`, so a changed schema re-embeds the tool. Its
top-level argument names ride along as the `param_names` metadata of
every hit, so a caller can see what a tool takes without loading it.

`tools` is an iterable of tool records, a `{name: tool}` mapping (the
key names a record that has no `name`; a record’s own name wins), or
a fetcher (a zero-argument callable or a `"module:attr"` reference,
see `resolve_fetcher()`). A record is duck-typed (see
`mcp_tool_record()`), so `ir` takes no MCP dependency; an adapter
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
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_md_reports(`*`, name='reports', projects_root=None, strategy=None, recursive=True, exclude_dirs=None, extra_roots=None, \*\*kwargs)

Markdown reports under projects’ `docs/` and `misc/docs/` trees.

Walks each `*/*/docs` and `*/*/misc/docs` folder, and those of
pocket repos (`i/_zodals/<repo>/docs`, see `iter_pocket_repos()`) and
root-level private companions (`_name/docs`, see `iter_companion_repos()`), **recursively**
(`recursive=True`, default) so reports nested one or more levels deep —
`docs/research/…`, `docs/decisions/…`, `docs/adr/…` — are indexed,
not just files sitting directly in the folder. Pass `recursive=False`
for the old shallow (top-level-only) behavior.

Excludes ALL-CAPS filenames (README/CLAUDE/MEMORY/SKILL…) and any file
under a vendored/hidden directory (`exclude_dirs`, default
`DFLT_EXCLUDE_DIRS`; a dotted directory is always skipped). Each
record is a project-tagged document; ids are paths relative to the
projects root.

Folders named in the local `ir` exclude file are left out.

`extra_roots` adds folders outside the doc trees (a root that is missing or
cannot be listed fails the build; see
`iter_extra_report_files()`). The same filename and folder rules apply,
plus the local `ir` exclude file; a file under the projects root keeps
its relative id, any other is known by its absolute path, and its project
is the root’s folder name.

A report that cannot be opened is skipped and what was indexed of it stays, as in
[`from_files()`](_autosummary/ir.html.md#ir.CorpusSource.from_files) (bytes that are not UTF-8 are left out of its text). Not so a
folder under the projects root that is missing or cannot be listed: its reports
leave the index. When it is the root itself, the build fails and the index stays.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_packages(`*`, name='packages', manifest=None, repos=None, exclude=None, readme_chars=20000, strategy=None, \*\*kwargs)

The local repos: the `.pth` manifest plus every fleet repo on disk.

`repos` overrides where the repo directories come from — a
zero-argument callable yielding directory paths, or a `"module:attr"`
reference (`resolve_fetcher()`). The default is
`package_repo_dirs()`: manifest packages first, then the repos
`priv.layout.scan_fleet` finds under the letter dirs (JS/TS apps,
data repos), so a repo is findable whether or not it is a Python package.

`exclude` is a list of `fnmatch` patterns for repos never to read
(see [`ir.config.exclude_path()`](_autosummary/ir.config.html.md#ir.config.exclude_path)); the default is that local file’s
patterns, applied to every directory whatever `repos` yields.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_records(`*`, name, fetcher, strategy=None, metadata_keys=None, id_key='id', text_key='text', \*\*kwargs)

Records produced by a **named callable** as a corpus.

The generic, *persistable* counterpart of [`from_mapping()`](_autosummary/ir.html.md#ir.CorpusSource.from_mapping): where
`from_mapping` takes an in-process object (so a registry entry cannot
name it), this takes a `fetcher` — a callable **or** a
`"module:attr"` import reference (see `resolve_fetcher()`) — so a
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
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_skills(`*`, name='skills', filter=None, fetcher=None, strategy=None, refresh=True, \*\*kwargs)

The agent-skills corpus, via `priv.skills_index`.

`refresh` (default) re-scans the `SKILL.md` files, so a new skill or
a changed description is seen by this build. `priv` caches its index
and rewrites it only on request. `refresh=False` reads that cache. A
scan that fails or looks incomplete falls back to the cache, with a warning.

`fetcher` overrides the source of skill records (each a mapping with
`name`/`description`/`parent`) — a callable (inject a test double
to avoid the `priv` dependency) or a `"module:attr"` reference
(`resolve_fetcher()`), which is the form a registry entry can carry.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### items()

Iterate `(artifact_id, raw)` pairs over the corpus scope.

### *class* ir.CorpusStore(meta, vectors, ledger, config, calibration=None, links=None, `*`, packed_dir=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Repository bundling the meta/vectors/ledger/config views of one corpus.

#### calibration_modes()

The ranking modes that currently have a stored calibration.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### delete_ledger_entry(key)

Remove a ledger entry; a missing key is tolerated.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### delete_links(artifact_id)

Remove an artifact’s edges; a missing entry is tolerated.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### delete_record(record_id)

Remove a record’s metadata + vector; a missing id is tolerated.

The meta goes first, so the id stops being listed before its vector
disappears. Each removal tolerates the file being gone already (another
process may be deleting the same record).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_calibration(mode)

The stored calibration record for ranking `mode` (`None` if absent).

A deep copy, so a caller cannot mutate the nested `grid` back into the
stored record (in-memory stores share their objects by reference).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_config()

The persisted corpus build settings (empty dict if never written).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_ledger_entry(key)

The ledger entry for *key* (`None` if absent).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_links(artifact_id)

The outgoing edges of *artifact_id* — `{edge_type: [target, ...]}`.

Empty dict when the artifact has no stored edges (or no links view).
A copy, so a caller cannot mutate the persisted adjacency in place.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_maintenance_state()

Background-work bookkeeping (e.g. `last_maintained`); `{}` if unset.

Kept under a separate `config`-view key from the build settings: it is
regenerable scheduler state (when `ir maintain` last ran), not part of
the corpus’s build identity, so it must never clobber it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_record(record_id)

Reassemble the [`Record`](_autosummary/ir.base.html.md#ir.base.Record) for *record_id* (`KeyError` if absent).

* **Return type:**
  [`Record`](_autosummary/ir.base.html.md#ir.base.Record)

#### get_search_defaults()

The `search` keywords tied to how this corpus was built; `{}` if unset.

Travels with the data (see [`ir.search_defaults`](_autosummary/ir.search_defaults.html.md#module-ir.search_defaults) for the precedence).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### *property* index_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [None](https://docs.python.org/3/builtins/constants.html#None)*

The directory for derived on-disk indexes (`None` for an in-memory store).

#### is_empty()

Whether no record is stored, without counting them (a listing per search).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### is_only_writer()

Whether every record written since [`watch_writes()`](_autosummary/ir.html.md#ir.CorpusStore.watch_writes) was written through this store.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### ledger_items()

Iterate `(key, entry)` ledger pairs (the ledger may be mutated while iterating).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### link_items()

Iterate `(artifact_id, {edge_type: [target]})` adjacency pairs.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### *classmethod* local(name)

File-backed store under `~/.local/share/ir/corpora/<name>`.

Its folders are made by the first write: opening a corpus that was never built
gives an empty store and leaves nothing behind.

* **Return type:**
  [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore)

#### matrix()

Return `(record_ids, normalized_matrix, metas)` for brute force.

Rows are L2-normalized so cosine similarity is a dot product. Empty
corpora return a `(0, 0)` matrix.

Caching is two-tier: an in-process cache (invalidated on the next write)
backed, for file-rooted stores, by an on-disk **packed** cache — one
normalized-matrix `.npy` plus its ids/metas, written once and reloaded
with a single memory-mapped read. The packed cache turns a cold reopen
from a per-record vector-file storm (thousands of tiny reads) into three
file reads; it is cleared by a writer’s first record write, and every
record write replaces a *write stamp* that a packed set must match to be
published or loaded, so a set built before any later write – by this
process or another – is never served (i2mint/ir#86).

Another process may be writing or deleting records while this one
rebuilds. A record that vanishes or is only half-written when read is
left out of the result (it is “not yet written”), with a warning; such
a partial result is cached in-process but never published as the
packed set, so a fresh process reads the records again.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], `ndarray`, [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### *classmethod* memory()

In-memory store (no dependencies); ideal for tests.

* **Return type:**
  [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore)

#### metas()

Return `(record_ids, metas)` **without** loading any vectors.

The vector-free counterpart of [`matrix()`](_autosummary/ir.html.md#ir.CorpusStore.matrix), for ranking modes that
score on text alone (`mode="lexical"`): they need candidate metadata
(text + filter fields) but never the embedding matrix, so they must not
pay its I/O. Reuses the in-process or packed cache when present; else
reads only the `meta` view (not `vectors`), skipping a record that
vanishes or is half-written mid-read (as [`matrix()`](_autosummary/ir.html.md#ir.CorpusStore.matrix) does). What was read
is kept, and given again as the same lists, until a record is written, by this
process or another ([`write_stamp()`](_autosummary/ir.html.md#ir.CorpusStore.write_stamp)).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### put_record(record)

Persist *record*’s metadata + vector, invalidating the search matrix.

The vector is written **before** the meta: record ids are listed from
the meta view, so a reader in another process that lists an id always
finds its vector (`delete_record` removes in the reverse order).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### record_ids()

Iterate the record ids currently stored.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### set_calibration(mode, record)

Persist a calibration `record` for ranking `mode` (one per mode).

`mode` keys a file in the calibration store, so it must be a non-empty
string with no path separator (the real modes — `dense` / `lexical` /
`hybrid` — already satisfy this).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_config(settings)

Persist the corpus build *settings* (name / embedder spec + id).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_ledger_entry(key, entry)

Write the ledger *entry* (version / embedder id / record ids) for *key*.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_links(artifact_id, edges)

Persist *artifact_id*’s outgoing *edges* (`{edge_type: [target]}`).

Empty edge-type lists are dropped; an empty result deletes the entry
(no empty adjacency rows linger). Targets are stored verbatim — a bare
`artifact_id` or a `[source, artifact_id]` pair.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_maintenance_state(state)

Persist the maintenance bookkeeping for this corpus.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_search_defaults(defaults)

Persist `defaults` (validated; unknown keys raise `ValueError`).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### watch_writes()

The write stamp now; [`is_only_writer()`](_autosummary/ir.html.md#ir.CorpusStore.is_only_writer) then says whether another wrote since.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### write_stamp()

A token that changes on every record write, by any process.

`None` for an in-memory store, or before the first stamped write.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### *class* ir.CoverageReport(name, on_disk, indexed, excluded, missing=list(), ledgered_no_records=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Disk-vs-index coverage for a filesystem-backed corpus.

#### *property* coverage_ratio *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Fraction of should-index files that are actually indexed (1.0 = full).

#### *property* should_index *: [int](https://docs.python.org/3/builtins/functions.html#int)*

On-disk files that pass the inclusion rule (indexed + missing).

### *class* ir.Disclosure(artifact_id, level, name, score, summary, body=None, pointer=None, metadata=dict(), source=None, passage=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The progressively-disclosed payload for one selected artifact.

#### artifact_id

the artifact this payload belongs to.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### level

how much was loaded — `"metadata"` (no I/O), `"body"` (the
pointer’s full text), or `"bundled"` (body + extras).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### name

a display name (the `name` filter field, else the id).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### score

the selecting hit’s score.

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### summary

the matched surface text — always present, always cheap.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### body

the full payload (SKILL.md / file text); `None` below
`"body"` level or when the pointer could not be read.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### pointer

the source pointer (`skill_path` / `path`) — the “package
pointer” an agent follows to act; `None` if the hit has none.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### metadata

the hit’s filter metadata, plus a `disclosure` note when a
pointer was present but unreadable (stale/moved/deleted), and an
`expansion` note when expansion was requested but not possible
for this hit.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### source

the corpus/source name the selecting hit came from (`None`
when unattributed) — the attribution a federated caller needs to
tell two same-id artifacts from different corpora apart.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### passage

the expanded neighborhood text (`disclose(..., expand=...)`)
— the mid-granularity payload between `summary` (the matched
surface) and `body` (the pointer’s full text); `None` when
expansion was not requested or not possible. Assembled from the
corpus’s *stored records* (see [`ir.expand`](_autosummary/ir.html.md#ir.expand)), unlike `body`,
which dereferences the pointer to an external resource.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### to_dict()

JSON-serializable form (score cast to `float`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.DiscoveryResult(query, mode, strategy, disclose_level, results, abstained, reason, n_retrieved, signals=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of [`discover()`](_autosummary/ir.html.md#ir.discover) — retrieve → select → (optional) disclose.

The qh-exposable payload: [`to_dict()`](_autosummary/ir.html.md#ir.DiscoveryResult.to_dict) is fully JSON-serializable (lists
of dicts, floats, strings, bools — no numpy, no objects), so a FastAPI
facade can return it directly.

#### *property* ids *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The committed artifact ids, best-first.

#### *property* sufficient *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Committed something, and no `required_terms` is missing (a signal only).

#### to_dict()

JSON-serializable result for the qh / HTTP surface.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.Fields(fields, `*`, head=(), layout='record', normalize=None, normalize_id=None, max_chars=1200, overlap=200, kind='record', split=None, split_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Index a record’s named text fields (a catalogue item: name, place, prose…).

`fields` are the body keys, read in order; `head` are keys (a name, a
place) that lead the record. Two layouts:

- `layout="record"` (default): one surface per window of the body, with the
  head text **prefixed to every window**, so a word in the name and a word in
  the place only score together because they share a surface. Measured on 12
  judged requests over ~44k records: BM25 hit@1 0.92 vs 0.58 for `"fields"`.
- `layout="fields"`: one surface per field (head and body), `kind` = the
  field name, so a query can target one field with `surfaces={...}`.

`normalize` (a `str -> str` callable, or a `"module:attr"` reference to
one, case/accent folding…) is applied to every text before indexing, and
[`ir.build()`](_autosummary/ir.html.md#ir.build) records it on the corpus so every search folds its query
with the same function (see [`ir.index.Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)). A reference is
persisted in a registry spec and in the built corpus, and is its own
identity; a callable is not persisted (a reopened corpus warns that its
queries are no longer folded, unless `open_corpus(query_normalize=...)`
hands it back), and is identified by its qualified name or an explicit
`normalize_id` (required for a lambda or closure).
`max_chars` / `overlap` window the *body* with `balanced_windows()`
(`split` swaps the splitter: a `(text, *, size, overlap) -> list[str]`
callable or `"module:attr"` reference, e.g. `word_windows()` for
word-aligned cuts; `split_id` names a lambda/closure for re-indexing) (the head is prefixed to each window and not itself windowed, so keep it short).
`kind` names the surface in the `"record"` layout; `"fields"` uses the
field names. A key listed in both `head` and `fields` is read once.
[`reads`](_autosummary/ir.html.md#ir.Fields.reads) lists every key the strategy reads, so a change signal can cover them.

```pycon
>>> plan = Fields(fields=["about"], head=["name", "place"]).decompose(
...     "r1", {"name": "Louvre", "place": "Paris", "about": "A museum."})
>>> [(s.kind, s.text) for s in plan.surfaces]
[('record', 'Louvre\nParis\nA museum.')]
```

#### *property* reads *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

Every record key this strategy reads (for change signals).

#### *property* synopsis_fields *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

The keys a synopsis should summarize (`ir.with_synopsis` reads this).

### *class* ir.GraphStore(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Structural contract a traversal operator binds to — node + neighbors.

Deliberately minimal (two methods) so it is satisfied by ir’s
[`CorpusGraph`](_autosummary/ir.html.md#ir.CorpusGraph) *and* by any external graph: `__getitem__` resolves
a node id to its scorable payload, `neighbors` lists adjacent node ids
(optionally of one edge type). Granularity-agnostic on purpose — an
artifact graph and a surface-level tree are both `GraphStore` objects.

`runtime_checkable` makes `isinstance(x, GraphStore)` a *structural*
check on attribute **names** only (not signatures) — enough to tell a
conforming adapter from an arbitrary object, but it cannot validate that
`neighbors` takes the right arguments; treat it as a smoke check.

### *class* ir.IndexPlan(filter_fields=dict(), surfaces=list(), incomplete='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)’s output for one artifact.

`incomplete` says why a surface is missing that a later try may give (an LLM that did
not answer): what there is gets indexed, and a later build asks for the plan again.

### *class* ir.IndexingStrategy(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Decompose one artifact into filter fields + embeddable surfaces.

### *class* ir.MaintenancePolicy(reindex=ReindexPolicy(), synopsis=SynopsisPolicy())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The background-work policy for one corpus (reindex + synopsis).

#### merged(override)

Layer an `override` dict on top of this policy (entry over defaults).

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### *class* ir.MaintenanceResult(name, ran, reason, reindex=False, synopsis=False, records=None, error=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`maintain_corpus()`](_autosummary/ir.html.md#ir.maintain_corpus) did (or would do) for one corpus.

#### incomplete *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{artifact: reason}` of the synopses that could not be written.

#### left_out *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ()*

The nested git repositories that the corpus is told to leave out.

#### skipped *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{name: reason}` of the files that could not be read; the rest is indexed.

### *class* ir.Package(`*`, chunk_size=1500, overlap=200, embed_deps=False, deps_template=None, max_tokens=None, token_model=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Package strategy: `name + description` surface plus README chunks.

Filter fields capture ownership (ours vs third-party), name, deps. AI
synopsis / problem-class surfaces are a documented extension point.

With `embed_deps=True`, `decompose` additionally emits one
`Surface(kind="deps", granularity="field")` whose text is a prefix-form
serialization of the **bare** dependency names (`deps_template`, default
`_default_deps_text()`) — so a query for a domain matches a package by the
libraries it depends on (e.g. `sentence-transformers` -> embeddings,
`networkx` -> graphs), and the BM25 leg picks up exact dep-token matches. The
deps bag is kept **separate from prose** (its own surface) so a rare library
name is not diluted, and deps remain a filter field regardless. `embed_deps`
defaults `False` (today’s behavior); it folds into the strategy id, so
toggling it re-decomposes incrementally. The deps surface is appended **last**,
leaving the `description` (position 0) and `readme_chunk` indices unchanged.

Surface indexing: the `description` surface (kept whenever *name* or
*description* is non-empty) occupies plan position 0, so `readme_chunk`
*j* is stored with
`Record.surface_index == j + 1` while its surface metadata says
`chunk_index == j` — `surface_index` is plan-global, `chunk_index`
per-kind (see [`ir.base.Record.make_id()`](_autosummary/ir.base.html.md#ir.base.Record.make_id)). Never derive sibling record
ids from `chunk_index`; use the ledger
([`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)). `n_chunks` is stamped on
readme chunks at decompose time, but corpora built before the stamp keep
records without it until the artifact re-indexes (content / embedder /
strategy change) — read it with `metadata.get("n_chunks")`.

#### synopsis_fields *= ('name', 'description', 'readme')*

The record fields a synopsis is written from (see [`ir.synopsis.with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis)):
prose only. The record’s `path` (a local absolute path) and `deps` never go to an LLM.

### *class* ir.Passage(artifact_id, surface_kind, score, text, record_ids=(), source=None, surface_index=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An expanded hit: the seed’s identity + the stitched neighborhood text.

`artifact_id` / `surface_kind` / `score` / `source` /
`surface_index` are the **seed hit’s** — expansion never disturbs hit
identity `(source, artifact_id)` or scores. `text` is the assembled
neighborhood (overlap-deduped, plan order) and `record_ids` the ordered
stored segments it was stitched from (empty when expansion degraded to the
seed’s own text).

#### to_dict()

JSON-serializable form (`score` cast to `float`, ids as a list).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.Record(id, artifact_id, surface_kind, surface_index, text, vector, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A stored, embedded surface — one row of the index.

#### *static* make_id(artifact_id, surface_kind, surface_index)

Deterministic storage id for a surface of an artifact.

`surface_index` is the surface’s **plan-global** position — its
enumeration index across *all* surfaces of the artifact’s
[`IndexPlan`](_autosummary/ir.html.md#ir.IndexPlan), regardless of kind — as assigned by
[`ir.index.build()`](_autosummary/ir.index.html.md#ir.index.build). On multi-kind strategies it therefore differs
from per-kind counters like `metadata["chunk_index"]` (e.g.
[`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package): the `description` surface takes
position 0, shifting `readme_chunk` *j* to `surface_index` `j+1`
— and the offset is plan-dependent, since empty surfaces are dropped).

Ids of already-built corpora are a stability contract: never re-derive
a sibling’s id from a per-kind index — address siblings through the
ledger via [`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* ir.ReindexPolicy(on='source-change', every_hours=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

When to (incrementally) rebuild a corpus.

### *class* ir.SearchHit(artifact_id, surface_kind, score, text, metadata=dict(), source=None, surface_index=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A scored record returned by retrieval (higher score = closer).

Maps onto ir_09’s `Result`: `text` is the snippet, `score` the rank
score, `metadata` the meta, and [`pointer`](_autosummary/ir.html.md#ir.SearchHit.pointer) the key into a resource
store (ir_09 §5). [`to_dict()`](_autosummary/ir.html.md#ir.SearchHit.to_dict) is the serialization-clean form for a
cross-process / subagent boundary (no numpy scalars leak).

`source` is the corpus/source name the hit came from (`None` when
unattributed — e.g. an ad-hoc corpus without a name). It is a first-class
field, not a metadata key, because `metadata` is the strategy-owned
hard-filter namespace and provenance is structural: artifact identity is
only unique *within* a source, so any cross-source operation keys on
`(source, artifact_id)` (see `best_per_artifact()`).

`surface_index` is the stored `Record.surface_index` of the hit’s
surface — its plan-global position among the artifact’s surfaces — so a
hit can name *which* surface of its artifact it is (the prerequisite for
sibling addressing and context expansion). `None` when unknown (e.g. a
hand-built hit). It is **not** the per-kind `metadata["chunk_index"]`;
see [`Record.make_id()`](_autosummary/ir.html.md#ir.Record.make_id) for why the two differ on multi-kind
strategies.

#### *property* pointer *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)*

The disclosure pointer on this hit, if any (see `POINTER_KEYS`).

#### to_dict()

JSON-serializable form (`score` cast to a Python `float`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.Selection(selected, candidates, abstained, reason, signals=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A selector’s commitment: the chosen subset of a ranked candidate list.

#### selected

the committed hits, best-first (empty iff `abstained`).

* **Type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

#### candidates

the full ranked input, kept for provenance / audit.

* **Type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

#### abstained

True iff the selector committed to nothing by policy.

* **Type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### reason

which rule ended the commit (e.g. `"rel_threshold"`,
`"score_gap"`, `"max_k"`, `"abstain:below_floor"`).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### signals

concrete, defined numbers behind the decision (`top_score`,
`n_candidates`, `n_selected`, `min_ratio`) — the auditable
replacement for an opaque “confidence” float.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *property* selected_ids *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The committed artifact ids, best-first.

#### *property* sufficient *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

A model-free sufficiency *hint* for an agent’s Evaluator (ir_09 §3).

`True` when this selection committed to at least one item (i.e. did not
abstain) and, when `select(required_terms=...)` was asked, no required term
is missing from the committed hits (`signals["lexical_miss"]`, see
[`ir.miss`](_autosummary/ir.miss.html.md#module-ir.miss)). It is a **signal, not a directive**: the re-query / `refinement`
decision and the loop belong to the agent layer (the back-edge, ir_09 §4)
— `ir` derives this from its own outcome and never acts on it.

#### to_dict()

JSON-serializable form (scores cast to `float`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.Skill

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Capability strategy: embed `name + description` only.

The body (SKILL.md) is loaded post-selection and is *not* indexed; name and
parent are filter fields.

### *class* ir.Surface(artifact_id, kind, text, granularity='document', metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One embeddable unit derived from an artifact.

`kind` names the surface type (e.g. `"description"`, `"synopsis"`,
`"problem_class"`, `"chunk"`) so a query can match the *right part* of
an artifact. `granularity` is a coarse hint (`"document"` / `"chunk"`
/ `"field"`). `metadata` is surface-local (e.g. chunk offsets).

### *class* ir.SynopsisPolicy(enabled=False, scope='recent', window_days=30, downtime_hours=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Whether/when to attach (expensive, LLM-generated) synopses.

`downtime_hours` is a `[start, end)` pair of local-clock hours
(wrapping past midnight is allowed, e.g. `(22, 6)`); `None` means
“any time”. `scope="recent"` limits synthesis to artifacts whose
timestamp is within `window_days` when it is indexed (in the kinds that have
one, `KINDS_WITH_TIME`; the others are synthesized whole);
`scope="all"` synthesizes every artifact (bounded by incrementality).

### *class* ir.WalkPolicy(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

The pluggable strategy of a walk — graph semantics, not safety.

`seed` produces the initial frontier; `score` ranks a node against the
query; `select` chooses which scored frontier nodes to commit/expand this
step (beam/greedy — default: all, best-first); `expand` yields a node’s
neighbors; `node_id` is the hashable visited-set key; `stop` is the
injected sufficiency check; `to_hit` materializes a committed node as a
[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) — or `None` for a *router-only* node (a
summary that routes but is not itself a result).

### *class* ir.WalkState(query, max_depth, budget, visited=set(), results=list(), cache=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The operator-owned state of one [`traverse()`](_autosummary/ir.html.md#ir.traverse) call — the safety home.

`visited` (node ids already committed), `budget`, and `max_depth` are
the structural safety primitives the operator enforces; `results` are the
emitted hits; `cache` is scratch space a policy may use (e.g. to embed the
query once). A policy reads this but the *operator* enforces the bounds —
a policy cannot opt out of termination.

### *class* ir.WholeText(`*`, text_key=None, kind='document')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One surface = the entire text. Sensible default for a naive corpus.

### ir.as_retriever(corpus_or_name, \*\*search_defaults)

Bind ONE corpus to the uniform `Retriever` contract.

Returns `retrieve(query, **overrides) -> list[SearchHit]` that calls
[`search()`](_autosummary/ir.html.md#ir.search) with `search_defaults` (a per-call kwarg overrides a bound
default). A corpus *name* is resolved once via [`ir.open_corpus()`](_autosummary/ir.html.md#ir.open_corpus); pass
an open [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) to skip that. The returned callable carries
the bound corpus on `.corpus` for introspection.

```pycon
>>> retr = as_retriever(corpus, mode="hybrid", k=20)
>>> hits = retr("how do I deploy the app")
>>> hits = retr("deploy", filter={"owner": "me"})
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]

### ir.build(source, \*, store=None, embedder=None, full=True, batch_size=256, edge_extractor=None, redact=<function redact_secrets>)

Build or incrementally update *source* into a [`Corpus`](_autosummary/ir.html.md#ir.Corpus).

* **Parameters:**
  * **store** ([`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore) | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **embedder** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any))
  * **full** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – of a file or a folder that cannot be read now stays until it can be or is gone
    (unless the embedder changed); a missing source folder fails the build when
    anything is indexed. When the registered definition or the redaction changed too,
    the corpus is its owner’s until then, whatever its label.
  * **batch_size** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – batches, so a build that is killed, or whose source raises, is continued by the
    next one (all at the end when the embedder or the normalizer changed, which
    keeps the old index searchable until then).
  * **redact** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – artifact before they are embedded and stored (default: credential-shaped
    strings are replaced, see [`ir.secret_scan`](_autosummary/ir.secret_scan.html.md#module-ir.secret_scan)); `None` stores them as
    they are. An artifact indexed under other redaction is looked at once and
    redone only if what is stored would change, whether it was redacted too little
    or too much; with `None`, what is indexed stays as it is, except an artifact
    that a stopped build left unfinished. While anything in the index is stored with
    `None`, the corpus is its owner’s, whatever its label. Artifact ids are never
    changed. The links of an artifact are redacted as its records are.
  * **edge_extractor** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – (`(artifact_id, filter_fields) -> {edge_type: [target]}`) that
    populates the corpus’s semantic `links` graph (see [`ir.graph`](_autosummary/ir.graph.html.md#module-ir.graph);
    pass [`ir.default_edge_extractor()`](_autosummary/ir.html.md#ir.default_edge_extractor) for the latent deps/parent
    edges). Ingest is **eager** — edges are (re)written for *every*
    in-scope artifact, a decompose-only pass with no embedding, so the
    graph never goes partially stale — while embedding stays fully
    incremental. Edges are derived state, **not** part of build identity.
    A rebuild *without* an extractor leaves existing edges untouched
    (they are only refreshed by re-running with one, redacted when the
    redaction changes, and only cleared per
    artifact by the `full` prune below) — so dropping `edge_extractor`
    does not wipe a graph.
  * **time** (*One build* *of* *a corpus on disk runs at a*)
  * **apart** (*from another process. Where the disk has no file locks they are not kept*)
  * **and**
  * **definition** (*then the index is not taken to be that* *of* *the registered*)
* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

:param ([`ir.registry.awaits_build()`](_autosummary/ir.registry.html.md#ir.registry.awaits_build)).:

### ir.build_corpus(name, \*\*kwargs)

Build (or update) a registered/preset corpus by *name*; returns a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus).

`**kwargs` are forwarded to [`ir.build()`](_autosummary/ir.html.md#ir.build) — notably `store`,
`embedder` (e.g. `"light"` for the numpy-only hashing embedder),
`full` (prune artifacts no longer in the source), and `batch_size`.

### ir.calibration_key(mode, tag=None, `*`, fusion=None, weights=None)

The key an abstention floor is stored and loaded under.

`mode` alone for a first-stage ranking (today’s behaviour, so existing floors keep
working); `"<mode>+<tag>"` for a reranked one. A hybrid ranking fused other than
by the default `"rrf"` scores on another scale, so its floor gets its own
`"<mode>~<fusion>"` key (a reranked search is scored by the reranker, so its key
ignores `fusion` and `weights`). `surface_weights` rescale a first-stage score,
so a weighted ranking’s floor gets its own `"...@<weights tag>"` key (see
`weights_tag()`); no weights, no suffix, so existing floors keep working.

```pycon
>>> calibration_key("hybrid")
'hybrid'
>>> calibration_key("hybrid", "rerank-m+artifact")
'hybrid+rerank-m+artifact'
>>> calibration_key("hybrid", fusion="blend"), calibration_key("hybrid", fusion="rrf")
('hybrid~blend', 'hybrid')
>>> calibration_key("hybrid", weights={"deps": 2.0}) == "hybrid@" + weights_tag({"deps": 2.0})
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.canonical_node_id(target, `*`, source)

Canonicalize a neighbor *target* to a `(source, artifact_id)` node id.

The repo’s node identity is `(source, artifact_id)` — the key a traversal
visited-set must use so the same id in two corpora stays two nodes.
[`CorpusGraph.neighbors()`](_autosummary/ir.html.md#ir.CorpusGraph.neighbors) returns targets in stored form: a bare
`artifact_id` (implicitly in *source*, the graph it came from) or a
`[source, artifact_id]` cross-corpus pair. This resolves either to the
canonical tuple.

```pycon
>>> canonical_node_id("dol", source="packages")
('packages', 'dol')
>>> canonical_node_id(["skills", "deploy"], source="packages")
('skills', 'deploy')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.collapsed_tree_policy(`*`, summary_kinds=('description', 'synopsis', 'capability', 'document'), leaf_kinds=('chunk', 'readme_chunk'), seed_k=10)

The pure-vector summary-routing / collapsed-tree [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy).

Seeds on the top *seed_k* matches among `summary_kinds` surfaces and
descends to each routed artifact’s `leaf_kinds` surfaces (the emitted
results), scored by cosine to the query. No LLM in the loop. A summary
surface is a *router* (suppressed from results) only when its artifact has
leaf surfaces; on a single-surface corpus (WholeText `document`, Skill
`capability`) the summaries are leaf-less and emitted directly, so the
walk degrades to flat-over-summaries instead of returning nothing.

The defaults keep `document` / `capability` in `summary_kinds` *on
purpose* — that is what lets a WholeText / Skill corpus seed at all; the
structural router check (above) is what keeps those seeds from being
silently swallowed.

```pycon
>>> hits = traverse(q, corpus, policy=collapsed_tree_policy())
```

* **Return type:**
  [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy)

### ir.corpora()

All registered corpus definitions, keyed by name.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.corpus_paths(corpus)

`{artifact_id: file}` for the artifacts of a built corpus that are files.

Read from the metadata the corpus stored at build time (the `path` that
file-backed sources such as `from_files` and `from_md_reports` record), so
no source is walked again; the files themselves are read live by
[`grep_hits()`](_autosummary/ir.html.md#ir.grep_hits). Artifacts without a stored path (records, packages, skills)
are left out.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### ir.default_edge_extractor(artifact_id, filter_fields)

Edges latent in the standard filter fields: `deps` → REF, `parent` → PARENT.

- `deps` (Package) → `REF` edges to each dependency’s bare name
  (version specifiers / extras / markers stripped). Self-edges and blanks
  are dropped.
- `parent` (Skill) → a single `PARENT` edge.

A package whose `deps` name other packages in the same corpus gets
intra-corpus REF edges; third-party deps become REF edges to ids not in the
corpus (harmless — [`CorpusGraph.neighbors()`](_autosummary/ir.html.md#ir.CorpusGraph.neighbors) lists them, and a
traversal simply finds no node to expand).

Self-edges are dropped case-insensitively (`_dep_name` lower-cases, so a
package `"AA"` depending on `"aa"` is recognized as a self-reference).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### ir.default_policy_for_kind(kind)

The smart-default [`MaintenancePolicy`](_autosummary/ir.html.md#ir.MaintenancePolicy) for a corpus `kind`.

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### ir.dependency_evidence_boost(relevant_libs, `*`, weight, saturate=1, deps_field='deps')

A `dep_boost` for [`search()`](_autosummary/ir.html.md#ir.search): reward dependencies on *relevant_libs*.

Reads the candidate’s `deps` filter field (as [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package)
stores it), reduces each spec to its bare, PEP 503-normalized name, and
returns `weight * min(n, saturate) / saturate` where `n` counts the
dependencies found in *relevant_libs*. With the default `saturate=1` a
single relevant dependency earns the full `weight`. A structural signal,
cheap and model-free, that a prose reranker cannot be fooled out of: an
async-task package whose README says “DAG” does not depend on graph
libraries.

*relevant_libs* is the **caller’s** call: which libraries matter for a goal is
a planning decision that belongs to the agent layer, never to `ir`.
`weight` is added to the score on the search’s scale (an RRF fused score is
near `0.03`, a cosine near `0.5`, a sigmoid reranker in `(0, 1)`), so
tune it per configuration.

```pycon
>>> from ir.base import SearchHit
>>> boost = dependency_evidence_boost({"networkx"}, weight=0.1)
>>> boost(SearchHit("unbox", "description", 0.4, "", {"deps": ["networkx>=3"]}))
0.1
>>> boost(SearchHit("au", "description", 0.5, "", {"deps": ["anyio"]}))
0.0
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.disclose(selection, `*`, level='body', loader=None, store=None, expand=None, corpus=None, redact=None)

Reveal the payload of each selected hit at `level` — append-only, pure.

* **Parameters:**
  * **selection** ([`Selection`](_autosummary/ir.html.md#ir.Selection)) – a committed [`Selection`](_autosummary/ir.html.md#ir.Selection).
  * **level** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"metadata"` (no I/O — summary + pointer only), `"body"` (load
    the pointer’s full text), or `"bundled"` (body + extras; today the
    same as `"body"`, reserved for bundled scripts/references).
  * **loader** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – override the body resolver — `metadata -> str | None`. The
    default reads the `skill_path` / `path` pointer from disk and
    tolerates a missing target (returns `None`, never raises). A name
    from `BODY_LOADERS` (`"package"`: description, dependencies and
    README, see [`package_body_loader()`](_autosummary/ir.html.md#ir.package_body_loader)) picks a shipped loader.
  * **store** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – a `ResourceStore` (`pointer -> payload` `Mapping`) to
    dereference instead of disk — ir_09 §5 pointer-passing over a `dol`
    store / URL map / blob storage. Mutually exclusive with `loader`.
  * **expand** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]]]) – a `NeighborhoodPolicy` to also stitch each
    hit’s neighborhood from the corpus’s stored records into
    [`Disclosure.passage`](_autosummary/ir.html.md#ir.Disclosure.passage) (see [`ir.expand`](_autosummary/ir.html.md#ir.expand)). Orthogonal to
    `level`, which governs *pointer* payloads: e.g.
    `level="metadata", expand=sentence_window_policy()` reads no
    pointer at all but still returns mid-granularity passages.
    Requires `corpus=`.
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – where `expand` finds each hit’s stored siblings — a
    [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) / [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore) / name,
    or, for cross-source selections, a `{source_name: corpus}`
    `Mapping` resolved per hit via `hit.source`. Only meaningful
    with `expand=`.
  * **redact** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]], [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – what a file’s text goes through before it is given, or one for each
    `hit.source`: a file never went through the redaction of the index (see
    [`ir.find.live_redactor()`](_autosummary/ir.find.html.md#ir.find.live_redactor)). Not applied to what a `store` or a
    `loader` of your own gives.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Disclosure`](_autosummary/ir.html.md#ir.Disclosure)]
* **Returns:**
  one [`Disclosure`](_autosummary/ir.html.md#ir.Disclosure) per selected hit, best-first. This is a pure
  read: the [`Selection`](_autosummary/ir.html.md#ir.Selection) and its hits are never mutated, so a caller
  can disclose append-only without disturbing a cached ranked prefix.

### ir.discover(corpus, query, `*`, k=10, mode='hybrid', strategy='conservative', disclose_level='metadata', filter=None, surfaces=None, max_k=3, rel=0.9, gap_ratio=0.5, min_score=None, merge='rrf', merge_weights=None, merge_rrf_k=None, loader=None, store=None, expand=None, dedup_by='auto', required_terms=(), audience=None, \*\*search_kw)

Find and commit to the capabilities for `query` — the one search tool.

Retrieves `k` candidates, commits to a distractor-robust subset, and
(optionally) discloses each committed item’s payload. This is the single
agent-callable surface the capability-discovery research argues for: one
tool that returns *few, high-precision* answers rather than a long candidate
list the model must then filter under context rot.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – a built [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus), or a registered corpus
    **name** (resolved with [`ir.open_corpus()`](_autosummary/ir.html.md#ir.open_corpus)). Pass a *name* for
    the qh / HTTP surface — it is the JSON-friendly form. Pass a
    **list/tuple of names (or Corpus objects)** for single-shot
    *federated* discovery across several corpora: each is searched,
    per-source abstention floors gate before any merging, and the
    survivors are rank-fused (see `merge`). The caller names the
    sources explicitly; ir never chooses the set (source planning is
    the agent layer’s job, ir_09 §3).
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the user intent.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – candidate depth retrieved before selection. Federated: `k`
    candidates are retrieved *per source*, and the fused ranking is
    also truncated to `k` before selection.
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode — `"hybrid"` (default; `ir`’s strongest overall),
    `"dense"`, or `"lexical"`.
  * **strategy** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]]) – selection strategy (see [`select()`](_autosummary/ir.html.md#ir.select)).
  * **disclose_level** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"metadata"` (default; cheap, no body I/O), `"body"`,
    or `"bundled"`.
  * **filter** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – retrieval constraints (forwarded to
    [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)).
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – retrieval constraints (forwarded to
    [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)).
  * **max_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – selection parameters (see
    [`select()`](_autosummary/ir.html.md#ir.select)). `min_score="auto"` loads the floor calibrated for
    this `(corpus, mode)` by [`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) and
    persisted on the corpus — the opt-in that turns on absolute
    abstention; it falls back to no floor (with a warning) when no
    calibration is stored or it is stale (a different embedder).
    **Federated**: floors are per-(corpus, mode, embedder), so a single
    number cannot apply across corpora — pass `"auto"` (each source’s
    own calibrated floor), a `{name: floor_or_"auto"}` mapping, or
    `None`; a bare float raises. Floors gate each source on its own
    raw scores *before* fusion; the fused ranking is never floored
    (rank-fused scores are ordinal — ir_07/ir_08).
  * **rel** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – selection parameters (see
    [`select()`](_autosummary/ir.html.md#ir.select)). `min_score="auto"` loads the floor calibrated for
    this `(corpus, mode)` by [`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) and
    persisted on the corpus — the opt-in that turns on absolute
    abstention; it falls back to no floor (with a warning) when no
    calibration is stored or it is stale (a different embedder).
    **Federated**: floors are per-(corpus, mode, embedder), so a single
    number cannot apply across corpora — pass `"auto"` (each source’s
    own calibrated floor), a `{name: floor_or_"auto"}` mapping, or
    `None`; a bare float raises. Floors gate each source on its own
    raw scores *before* fusion; the fused ranking is never floored
    (rank-fused scores are ordinal — ir_07/ir_08).
  * **gap_ratio** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – selection parameters (see
    [`select()`](_autosummary/ir.html.md#ir.select)). `min_score="auto"` loads the floor calibrated for
    this `(corpus, mode)` by [`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) and
    persisted on the corpus — the opt-in that turns on absolute
    abstention; it falls back to no floor (with a warning) when no
    calibration is stored or it is stale (a different embedder).
    **Federated**: floors are per-(corpus, mode, embedder), so a single
    number cannot apply across corpora — pass `"auto"` (each source’s
    own calibrated floor), a `{name: floor_or_"auto"}` mapping, or
    `None`; a bare float raises. Floors gate each source on its own
    raw scores *before* fusion; the fused ranking is never floored
    (rank-fused scores are ordinal — ir_07/ir_08).
  * **min_score** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – selection parameters (see
    [`select()`](_autosummary/ir.html.md#ir.select)). `min_score="auto"` loads the floor calibrated for
    this `(corpus, mode)` by [`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) and
    persisted on the corpus — the opt-in that turns on absolute
    abstention; it falls back to no floor (with a warning) when no
    calibration is stored or it is stale (a different embedder).
    **Federated**: floors are per-(corpus, mode, embedder), so a single
    number cannot apply across corpora — pass `"auto"` (each source’s
    own calibrated floor), a `{name: floor_or_"auto"}` mapping, or
    `None`; a bare float raises. Floors gate each source on its own
    raw scores *before* fusion; the fused ranking is never floored
    (rank-fused scores are ordinal — ir_07/ir_08).
  * **merge** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – federated only — how the per-source rankings combine: `"rrf"`
    (default; rank-based, scale-free — see
    [`ir.retrieve.fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits)), `"score"` (raw-score merge,
    valid only when all corpora share an embedder — verified, raises
    on mismatch), or a callable `{name: hits} -> hits`.
  * **merge_weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – federated only — per-source trust weights for
    `merge="rrf"` (default 1.0 each).
  * **merge_rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – federated only — the cross-source RRF rank constant
    (default: [`DFLT_RRF_K`](_autosummary/ir.retrieve.html.md#ir.retrieve.DFLT_RRF_K); distinct from the
    within-corpus hybrid `rrf_k` in `search_kw`).
  * **loader** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – optional body resolver for disclosure (see [`disclose()`](_autosummary/ir.html.md#ir.disclose)).
  * **expand** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]]]) – a `NeighborhoodPolicy` — also stitch each
    committed hit’s neighborhood from its corpus’s stored records into
    [`Disclosure.passage`](_autosummary/ir.html.md#ir.Disclosure.passage) (retrieval-time context expansion, see
    [`ir.expand`](_autosummary/ir.html.md#ir.expand)). Works at any `disclose_level`; the federated
    form resolves each hit’s corpus via its `source`.
  * **dedup_by** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – collapse hits sharing this metadata key to the best-scoring
    one *before* selection, so duplicate copies of one thing (a skill in
    several repos) cannot make the top-2 gap zero. `"auto"` (default)
    collapses by `name` for the `skills` corpus
    (`DFLT_DEDUP_BY`) and leaves other corpora alone; `None`
    keeps every hit; any other string names a metadata key.
  * **required_terms** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – terms the answer must mention (an entity the user named).
    The committed hits are checked for them; `signals["lexical_miss"]`
    reports the result ([`ir.miss.lexical_miss()`](_autosummary/ir.miss.html.md#ir.miss.lexical_miss)) and
    `DiscoveryResult.sufficient` is False if one is absent. A signal for
    the agent layer’s Evaluator, never a re-query.
  * **audience** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – who will see the result: `"relay"` (an assistant that may pass it
    on) or `"public"`. If one of the corpora is not open to them, nothing is
    searched and [`ir.visibility.NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen) is raised; one given opened is
    opened again, by its name. No file is read for them either, since it may hold
    more than was indexed: a `disclose_level` of `"body"` gives none, unless
    `store` or a `loader` of one’s own does. `None` (default) and `"owner"`
    refuse nothing.
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword (`rrf_k`,
    `rerank`, `bm25`, …).
* **Return type:**
  [`DiscoveryResult`](_autosummary/ir.html.md#ir.DiscoveryResult)
* **Returns:**
  a [`DiscoveryResult`](_autosummary/ir.html.md#ir.DiscoveryResult) (`.to_dict()` for JSON / qh). Federated
  results add `signals["per_source"]` (per-corpus `n_retrieved` /
  `top_score` / `floor` / `abstained`) and each disclosure carries
  its `source`.

### ir.expand(hit, corpus, `*`, policy=None)

Expand *hit* into a [`Passage`](_autosummary/ir.html.md#ir.Passage) of its neighborhood in *corpus*.

Fetches the hit’s sibling records through the ledger
([`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)), asks *policy* which to keep,
and stitches them in plan order with overlap-aware dedupe. The default
policy is a ±:data:`DFLT_WINDOW` sentence window; pass
[`parent_policy()`](_autosummary/ir.html.md#ir.parent_policy) for the whole artifact, or any
`NeighborhoodPolicy`.

* **Parameters:**
  * **hit** ([`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)) – the seed [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) (its identity and score pass
    through to the [`Passage`](_autosummary/ir.html.md#ir.Passage) untouched).
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus), [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore),
    or corpus name — whatever [`records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)
    accepts. Must be the corpus the hit came from.
  * **policy** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]]]) – which siblings make up the neighborhood (default: sentence
    window). A policy that selects nothing degrades the passage to the
    hit’s own text (`record_ids=()`) rather than returning nothing.
* **Raises:**
  * [**KeyError**](https://docs.python.org/3/builtins/exceptions.html#KeyError) – the corpus has no ledger entry for the hit’s artifact
        ([`ir.retrieve.NoLedgerEntry`](_autosummary/ir.retrieve.html.md#ir.retrieve.NoLedgerEntry)), or the ledger is stale —
        an entry listing records missing from the store.
  * **SeedNotFound** – the default window policy cannot find the seed among
        its artifact’s stored records (stale hit / wrong corpus).
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – the policy returned records that are not siblings of the
        hit’s artifact (operator-enforced safety), or the seed hit lacks
        `surface_index` (hand-built hit) under the default window
        policy — use [`parent_policy()`](_autosummary/ir.html.md#ir.parent_policy), which needs no seed position.
* **Return type:**
  [`Passage`](_autosummary/ir.html.md#ir.Passage)

### ir.fuse_hits(hits_by_source, `*`, rrf_k=60, weights=None, identity=None, ties='ordinal', k=None)

Merge per-source ranked hit lists into one ranking — by rank, not score.

The cross-source counterpart of the within-corpus hybrid fusion: scores
from different (corpus, mode, embedder) tuples live on incommensurable
scales (ir_07: “a different model re-scales everything”), so **raw scores
never cross the source boundary** — within each source they order and
dedup that source’s hits (one scale, sound), and across sources only ranks
interact, via weighted Reciprocal Rank Fusion: each hit contributes
`weights[source] / (rrf_k + rank)`.

* **Parameters:**
  * **hits_by_source** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]) – `{source_name: ranked hits}`. Hits without a
    `source` are stamped with their mapping key (existing tags win,
    so one corpus bound under two keys still counts as one source).
    A `None` key is the *untagged pseudo-source*: its hits fuse as
    one rank group and stay unattributed (`source=None`). Within
    each list, duplicate artifacts — and, when `identity` is given,
    identity-duplicates — collapse to their best raw score before
    ranking, so a multi-query / multi-round pool can never
    double-count one artifact’s RRF mass.
  * **rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – the RRF rank constant (standard default 60).
  * **weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional per-source trust dial (default 1.0 each) — a
    source’s contribution scales linearly, no score comparability
    needed. Keys naming sources absent from `hits_by_source` are
    ignored (a per-round pool may legitimately lack a configured
    source); callers with a closed source set should validate keys
    upfront, as federated [`ir.discover()`](_autosummary/ir.html.md#ir.discover) does.
  * **identity** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – how cross-source duplicates merge — see `Identity`.
    Default `None`: never; each `(source, artifact_id)` stays a
    distinct result.
  * **ties** ([`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'ordinal'`, `'min'`]) – how a source’s equal raw scores rank. `"ordinal"` (default):
    1, 2, 3 in list order, which keeps sources that share no item
    interleaved one by one, but lets the input order (often time or id)
    decide who leads once `identity` merges the sources. `"min"`:
    equal scores share their best rank (1, 1, 3), so a source that
    cannot tell its items apart has no say between them, nor has the
    order in which tied artifacts are listed. Use it with an
    `identity`, when sources score the same items and one ties often
    (a word-overlap score that is 0.0 for most). Between sources that
    share few items it lets a mostly tied one fill the top `k` with
    its tied hits.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – truncate the fused ranking to this many hits.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]
* **Returns:**
  the fused hits, best-first. Each carries the fused score in `score`
  and keeps its pre-fusion magnitude as `metadata["source_score"]` (+
  `"source_rank"`), so downstream consumers (abstention gates, LLM
  judges) never lose the per-source signal. When an `identity` merge
  combined several sources’ hits, `metadata["fused_sources"]` lists
  them and the representative hit is the one with the best rank (for
  `ties="min"`, see the end of this section).
  **Single-source input passes through with raw scores** (RRF of one
  list is that list’s order — same convention as the hybrid fusion’s
  single-channel fallback), so the fused-score rescaling only happens
  when there is genuinely something to fuse. The post-fusion `score`
  is ordinal: valid for ordering and relative cuts, meaningless against
  absolute floors — apply calibrated `min_score` floors per source,
  *before* fusing (see ir_07/ir_08 and `ir.discover`’s federated form).

  Equal fused scores are ordered by best per-source rank, then the order
  of `hits_by_source`, then `artifact_id`. Under `ties="min"` a tied
  hit counts here as the last of its group (of two such, the one in the
  smaller group is better), for the representative of an `identity` merge
  too: a source that ranked the item stands for it before one that did not.

```pycon
>>> def hits(*scores):
...     return [SearchHit(i, "text", s, "") for i, s in zip("abc", scores)]
>>> sources = {"overlap": hits(0.0, 0.0, 0.0), "dense": hits(0.7, 0.8, 0.9)}
>>> same_id = lambda h: h.artifact_id
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id)]  # list order wins
['a', 'c', 'b']
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id, ties="min")]
['c', 'b', 'a']
```

### ir.grep_hits(pattern, `*`, roots=None, paths=None, glob='\*', k=10, ignore_case=True, fixed=False, filter=None, metadata_of=None, weight_of=None, score_line=None, recency_half_life_days=None, id_of=None, use_rg=None, rg_batch=500, exclude_dirs=('.git', 'node_modules', '_\_pycache_\_', '.venv'), absolute_paths=False, snippet_chars=200, source=None, now=None)

The top-`k` files under `roots` whose lines match `pattern`, as hits.

`pattern` is a Python regex (`fixed=True`: a literal). Files are those whose
root-relative posix path matches the fnmatch `glob` (`*` crosses `/`, so
`"*.md"` means every markdown file below the root); a root that is a file
stands for itself. `filter` is applied to `metadata_of(path)` *before* any file
is read (a filter without `metadata_of` sees `{"path", "filename"}`, the path
relative to its root). `id_of(root, path)` names the artifact (default: the
relative path); two files with the same id raise `ValueError` (several roots with
a common relative path: pass `id_of`). `use_rg`: `None` = prefilter with
`rg` if installed, `True` = require it (`RuntimeError` otherwise), `False` =
Python only. The score is described in the module docstring.

`paths` replaces `roots`: an explicit `{artifact_id: path}` mapping (e.g.
[`corpus_paths()`](_autosummary/ir.html.md#ir.corpus_paths)), its keys used as ids and matched against `glob`; a path
that is not a file any more is skipped. Give exactly one of `roots` and `paths`.
`score_line(line, rx)` scores each matching line (default 1, so the score is
the count); see [`markdown_heading_score()`](_autosummary/ir.html.md#ir.markdown_heading_score) and [`json_field_score()`](_autosummary/ir.html.md#ir.json_field_score).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

### ir.json_field_score(weights, `*`, default=1.0, other_lines=1.0)

A `score_line` seam for JSONL records: field weights, for title-over-body.

Each line is read as one JSON object; the line scores the sum of `weights[f]`
over the top-level fields `f` whose (string) value matches, `default` for a
matching field not in `weights`. A match only in a key, or in a non-string
value, scores 0. A line that is not a JSON object scores `other_lines`.

```pycon
>>> score = json_field_score({"title": 3.0, "body": 1.0})
>>> rx = re.compile("acme", re.I)
>>> score('{"title": "Acme", "body": "acme again"}', rx)
4.0
>>> score('{"title": "Other", "body": "about acme"}', rx)
1.0
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Pattern`](https://docs.python.org/3/library/re.html#re.Pattern)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.keep_word_index(name, `*`, keep=True)

Keep the word (lexical) index of corpus `name` on disk, up to date after each build.

Without it, the first lexical search of every process reads all the corpus’s records
and indexes them in memory: about 0.4 s per 1000 records, so minutes for a few hundred
thousand, and a search that waits 30 s for a scope never gets its answer. With it, a
lexical search asks the file ([`ir.word_index`](_autosummary/ir.word_index.html.md#module-ir.word_index)) and reads only what it returns.
Costs disk: about twice the text, and as much again while a build writes it.

What changes in the results: words are stemmed (“metrics” finds “metric”), function
words do not count, and scores are SQLite’s `bm25()`. Records written by other means
than a build are found after the next one. Searches that are restricted (`filter`,
`surfaces`, `doc_filter`), that name a `lexical` backend or its options, or that
have a score floor go on loading the records.

`keep=False` goes back to indexing in memory and deletes the file. Returns what was
`{added, changed, removed}`. The choice is stored with the corpus’s data, so
registering it again keeps it. Keeping an index there is already compares it with every
record and checks the file.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.lexical_miss(hits, `*`, required=(), candidates=None)

Miss signals for the committed `hits`; `{"miss": bool, ...}`.

`required` are terms the answer must mention. `candidates` (all retrieved
hits, a superset of `hits`) enables `zero_hits` over retrieval and
`missing_in_candidates`; without it the committed hits stand in for both.

```pycon
>>> hit = SearchHit("a", "doc", 1.0, "the acme invoice")
>>> lexical_miss([hit], required=["acme", "globex"])["missing_required"]
['globex']
>>> lexical_miss([])["miss"]
True
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.maintain(name=None, `*`, all=False, now=None, dry_run=False, progress=None)

Run due background work for one corpus (*name*) or every registered one (*all*).

With neither, defaults to all registered corpora. Returns one
[`MaintenanceResult`](_autosummary/ir.html.md#ir.MaintenanceResult) per corpus considered.

**A named corpus raises; a sweep records.** Asking for one corpus by name is a
direct request, and swallowing its error would turn a typo’d name into a
result that reads as success to any caller written before `error` existed.
A sweep is the unattended case, where the opposite is true: one corpus
failing must not leave every corpus after it stale with nothing to say so.

*progress*, when given, is called with a heartbeat line as each corpus starts
and finishes, so a long run leaves a trail in the scheduled job’s log.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult)]

### ir.maintain_corpus(name, `*`, now=None, dry_run=False, full=True)

Do the due background work for one corpus (idempotent).

Reads the corpus’s resolved policy and its `last_maintained` time, decides
whether a (synopsis-aware) reindex is due *and* permitted now, and — unless
`dry_run` — runs the incremental build and records the run.

* **Return type:**
  [`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult)

### ir.make_grep_retriever(roots, \*\*grep_defaults)

Bind roots (and defaults) to the uniform [`ir.retrieve.Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract.

The result is `retrieve(pattern, **overrides) -> list[SearchHit]` (`roots` may
be overridden per call too), the same shape as [`ir.as_retriever()`](_autosummary/ir.html.md#ir.as_retriever), so a grep
leaf can sit in a `Mapping[name, Retriever]` registry beside index-backed
corpora. Overrides are the keywords of [`grep_hits()`](_autosummary/ir.html.md#ir.grep_hits); an unknown one
(`mode=`) is a `TypeError`, not silently dropped.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]

### ir.make_keyword_formulator(`*`, rewriter=None, n=4, include_original=True, \*\*kwargs)

An LLM `Formulator` that writes **keyword** queries for BM25 / grep.

Like [`make_llm_formulator()`](_autosummary/ir.html.md#ir.make_llm_formulator) (same injectable `rewriter`, lazy `aix`,
identity fallback), but its default prompt asks for term lists (variants and
the artifacts an answer would leave behind) instead of fluent paraphrases,
which is what a lexical first stage can match. With `include_original` the
query itself is always one of the produced queries, so a bad rewrite can add
noise but never drop the literal request; pair it with
`search(variant_weight=...)` to keep the original on top.

```pycon
>>> f = make_keyword_formulator(rewriter=lambda q: ["deploy deployment", "ci.yml"])
>>> f("how do we ship")
['how do we ship', 'deploy deployment', 'ci.yml']
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.make_llm_formulator(`*`, rewriter=None, prompt='Rewrite the search query into {n} short, diverse alternative search queries that would retrieve the same target documents: fix typos, expand jargon, and add synonyms, but keep each a terse search phrase. One query per line, no numbering.\\n\\nQuery: {query}', n=3, fallback=None, \*\*prompt_function_kwargs)

An LLM-backed `Formulator` (rewrite / expand / multi-query).

`rewriter` is an injectable `query -> str | [str, ...]` callable (a test
double, or your own router); when omitted it is built lazily on `aix`
(`aix.prompt_func`), so importing this module stays offline. `n` is the
multi-query fan-out width. Any error or empty reply falls back to `fallback`
(default: `identity_formulator()`).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.make_llm_synthesizer(`*`, summarize=None, prompt='Write a concise synopsis (2-4 sentences) of the document below: what it is about and what questions it answers, so that a search over synopses can route to it. Output only the synopsis, no preamble.\\n\\nDocument:\\n{text}', model=None, synthesizer_id=None, text_key=None, text_fields=None, \*\*prompt_function_kwargs)

An LLM-backed `Synthesizer` ([`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → synopsis).

`summarize` is an injectable `text -> str` callable (a test double, or
your own summarizer); when omitted it is built lazily on `aix`
(`aix.prompt_func`) on the **first** synthesis and reused — so importing
this module, and even constructing the synthesizer, stays offline. The
artifact’s text is extracted with [`ir.strategy.text_of()`](_autosummary/ir.strategy.html.md#ir.strategy.text_of) using
`text_key` — which [`with_synopsis()`](_autosummary/ir.html.md#ir.with_synopsis) threads from the inner strategy, so
the synopsis summarizes the *same* field the strategy indexes.

`text_fields` (mutually exclusive with `text_key`) names the fields of a
mapping artifact whose text is sent to the LLM, and **only those**: without it,
a mapping with no `text` / `text_key` has *every* string field joined and
sent (see [`ir.strategy.text_of()`](_autosummary/ir.strategy.html.md#ir.strategy.text_of)) — including, for a
[`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package) record, its local `path`. `with_synopsis`
threads the inner strategy’s `synopsis_fields` (`Package` declares
`("name", "description", "readme")`), so the Package default never leaks the
path. The fields fold into the default `synthesizer_id`, so changing them
re-synthesizes. An empty text,
or any synthesis error, yields `""` (the surface is then skipped, never a
fabricated summary). After an error [`ir.build()`](_autosummary/ir.html.md#ir.build) reports the artifact
(`Corpus.incomplete`), and a later build tries it again.

The returned callable carries a `synthesizer_id` attribute (default
`"aix:{model}:{sha(prompt)[:12]}"`) that [`with_synopsis()`](_autosummary/ir.html.md#ir.with_synopsis) reads into the
corpus’s `strategy_id` for staleness — a prompt or model change re-synthesizes.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.make_search(corpus, `*`, name=None, description=None, k=8, mode='hybrid', filter=None, expose_filter=False, rerank=None, rerank_text='surface', audience=None)

Return a **corpus-bound** `search(query, k=...) -> dict` tool.

The returned function exposes only `query` (and `k`) — the corpus is fixed
— so a connector built over it surfaces exactly one corpus and nothing else.
Its `__name__` / `__doc__` are set so an MCP/agent host shows a clean tool
name and description. Use this when wiring a single-corpus connector; use
[`search()`](_autosummary/ir.html.md#ir.search) when the caller should choose the corpus.

`filter` is a metadata filter bound into the tool (e.g. one project of a
shared corpus). With `expose_filter=True` the tool also takes a per-call
`filter`, ANDed with the bound one.

`audience` is bound into the tool too, and is not one of its parameters: each call is
refused while the corpus is not open to it, in words that name the tool and not the corpus.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.make_thin_description_predicate(`*`, min_chars=40, field='description')

A `Predicate` true when the artifact’s `field` is empty or thin.

Reads `artifact.raw[field]` (a [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package) record’s
`description`); a raw that is not a mapping is a thin source when its text
is shorter than `min_chars`. Whitespace is ignored. The returned callable
carries a `when_id` stamp so the threshold folds into `strategy_id`.

```pycon
>>> thin = make_thin_description_predicate(min_chars=10)
>>> thin(Artifact(id="a", raw={"name": "a", "description": ""}))
True
>>> thin(Artifact(id="b", raw={"name": "b", "description": "Tools to parse dates"}))
False
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ir.markdown_heading_score(heading=3.0, `*`, body=1.0)

A `score_line` seam: a match on a markdown heading line counts `heading`.

Any other matching line counts `body`, so a document whose title names the
pattern outranks one that only mentions it in passing.

```pycon
>>> score = markdown_heading_score(3.0)
>>> rx = re.compile("acme", re.I)
>>> score("# Acme invoices", rx), score("paid acme today", rx)
(3.0, 1.0)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Pattern`](https://docs.python.org/3/library/re.html#re.Pattern)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.open_corpus(name, `*`, embedder=None, query_normalize=None)

Reopen a previously built corpus by name.

The embedding model is **lazily** resolved (see `_LazyEmbedder`): the
returned corpus knows its `embedder_id` from stored config immediately, but
only loads the model when a dense/hybrid query actually embeds. So `ir ls`,
`ir info`, and lexical-only search open a corpus without the model-load
cost. Pass `embedder=` to override the stored spec.

Without an override the corpus is **pinned to the embedder it was built
with** (its stored `embedder_id`), not re-resolved from the spec: a spec
like `"default"` means different models on machines with and without
`sentence-transformers`, which would make the query vectors incompatible
with the index.

The query normalizer the corpus was built with (see [`Corpus`](_autosummary/ir.html.md#ir.Corpus)) is
reopened from its stored `"module:attr"` reference; pass
`query_normalize=` (a callable or a reference) to override it.

* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

### ir.package_body_loader(`*`, parts=('description', 'dependencies', 'readme'), max_chars=20000)

A `BodyLoader` for a package hit: description, dependencies and README.

A graded relevance judge needs more than the README to tell “mentions the
topic” from “is about it”: the one-line description and the dependency list
are often the strongest evidence. The package directory is the hit’s pointer;
the description and dependencies come from `pyproject.toml` (falling back to
`setup.cfg` / `package.json`, the same reading the `packages` corpus
indexes), the README from the usual file names. `parts` picks and orders
the sections (a subset of `PACKAGE_BODY_PARTS`); `max_chars` bounds
the README. A missing target or an empty package yields `None`; like the
default loader it never raises on a stale pointer. Pass it as
`disclose(..., loader=package_body_loader())` or by name,
`loader="package"`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]

### ir.parent_policy()

The whole artifact (small-to-big): every stored surface, plan order.

The mid-granularity analogue of `disclose(level="body")` — but assembled
from the *indexed* segments rather than dereferencing the pointer, so it
works for corpora whose artifacts have no on-disk body.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]]

### ir.policy_for(name)

The effective [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.

Resolves the registered entry’s `maintenance` over its kind’s smart default
over the global default (see [`ir.policy.resolve_policy()`](_autosummary/ir.policy.html.md#ir.policy.resolve_policy)). An unregistered
name resolves to the global default policy.

### ir.recency_weight(half_life_days, `*`, now=None)

A composable `weight_of` seam: a file’s weight halves per `half_life_days` of age.

`now` pins the clock (default: the time of each call). Multiply it into your own
`weight_of` to combine it with other weights; it is what
`recency_half_life_days` uses.

```pycon
>>> import os, tempfile, time
>>> from pathlib import Path
>>> with tempfile.TemporaryDirectory() as d:
...     f = Path(d, "a.md"); _ = f.write_text("x")
...     os.utime(f, (0, 0))
...     recency_weight(10, now=10 * _SECONDS_PER_DAY)(f)
0.5
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.records_for_artifact(store_or_corpus, artifact_id, `*`, surface_kind=None)

All stored records of *artifact_id*, ordered by `surface_index`.

The sibling-addressing primitive beneath retrieval-time context expansion:
a [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) names its artifact (and, via
`surface_index`, which surface of it matched);
this returns every surface of that artifact, in plan order, so an expansion
policy can stitch neighbors / parents around the hit.

Resolution is **ledger-backed only**: the artifact’s ledger entry lists its
`record_ids`. Record ids are never re-derived from a per-kind index like
`metadata["chunk_index"]` — on multi-kind strategies that index differs
from the plan-global `surface_index` baked into the id (see
[`ir.base.Record.make_id()`](_autosummary/ir.base.html.md#ir.base.Record.make_id)), so derivation would fetch wrong or missing
siblings.

* **Parameters:**
  * **store_or_corpus** – a [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore), anything carrying
    one as `.store` (e.g. a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)), or a corpus
    *name* — resolved straight to its local store: sibling lookup
    never embeds, so unlike [`ir.open_corpus()`](_autosummary/ir.html.md#ir.open_corpus) no embedder is
    loaded.
  * **artifact_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the artifact whose surfaces to fetch.
  * **surface_kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict to one surface kind (e.g. `"readme_chunk"`);
    a known artifact with no surfaces of that kind yields `[]`.
* **Raises:**
  * [**NoLedgerEntry**](_autosummary/ir.retrieve.html.md#ir.retrieve.NoLedgerEntry) – the ledger has no entry for *artifact_id* (an unknown
        artifact, or a corpus built without [`ir.index.build()`](_autosummary/ir.index.html.md#ir.index.build)’s
        ledger bookkeeping), or a build has not written any of its records
        yet. A `KeyError` subclass. While a build is writing them, or after it
        was stopped, those written so far are returned.
  * [**KeyError**](https://docs.python.org/3/builtins/exceptions.html#KeyError) – an entry exists but lists a record missing from the store
        (a stale ledger: interrupted build or out-of-band
        `delete_record`) — data corruption, named in the message.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]

### ir.register(name, kind, `*`, embedder='default', strategy=None, maintenance=None, storage=None, search_defaults=None, visibility=None, \*\*params)

Register (or overwrite) a named corpus definition.

Beyond the v1 `kind` / `embedder` / `params`, an entry may now carry
(all optional, with smart per-kind defaults applied at resolution time — see
[`ir.policy`](_autosummary/ir.policy.html.md#module-ir.policy)):

- `strategy` — an [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) (or a
  `{"name", "params"}` spec) persisted so the corpus’s *segmentation* is
  stable across rebuilds. `None` keeps the preset’s default strategy.
- `maintenance` — the background-work policy dict (`reindex` / `synopsis`;
  validated here, see [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)).
- `storage` — the persistence backend (default `{"backend": "local"}`).
- `search_defaults` — this user’s preferred `search` keywords for the corpus
  (`fusion`, `surface_weights`), used when a caller passes none; unknown keys
  are rejected here (see [`ir.search_defaults`](_autosummary/ir.search_defaults.html.md#module-ir.search_defaults)).
- `visibility` — the widest audience the corpus is for (`owner`, `relay` or
  `public`; see [`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)). Registering a corpus again without it keeps
  the label if what is read stays the same (`kind`, `params`, `strategy`, `storage`); a labelled corpus
  that is redefined becomes its owner’s until it is labelled again. A corpus that has an index already is opened
  by `set_visibility()` only: build, then label.

Entries written by older `ir` (none of these keys) keep working unchanged.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.reports_coverage(name='reports', `*`, projects_root=None, indexed_ids=None, exclude_dirs=frozenset({'.git', '.hg', '.ipynb_checkpoints', '.obsidian', '.svn', '.tox', '.venv', '_\_pycache_\_', 'build', 'dist', 'node_modules', 'site-packages', 'venv'}), extra_roots=None)

Diff the reports docs tree on disk against the built `name` corpus.

Walks every `*/*/docs` and `*/*/misc/docs` folder recursively (raw, no
filtering), classifies each `*.md` with the shared inclusion SSOT, and
reports how many *includable* reports are indexed vs. silently missing. A
`coverage_ratio` below 1.0 means on-disk reports are absent from the index —
rebuild with `ir build <name>`.

`indexed_ids` (the built corpus’s artifact ids) is read from the registered
`name` corpus by default; pass it explicitly (with `projects_root`) to
diff an arbitrary tree against an arbitrary index without opening a corpus.
`extra_roots` (default: those of the registered `name` corpus) are walked
too.

* **Return type:**
  [`CoverageReport`](_autosummary/ir.coverage.html.md#ir.coverage.CoverageReport)

### ir.resolve_policy(entry)

The effective policy for a registry `entry`: entry over kind over global.

A v1 entry (no `maintenance` key) resolves to its kind’s smart default, so
existing corpora gain a sensible policy without a migration.

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### ir.resolve_reranker(spec)

The reranker `spec` names, or `None` when there is none to apply.

`spec` is `None` (no rerank), any `ef.Reranker` callable (returned as is), or the
string `"cross-encoder"` / `"cross-encoder:<model>"` – ef’s sentence-transformers
cross-encoder, built lazily and cached per model name (loading one is the expensive
part). If its optional dependency is absent this warns once and returns `None`, so
the caller degrades to first-stage ranking; resolve *before* deriving a calibration key
so the degraded run uses the plain key.

```pycon
>>> resolve_reranker(len) is len
True
>>> resolve_reranker("nope")
Traceback (most recent call last):
    ...
ValueError: unknown rerank spec 'nope'; expected a callable, 'cross-encoder' or 'cross-encoder:<model>'.
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.retriever_for(name, \*\*search_defaults)

A [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.

Opens the corpus (it must have been built) and wraps it with
[`ir.as_retriever()`](_autosummary/ir.html.md#ir.as_retriever); `search_defaults` (e.g. `mode="hybrid"`) bind to
every call.

### ir.retrievers(\*\*search_defaults)

A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).

The query-time projection of the build-recipe registry: each value is a
ready-to-call [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever). This is the source-registry
facade an orchestration layer (`raglab`) consumes — it never opens a corpus
until the key is accessed, and always reflects the current `registered()`
set. `search_defaults` apply to every source.

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.reverse_dependency_policy(`*`, seeds, edge_type='REF', fan_in_weight=0.0, proximity_weight=0.0)

A [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy) that walks dependency edges backwards from *seeds*.

*seeds* are library ids the **caller** deems relevant to the query (ir never
chooses them: picking the domain libraries for a goal is the planner’s job, in
the agent layer). They are a set: their order never changes the result, and
spelling variants of one library (`"scikit-learn"`, `"Scikit_Learn"`) are one
seed, matched to the corpus artifact they name (see
[`resolve()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.resolve)). A `(source, artifact_id)` pair names an
artifact of a corpus: when *source* is this corpus it matches loosely, like a
string seed, and is committed; any other pair matches edge targets exactly and
only routes. A single pair is still a collection of seeds, so wrap it:
`seeds=[("other", "Meshed")]`. A dependent’s `metadata["seed"]` is the
normalized key of the seed it was reached from (the corpus artifact id, the
normalized library name, or the foreign pair as a tuple). The walk
commits each seed that is an artifact of the corpus, then its dependents (the
artifacts whose `edge_type` edges point at it), then theirs, up to
[`traverse()`](_autosummary/ir.html.md#ir.traverse)’s `max_depth`. A seed outside the corpus (a third-party
library) routes without being a result. So a package that depends on a domain
library but never says so in prose is still found. A dependent reachable from
several seeds is credited to the one on its best-scoring path (on a tie, the
alphabetically first).

Each result scores its best surface’s cosine to the query, plus
`fan_in_weight` times its normalized fan-in (its share of the most
depended-on target, a centrality prior), plus `proximity_weight / (1 +
hops)` (closer to a seed scores higher). Both weights default to `0`, so
the score is plain cosine. Hits carry `metadata["walk_depth"]`,
`metadata["fan_in"]` and, for dependents, `metadata["seed"]`.

The store passed to [`traverse()`](_autosummary/ir.html.md#ir.traverse) is a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) built
with an edge extractor (e.g. [`ir.default_edge_extractor()`](_autosummary/ir.html.md#ir.default_edge_extractor), whose
`REF` edges run from a package to its dependencies). Fuse the walk’s hits
with flat search through [`ir.fuse_hits()`](_autosummary/ir.html.md#ir.fuse_hits).

```pycon
>>> policy = reverse_dependency_policy(seeds=["networkx"])
>>> hits = traverse(query, corpus, policy=policy)
```

* **Return type:**
  [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy)

### ir.search(corpus, query, `*`, audience=None, \*\*kwargs)

Search a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) (or a corpus *name*, reopened lazily).

Thin facade over [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search); `**kwargs` are forwarded to
it — the useful ones are `k` (how many hits), `mode` (`"dense"` /
`"lexical"` / `"hybrid"`), `filter` (a `vd` Mongo-style metadata
filter), `surfaces` (restrict to surface kinds), and `per_artifact`
(collapse to the best surface per artifact). See [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)
for the full signature and defaults.

`audience` (`"relay"`, `"public"`) says who will see the hits: a corpus not open
to them is refused, with [`ir.visibility.NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen).

### ir.search_tool(query, `*`, corpus, k=8, mode='hybrid', filter=None, rerank=None, rerank_text='surface', audience=None)

Search a named `ir` corpus and return a JSON-serializable result dict.

Thin agent-callable wrapper over [`ir.discover()`](_autosummary/ir.html.md#ir.discover) — returns its
`.to_dict()` (committed results, scores, disclosures), fit to hand straight
back from an MCP tool or HTTP endpoint. The *corpus* is a parameter, so this
single function serves any corpus.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the natural-language query.
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – a registered corpus **name** (str), a list of names (federated
    search), or a built [`ir.Corpus`](_autosummary/ir.html.md#ir.Corpus).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – maximum number of results. Fewer come back when the others score much less
    than the best one. Where scores come from ranks (`"hybrid"` mode,
    and several corpora in any mode), that leaves about seven of each corpus
    however well the rest match.
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"dense"` | `"lexical"` | `"hybrid"`.
  * **filter** ([`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional `vd` Mongo-style metadata filter (hard pre-filter).
  * **rerank** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – optional second-stage reranker (e.g. `"cross-encoder"`); off by
    default. `rerank_text` picks the text it reads.
  * **audience** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – who will see the result, `"relay"` or `"public"`: a corpus not open
    to them is refused ([`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)). The caller of a tool can leave it
    out: to hold a connector to one audience, bind it with [`make_search()`](_autosummary/ir.html.md#ir.make_search).
* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.select(hits, `*`, strategy='conservative', max_k=3, rel=0.9, gap_ratio=0.5, min_score=None, required_terms=())

Commit to a subset of ranked `hits` — the selection stage.

* **Parameters:**
  * **hits** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]) – ranked [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)s (best first), as returned by
    [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).
  * **strategy** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]]) – `"conservative"` (the default distractor-robust commit),
    one of `"top_k"` / `"abs_threshold"` / `"rel_threshold"` /
    `"score_gap"`, or any `Selector` callable (`hits ->
    subset`) — e.g. one built by `make_llm_selector()`.
  * **max_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – never commit to more than this many (caps distractor exposure).
  * **rel** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – relative-to-top keep threshold for `"conservative"` / the ratio
    for `"rel_threshold"`.
  * **gap_ratio** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – score-gap elbow ratio — used by the `"score_gap"` strategy
    only (`"conservative"` deliberately uses `rel` alone, not an
    elbow; see this module’s docstring).
  * **min_score** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional absolute floor; with `"conservative"` the selector
    abstains when even the top hit falls below it (also usable as the
    `"abs_threshold"` floor).
  * **required_terms** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – terms the answer must mention; when given, the committed
    hits are checked for them and `signals["lexical_miss"]` (see
    [`ir.miss`](_autosummary/ir.miss.html.md#module-ir.miss)) is added, which turns `Selection.sufficient` False if
    one is absent. A signal only: the selection itself is unchanged.
* **Return type:**
  [`Selection`](_autosummary/ir.html.md#ir.Selection)
* **Returns:**
  a [`Selection`](_autosummary/ir.html.md#ir.Selection). `abstained` is True iff `selected` is empty.

### ir.sentence_window_policy(k=1)

±\*k\* same-kind neighbors around the seed (NEXT/PREV expansion).

The window runs over the artifact’s surfaces of the **seed’s kind only**,
in plan order — a `readme_chunk` window never swallows the
`description` surface. `k=0` selects just the seed’s own record.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]]

### ir.tag_source(hits, source)

Stamp *source* on every hit that doesn’t already carry one.

Existing tags win: a hit already attributed to a corpus keeps that
attribution (so re-tagging under a different registry key cannot
double-count one corpus as two sources). A `None` source is the
untagged pseudo-source — hits pass through unattributed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

### ir.traverse(query, store, `*`, policy, max_depth=2, node_budget=64, k=10)

Walk *store* from *query* under *policy*, returning the top-*k* hits.

The loop — *score the frontier → select → commit → expand* — is the
operator’s; the **safety primitives are non-negotiable and enforced here**:
a node id is committed at most once (the visited-set), expansion stops at
`max_depth`, and no more than `node_budget` nodes are ever committed.
A policy whose `expand` cycles forever and whose `stop` never fires
still terminates.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the user intent.
  * **store** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – passed to *policy* verbatim — a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) for
    [`collapsed_tree_policy()`](_autosummary/ir.html.md#ir.collapsed_tree_policy), a [`CorpusGraph`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph) for
    an artifact-link policy. The operator never inspects it.
  * **policy** ([`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy)) – the [`WalkPolicy`](_autosummary/ir.html.md#ir.WalkPolicy) (e.g. [`collapsed_tree_policy()`](_autosummary/ir.html.md#ir.collapsed_tree_policy)).
  * **max_depth** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – maximum expansion depth from a seed (safety).
  * **node_budget** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – maximum nodes committed (safety).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – number of hits to return.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]
* **Returns:**
  the committed hits, best-first, top-*k* — each a
  [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) with `metadata["walk_depth"]` / `["seed"]`.

### ir.with_synopsis(strategy, `*`, synthesize=None, synthesizer_id=None, synopsis_kind='synopsis', when='always', when_id=None)

Wrap *strategy* to add one LLM-derived `synopsis` surface per artifact.

* **Parameters:**
  * **strategy** ([`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)) – the inner [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) (`Chunked`,
    `Package`, …). Its surfaces are kept; the synopsis is prepended.
  * **synthesize** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – an injectable `Artifact -> str` (test double / custom
    summarizer). Omitted → [`make_llm_synthesizer()`](_autosummary/ir.html.md#ir.make_llm_synthesizer) (lazy `aix`).
  * **synthesizer_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – explicit identity stamp for staleness (recommended when
    injecting an unnamed callable / lambda). Omitted → the synthesizer’s
    own `synthesizer_id` / `__qualname__`.
  * **synopsis_kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the surface kind (default `"synopsis"`, a summary kind).
  * **when** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]]) – `"always"` (default: every artifact) or a predicate
    `Artifact -> bool`; the synthesizer is called, and a synopsis
    surface added, only where it returns true (e.g.
    `thin_description_predicate`). A predicate that raises
    propagates.
  * **when_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – explicit identity stamp for an unnamed predicate (staleness);
    omitted → the predicate’s `when_id` / `__qualname__`.
* **Return type:**
  [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)
* **Returns:**
  an [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) usable anywhere a strategy is —
  `ir.CorpusSource.from_mapping(docs, name=..., strategy=with_synopsis(...))`.

```pycon
>>> strat = with_synopsis(Chunked(), synthesize=lambda a: "a summary")
```

### Modules

| [`audit`](_autosummary/ir.audit.html.md#module-ir.audit)                     | What each corpus holds: which folders, and what should not be in it.                                                         |
|--------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| [`base`](_autosummary/ir.base.html.md#module-ir.base)                       | Core data model for `ir`.                                                                                                    |
| [`cli`](_autosummary/ir.cli.html.md#module-ir.cli)                         | Command-line surface for `ir` (dispatched by cw).                                                                            |
| [`config`](_autosummary/ir.config.html.md#module-ir.config)                   | Filesystem locations and process-wide defaults for `ir`.                                                                     |
| [`coverage`](_autosummary/ir.coverage.html.md#module-ir.coverage)               | Corpus-coverage diagnostic — what's on disk vs. what's actually indexed.                                                     |
| [`documents`](_autosummary/ir.documents.html.md#module-ir.documents)             | A folder of PDF and Office documents as a mapping of `relative path -> text`.                                                |
| [`embed`](_autosummary/ir.embed.html.md#module-ir.embed)                     | Embedder resolution for `ir` — a decent local default, a light fallback.                                                     |
| [`eval`](_autosummary/ir.eval.html.md#module-ir.eval)                       | Capability-discovery evaluation — measuring how well a corpus is *found*.                                                    |
| [`eval_gen`](_autosummary/ir.eval_gen.html.md#module-ir.eval_gen)               | LLM-backed generation of evaluation cases for [`ir.eval`](_autosummary/ir.eval.html.md#module-ir.eval).       |
| [`find`](_autosummary/ir.find.html.md#module-ir.find)                       | `find`: scoped, federated search for people and assistants, with a query log.                                                |
| [`formulate`](_autosummary/ir.formulate.html.md#module-ir.formulate)             | Query formulation — the Formulator seam (ir_09 §3).                                                                          |
| [`front_matter`](_autosummary/ir.front_matter.html.md#module-ir.front_matter)       | The fields at the head of a Markdown file, read without a YAML parser.                                                       |
| [`graph`](_autosummary/ir.graph.html.md#module-ir.graph)                     | The semantic link graph — typed edges between artifacts (report 12).                                                         |
| [`grep`](_autosummary/ir.grep.html.md#module-ir.grep)                       | The grep Retriever leaf: an index-free first stage over a corpus's raw files.                                                |
| [`improve`](_autosummary/ir.improve.html.md#module-ir.improve)                 | `improve`: turn the query log's misses into fixes, measured before and after.                                                |
| [`index`](_autosummary/ir.index.html.md#module-ir.index)                     | The indexing pipeline and incremental maintenance.                                                                           |
| [`issues`](_autosummary/ir.issues.html.md#module-ir.issues)                   | GitHub issues as records of a corpus, with the relations GitHub itself keeps between them.                                   |
| [`lexical_fts5`](_autosummary/ir.lexical_fts5.html.md#module-ir.lexical_fts5)       | A persisted, incremental lexical backend on SQLite FTS5 (`search(lexical="fts5")`).                                          |
| [`links`](_autosummary/ir.links.html.md#module-ir.links)                     | Typed links between indexed things, read from what they already say (issue #241).                                            |
| [`links_page`](_autosummary/ir.links_page.html.md#module-ir.links_page)           | One web page to look around the links between indexed things (issue #241).                                                   |
| [`maintenance`](_autosummary/ir.maintenance.html.md#module-ir.maintenance)         | Idempotent background-work runner — `ir maintain` (issue #58).                                                               |
| [`miss`](_autosummary/ir.miss.html.md#module-ir.miss)                       | Lexical miss signals: did a keyword search actually find what was asked for?                                                 |
| [`policy`](_autosummary/ir.policy.html.md#module-ir.policy)                   | Per-corpus policy — how a corpus is segmented/stored and what background work it gets.                                       |
| [`querylog`](_autosummary/ir.querylog.html.md#module-ir.querylog)               | The query log: one record per search, the explicit feedback on it, and the miss report.                                      |
| [`registry`](_autosummary/ir.registry.html.md#module-ir.registry)               | Named-corpus registry — persistent, reusable corpus definitions.                                                             |
| [`related`](_autosummary/ir.related.html.md#module-ir.related)                 | What is related to what a search finds: the search picks the start, the links go on (issue #241).                            |
| [`requirements`](_autosummary/ir.requirements.html.md#module-ir.requirements)       | Dependency check for `ir`: name what is missing and how to install it.                                                       |
| [`rerank`](_autosummary/ir.rerank.html.md#module-ir.rerank)                   | The precision stage: a cross-encoder rerank over the first-stage candidates.                                                 |
| [`retrieve`](_autosummary/ir.retrieve.html.md#module-ir.retrieve)               | Retrieval — hard metadata filtering + dense / lexical / hybrid ranking.                                                      |
| [`schedule`](_autosummary/ir.schedule.html.md#module-ir.schedule)               | Install and operate the OS job that runs `ir maintain` — `ir schedule` (issue #75).                                          |
| [`scopes`](_autosummary/ir.scopes.html.md#module-ir.scopes)                   | Named search scopes: the words a person or an assistant uses instead of corpus names.                                        |
| [`search_defaults`](_autosummary/ir.search_defaults.html.md#module-ir.search_defaults) | Per-corpus search defaults: what `search` / `discover` use when the caller says nothing.                                     |
| [`secret_scan`](_autosummary/ir.secret_scan.html.md#module-ir.secret_scan)         | Find and redact credential-shaped strings in text that is about to be indexed.                                               |
| [`sources`](_autosummary/ir.sources.html.md#module-ir.sources)                 | Defining a corpus source — an abstract strategy plus parameters.                                                             |
| [`store`](_autosummary/ir.store.html.md#module-ir.store)                     | Persistence for `ir` — the repository layer over `dol` key-value views.                                                      |
| [`strategy`](_autosummary/ir.strategy.html.md#module-ir.strategy)               | Indexing strategies — the "what do we index?" seam.                                                                          |
| [`synonyms`](_autosummary/ir.synonyms.html.md#module-ir.synonyms)               | The synonym ledger: corpus vocabulary an agent learns, for keyword and regex search.                                         |
| [`synonyms_eval`](_autosummary/ir.synonyms_eval.html.md#module-ir.synonyms_eval)     | Replay the synonym ledger through `ir.eval`: keep the entries that earn their place.                                         |
| [`synopsis`](_autosummary/ir.synopsis.html.md#module-ir.synopsis)               | Synopsis surfaces — LLM-derived summaries as an indexed surface (report 12).                                                 |
| [`text_files`](_autosummary/ir.text_files.html.md#module-ir.text_files)           | A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.                                |
| [`tiers`](_autosummary/ir.tiers.html.md#module-ir.tiers)                     | Ordered tiers in front of the fused ranking of [`ir.find.find()`](_autosummary/ir.find.html.md#ir.find.find). |
| [`tools`](_autosummary/ir.tools.html.md#module-ir.tools)                     | Agent-callable tool surface over `ir` — plain functions returning JSON-ready dicts, deliberately MCP/HTTP-agnostic.          |
| [`visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)           | Who may see a corpus, and which corpora an audience may search (issue #215).                                                 |
| [`word_index`](_autosummary/ir.word_index.html.md#module-ir.word_index)           | A corpus's word index, kept on disk: a lexical search that loads no other record.                                            |


# _autosummary/ir.audit.html.md

# ir.audit

What each corpus holds: which folders, and what should not be in it.

A search can put anything indexed in front of an assistant, which may pass it on.
[`audit_corpus()`](_autosummary/ir.audit.html.md#ir.audit.audit_corpus) lets the owner see the reach of a corpus: artifacts per folder,
artifacts under a folder the exclude file names (indexed before it was listed), and
artifacts whose indexed text holds something shaped like a secret. The build redacts
the known formats with the same patterns, so finding none of those says little: a second,
broader detector ([`suspect_kinds()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.suspect_kinds)) lists what a person should look at.

### Module Attributes

| [`DFLT_DEPTH`](_autosummary/ir.audit.html.md#ir.audit.DFLT_DEPTH)         | `<letter>/<repo>` under the projects folder.                        |
|---------------------------------------------------------------------|---------------------------------------------------------------------|
| [`MAX_SHOWN_SUSPECTS`](_autosummary/ir.audit.html.md#ir.audit.MAX_SHOWN_SUSPECTS) | Suspects printed per corpus; `AuditReport.suspects` holds them all. |
| [`NO_PATH`](_autosummary/ir.audit.html.md#ir.audit.NO_PATH)            | Label of artifacts that record no local file.                       |

### Functions

| [`audit_corpus`](_autosummary/ir.audit.html.md#ir.audit.audit_corpus)(name, \*[, depth, ...])   | Audit the built corpus `name`.   |
|-----------------------------------------------------------------------------------------|----------------------------------|

### Classes

| [`AuditReport`](_autosummary/ir.audit.html.md#ir.audit.AuditReport)(name[, built, artifacts, ...])   | One corpus: artifact counts by folder, and the artifacts to look at.   |
|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* ir.audit.AuditReport(name, built=True, artifacts=0, folders=dict(), excluded=list(), secrets=dict(), suspects=dict(), ids=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One corpus: artifact counts by folder, and the artifacts to look at.

`excluded`, `secrets` and `suspects` name an artifact by a label fit to print:
its id, with what looks like a secret masked, and a hash when two labels are the
same. `ids` gives the id behind each label. It may hold a secret, so neither
`str` nor `repr` shows it; `dataclasses.asdict` does.

### ir.audit.DFLT_DEPTH *= 2*

`<letter>/<repo>` under the projects folder.

* **Type:**
  Folder levels shown

### ir.audit.MAX_SHOWN_SUSPECTS *= 20*

Suspects printed per corpus; `AuditReport.suspects` holds them all.

### ir.audit.NO_PATH *= '(no local path)'*

Label of artifacts that record no local file.

### ir.audit.audit_corpus(name, \*, depth=2, projects_root=None, patterns=None, open_corpus=<function open_built_corpus>, scan=<function secret_kinds>, suspect=<function suspect_kinds>)

Audit the built corpus `name`. Reads every record; writes nothing.

`scan` names the secrets of known formats; `suspect` the broader finds for a
person to look at (`None` skips them). `suspect` is not given the paths and
links of a record’s metadata, whose slugs and ids look random. In the ids and folders
of the report (`scan` is given each of those too), what a rule takes for a secret
is masked; `AuditReport.ids` leads from a masked id back to the real one.

* **Return type:**
  [`AuditReport`](_autosummary/ir.audit.html.md#ir.audit.AuditReport)


# _autosummary/ir.base.html.md

# ir.base

Core data model for `ir`.

Retrieval in `ir` flows through four small, explicit types:

- [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) — a logical item in a corpus (a file, a skill, a package).
  Opaque `raw` payload plus `metadata`.
- [`Surface`](_autosummary/ir.base.html.md#ir.base.Surface) — one *embeddable unit* derived from an artifact. A single
  artifact may yield several heterogeneous surfaces (a short description, an
  AI-authored synopsis, a list of problem classes, body chunks). The
  artifact→surfaces decomposition is the job of an
  [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy).
- [`IndexPlan`](_autosummary/ir.base.html.md#ir.base.IndexPlan) — a strategy’s output for one artifact: the
  `filter_fields` (hard-filterable metadata, *not* embedded) and the list of
  surfaces (embedded).
- [`Record`](_autosummary/ir.base.html.md#ir.base.Record) — a stored, embedded surface (one row in the index; maps
  directly to a `vd` `Document`).
- [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) — a scored record returned by retrieval, with a helper to
  collapse multiple surface-hits of the same artifact.

The split between **filter_fields** (metadata you filter on) and **surfaces**
(text you embed) is deliberate and central: good retrieval is hard metadata
filtering *and* semantic ranking, not only embeddings.

### Module Attributes

| [`FilterFields`](_autosummary/ir.base.html.md#ir.base.FilterFields)   | Non-embedded, hard-filterable metadata for an artifact (name, owner, tags).                                       |
|-----------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`POINTER_KEYS`](_autosummary/ir.base.html.md#ir.base.POINTER_KEYS)   | Metadata keys checked, in order, for a disclosure *pointer* — the file/dir whose contents are an artifact's body. |

### Functions

| [`best_per_artifact`](_autosummary/ir.base.html.md#ir.base.best_per_artifact)(hits)   | Collapse hits to the highest-scoring surface per artifact.                  |
|----------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`ledger_key`](_autosummary/ir.base.html.md#ir.base.ledger_key)(artifact_id)   | The ledger key under which an artifact's entry is filed.                    |
| [`storage_key`](_autosummary/ir.base.html.md#ir.base.storage_key)(\*parts)      | Stable, filesystem-safe id from arbitrary string parts (truncated SHA-256). |
| [`tag_source`](_autosummary/ir.base.html.md#ir.base.tag_source)(hits, source)  | Stamp *source* on every hit that doesn't already carry one.                 |

### Classes

| [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)(id, raw[, metadata])                     | A logical corpus item before decomposition into surfaces.                                                                    |
|----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| [`IndexPlan`](_autosummary/ir.base.html.md#ir.base.IndexPlan)([filter_fields, surfaces, incomplete])  | An [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)'s output for one artifact. |
| [`Record`](_autosummary/ir.base.html.md#ir.base.Record)(id, artifact_id, surface_kind, ...[, ...]) | A stored, embedded surface — one row of the index.                                                                           |
| [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)(artifact_id, surface_kind, score, text) | A scored record returned by retrieval (higher score = closer).                                                               |
| [`Surface`](_autosummary/ir.base.html.md#ir.base.Surface)(artifact_id, kind, text[, ...])           | One embeddable unit derived from an artifact.                                                                                |

### *class* ir.base.Artifact(id, raw, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A logical corpus item before decomposition into surfaces.

### ir.base.FilterFields

Non-embedded, hard-filterable metadata for an artifact (name, owner, tags).

alias of [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* ir.base.IndexPlan(filter_fields=dict(), surfaces=list(), incomplete='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)’s output for one artifact.

`incomplete` says why a surface is missing that a later try may give (an LLM that did
not answer): what there is gets indexed, and a later build asks for the plan again.

### ir.base.POINTER_KEYS *= ('skill_path', 'path')*

Metadata keys checked, in order, for a disclosure *pointer* — the file/dir
whose contents are an artifact’s body. A [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) is a
*pointer + snippet* (ir_09 §5): `text` is the snippet, the pointer is the
key a resource store dereferences to the full payload. Skills stamp
`skill_path`; packages / reports / files stamp `path` (see
[`ir.sources`](_autosummary/ir.sources.html.md#module-ir.sources)). [`ir.select`](_autosummary/ir.html.md#ir.select) re-exports this for disclosure.

### *class* ir.base.Record(id, artifact_id, surface_kind, surface_index, text, vector, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A stored, embedded surface — one row of the index.

#### *static* make_id(artifact_id, surface_kind, surface_index)

Deterministic storage id for a surface of an artifact.

`surface_index` is the surface’s **plan-global** position — its
enumeration index across *all* surfaces of the artifact’s
[`IndexPlan`](_autosummary/ir.base.html.md#ir.base.IndexPlan), regardless of kind — as assigned by
[`ir.index.build()`](_autosummary/ir.index.html.md#ir.index.build). On multi-kind strategies it therefore differs
from per-kind counters like `metadata["chunk_index"]` (e.g.
[`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package): the `description` surface takes
position 0, shifting `readme_chunk` *j* to `surface_index` `j+1`
— and the offset is plan-dependent, since empty surfaces are dropped).

Ids of already-built corpora are a stability contract: never re-derive
a sibling’s id from a per-kind index — address siblings through the
ledger via [`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* ir.base.SearchHit(artifact_id, surface_kind, score, text, metadata=dict(), source=None, surface_index=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A scored record returned by retrieval (higher score = closer).

Maps onto ir_09’s `Result`: `text` is the snippet, `score` the rank
score, `metadata` the meta, and [`pointer`](_autosummary/ir.base.html.md#ir.base.SearchHit.pointer) the key into a resource
store (ir_09 §5). [`to_dict()`](_autosummary/ir.base.html.md#ir.base.SearchHit.to_dict) is the serialization-clean form for a
cross-process / subagent boundary (no numpy scalars leak).

`source` is the corpus/source name the hit came from (`None` when
unattributed — e.g. an ad-hoc corpus without a name). It is a first-class
field, not a metadata key, because `metadata` is the strategy-owned
hard-filter namespace and provenance is structural: artifact identity is
only unique *within* a source, so any cross-source operation keys on
`(source, artifact_id)` (see [`best_per_artifact()`](_autosummary/ir.base.html.md#ir.base.best_per_artifact)).

`surface_index` is the stored `Record.surface_index` of the hit’s
surface — its plan-global position among the artifact’s surfaces — so a
hit can name *which* surface of its artifact it is (the prerequisite for
sibling addressing and context expansion). `None` when unknown (e.g. a
hand-built hit). It is **not** the per-kind `metadata["chunk_index"]`;
see [`Record.make_id()`](_autosummary/ir.base.html.md#ir.base.Record.make_id) for why the two differ on multi-kind
strategies.

#### *property* pointer *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)*

The disclosure pointer on this hit, if any (see [`POINTER_KEYS`](_autosummary/ir.base.html.md#ir.base.POINTER_KEYS)).

#### to_dict()

JSON-serializable form (`score` cast to a Python `float`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.base.Surface(artifact_id, kind, text, granularity='document', metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One embeddable unit derived from an artifact.

`kind` names the surface type (e.g. `"description"`, `"synopsis"`,
`"problem_class"`, `"chunk"`) so a query can match the *right part* of
an artifact. `granularity` is a coarse hint (`"document"` / `"chunk"`
/ `"field"`). `metadata` is surface-local (e.g. chunk offsets).

### ir.base.best_per_artifact(hits)

Collapse hits to the highest-scoring surface per artifact.

Returns the surviving hits sorted by score (descending). Identity is
`(source, artifact_id)`: the same id in two different sources names two
different artifacts (the skills-corpus “dol” is not the packages-corpus
“dol”), so cross-source input never collapses them. Single-source input
(all hits sharing one `source`, or all `None`) behaves exactly as an
id-keyed collapse. Note the raw-score comparison and the final sort assume
one score scale — sound within a source; for mixed-source hits use
[`ir.retrieve.fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits), which only compares scores within a source.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

### ir.base.ledger_key(artifact_id)

The ledger key under which an artifact’s entry is filed.

The single source of truth for ledger keying — [`ir.index.build()`](_autosummary/ir.index.html.md#ir.index.build)
writes entries under this key and readers (e.g.
[`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)) resolve them with it, so the
two can never drift apart.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.base.storage_key(\*parts)

Stable, filesystem-safe id from arbitrary string parts (truncated SHA-256).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.base.tag_source(hits, source)

Stamp *source* on every hit that doesn’t already carry one.

Existing tags win: a hit already attributed to a corpus keeps that
attribution (so re-tagging under a different registry key cannot
double-count one corpus as two sources). A `None` source is the
untagged pseudo-source — hits pass through unattributed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]


# _autosummary/ir.cli.html.md

# ir.cli

Command-line surface for `ir` (dispatched by cw).

Commands operate on **named** corpora from the registry (see
[`ir.registry`](_autosummary/ir.registry.html.md#module-ir.registry)):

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

| [`audit`](_autosummary/ir.cli.html.md#ir.cli.audit)([name, depth])                               | Show what a corpus holds (every registered one without a name).                       |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`build`](_autosummary/ir.cli.html.md#ir.cli.build)(name, \*[, embedder, full])                  | Build or incrementally update a registered (or preset) corpus.                        |
| [`calibrate_min_score`](_autosummary/ir.cli.html.md#ir.cli.calibrate_min_score)(name, cases, \*[, mode, ...])  | Calibrate the absolute abstention min_score floor for a corpus + mode.                |
| [`coverage`](_autosummary/ir.cli.html.md#ir.cli.coverage)([name])                                   | Report disk-vs-index coverage for a reports or packages corpus (silent-gap detector). |
| [`discover`](_autosummary/ir.cli.html.md#ir.cli.discover)(name, query, \*[, k, mode, ...])          | Search a corpus, commit to a distractor-robust subset, and show it.                   |
| [`eval`](_autosummary/ir.cli.html.md#ir.cli.eval)(name, cases, \*[, mode, k])                   | Score a built corpus's retrieval against a DiscoveryCase JSONL file.                  |
| [`eval_gen`](_autosummary/ir.cli.html.md#ir.cli.eval_gen)(name, out, \*[, k, abstention_frac, ...]) | Generate an eval-case file for a corpus by back-translation (needs aix/LLM).          |
| [`eval_select`](_autosummary/ir.cli.html.md#ir.cli.eval_select)(name, cases, \*[, strategy, ...])      | Score a selector against a DiscoveryCase JSONL file (selection quality).              |
| [`feedback`](_autosummary/ir.cli.html.md#ir.cli.feedback)(query_id, \*[, wanted, wrong, ...])       | Record that search QUERY_ID missed: what was wanted, what was wrong, where it was.    |
| [`find`](_autosummary/ir.cli.html.md#ir.cli.find)(query, \*[, scope, k, caller, session, ...])  | Find QUERY among your things: scoped, federated search, logged for improvement.       |
| [`improve`](_autosummary/ir.cli.html.md#ir.cli.improve)(\*[, since, apply, mode, desk, json])      | Turn logged search misses into fixes: ledger entries, find cases, proposals.          |
| [`info`](_autosummary/ir.cli.html.md#ir.cli.info)(name)                                         | Show a corpus's stored config, stats, policy, and any abstention floors.              |
| [`ls`](_autosummary/ir.cli.html.md#ir.cli.ls)()                                               | List registered corpora with their kind, embedder, and record count.                  |
| [`maintain`](_autosummary/ir.cli.html.md#ir.cli.maintain)([name, all, dry_run])                     | Run due background work: incremental reindex, synopsis in its downtime window.        |
| [`misses`](_autosummary/ir.cli.html.md#ir.cli.misses)(\*[, since, window, json])                  | Report the searches that missed: failed, reformulated, or flagged with feedback.      |
| [`neighbors`](_autosummary/ir.cli.html.md#ir.cli.neighbors)(name, \*[, types, depth, limit, ...])    | Show what NAME links to and what links to it, with the line each link is on.          |
| [`register`](_autosummary/ir.cli.html.md#ir.cli.register)(name, kind, \*[, root, pattern, ...])     | Register a named corpus.                                                              |
| [`related`](_autosummary/ir.cli.html.md#ir.cli.related)(query, \*[, k, seeds, scope, types, ...])  | What is linked to what QUERY finds: the search picks the start, the links go on.      |
| [`rm`](_autosummary/ir.cli.html.md#ir.cli.rm)(name)                                           | Unregister a corpus (does not delete its built data).                                 |
| [`schedule`](_autosummary/ir.cli.html.md#ir.cli.schedule)(\*[, every, status, restart, ...])        | Install, inspect, and operate the job that runs `ir maintain`.                        |
| [`search`](_autosummary/ir.cli.html.md#ir.cli.search)(name, query, \*[, k, mode, fusion, ...])    | Search a built corpus and print the top-k hits.                                       |
| [`sweep_select`](_autosummary/ir.cli.html.md#ir.cli.sweep_select)(name, cases, \*[, strategy, ...])     | Sweep selector knobs (max_k × rel) against a case file; print the grid + best.        |
| [`synonyms`](_autosummary/ir.cli.html.md#ir.cli.synonyms)([term, corpus])                           | Show what the synonym ledger knows: a term's aliases and grep regex, or all entries.  |
| [`synonyms_add`](_autosummary/ir.cli.html.md#ir.cli.synonyms_add)(terms, \*[, note, oneway, ...])       | Record corpus vocabulary in the synonym ledger: comma-separated equivalent terms.     |
| [`synonyms_replay`](_autosummary/ir.cli.html.md#ir.cli.synonyms_replay)(name, \*[, apply, mode])           | Replay the synonym ledger's entries against corpus NAME and say which still help.     |
| [`visibility`](_autosummary/ir.cli.html.md#ir.cli.visibility)([name, level])                          | Show who each corpus is for, or label corpus NAME: owner | relay | public.            |
| [`word_index`](_autosummary/ir.cli.html.md#ir.cli.word_index)(name, \*[, drop])                       | Keep corpus NAME's word index on disk, so a lexical search answers at once.           |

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

cases: path to a JSONL file of cases (see [`ir.eval`](_autosummary/ir.eval.html.md#module-ir.eval)); each line is a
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
and goes back to indexing in memory. See [`ir.keep_word_index()`](_autosummary/ir.html.md#ir.keep_word_index).


# _autosummary/ir.config.html.md

# ir.config

Filesystem locations and process-wide defaults for `ir`.

`ir` separates three kinds of on-disk state, each under an XDG-standard base
(overridable per-install via `IR_CONFIG_DIR` / `IR_DATA_DIR` /
`IR_CACHE_DIR`, then `XDG_CONFIG_HOME` / `XDG_DATA_HOME` /
`XDG_CACHE_HOME`, then `~/.config` / `~/.local/share` / `~/.cache`):

- **config** (`~/.config/ir`) — the named-corpus registry and user settings.
- **data** (`~/.local/share/ir`) — durable corpus stores (record metadata,
  vectors, ledgers). The source of truth; losing it means rebuilding the index.
- **cache** (`~/.cache/ir`) — regenerable derived data, chiefly the embedding
  cache keyed by `(model, content_hash)`.

Every path is a plain [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) created on demand, so callers can
treat the directories as guaranteed to exist.

### Functions

| [`cache_dir`](_autosummary/ir.config.html.md#ir.config.cache_dir)()                    | Regenerable cache directory (default `~/.cache/ir`).                                                              |
|---------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`config_dir`](_autosummary/ir.config.html.md#ir.config.config_dir)()                   | User configuration directory (default `~/.config/ir`).                                                            |
| [`corpus_dir`](_autosummary/ir.config.html.md#ir.config.corpus_dir)(name)               | Durable directory holding one corpus's stores.                                                                    |
| [`corpus_path`](_autosummary/ir.config.html.md#ir.config.corpus_path)(name)              | Where one corpus's stores are, or would be: nothing is created.                                                   |
| [`data_dir`](_autosummary/ir.config.html.md#ir.config.data_dir)()                     | Durable data directory (default `~/.local/share/ir`).                                                             |
| [`embeddings_cache_dir`](_autosummary/ir.config.html.md#ir.config.embeddings_cache_dir)(model_id) | Cache directory for one embedding model's vectors.                                                                |
| [`exclude_path`](_autosummary/ir.config.html.md#ir.config.exclude_path)()                 | Local list of repo paths never to index (default `~/.config/ir/exclude`).                                         |
| [`excluded_patterns`](_autosummary/ir.config.html.md#ir.config.excluded_patterns)()            | The patterns in [`exclude_path()`](_autosummary/ir.config.html.md#ir.config.exclude_path), or `[]` when the file is absent. |
| [`registry_path`](_autosummary/ir.config.html.md#ir.config.registry_path)()                | JSON file mapping registered corpus names to their build settings.                                                |
| [`safe_name`](_autosummary/ir.config.html.md#ir.config.safe_name)(name)                | Filesystem-safe slug for a corpus/model identifier.                                                               |

### ir.config.cache_dir()

Regenerable cache directory (default `~/.cache/ir`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.config_dir()

User configuration directory (default `~/.config/ir`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.corpus_dir(name)

Durable directory holding one corpus’s stores.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.corpus_path(name)

Where one corpus’s stores are, or would be: nothing is created.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.data_dir()

Durable data directory (default `~/.local/share/ir`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.embeddings_cache_dir(model_id)

Cache directory for one embedding model’s vectors.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.exclude_path()

Local list of repo paths never to index (default `~/.config/ir/exclude`).

One `fnmatch` pattern per line, matched against a repo’s path relative to
the projects folder (`q/some-private-repo`, `projects/*`) or its absolute
path; blank lines and `#` comments are ignored. It is per-machine config,
never committed, so a private repo’s name stays out of any shared file.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.excluded_patterns()

The patterns in [`exclude_path()`](_autosummary/ir.config.html.md#ir.config.exclude_path), or `[]` when the file is absent.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.config.registry_path()

JSON file mapping registered corpus names to their build settings.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.config.safe_name(name)

Filesystem-safe slug for a corpus/model identifier.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.coverage.html.md

# ir.coverage

Corpus-coverage diagnostic — what’s on disk vs. what’s actually indexed.

Retrieval can only return what was indexed, and an ingestion gap is *silent*:
a whole folder of reports can be missing from the index with no error (a
non-recursive glob once dropped every doc in a `research/` / `decisions/`
subtree — 29% of the corpus — invisibly). Back-translation evals cannot catch
this: their gold is drawn from what is *already* indexed, so an un-indexed doc
can never lower a metric. Coverage therefore needs its own check.

[`reports_coverage()`](_autosummary/ir.coverage.html.md#ir.coverage.reports_coverage) **independently** walks the reports doc-trees on disk
(the raw `*/*/docs` and `*/*/misc/docs` files, plus pocket repos and root-level
`_name` companions, before any filtering),
classifies each file with the same inclusion SSOT the ingestion walk uses
([`ir.sources.report_exclude_reason()`](_autosummary/ir.sources.html.md#ir.sources.report_exclude_reason)), and diffs the *should-be-indexed*
set against the built corpus’s ledger — surfacing exactly the on-disk-but-absent
reports that a search would silently miss. [`packages_coverage()`](_autosummary/ir.coverage.html.md#ir.coverage.packages_coverage) does the same
for the `packages` corpus (repo directories on disk vs. repos in the index), so
“the registry has no such package” can be told apart from “the registry is stale”.

### Functions

| [`packages_coverage`](_autosummary/ir.coverage.html.md#ir.coverage.packages_coverage)([name, repo_dirs, ...])    | Diff the repo directories on disk against the built `name` packages corpus.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`reports_coverage`](_autosummary/ir.coverage.html.md#ir.coverage.reports_coverage)([name, projects_root, ...]) | Diff the reports docs tree on disk against the built `name` corpus.           |

### Classes

| [`CoverageReport`](_autosummary/ir.coverage.html.md#ir.coverage.CoverageReport)(name, on_disk, indexed, excluded)   | Disk-vs-index coverage for a filesystem-backed corpus.   |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------|

### *class* ir.coverage.CoverageReport(name, on_disk, indexed, excluded, missing=list(), ledgered_no_records=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Disk-vs-index coverage for a filesystem-backed corpus.

#### *property* coverage_ratio *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Fraction of should-index files that are actually indexed (1.0 = full).

#### *property* should_index *: [int](https://docs.python.org/3/builtins/functions.html#int)*

On-disk files that pass the inclusion rule (indexed + missing).

### ir.coverage.packages_coverage(name='packages', `*`, repo_dirs=None, indexed_paths=None, exclude=None)

Diff the repo directories on disk against the built `name` packages corpus.

`repo_dirs` defaults to what a build would scan ([`ir.sources.package_repo_dirs()`](_autosummary/ir.sources.html.md#ir.sources.package_repo_dirs):
the manifest, then every fleet repo), minus the excluded patterns (default: the
local `ir` exclude file). `indexed_paths` (each indexed repo’s directory) is
read from the registered corpus by default. A repo listed in `missing` is on
disk but not searchable: a `discover` that misses it is then a stale index
(`ir build <name>`), not a ranking miss.

* **Return type:**
  [`CoverageReport`](_autosummary/ir.coverage.html.md#ir.coverage.CoverageReport)

### ir.coverage.reports_coverage(name='reports', `*`, projects_root=None, indexed_ids=None, exclude_dirs=frozenset({'.git', '.hg', '.ipynb_checkpoints', '.obsidian', '.svn', '.tox', '.venv', '_\_pycache_\_', 'build', 'dist', 'node_modules', 'site-packages', 'venv'}), extra_roots=None)

Diff the reports docs tree on disk against the built `name` corpus.

Walks every `*/*/docs` and `*/*/misc/docs` folder recursively (raw, no
filtering), classifies each `*.md` with the shared inclusion SSOT, and
reports how many *includable* reports are indexed vs. silently missing. A
`coverage_ratio` below 1.0 means on-disk reports are absent from the index —
rebuild with `ir build <name>`.

`indexed_ids` (the built corpus’s artifact ids) is read from the registered
`name` corpus by default; pass it explicitly (with `projects_root`) to
diff an arbitrary tree against an arbitrary index without opening a corpus.
`extra_roots` (default: those of the registered `name` corpus) are walked
too.

* **Return type:**
  [`CoverageReport`](_autosummary/ir.coverage.html.md#ir.coverage.CoverageReport)


# _autosummary/ir.documents.html.md

# ir.documents

A folder of PDF and Office documents as a mapping of `relative path -> text`.

[`DocumentTexts`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts) is what [`ir.CorpusSource.from_documents()`](_autosummary/ir.html.md#ir.CorpusSource.from_documents) indexes, the way
`from_files` indexes a folder of text files. Three things set it apart from a plain
file mapping:

- **Extraction is a seam.** `extract(path) -> text` defaults to [`default_extract()`](_autosummary/ir.documents.html.md#ir.documents.default_extract)
  (the in-process converters of `contaix`/`dn`, PDF without OCR, imported on first use, so `import ir` stays light);
  pass your own to use another converter. No LLM is involved.
- **Extracted text is cached outside the indexed folder** (under `ir`’s cache
  directory by default), keyed by path, size and modification time, so a rebuild
  re-extracts only the files that changed. A full pass drops the entries of files that
  are gone or were changed since.
- **A file that cannot be read does not fail the build, nor drop what was indexed.** A
  scanned PDF with no text, a password-protected file or a corrupt one is skipped and
  listed in `DocumentTexts.failures` with the reason; its earlier index records
  stay ([`DocumentTexts.held_paths`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts.held_paths)) until the file is gone from the folder. A missing
  converter (`ImportError`), or every file failing, stops the build instead.

`exclude` is applied to folders (their relative path with a trailing `/`) and to
files (their relative path), before anything inside is opened, so an excluded folder is
never read. A predicate meant for files only should return `False` for a path ending
in `/`. Symbolic links are not followed.

```pycon
>>> import tempfile, pathlib
>>> root = pathlib.Path(tempfile.mkdtemp())
>>> (root / "a.pdf").write_bytes(b"x")
1
>>> docs = DocumentTexts(root, extract=lambda p: "hello " + p.name, cache=False)
>>> dict(docs)
{'a.pdf': 'hello a.pdf'}
```

### Module Attributes

| [`DFLT_EXTENSIONS`](_autosummary/ir.documents.html.md#ir.documents.DFLT_EXTENSIONS)   | What the in-process converters read.                                      |
|--------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`CACHE_VERSION`](_autosummary/ir.documents.html.md#ir.documents.CACHE_VERSION)     | Bump when the cached text's shape changes, so old entries are not reused. |

### Functions

| [`default_extract`](_autosummary/ir.documents.html.md#ir.documents.default_extract)(path)   | The text of the document at `path`, as markdown, by an in-process converter.   |
|--------------------------------------------------------------------------|--------------------------------------------------------------------------------|

### Classes

| [`DocumentTexts`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts)(root, \*[, extensions, ...])   | `{relative path: extracted text}` over a folder tree; text is extracted lazily.   |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### Exceptions

| [`DocumentExtractionError`](_autosummary/ir.documents.html.md#ir.documents.DocumentExtractionError)   | Every document in the folder failed, so the cause is shared (a missing converter, an unreadable folder): the build stops rather than index nothing.   |
|----------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|

### ir.documents.CACHE_VERSION *= '1'*

Bump when the cached text’s shape changes, so old entries are not reused.

### ir.documents.DFLT_EXTENSIONS *= ('.pdf', '.docx', '.pptx', '.xlsx')*

What the in-process converters read. E-books, ODT and RTF go through `pandoc` or
`calibre` with no time limit: ask for them with `extensions=` and an `extract=`.

### *exception* ir.documents.DocumentExtractionError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Every document in the folder failed, so the cause is shared (a missing converter,
an unreadable folder): the build stops rather than index nothing.

### *class* ir.documents.DocumentTexts(root, \*, extensions=('.pdf', '.docx', '.pptx', '.xlsx'), exclude=None, extract=<function default_extract>, cache=True, on_progress=None)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`{relative path: extracted text}` over a folder tree; text is extracted lazily.

* **Parameters:**
  * **root** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – the folder to read.
  * **extensions** ([`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]) – file suffixes to take (case-insensitive).
  * **exclude** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `relative_path -> bool`; true for a folder (path with a trailing
    `/`) or a file to skip. A folder is tested before it is entered.
  * **extract** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – `Path -> str`; see [`default_extract()`](_autosummary/ir.documents.html.md#ir.documents.default_extract).
  * **cache** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool) | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – `True` for the default cache folder, a path for another one, `False`
    for none.
  * **on_progress** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`None`](https://docs.python.org/3/builtins/constants.html#None)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `(done, total, relative_path)` called after each file; an error
    it raises is reported as a warning and does not stop the build.

`failures` maps the relative path of each file that could not be extracted (or
that held no text) to the reason; it is reset by each pass over the folder.
`held` is the same set of paths and `held_paths` that of the full ones, for the
build to keep their earlier records ([`ir.text_files`](_autosummary/ir.text_files.html.md#module-ir.text_files)).

#### *property* held *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

their earlier index records are kept.

* **Type:**
  Paths that failed this pass

#### *property* held_paths *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The same as full paths, which tell a file from one of that name elsewhere.

#### items()

`(relative path, text)` for every readable document, with progress.

Raises [`DocumentExtractionError`](_autosummary/ir.documents.html.md#ir.documents.DocumentExtractionError) after the last file when there were
documents and none could be read: a build must not prune an index over that.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.documents.default_extract(path)

The text of the document at `path`, as markdown, by an in-process converter.

`dn` (`contaix`’s converters) for PDF (no OCR), Word, Excel and PowerPoint; a converter that
fails raises (its bytes are never read as text). Another suffix raises `ValueError`:
pass your own `extract=`. Raises `ImportError` with the install hint when
`contaix` is missing.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.embed.html.md

# ir.embed

Embedder resolution for `ir` — a decent local default, a light fallback.

`ir` favors a *decent local* embedding so retrieval works offline and tests
need no API keys, while keeping a *light* (numpy-only) option for when semantic
power is not what’s under test.

- `"default"` / `"local"` / `"minilm"` → `all-MiniLM-L6-v2` (384-dim)
  via `ef.embedder_adapters.sentence_transformers_embedder()`
  (`normalize=True`), wrapped in `ef.CachedEmbedder` over a `dol`
  cache under `~/.cache/ir/embeddings/<model>`. If `sentence-transformers`
  is unavailable, it degrades to the hashing embedder with a warning.
- `"light"` / `"hashing"` → `ef.HashingEmbedder` (numpy only).
- any other string → treated as a sentence-transformers model name.
- a callable / existing `Embedder` → passed through `ef.as_embedder`.

[`make_embedder()`](_autosummary/ir.embed.html.md#ir.embed.make_embedder) returns `(embedder, embedder_id)`; the id pins the
model in the corpus ledger so a model change triggers a re-embed (the SSOT
discipline that keeps the index from silently drifting).

Importing this module sets `USE_TF=0` so `sentence-transformers` (via
`transformers`) does not import TensorFlow, which crashes on this stack’s
numpy ABI. Import `ir` before anything that imports `transformers`.

### Module Attributes

| [`MODEL_CACHE_MAXSIZE`](_autosummary/ir.embed.html.md#ir.embed.MODEL_CACHE_MAXSIZE)   | Local models kept loaded in a process; loading one takes seconds.   |
|------------------------------------------------------------------------|---------------------------------------------------------------------|

### Functions

| [`make_embedder`](_autosummary/ir.embed.html.md#ir.embed.make_embedder)([spec, cache, strict])           | Resolve *spec* to `(embedder, embedder_id)`.                        |
|-------------------------------------------------------------------------------------------------|---------------------------------------------------------------------|
| [`make_embedder_for_id`](_autosummary/ir.embed.html.md#ir.embed.make_embedder_for_id)(embedder_id, \*[, cache]) | Re-create the embedder a corpus was built with, from its stored id. |

### Exceptions

| [`EmbedderError`](_autosummary/ir.embed.html.md#ir.embed.EmbedderError)       | A corpus cannot be queried with the embedder at hand.       |
|----------------------------------------------------------------------|-------------------------------------------------------------|
| [`EmbedderMismatch`](_autosummary/ir.embed.html.md#ir.embed.EmbedderMismatch)    | The query embedding's dimension differs from the index's.   |
| [`EmbedderUnavailable`](_autosummary/ir.embed.html.md#ir.embed.EmbedderUnavailable) | The embedder a corpus was built with cannot be loaded here. |

### *exception* ir.embed.EmbedderError

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

A corpus cannot be queried with the embedder at hand.

Subclasses [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError) (the type earlier versions raised) so existing
`except ValueError` callers keep working. The message is always actionable:
it says what is wrong and the command that fixes it.

### *exception* ir.embed.EmbedderMismatch

Bases: [`EmbedderError`](_autosummary/ir.embed.html.md#ir.embed.EmbedderError)

The query embedding’s dimension differs from the index’s.

### *exception* ir.embed.EmbedderUnavailable

Bases: [`EmbedderError`](_autosummary/ir.embed.html.md#ir.embed.EmbedderError)

The embedder a corpus was built with cannot be loaded here.

### ir.embed.MODEL_CACHE_MAXSIZE *= 4*

Local models kept loaded in a process; loading one takes seconds.

### ir.embed.make_embedder(spec='default', `*`, cache=True, strict=False)

Resolve *spec* to `(embedder, embedder_id)`.

`embedder` is a batch callable `Iterable[str] -> ndarray(n, dim)` that
also accepts `input_type=` (`"query"` / `"document"`).

With `strict=True` a local model that cannot be loaded raises
[`EmbedderUnavailable`](_autosummary/ir.embed.html.md#ir.embed.EmbedderUnavailable) instead of degrading to the hashing embedder
(used when reopening a corpus, whose vectors only match its own model).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.embed.make_embedder_for_id(embedder_id, `*`, cache=True)

Re-create the embedder a corpus was built with, from its stored id.

The ids [`make_embedder()`](_autosummary/ir.embed.html.md#ir.embed.make_embedder) emits are invertible: `hashing__dim<N>` and
`st__<model>`. Returns `None` for an id that is not one of those forms (e.g.
`"custom"`, or empty), so the caller falls back to the stored spec. Never
degrades silently: an unavailable model raises [`EmbedderUnavailable`](_autosummary/ir.embed.html.md#ir.embed.EmbedderUnavailable), and
an id of one of those forms that does not parse raises [`EmbedderError`](_autosummary/ir.embed.html.md#ir.embed.EmbedderError)
(falling back to the spec there is the drift this exists to prevent).
This is what pins a corpus to its own embedder, so the *machine* querying it
(with or without `sentence-transformers`) cannot change the vector space.


# _autosummary/ir.eval.html.md

# ir.eval

Capability-discovery evaluation — measuring how well a corpus is *found*.

`ir.eval` answers the question that the rest of `ir` raises: *does retrieval
actually surface the right capability?* It is a thin, deterministic scoring layer
over the substrate already in place — `ir.retrieve.search` for ranking and
`ef.evaluation` for the metric mathematics — plus the genuinely new pieces a
*capability-discovery* eval needs that generic retrieval evaluation does not.

## Design stance (retrieval-centric, reuse `ef`)

`ir`’s corpora are **documents** — skills, packages, reports — each a
name + description (+ body), joined on a stable `artifact_id`. They are *not*
a typed function-calling registry with argument signatures. So the eval that
fits is **retrieval of the right artifact**, not argument-dict scoring:

- **recall@k / NDCG@k / MRR / MAP** — computed by `ef.evaluation`’s pure,
  tested primitives (`ef.evaluation.recall_at_k()`, … ) and driver
  (`ef.evaluation.evaluate_retrieval()`). `ir.eval` does not reimplement
  them; it adapts an `ir` corpus to `ef`’s retriever contract and reads back
  a `ef.evaluation.RetrievalEvalReport`.
- **distractor-robustness curve** — retrieval accuracy as the catalog grows
  (1 gold + N−1 distractors). The single most diagnostic capability-discovery
  metric, and one `ef` does not provide.
- **failure-mode taxonomy** — every gold case is classed `hit_rank_1` /
  `surfaced_low_rank` / `retrieval_miss` so a headline number decomposes
  into *why* it is what it is.
- **abstention** — an optional score-threshold proxy for “no artifact applies”
  cases. True abstention is a *selection* concern (a selector commits or
  refuses); here it is a retrieval-side diagnostic, clearly labelled as such.

The unit of evaluation is a [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase): an intent (`query`) and
the `gold` `artifact_id`s that should answer it (empty `gold` = an
abstention case). Cases are plain data — [`save_cases()`](_autosummary/ir.eval.html.md#ir.eval.save_cases) / [`load_cases()`](_autosummary/ir.eval.html.md#ir.eval.load_cases)
round-trip them as JSONL so an evaluation set is a committable, reproducible
fixture (the corpora themselves are machine-specific and live, so freezing the
cases is what makes a run repeatable; [`validate_cases()`](_autosummary/ir.eval.html.md#ir.eval.validate_cases) flags gold ids that
have since drifted out of the corpus).

Case *generation* (back-translation from a corpus with name-masking) needs an
LLM and is deliberately **out of scope here** — this module scores a given set
of cases offline, with no network and no model download. (Dense scoring needs
only numpy; `lexical` / `hybrid` ranking additionally need the optional
`vd` dependency — a hybrid run that silently fell back to dense because `vd`
was absent is flagged in the report.)

Quick start:

```default
import ir
from ir import eval as ev

corpus = ir.build(ir.CorpusSource.from_skills())     # or ir.open_corpus("skills")
cases = ev.load_cases("skills_eval.jsonl")
report = ev.evaluate_discovery(corpus, cases, mode="hybrid")
print(report)                                        # NDCG@10 + taxonomy

# Just the BEIR-shaped metrics (pure ef), e.g. to A/B dense vs hybrid:
ev.retrieval_report(corpus, cases, mode="dense").primary    # mean NDCG@10
ev.retrieval_report(corpus, cases, mode="hybrid").primary
```

### Module Attributes

| [`DFLT_K_VALUES`](_autosummary/ir.eval.html.md#ir.eval.DFLT_K_VALUES)                 | Rank cutoffs reported by default.                                                                                                                                                                                                                      |
|--------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_METRICS`](_autosummary/ir.eval.html.md#ir.eval.DFLT_METRICS)                  | Metrics reported by default — the `ef.evaluation` retrieval metric names.                                                                                                                                                                              |
| [`DFLT_MODE`](_autosummary/ir.eval.html.md#ir.eval.DFLT_MODE)                     | Default ranking mode for the eval adapter (hybrid is `ir`'s strongest).                                                                                                                                                                                |
| [`DFLT_DISTRACTOR_SIZES`](_autosummary/ir.eval.html.md#ir.eval.DFLT_DISTRACTOR_SIZES)         | Catalog sizes swept by [`distractor_robustness_curve()`](_autosummary/ir.eval.html.md#ir.eval.distractor_robustness_curve) (RAG-MCP-style).                                                                                                                                 |
| [`DFLT_CURVE_MODE`](_autosummary/ir.eval.html.md#ir.eval.DFLT_CURVE_MODE)               | Defaults for [`distractor_robustness_curve()`](_autosummary/ir.eval.html.md#ir.eval.distractor_robustness_curve) — deliberately *not* `DFLT_MODE`: the curve builds throwaway in-memory sub-corpora, so it favours the fast, always-offline dense + hashing path.           |
| [`DFLT_SWEEP_MAX_K`](_autosummary/ir.eval.html.md#ir.eval.DFLT_SWEEP_MAX_K)              | `max_k` values swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) (the commit-size cap).                                                                                                                                       |
| [`DFLT_SWEEP_REL`](_autosummary/ir.eval.html.md#ir.eval.DFLT_SWEEP_REL)                | `rel` values swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) (relative-to-top keep band).                                                                                                                                   |
| [`DFLT_SWEEP_MIN_SCORE`](_autosummary/ir.eval.html.md#ir.eval.DFLT_SWEEP_MIN_SCORE)          | `min_score` floors swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector).                                                                                                                                                         |
| [`DFLT_SWEEP_OBJECTIVE`](_autosummary/ir.eval.html.md#ir.eval.DFLT_SWEEP_OBJECTIVE)          | Default objective [`SelectionSweep.best()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.best) optimizes — the standard precision/recall balance.                                                                                                            |
| [`SWEEP_METRICS`](_autosummary/ir.eval.html.md#ir.eval.SWEEP_METRICS)                 | The scalar selection metrics a sweep can optimize / rank by.                                                                                                                                                                                           |
| [`DFLT_CALIB_SENSITIVITY_WEIGHT`](_autosummary/ir.eval.html.md#ir.eval.DFLT_CALIB_SENSITIVITY_WEIGHT) | Weight on *sensitivity* (catch true positives) vs *specificity* (reject out-of-scope queries) when [`calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) picks the abstention floor: `objective = w·sensitivity + (1−w)·specificity`. |
| [`RELEVANCE_LEVELS`](_autosummary/ir.eval.html.md#ir.eval.RELEVANCE_LEVELS)              | Graded relevance levels for the package-relevance harness, weakest -> strongest.                                                                                                                                                                       |
| [`LEVEL_GAINS`](_autosummary/ir.eval.html.md#ir.eval.LEVEL_GAINS)                   | Graded relevance gains per level — fed straight to `ef.evaluation`'s graded nDCG.                                                                                                                                                                      |

### Functions

| [`as_doc_retriever`](_autosummary/ir.eval.html.md#ir.eval.as_doc_retriever)(corpus, \*[, mode, surfaces])     | Adapt an `ir` corpus to `ef`'s retriever contract.                                                                                                             |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`calibrate_min_score`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score)(corpus, cases, \*[, ...])      | Calibrate the absolute abstention `min_score` floor for one `mode`.                                                                                            |
| [`compare_indexings`](_autosummary/ir.eval.html.md#ir.eval.compare_indexings)(corpora, cases, \*, themes, ...) | A/B (or N-way) regression gate over indexing / embedder configurations.                                                                                        |
| [`corpus_artifact_ids`](_autosummary/ir.eval.html.md#ir.eval.corpus_artifact_ids)(corpus)                        | The set of `artifact_id`s present in a built corpus.                                                                                                           |
| [`derive_named_sets`](_autosummary/ir.eval.html.md#ir.eval.derive_named_sets)(cases, theme, \*, ...[, gains])  | Derive the [`NamedSets`](_autosummary/ir.eval.html.md#ir.eval.NamedSets) for `theme` deterministically from labels.                                               |
| [`distractor_curve_from_cases`](_autosummary/ir.eval.html.md#ir.eval.distractor_curve_from_cases)(source, cases, ...)    | Convenience: a distractor curve over a source's scope from single-gold cases.                                                                                  |
| [`distractor_robustness_curve`](_autosummary/ir.eval.html.md#ir.eval.distractor_robustness_curve)(scope, probes, \*)     | Retrieval accuracy as the catalog grows — the needle-in-a-haystack curve.                                                                                      |
| [`evaluate_discovery`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery)(corpus, cases, \*[, ...])       | Score a corpus against `cases` — metrics, failure taxonomy, abstention.                                                                                        |
| [`evaluate_named_sets`](_autosummary/ir.eval.html.md#ir.eval.evaluate_named_sets)(corpus, named_sets[, ...])     | Score one theme's named distractor / hard-positive sets with a single probe.                                                                                   |
| [`evaluate_selection`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection)(corpus, cases, \*[, ...])       | Score a selector against `cases` — selection quality, isolated.                                                                                                |
| [`fp_rate_on_distractors`](_autosummary/ir.eval.html.md#ir.eval.fp_rate_on_distractors)(ranking, ...)               | Fraction of named distractors that appear in the top-`k` of `ranking`.                                                                                         |
| [`level_histogram`](_autosummary/ir.eval.html.md#ir.eval.level_histogram)(cases, theme)                      | Count of artifacts at each level for `theme` (every level represented).                                                                                        |
| [`load_calibration`](_autosummary/ir.eval.html.md#ir.eval.load_calibration)(corpus, mode, \*[, rerank, ...])  | Load a persisted [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration) for `(corpus, mode)`.                                                    |
| [`load_cases`](_autosummary/ir.eval.html.md#ir.eval.load_cases)(path)                                   | Read [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s from a JSONL file (skips a `__meta__` header).                                            |
| [`load_package_cases`](_autosummary/ir.eval.html.md#ir.eval.load_package_cases)(path)                           | Read [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)s from JSONL (skips a `__meta__` header).                                            |
| [`read_package_meta`](_autosummary/ir.eval.html.md#ir.eval.read_package_meta)(path)                            | Return the `__meta__` header dict from a package-cases JSONL (`{}` if absent).                                                                                 |
| [`recall_on_hard_positives`](_autosummary/ir.eval.html.md#ir.eval.recall_on_hard_positives)(ranking, ...)             | Fraction of named hard-positives in the top-`k` (duplicate ids counted once).                                                                                  |
| [`retrieval_report`](_autosummary/ir.eval.html.md#ir.eval.retrieval_report)(corpus, cases, \*[, ...])         | Score a corpus's retrieval against the cases — the pure-`ef` path.                                                                                             |
| [`save_cases`](_autosummary/ir.eval.html.md#ir.eval.save_cases)(cases, path, \*[, meta])                | Write `cases` to a JSONL file (one case per line).                                                                                                             |
| [`save_package_cases`](_autosummary/ir.eval.html.md#ir.eval.save_package_cases)(cases, path, \*[, meta])        | Write [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)s to JSONL (mirrors [`save_cases()`](_autosummary/ir.eval.html.md#ir.eval.save_cases)). |
| [`score_ranking`](_autosummary/ir.eval.html.md#ir.eval.score_ranking)(ranking, cases, theme, \*, k[, ...]) | One theme ranking's graded metrics, and where each named id landed.                                                                                            |
| [`sweep_selector`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector)(corpus, cases, \*[, strategy, ...]) | Tune the selector: score a grid of commit knobs against the cases.                                                                                             |
| [`to_graded_qrels`](_autosummary/ir.eval.html.md#ir.eval.to_graded_qrels)(cases, theme, \*[, probe, ...])    | Build `ef`'s **graded** `(queries, qrels)` for one `theme`.                                                                                                    |
| [`to_qrels`](_autosummary/ir.eval.html.md#ir.eval.to_qrels)(cases, \*[, grade])                       | Build `ef`'s `(queries, qrels)` from the gold-bearing cases.                                                                                                   |
| [`validate_cases`](_autosummary/ir.eval.html.md#ir.eval.validate_cases)(corpus, cases)                      | Gold ids a case references that are absent from the corpus.                                                                                                    |

### Classes

| [`ComparisonReport`](_autosummary/ir.eval.html.md#ir.eval.ComparisonReport)(k, themes, labels, ...)          | The outcome of [`compare_indexings()`](_autosummary/ir.eval.html.md#ir.eval.compare_indexings) — an N-way indexing/embedder bake-off.   |
|----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)(query[, gold, corpus, ...])         | One discovery probe: an intent and the artifact(s) that should answer it.                                                    |
| [`DiscoveryReport`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryReport)(retrieval, failure_classes, ...)  | The outcome of [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery).                                        |
| [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration)(corpus_name, mode, k, ...)    | A calibrated absolute abstention floor for one `(corpus, mode)`.                                                             |
| [`NamedSetReport`](_autosummary/ir.eval.html.md#ir.eval.NamedSetReport)(theme, k, fp_rate, ...[, ...])     | The outcome of [`evaluate_named_sets()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_named_sets) for one theme.                         |
| [`NamedSets`](_autosummary/ir.eval.html.md#ir.eval.NamedSets)(theme[, distractors, hard_positives])   | The two named diagnostic sets for one theme.                                                                                 |
| [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)(artifact_id[, labels, ...])  | One artifact's graded relevance to one or more themes.                                                                       |
| [`SelectionGridPoint`](_autosummary/ir.eval.html.md#ir.eval.SelectionGridPoint)(max_k, rel, min_score, report) | One cell of a selector sweep: a parameter setting and the report it scored.                                                  |
| [`SelectionReport`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport)(selection_precision, ...[, ...])  | The outcome of [`evaluate_selection()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection) — selection quality, isolated.          |
| [`SelectionSweep`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep)(points, objective, strategy, ...)  | The outcome of [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) — a grid of selector settings scored.       |

### *class* ir.eval.ComparisonReport(k, themes, labels, baseline, metrics, deltas)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of [`compare_indexings()`](_autosummary/ir.eval.html.md#ir.eval.compare_indexings) — an N-way indexing/embedder bake-off.

#### k

the rank cutoff all `@k` metrics use.

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### themes / labels

the themes scored and the corpus labels compared.

#### baseline

the label every [`regressions()`](_autosummary/ir.eval.html.md#ir.eval.ComparisonReport.regressions) check compares against
(the first entry of `corpora`).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### metrics

`{label: {theme: {"ndcg", "fp_rate"?, "hard_positive_recall"?}}}`.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]]

#### deltas

`{theme: {artifact_id: {"role", "by_label": {label: {"rank",
"score"}}}}}` for every named FP/FN id — the per-package effect.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### regressions(`*`, threshold=0, baseline=None)

Named packages that got WORSE than `baseline` — drives a pytest gate.

For a `hard_positive`, worse = its rank dropped (grew larger) by more
than `threshold` positions. For a `distractor`, worse = its rank rose
(grew smaller, more prominent) by more than `threshold`. A package
absent from a ranking is treated as rank `inf` (worst), so a vanished
hard-positive and a newly-appearing distractor both register. Returns one
dict per regressing `(theme, id, label)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

#### to_dict()

JSON-serializable form — the qh / HTTP surface.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.eval.DFLT_CALIB_SENSITIVITY_WEIGHT *= 0.5*

Weight on *sensitivity* (catch true positives) vs *specificity* (reject
out-of-scope queries) when [`calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score) picks the abstention
floor: `objective = w·sensitivity + (1−w)·specificity`. `0.5` is balanced
(its argmax matches Youden’s J / balanced accuracy). Lower it to lean
*precision* — abstain more readily — per ir_01 §3’s stance that a padded
commit is the costlier failure for an agent surface than a dropped gold.

### ir.eval.DFLT_CURVE_MODE *= 'dense'*

Defaults for [`distractor_robustness_curve()`](_autosummary/ir.eval.html.md#ir.eval.distractor_robustness_curve) — deliberately *not*
`DFLT_MODE`: the curve builds throwaway in-memory sub-corpora, so it favours
the fast, always-offline dense + hashing path. Pass `mode="hybrid"` /
`embedder="default"` to measure the production configuration instead.

### ir.eval.DFLT_DISTRACTOR_SIZES *= (1, 4, 8, 16, 32, 64, 128)*

Catalog sizes swept by [`distractor_robustness_curve()`](_autosummary/ir.eval.html.md#ir.eval.distractor_robustness_curve) (RAG-MCP-style).

### ir.eval.DFLT_K_VALUES *= (1, 5, 10)*

Rank cutoffs reported by default.

### ir.eval.DFLT_METRICS *= ('ndcg', 'recall', 'precision', 'mrr', 'map')*

Metrics reported by default — the `ef.evaluation` retrieval metric names.

### ir.eval.DFLT_MODE *= 'hybrid'*

Default ranking mode for the eval adapter (hybrid is `ir`’s strongest).

### ir.eval.DFLT_SWEEP_MAX_K *= (1, 2, 3, 5, 8)*

`max_k` values swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) (the commit-size cap).

### ir.eval.DFLT_SWEEP_MIN_SCORE *= (None,)*

`min_score` floors swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector). Default `(None,)` —
the absolute floor is mode-specific (cosine / RRF / BM25 scales differ), so
it is left off unless the caller supplies calibrated values to sweep.

### ir.eval.DFLT_SWEEP_OBJECTIVE *= 'selection_f1'*

Default objective [`SelectionSweep.best()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.best) optimizes — the standard
precision/recall balance. `mean_selected_size` is the only metric minimized;
every other is maximized (see `_SWEEP_MINIMIZE`).

### ir.eval.DFLT_SWEEP_REL *= (0.4, 0.5, 0.6, 0.7, 0.8, 0.9)*

`rel` values swept by [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) (relative-to-top keep band).

### *class* ir.eval.DiscoveryCase(query, gold=(), corpus=None, source_id=None, metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One discovery probe: an intent and the artifact(s) that should answer it.

#### query

the user intent / search query.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### gold

the `artifact_id`s that correctly answer `query` (one for a
single-answer case, several when capabilities overlap). An **empty**
tuple marks an *abstention* case — no artifact applies.

* **Type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### corpus

optional name of the corpus the case targets (provenance / for
multi-corpus case files).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### source_id

optional `artifact_id` the query was generated from
(back-translation provenance).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### metadata

free-form per-case metadata (difficulty, generator, …).

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *classmethod* from_dict(d)

Inverse of [`to_dict()`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase.to_dict); `gold` may be a string or a list.

* **Return type:**
  [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)

#### *property* gold_is_none *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True when no artifact should match — an abstention case.

#### to_dict()

JSON-serializable form (omitting empty optional fields).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.DiscoveryReport(retrieval, failure_classes, n_cases, n_gold, n_abstention, primary_k=10, abstention_accuracy=None, mode='hybrid', vd_degraded=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery).

Bundles the standard retrieval metrics with the capability-discovery extras:

#### retrieval

the `ef.evaluation.RetrievalEvalReport` over the
gold-bearing cases.

* **Type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

#### failure_classes

counts per failure class (`hit_rank_1` /
`surfaced_low_rank` / `retrieval_miss` for gold cases;
`abstention_ok` / `false_action` / `abstention_unscored` for
abstention cases).

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### n_cases / n_gold / n_abstention

case counts.

#### primary_k

the cutoff `primary` reports at (default 10).

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### abstention_accuracy

accuracy on the abstention slice when an
`abstain_threshold` was supplied, else `None`.

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### mode

the ranking mode the report was produced with — recorded so a
number is never mistaken for a different configuration’s.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### vd_degraded

True when `mode` was `lexical` / `hybrid` but `vd`
was unavailable, so ranking silently fell back to dense (the scores
are *not* the requested configuration’s).

* **Type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### *property* primary *: [float](https://docs.python.org/3/builtins/functions.html#float) | [None](https://docs.python.org/3/builtins/constants.html#None)*

The headline number — mean NDCG@\`\`primary_k\`\` (`None` if not computed).

### ir.eval.LEVEL_GAINS *= {'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0}*

Graded relevance gains per level — fed straight to `ef.evaluation`’s graded
nDCG. `uses-tools` is a *weak* positive (a package that merely uses the
relevant tooling); `tangential`/`none` are non-relevant (gain `0`). These
gains are the knob that lets nDCG rank a core-first ordering strictly above a
uses-tools-first one at identical recall.

### *class* ir.eval.MinScoreCalibration(corpus_name, mode, k, min_score, sensitivity, specificity, youden_j, balanced_accuracy, separable, sensitivity_weight, n_positive, n_abstention, n_retrieval_miss, positive_scores, abstention_scores, grid, reason, embedder_id=None, strategy='conservative', vd_degraded=False, rerank=None, fusion=None, surface_weights=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A calibrated absolute abstention floor for one `(corpus, mode)`.

Produced by [`calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score). `min_score` is the floor to pass to
`ir.select.select()` / [`ir.discover()`](_autosummary/ir.html.md#ir.discover) (`discover(min_score="auto")`
loads it): the conservative selector abstains when even the top hit scores
below it. `None` means no floor could be calibrated (one of the two query
classes was missing — see [`reason`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration.reason)); the selector then never abstains
by absolute score, exactly as before.

The quality numbers treat `top_score ≥ min_score → commit` as a binary
classifier over in-scope (label *commit*) vs out-of-scope (label *abstain*)
queries:

#### min_score

the calibrated floor (`None` if not calibratable).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### sensitivity

TPR — fraction of in-scope queries kept (`top ≥ floor`).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### specificity

TNR — fraction of out-of-scope queries abstained
(`top < floor`).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### youden_j

`sensitivity + specificity − 1` (0 = no separation, 1 = perfect).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### balanced_accuracy

`(sensitivity + specificity) / 2`.

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### separable

whether the two score distributions are perfectly separable
(some floor reaches `youden_j == 1`).

* **Type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### sensitivity_weight

the `w` used to pick the floor (see
[`DFLT_CALIB_SENSITIVITY_WEIGHT`](_autosummary/ir.eval.html.md#ir.eval.DFLT_CALIB_SENSITIVITY_WEIGHT)).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### n_positive

in-scope cases used (gold-bearing **and** gold-retrieved).

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### n_abstention

out-of-scope (empty-gold) cases used.

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### n_retrieval_miss

gold-bearing cases whose gold never reached the `k`
candidates — excluded (a *retrieval* failure, not an abstention
signal), mirroring [`evaluate_selection()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection)’s conditioning.

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### positive_scores / abstention_scores

`{min, median, max}` summaries of
each class’s top-score distribution (the auditable evidence the floor
sits between them).

#### grid

every evaluated floor, `{min_score, sensitivity, specificity,
youden_j, objective}` — the full sweep behind the choice.

* **Type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

#### reason

why `min_score` is what it is (`"calibrated"`,
`"no_positive_cases"`, `"no_abstention_cases"`, `"no_cases"`).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### corpus_name / mode / k / embedder_id

the configuration scored — and the
`embedder_id` stamp lets a consumer detect a stale floor after a
rebuild with a different embedder.

#### vd_degraded

True when `mode` was `lexical` / `hybrid` but `vd`
was unavailable, so ranking fell back to dense and the floor is on the
*dense* scale, not the requested mode’s — recalibrate once `vd` is
installed.

* **Type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### *classmethod* from_dict(d)

Inverse of [`to_dict()`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration.to_dict) (tolerant of a persisted record’s defaults).

* **Return type:**
  [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration)

#### save(corpus)

Persist this calibration on `corpus` (keyed by mode); returns self.

Stored in the corpus’s `calibration` view (not its build `config`), so
it survives reopen and is loaded by `discover(min_score="auto")`. The
floor is machine-local (derived from a live corpus + embedder) and is
never committed to source control.

* **Return type:**
  [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration)

#### surface_weights *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [float](https://docs.python.org/3/builtins/functions.html#float)] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

the `surface_weights` it was calibrated under (their own floor), or `None`

#### to_dict()

JSON-serializable form (for persistence and the qh / HTTP surface).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.NamedSetReport(theme, k, fp_rate, hard_positive_recall, distractors_seen=(), hard_positives_missed=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of [`evaluate_named_sets()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_named_sets) for one theme.

### theme / k

the theme and the rank cutoff scored.

#### fp_rate

distractor false-positive rate at `k` (lower is better).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### hard_positive_recall

recall over the hard-positive set at `k` (higher
is better).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### distractors_seen

the distractor ids actually in the top-`k` — so the
`fp_rate` is auditable back to specific packages.

* **Type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### hard_positives_missed

the hard-positive ids NOT in the top-`k`.

* **Type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### to_dict()

JSON-serializable form.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.NamedSets(theme, distractors=(), hard_positives=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The two named diagnostic sets for one theme.

#### theme

the theme these sets diagnose.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### distractors

ids that are NOT relevant (`none`/`tangential`) yet rank
prominently — every appearance in the top-`k` is a false positive.

* **Type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### hard_positives

ids that ARE relevant (`core`/`strong`) but hard to
rank (e.g. thin-description packages) — recall on these is the
headline gap a fix must close.

* **Type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### *classmethod* from_dict(d)

Inverse of [`to_dict()`](_autosummary/ir.eval.html.md#ir.eval.NamedSets.to_dict).

* **Return type:**
  [`NamedSets`](_autosummary/ir.eval.html.md#ir.eval.NamedSets)

#### to_dict()

JSON-serializable form.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.PackageRelevanceCase(artifact_id, labels=dict(), evidence=dict(), observed=dict(), thin_description=False, is_distractor=dict(), metadata=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One artifact’s graded relevance to one or more themes.

Unlike [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase) (one query -> gold ids, flat-binary gold), a
case here is one **artifact** carrying its graded label per theme. The
per-theme *probe text* (the query each theme is scored with) is **not** on the
case — it lives in the JSONL `__meta__` header (see
[`save_package_cases()`](_autosummary/ir.eval.html.md#ir.eval.save_package_cases)), alongside the corpus signature
([`ir.eval_gen.corpus_signature()`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.corpus_signature)), so a frozen label set pins to the
corpus snapshot it was judged against.

#### artifact_id

the package id (matches the corpus’ `artifact_id`).

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### labels

`{theme: level}` with each level in [`RELEVANCE_LEVELS`](_autosummary/ir.eval.html.md#ir.eval.RELEVANCE_LEVELS).

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### evidence

`{theme: short reason}` — the human-auditable *why*.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### observed

`{theme: score}` the ranking gave this artifact in the frozen
run (optional; used to *derive* the named distractor set).

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

#### thin_description

True when the package had an empty/near-empty pyproject
description (used to derive the hard-positive set).

* **Type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### is_distractor

optional cached `{theme: bool}`; when absent it is
derived (see [`derive_named_sets()`](_autosummary/ir.eval.html.md#ir.eval.derive_named_sets)).

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

#### metadata

free-form per-case metadata.

* **Type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *classmethod* from_dict(d)

Inverse of [`to_dict()`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase.to_dict); rejects any level outside [`RELEVANCE_LEVELS`](_autosummary/ir.eval.html.md#ir.eval.RELEVANCE_LEVELS).

* **Return type:**
  [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)

#### gain(theme, `*`, gains={'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0})

The graded gain for `theme` under `gains` (default [`LEVEL_GAINS`](_autosummary/ir.eval.html.md#ir.eval.LEVEL_GAINS)).

A level missing from `gains` (e.g. a partial caller-supplied mapping)
defaults to `0.0` — the non-relevant convention — rather than raising.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### level(theme)

This artifact’s graded level for `theme` (`"none"` if unlabeled).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### to_dict()

JSON-serializable form (omitting empty optional fields).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.eval.RELEVANCE_LEVELS *= ('none', 'tangential', 'uses-tools', 'strong', 'core')*

Graded relevance levels for the package-relevance harness, weakest -> strongest.
The SSOT consumed by [`LEVEL_GAINS`](_autosummary/ir.eval.html.md#ir.eval.LEVEL_GAINS), [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase), and
[`to_graded_qrels()`](_autosummary/ir.eval.html.md#ir.eval.to_graded_qrels).

### ir.eval.SWEEP_METRICS *= ('selection_f1', 'selection_precision', 'selection_recall', 'conditional_commit_rate', 'abstention_accuracy', 'mean_selected_size')*

The scalar selection metrics a sweep can optimize / rank by.

### *class* ir.eval.SelectionGridPoint(max_k, rel, min_score, report)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One cell of a selector sweep: a parameter setting and the report it scored.

### max_k / rel / min_score

the swept selection parameters at this cell.

#### report

the [`SelectionReport`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport) for those parameters.

* **Type:**
  [`SelectionReport`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport)

#### *property* params *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]*

The swept parameters as a plain dict (`max_k` / `rel` / `min_score`).

#### to_dict()

JSON-serializable form: the params plus the full report dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.SelectionReport(selection_precision, selection_recall, selection_f1, conditional_commit_rate, n_gold_retrieved, abstention_accuracy, mean_selected_size, n_cases, n_gold, n_abstention, strategy='conservative', mode='hybrid', k=10)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of [`evaluate_selection()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection) — selection quality, isolated.

Where [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery) scores the *ranking*, this scores the
*commit*: given the same `k` candidates, what subset did the selector keep?
The headline is [`conditional_commit_rate`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport.conditional_commit_rate) — accuracy of the selection
decision **conditioned on retrieval having surfaced the gold** — which is the
one number that separates a selection failure from a retrieval failure.

Every selection-quality metric shares that conditioning: precision, recall
and F1 are computed **only over the** [`n_gold_retrieved`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport.n_gold_retrieved) **cases** whose
gold reached the `k` candidates, so a retrieval miss is never charged to the
selector (it is [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery)’s to report).

#### selection_precision

mean over committed gold-retrieved cases of
`|selected ∩ gold| / |selected|` (`None` if nothing was ever
committed) — how clean the committed sets are.

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### selection_recall

mean over gold-retrieved cases of
`|selected ∩ gold| / |gold ∩ retrieved|` — of the gold the selector
was actually shown, how much it kept (denominator is the *retrievable*
gold, so retrieval misses do not depress it).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### selection_f1

mean per-case F1 over gold-retrieved cases (an empty commit
scores 0).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### conditional_commit_rate

among gold cases whose gold was in the `k`
candidates, the fraction where the selector committed to ≥1 gold —
the selection decision isolated from retrieval recall (`None` if
retrieval never surfaced any gold).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### n_gold_retrieved

the shared denominator of every selection-quality
metric above (cases whose gold reached the `k` candidates).

* **Type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### abstention_accuracy

fraction of abstention cases (empty gold) the
selector correctly committed nothing to (`None` if none).

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### mean_selected_size

mean committed-set size over gold-retrieved cases.

* **Type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### n_cases / n_gold / n_abstention

case counts.

### strategy / mode / k

the configuration scored (so a number is never
mistaken for a different setup’s).

#### to_dict()

JSON-serializable form (for the qh / HTTP surface).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* ir.eval.SelectionSweep(points, objective, strategy, mode, k, n_cases, n_gold, n_abstention, n_gold_retrieved)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The outcome of [`sweep_selector()`](_autosummary/ir.eval.html.md#ir.eval.sweep_selector) — a grid of selector settings scored.

Every point shares the same cases, retrieval `mode` / candidate depth `k`
and `strategy`; they differ only in the swept selection knobs (`max_k`,
`rel`, `min_score`). [`best()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.best) picks a single setting by an objective;
[`frontier()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.frontier) returns the precision/recall Pareto front for the honest
trade-off view; [`table()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.table) renders the whole grid.

#### points

one [`SelectionGridPoint`](_autosummary/ir.eval.html.md#ir.eval.SelectionGridPoint) per grid cell (grid order).

* **Type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SelectionGridPoint`](_autosummary/ir.eval.html.md#ir.eval.SelectionGridPoint)]

#### objective

the default metric [`best()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.best) optimizes.

* **Type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### strategy / mode / k

the shared configuration the grid was scored under.

### n_cases / n_gold / n_abstention / n_gold_retrieved

case counts (echoed
from the reports; selection metrics share the `n_gold_retrieved`
denominator, so it is surfaced here too).

#### best(metric=None, `*`, minimize=None)

The grid point that optimizes `metric` (default [`objective`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.objective)).

Ties are broken toward the *cheaper, tighter* commit — smaller
`mean_selected_size`, then smaller `max_k`, then larger `rel` —
encoding the capability-discovery stance that fewer, higher-precision
commits beat more (ir_01 §3). `minimize` is inferred from the metric
(only `mean_selected_size` minimizes) but can be forced.

* **Raises:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – if the sweep is empty or `metric` is unknown.
* **Return type:**
  [`SelectionGridPoint`](_autosummary/ir.eval.html.md#ir.eval.SelectionGridPoint)

#### frontier(`*`, x='selection_recall', y='selection_precision')

The Pareto-optimal points trading `x` off against `y` (both maximized).

A point is on the frontier when no other point is at least as good on both
axes and strictly better on one. `mean_selected_size` on an axis is read
as “smaller is better” automatically. Returned sorted by `x` ascending.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SelectionGridPoint`](_autosummary/ir.eval.html.md#ir.eval.SelectionGridPoint)]

#### table(`*`, sort_by=None)

A human-readable grid table, one row per setting (best objective first).

`sort_by` defaults to [`objective`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.objective). `min_score` is shown only
when any cell sets one (an all-`None` column is elided as noise).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### to_dict()

JSON-serializable form: the grid, the best point, and the config.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.eval.as_doc_retriever(corpus, `*`, mode='hybrid', surfaces=None, \*\*search_kw)

Adapt an `ir` corpus to `ef`’s retriever contract.

Returns a callable `retriever(query, *, limit=10) -> [artifact_id, …]` —
bare doc-id strings, best-ranked first, one per artifact. That is exactly
what `ef.evaluation.evaluate_retrieval()` consumes (it maps a bare
string straight to a document id), so the returned callable can be handed to
`ef` with no further adaptation.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – an [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) or a registered corpus *name*.
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode — `"dense"` / `"lexical"` / `"hybrid"`.
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict to these surface kinds (e.g. `{"description"}`).
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword (`filter`,
    `rrf_k`, `rerank`, `bm25`, …).
* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.eval.calibrate_min_score(corpus, cases, `*`, mode='hybrid', k=10, surfaces=None, sensitivity_weight=0.5, floor_grid=None, persist=False, \*\*search_kw)

Calibrate the absolute abstention `min_score` floor for one `mode`.

Retrieves `k` candidates per case **once** (reusing [`evaluate_selection()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection)’s
retrieval pass), then treats floor-picking as a 1-D separation between the
*in-scope* top scores (gold-bearing cases whose gold reached the candidates)
and the *out-of-scope* top scores (empty-gold abstention cases). The floor
that best separates them — by `w·sensitivity + (1−w)·specificity` — is the
calibrated `min_score`.

`cases` must contain **both** gold-bearing and abstention cases; with only
one class the floor is undefined (`min_score=None`, `reason` records which
class was missing). Generate abstention cases with [`ir.eval_gen`](_autosummary/ir.eval_gen.html.md#module-ir.eval_gen) (its
`abstention` slice) — this module does not synthesize them.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – an [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) or a registered corpus *name*.
  * **cases** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]) – mixed [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s (gold-bearing + abstention).
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode to calibrate (a floor is mode-specific).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – candidate depth retrieved before selection (match your `discover` k).
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict retrieval to these surface kinds.
  * **sensitivity_weight** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – `w` in the pick objective (see
    [`DFLT_CALIB_SENSITIVITY_WEIGHT`](_autosummary/ir.eval.html.md#ir.eval.DFLT_CALIB_SENSITIVITY_WEIGHT)); `0.5` is balanced.
  * **floor_grid** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – candidate floors to evaluate; default derives them from the
    observed top scores (midpoints between adjacent values + the
    commit-all / abstain-all extremes), which is exact for a 1-D split.
  * **persist** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – when True, [`MinScoreCalibration.save()`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration.save) the result on the
    corpus so `discover(min_score="auto")` will load it.
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword.
* **Return type:**
  [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration)
* **Returns:**
  a [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration).

### ir.eval.compare_indexings(corpora, cases, `*`, themes, probes, k=20, named_sets=None, mode='hybrid', rank_depth=1000, gains={'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0}, surfaces=None, search_kw_by_label=None, \*\*search_kw)

A/B (or N-way) regression gate over indexing / embedder configurations.

`corpora` maps a label -> a built corpus (an `ef` instruction-tuned-embedder
corpus or an `ir` deps-as-text corpus is just another entry — the harness is
embedder-agnostic). For each `(label, theme)` it computes graded nDCG@k (via
[`to_graded_qrels()`](_autosummary/ir.eval.html.md#ir.eval.to_graded_qrels) + `ef.evaluation.ndcg_at_k`), the named-set FP-rate /
hard-positive recall@k (when `named_sets` is given), and the rank+score of
every named FP/FN id — so a change’s effect is quantified *per package*.
`probes` supplies the per-theme query text (normally loaded from the JSONL
`__meta__` via [`read_package_meta()`](_autosummary/ir.eval.html.md#ir.eval.read_package_meta)). The first label is the baseline
that [`ComparisonReport.regressions()`](_autosummary/ir.eval.html.md#ir.eval.ComparisonReport.regressions) compares against. Each ranking is
fetched once to depth `rank_depth` (deep enough that even a buried named id
gets a real rank) and sliced at `k` for the `@k` metrics.

`search_kw_by_label` overrides search settings per label, on top of the
shared `mode` / `surfaces` / `**search_kw`: map one corpus under several
labels to compare *search* configurations rather than indexings, e.g.
`{"deps x2": {"surface_weights": {"deps": 2.0}}}`. Any
[`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword except `k` (the depth is `rank_depth`)
and `per_artifact` (rankings are per artifact).

A `corpora` value may instead be a [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever), a callable
`(probe, *, k) -> hits` (best first), for an arm that is not one
[`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) call: flat hits fused with a
`ir.traverse.traverse()` walk, a multi-query pool, an agent’s pipeline, or
simply `ir.as_retriever(corpus, ...)`. Its hits are de-duplicated (first
occurrence wins) and cut to `rank_depth`, then scored the same way. The search
settings above do not apply to it, so naming it in `search_kw_by_label`
raises.

* **Return type:**
  [`ComparisonReport`](_autosummary/ir.eval.html.md#ir.eval.ComparisonReport)

### ir.eval.corpus_artifact_ids(corpus)

The set of `artifact_id`s present in a built corpus.

* **Return type:**
  [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.eval.derive_named_sets(cases, theme, `*`, observed_floor, gains={'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0})

Derive the [`NamedSets`](_autosummary/ir.eval.html.md#ir.eval.NamedSets) for `theme` deterministically from labels.

`distractors` = non-relevant (`none`/`tangential`) packages whose frozen
`observed` score for the theme is at or above `observed_floor` (they
ranked high enough to pollute the top-`k`) — unless a case carries an
explicit cached `is_distractor[theme]`, which then overrides the
observed-floor rule. `hard_positives` = relevant (`core`/`strong`)
packages flagged `thin_description` (the ones a description+README index
struggles to surface). Both lists are de-duplicated and sorted, so the result
is a stable, committable artifact.

* **Return type:**
  [`NamedSets`](_autosummary/ir.eval.html.md#ir.eval.NamedSets)

### ir.eval.distractor_curve_from_cases(source, cases, \*\*kwargs)

Convenience: a distractor curve over a source’s scope from single-gold cases.

Probes are the single-gold cases (`(query, gold[0])`); the source’s
`scope` is the distractor pool and its `indexing_strategy` is reused
unless a `strategy` is passed in `kwargs`. For a registered corpus that is without
the synopses of its policy: each point builds an index, and none may call an LLM.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.eval.distractor_robustness_curve(scope, probes, `*`, strategy=None, embedder='light', mode='dense', sizes=(1, 4, 8, 16, 32, 64, 128), trials=20, seed=0, k=1)

Retrieval accuracy as the catalog grows — the needle-in-a-haystack curve.

For each catalog size `N` and each `(query, gold_id)` probe, build many
`N`-artifact sub-corpora (the gold artifact plus `N−1` distractors
sampled from `scope`) and measure how often the gold artifact lands in the
top `k`. The accuracy at each `N` is averaged over the probes and over
`trials` random distractor draws. `N=1` is the trivial anchor (gold
alone) and is always 1.0; a steep decline as `N` grows is the signature of
retrieval that does not discriminate.

Sub-corpora are built in-memory with the `"light"` (numpy-only) embedder
by default, so the curve is fast and offline; pass `embedder="default"`
(and `mode="hybrid"`) to measure the production configuration.

Sizes larger than the corpus are **capped** at `len(scope)` (the largest
catalog the pool can fill) and de-duplicated, so the returned keys are the
catalog sizes actually built — the x-axis never claims an `N` larger than
the corpus could supply.

* **Parameters:**
  * **scope** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]) – the full `{artifact_id: raw}` pool to draw the catalog from.
  * **probes** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – `(query, gold_id)` pairs; `gold_id` must be a key of `scope`.
  * **strategy** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – the [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) to index with
    (default [`WholeText`](_autosummary/ir.strategy.html.md#ir.strategy.WholeText)).
  * **embedder** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – embedder spec for the sub-corpora.
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode for the probe searches.
  * **sizes** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – the catalog sizes to sweep (capped at `len(scope)`, deduped).
  * **trials** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – random distractor draws averaged per size (a size that consumes
    the whole pool has no sampling freedom, so it runs a single trial).
  * **seed** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – base RNG seed (reproducible; varied per size).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – the top-`k` the gold must reach to count as a hit.
* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`float`](https://docs.python.org/3/builtins/functions.html#float)]
* **Returns:**
  `{N: accuracy}` for each *achievable* `N` (the requested sizes capped
  at `len(scope)` and de-duplicated).

### ir.eval.evaluate_discovery(corpus, cases, `*`, k_values=(1, 5, 10), primary_k=10, metrics=('ndcg', 'recall', 'precision', 'mrr', 'map'), mode='hybrid', surfaces=None, abstain_threshold=None, \*\*search_kw)

Score a corpus against `cases` — metrics, failure taxonomy, abstention.

Runs retrieval **once per case** and, from each ranking, computes the
`ef.evaluation` metric primitives (so the numbers match the pure-`ef`
path) *and* the capability-discovery extras in one pass.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – an [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) or a registered corpus *name*.
  * **k_values** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – rank cutoffs to report (`primary_k` is always included).
  * **primary_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – the cutoff the headline `primary` reports at.
  * **metrics** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – which `ef` metrics to compute (`ndcg` / `recall` /
    `precision` / `mrr` / `map`).
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode passed to [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict to these surface kinds.
  * **abstain_threshold** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – if given, an abstention case is scored *correct* when
    the top hit’s score is below this threshold (a retrieval-side proxy
    for “no artifact applies”); leave `None` to only count abstention
    cases without scoring them.
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword.
* **Return type:**
  [`DiscoveryReport`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryReport)
* **Returns:**
  a [`DiscoveryReport`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryReport). If no case carries gold (an empty or
  all-abstention set) the retrieval metrics are omitted — `report.primary`
  is `None` — but the taxonomy and abstention counts are still returned
  (unlike [`retrieval_report()`](_autosummary/ir.eval.html.md#ir.eval.retrieval_report), which raises `ValueError` on that
  input).

### ir.eval.evaluate_named_sets(corpus, named_sets, theme=None, `*`, probe, mode='hybrid', k=10, surfaces=None, \*\*search_kw)

Score one theme’s named distractor / hard-positive sets with a single probe.

Runs the theme `probe` once, takes the per-artifact ranking, and reports the
distractor false-positive rate and hard-positive recall at `k` — plus the
distractor ids actually seen in the top-`k` and the hard-positives missed, so
a number is always auditable back to specific packages. `theme` defaults to
`named_sets.theme` (the only thing it labels); pass it only to override.

* **Return type:**
  [`NamedSetReport`](_autosummary/ir.eval.html.md#ir.eval.NamedSetReport)

### ir.eval.evaluate_selection(corpus, cases, `*`, strategy='conservative', mode='hybrid', k=10, surfaces=None, max_k=3, rel=0.9, gap_ratio=0.5, min_score=None, \*\*search_kw)

Score a selector against `cases` — selection quality, isolated.

Retrieves `k` candidates per case (the window the selector sees), commits
with `ir.select.select()`, and scores the *commit*. The key number,
[`SelectionReport.conditional_commit_rate`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport.conditional_commit_rate), conditions on retrieval
having surfaced the gold among those `k` — so a low value means the
*selector* dropped a gold it was shown, not that retrieval missed it.

`k` is the candidate window; hold it equal to the `k` used with
[`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery) to compare the two stages on the same footing.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – an [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) or a registered corpus *name*.
  * **cases** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]) – the [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s (gold-bearing and/or abstention).
  * **strategy** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – selection strategy (see `ir.select.select()`).
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode for retrieval.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – candidate depth retrieved before selection.
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict retrieval to these surface kinds.
  * **max_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – selection parameters.
  * **rel** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – selection parameters.
  * **gap_ratio** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – selection parameters.
  * **min_score** ([`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – selection parameters.
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword.
* **Return type:**
  [`SelectionReport`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport)
* **Returns:**
  a [`SelectionReport`](_autosummary/ir.eval.html.md#ir.eval.SelectionReport).

### ir.eval.fp_rate_on_distractors(ranking, distractor_ids, `*`, k)

Fraction of named distractors that appear in the top-`k` of `ranking`.

A distractor surfacing in the committed top-`k` is a false positive; this is
the rate over the named set (`0.0` when the set is empty). Duplicate ids are
counted once.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### ir.eval.level_histogram(cases, theme)

Count of artifacts at each level for `theme` (every level represented).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### ir.eval.load_calibration(corpus, mode, `*`, rerank=None, rerank_text='surface', rerank_max_chars=2000, fusion=None, surface_weights=None)

Load a persisted [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration) for `(corpus, mode)`.

`rerank` / `rerank_text` select the floor calibrated for a reranked search
(same values as [`ir.search()`](_autosummary/ir.html.md#ir.search)); the default is the first-stage floor.

Returns `None` when no calibration has been stored for that mode. Does not
validate the embedder stamp — that staleness check lives at the
`discover(min_score="auto")` boundary, which knows the live corpus’s
embedder id.

* **Return type:**
  [`MinScoreCalibration`](_autosummary/ir.eval.html.md#ir.eval.MinScoreCalibration) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.eval.load_cases(path)

Read [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s from a JSONL file (skips a `__meta__` header).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]

### ir.eval.load_package_cases(path)

Read [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)s from JSONL (skips a `__meta__` header).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)]

### ir.eval.read_package_meta(path)

Return the `__meta__` header dict from a package-cases JSONL (`{}` if absent).

The header carries the per-theme probe text (`probes`) and the corpus
signature the labels were frozen against — everything [`compare_indexings()`](_autosummary/ir.eval.html.md#ir.eval.compare_indexings)
needs that is not on a per-artifact case.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.eval.recall_on_hard_positives(ranking, hard_positive_ids, `*`, k)

Fraction of named hard-positives in the top-`k` (duplicate ids counted once).

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### ir.eval.retrieval_report(corpus, cases, `*`, k_values=(1, 5, 10), metrics=('ndcg', 'recall', 'precision', 'mrr', 'map'), mode='hybrid', surfaces=None, limit=None, \*\*search_kw)

Score a corpus’s retrieval against the cases — the pure-`ef` path.

A thin wrapper that builds the retriever adapter and hands it, with the
cases’ `(queries, qrels)`, to `ef.evaluation.evaluate_retrieval()`.
Returns its `ef.evaluation.RetrievalEvalReport` (`.primary` is mean
[NDCG@10](mailto:NDCG@10)). Use this to A/B configurations — dense vs hybrid, with vs without
a reranker — on the standard BEIR/MTEB metrics.

For the richer report (taxonomy + abstention) use [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery).

* **Raises:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – if no case carries gold (`ef` requires at least one
      positively-judged query). [`evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery) instead
      tolerates an all-abstention set — the two paths differ only on that
      degenerate input.
* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.eval.save_cases(cases, path, `*`, meta=None)

Write `cases` to a JSONL file (one case per line).

An optional `meta` mapping is written as a leading `{"__meta__": …}`
line — the natural home for a corpus-version anchor that pins the cases to
the corpus snapshot they were generated against.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.eval.save_package_cases(cases, path, `*`, meta=None)

Write [`PackageRelevanceCase`](_autosummary/ir.eval.html.md#ir.eval.PackageRelevanceCase)s to JSONL (mirrors [`save_cases()`](_autosummary/ir.eval.html.md#ir.eval.save_cases)).

`meta` is written as a leading `{"__meta__": …}` line — the home for the
per-theme probe text (`probes`) and the corpus signature
([`ir.eval_gen.corpus_signature()`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.corpus_signature)) that pin the labels to a corpus snapshot.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.eval.score_ranking(ranking, cases, theme, `*`, k, named_sets=None, scores=None, gains={'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0})

One theme ranking’s graded metrics, and where each named id landed.

The per-ranking half of [`compare_indexings()`](_autosummary/ir.eval.html.md#ir.eval.compare_indexings), for scoring a ranking made
any other way. Returns `(row, named)`: `row` is `{"ndcg"}` (graded nDCG@k
over the cases’ [`LEVEL_GAINS`](_autosummary/ir.eval.html.md#ir.eval.LEVEL_GAINS)) plus, with `named_sets`, `"fp_rate"`
and `"hard_positive_recall"` at `k`; `named` maps every named distractor
and hard positive to `{"role", "rank", "score"}` (rank 1-based, `0` when
absent; score from `scores`, else `None`). A repeated id counts at its first
position.

```pycon
>>> cases = [PackageRelevanceCase("a", {"t": "core"}),
...          PackageRelevanceCase("b", {"t": "none"})]
>>> row, named = score_ranking(["b", "a"], cases, "t", k=5,
...                            named_sets=NamedSets("t", distractors=("b",)))
>>> round(row["ndcg"], 4), row["fp_rate"], named["b"]["rank"]
(0.6309, 1.0, 1)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

### ir.eval.sweep_selector(corpus, cases, `*`, strategy='conservative', mode='hybrid', k=10, surfaces=None, max_k_grid=(1, 2, 3, 5, 8), rel_grid=(0.4, 0.5, 0.6, 0.7, 0.8, 0.9), min_score_grid=(None,), gap_ratio=0.5, objective='selection_f1', \*\*search_kw)

Tune the selector: score a grid of commit knobs against the cases.

The selection defaults (`DFLT_MAX_K`,
`DFLT_REL_THRESHOLD`) were tuned on real corpora (see
ir_06), not guessed. This sweeps `max_k × rel × min_score` and scores each
cell with [`evaluate_selection()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_selection)’s exact metric, so the right defaults
for a *given* corpus can be read off empirically (precision vs recall vs
commit size) rather than assumed.

Retrieval is run **once per case** (selector parameters do not change the
ranking) and the cached candidates are reused across the whole grid, so a
6×5 grid costs one retrieval pass, not thirty.

* **Parameters:**
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – an [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) or a registered corpus *name*.
  * **cases** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]) – the [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s to score against.
  * **strategy** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the selection strategy held fixed across the grid (the swept
    knobs are `conservative`’s; a non-`conservative` strategy that
    ignores some knobs simply yields duplicate rows).
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – ranking mode for retrieval.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – candidate depth retrieved before selection (the selector’s window).
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict retrieval to these surface kinds.
  * **min_score_grid** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`float`](https://docs.python.org/3/builtins/functions.html#float) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – the axes of the sweep.
  * **gap_ratio** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – held fixed (used only by the `score_gap` strategy).
  * **objective** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the default metric [`SelectionSweep.best()`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep.best) optimizes.
  * **\*\*search_kw** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – any other [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) keyword.
* **Return type:**
  [`SelectionSweep`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep)
* **Returns:**
  a [`SelectionSweep`](_autosummary/ir.eval.html.md#ir.eval.SelectionSweep) (`.best()` / `.frontier()` / `.table()` /
  `.to_dict()`).

### ir.eval.to_graded_qrels(cases, theme, `*`, probe=None, gains={'core': 3.0, 'none': 0.0, 'strong': 2.0, 'tangential': 0.0, 'uses-tools': 1.0}, query_id=None)

Build `ef`’s **graded** `(queries, qrels)` for one `theme`.

Unlike [`to_qrels()`](_autosummary/ir.eval.html.md#ir.eval.to_qrels) (which hardcodes grade `1`), every positive artifact
is judged at its graded [`LEVEL_GAINS`](_autosummary/ir.eval.html.md#ir.eval.LEVEL_GAINS) value, so graded gains reach
`ef.evaluation`’s nDCG with zero `ef` change. There is exactly **one**
query per theme (the theme *probe*); `qrels` maps it to `{artifact_id:
gain}` for every artifact with a positive gain. Non-positive
(`none`/`tangential`) artifacts are omitted, matching `ef`’s
judged-positive qrels convention.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]]

### ir.eval.to_qrels(cases, `*`, grade=1.0)

Build `ef`’s `(queries, qrels)` from the gold-bearing cases.

Abstention cases (empty `gold`) are skipped — `ef`’s retrieval metrics
require at least one positively-judged document per query. Query ids are
derived from each case’s position so they stay stable across the gap left
by skipped abstention cases.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]]

### ir.eval.validate_cases(corpus, cases)

Gold ids a case references that are absent from the corpus.

Returns `{case_index: [missing_artifact_id, …]}` for every case whose gold
has drifted out of the corpus (an empty dict means the cases are aligned).
The eval corpora are live and machine-specific, so a committed case file can
quietly fall out of sync; run this before trusting a report.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]


# _autosummary/ir.eval_gen.html.md

# ir.eval_gen

LLM-backed generation of evaluation cases for [`ir.eval`](_autosummary/ir.eval.html.md#module-ir.eval).

This is the **build-time** companion to the offline scoring harness: it turns a
corpus into a set of [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)s by *back-translation* —
given a capability’s description, ask an LLM for the user intents that should
route to it. The artifact’s id is the free ground-truth label.

Two ideas make the generated set honest:

- **Name masking.** The artifact’s *name* is stripped from the description
  *before* it is shown to the generator (and any output that still leaks the
  name is dropped). Otherwise a lexical retriever (the BM25 leg of hybrid) would
  trivially match query→gold on surface name overlap and inflate scores. Many
  real descriptions contain their own name, so masking the **input** — not just
  filtering the output — is what matters.
- **An abstention slice.** A fraction of cases are “no artifact applies” intents
  (empty `gold`), so the eval can measure correct refusal, not just hits.

The LLM is **injected** (`query_generator` / `abstention_generator` callables),
so the generation *logic* — masking, gold assignment, the leakage guard, the
abstention fraction — is fully testable with a deterministic stub and no network.
The default generators are built lazily on `aix` (`aix.prompt_func`, the
multi-provider LLM facade), so `import ir.eval_gen` stays cheap and offline;
`aix` is only imported when you actually generate with the real LLM.

The output is plain [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase) data — freeze it with
[`ir.eval.save_cases()`](_autosummary/ir.eval.html.md#ir.eval.save_cases) (stamping [`corpus_signature()`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.corpus_signature) into the
`__meta__` header) and score it with [`ir.eval`](_autosummary/ir.eval.html.md#module-ir.eval). Generation needs a model;
scoring never does.

Quick start:

```default
import ir
from ir import eval_gen as eg

source = ir.CorpusSource.from_skills()
cases = eg.build_eval_set(source, k=5, corpus_name="skills")   # uses aix
from ir.eval import save_cases
save_cases(cases, "skills_eval.jsonl",
           meta={"corpus": "skills", "corpus_signature": eg.corpus_signature(source)})
```

### Module Attributes

| [`DFLT_QUERIES_PER_ARTIFACT`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.DFLT_QUERIES_PER_ARTIFACT)   | Queries generated per artifact by default.                                |
|------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`DFLT_ABSTENTION_FRAC`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.DFLT_ABSTENTION_FRAC)        | Target share of the case set that is abstention ("no artifact applies").  |
| [`DFLT_MIN_DESCRIPTION_CHARS`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.DFLT_MIN_DESCRIPTION_CHARS)  | Minimum description length (chars) for an artifact to be back-translated. |
| [`NAME_PLACEHOLDER`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.NAME_PLACEHOLDER)            | What a masked name is replaced with in a description / query.             |
| [`DFLT_ABSTENTION_THEME`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.DFLT_ABSTENTION_THEME)       | Default theme used when generating abstention ("out of scope") intents.   |
| [`QueryGenerator`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.QueryGenerator)              | `(description, *, n) -> list[str]` (n candidate intents).                 |
| [`AbstentionGenerator`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.AbstentionGenerator)         | `(*, n, theme) -> list[str]` (n out-of-scope intents).                    |

### Functions

| [`build_eval_set`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.build_eval_set)(source, \*[, k, ...])               | Generate a full eval set — gold cases plus an abstention slice.      |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------|
| [`corpus_signature`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.corpus_signature)(source_or_corpus)                 | A short, order-independent hash of a corpus's artifact ids.          |
| [`generate_abstention_cases`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.generate_abstention_cases)(n, \*[, generator, ...]) | Generate `n` abstention cases — out-of-scope intents (empty `gold`). |
| [`generate_cases`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.generate_cases)(source, \*[, k, mask_names, ...])   | Back-translate a corpus source into gold-bearing `DiscoveryCase`s.   |
| [`make_default_abstention_generator`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.make_default_abstention_generator)(\*[, prompt])    | Build the default abstention generator on `aix` (lazy import).       |
| [`make_default_query_generator`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.make_default_query_generator)(\*[, prompt])         | Build the default back-translation generator on `aix` (lazy import). |
| [`mask_name`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.mask_name)(text, name, \*[, placeholder])           | Replace occurrences of `name` in `text` with `placeholder`.          |

### ir.eval_gen.AbstentionGenerator

`(*, n, theme) -> list[str]` (n out-of-scope intents).

* **Type:**
  An abstention generator

alias of `Callable`[[…], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.eval_gen.DFLT_ABSTENTION_FRAC *= 0.15*

Target share of the case set that is abstention (“no artifact applies”).

### ir.eval_gen.DFLT_ABSTENTION_THEME *= 'software developer tools'*

Default theme used when generating abstention (“out of scope”) intents.

### ir.eval_gen.DFLT_MIN_DESCRIPTION_CHARS *= 20*

Minimum description length (chars) for an artifact to be back-translated.

### ir.eval_gen.DFLT_QUERIES_PER_ARTIFACT *= 5*

Queries generated per artifact by default.

### ir.eval_gen.NAME_PLACEHOLDER *= 'this capability'*

What a masked name is replaced with in a description / query.

### ir.eval_gen.QueryGenerator

`(description, *, n) -> list[str]` (n candidate intents).

* **Type:**
  A query generator

alias of `Callable`[[…], [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.eval_gen.build_eval_set(source, `*`, k=5, abstention_frac=0.15, query_generator=None, abstention_generator=None, theme='software developer tools', corpus_name=None, \*\*gen_kwargs)

Generate a full eval set — gold cases plus an abstention slice.

The abstention count is chosen so abstention cases make up (at least)
`abstention_frac` of the returned set: `ceil(frac * G / (1 - frac))` for
`G` gold cases. Extra `gen_kwargs` flow to [`generate_cases()`](_autosummary/ir.eval_gen.html.md#ir.eval_gen.generate_cases)
(`mask_names`, `min_chars`, `max_artifacts`, `describe`).

* **Raises:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – if `abstention_frac` is outside `[0, 1)` (`frac=0`
      means no abstention slice) or `k` is less than 1.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]

### ir.eval_gen.corpus_signature(source_or_corpus)

A short, order-independent hash of a corpus’s artifact ids.

Stamp this into a case file’s `__meta__` header so a frozen eval set can be
checked against the (live, machine-specific) corpus it was generated from.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.eval_gen.generate_abstention_cases(n, `*`, generator=None, theme='software developer tools', corpus_name=None)

Generate `n` abstention cases — out-of-scope intents (empty `gold`).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]

### ir.eval_gen.generate_cases(source, `*`, k=5, mask_names=True, query_generator=None, describe=None, min_chars=20, max_artifacts=None, corpus_name=None)

Back-translate a corpus source into gold-bearing `DiscoveryCase`s.

For each artifact in `source.scope` (id → raw), extract a description,
mask the artifact’s name out of it, ask `query_generator` for `k` user
intents, and emit one case per surviving intent (gold = the artifact id).
Intents that still leak the name are dropped; artifacts whose description is
shorter than `min_chars` are skipped (and the count is warned, never
silently dropped).

* **Parameters:**
  * **source** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – a [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource) (anything with `.items()`).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – intents to request per artifact.
  * **mask_names** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – scrub the artifact name from the description before
    generating, and drop any generated intent that still contains it.
  * **query_generator** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]]) – `(description, *, n) -> [intent, …]`. Defaults to the
    `aix`-backed back-translator (built lazily; needs a model).
  * **describe** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – `raw -> description` (default: the `description` / `text`
    field, else the joined string fields).
  * **min_chars** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – skip artifacts whose description is shorter than this.
  * **max_artifacts** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – cap how many artifacts to process (for a quick/cheap run);
    when set, artifacts are taken in sorted-id order so the subset is
    deterministic even for filesystem-ordered (`dol`-backed) scopes.
  * **corpus_name** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – stamped on each case’s `corpus` field.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase)]
* **Returns:**
  the generated gold cases.
* **Raises:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – if `k` is less than 1.

### ir.eval_gen.make_default_abstention_generator(`*`, prompt='You are generating "no applicable tool" cases for a tool-retrieval evaluation.\\n\\nThe tool catalog is about: {theme}.\\n\\nWrite {n} natural, plausible user requests that such a catalog should NOT be able\\nto satisfy because they fall outside its scope.\\nOne request per line. No numbering, no quotes, no extra commentary.\\n', \*\*prompt_function_kwargs)

Build the default abstention generator on `aix` (lazy import).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.eval_gen.make_default_query_generator(`*`, prompt='You are generating evaluation data for a tool-retrieval system.\\n\\nBelow is a description of a capability (its name has been hidden on purpose):\\n\\n{description}\\n\\nWrite {n} natural, varied user requests that this capability should handle.\\nRules:\\n- Do NOT mention any tool, function, skill, or package name.\\n- Vary phrasing, specificity, and the implied (not explicit) parameters.\\n- One request per line. No numbering, no quotes, no extra commentary.\\n', \*\*prompt_function_kwargs)

Build the default back-translation generator on `aix` (lazy import).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.eval_gen.mask_name(text, name, `*`, placeholder='this capability')

Replace occurrences of `name` in `text` with `placeholder`.

Matches the name as a contiguous phrase tolerant of the separator between its
tokens (`"ci-advisor"` / `"ci advisor"` / `"ci_advisor"` all match),
case-insensitively and whole-word (a short token like `"ci"` does not blast
through `"specific"`). If `placeholder` would itself match the name, a
neutral alternate is used so the masked text is not self-referential. Used to
scrub the artifact name out of a description *before* it is generated from.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.find.html.md

# ir.find

`find`: scoped, federated search for people and assistants, with a query log.

`ir.select.discover()` is the engine an agent calls when it already knows which
corpora to search. People and assistants ask “find X among my things”, name no corpora,
and need to be told when a search failed. [`find()`](_autosummary/ir.find.html.md#ir.find.find) is that facade:

1. resolve **scopes** (`repos`, `packages`, …) to corpora ([`ir.scopes`](_autosummary/ir.scopes.html.md#module-ir.scopes)),
   skipping, and naming, those not built on this machine;
2. run federated `discover` over the built ones (rank fusion across sources);
3. **merge** hits that are the same thing seen from two corpora (a package and its
   GitHub repository) into one result carrying both ids;
4. **order** them in tiers ([`ir.tiers`](_autosummary/ir.tiers.html.md#module-ir.tiers)): the thing whose id was typed first;
5. write one **query-log** record ([`ir.query log`](_autosummary/ir.querylog.html.md#module-ir.querylog)), whose id the
   output prints so a miss can be reported with `ir feedback`.

Each step is a keyword seam with a working default: `open_corpus=` (which corpora
are built), `search=` (the federated engine), `formulate=` (query variants: the
synonym ledger, identity while it is empty), `merge=` (what counts as the same
thing), `order=` (what goes first), `log=` (where records go; `None` logs nothing).

[`evaluate_find()`](_autosummary/ir.find.html.md#ir.find.evaluate_find) scores `find` on a case file (`query`, optional `scope`,
`gold` ids in order) with MRR and recall@k, so each fix to scopes, synonyms or
indexes is measured before and after. `ir eval find CASES` runs it.

### Module Attributes

| [`DFLT_K`](_autosummary/ir.find.html.md#ir.find.DFLT_K)                 | few enough to read on a phone, enough to see a near miss.                             |
|-------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`DFLT_FETCH_FACTOR`](_autosummary/ir.find.html.md#ir.find.DFLT_FETCH_FACTOR)      | merging a package with its repository frees slots, which deeper candidates then fill. |
| [`MIN_FETCH`](_autosummary/ir.find.html.md#ir.find.MIN_FETCH)              | Candidates fetched per corpus at least, however few results are asked for.            |
| [`LOCAL_PATH_KEYS`](_autosummary/ir.find.html.md#ir.find.LOCAL_PATH_KEYS)        | Metadata keys naming a local filesystem location for a hit.                           |
| [`LINK_KEYS`](_autosummary/ir.find.html.md#ir.find.LINK_KEYS)              | Metadata keys naming a web link for a hit.                                            |
| [`DFLT_BUDGET_S`](_autosummary/ir.find.html.md#ir.find.DFLT_BUDGET_S)          | no limit).                                                                            |
| [`DFLT_MODE`](_autosummary/ir.find.html.md#ir.find.DFLT_MODE)              | Ranking mode for a corpus whose scope names none.                                     |
| [`DFLT_DESCRIPTION_CHARS`](_autosummary/ir.find.html.md#ir.find.DFLT_DESCRIPTION_CHARS) | Longest one-line description printed per hit.                                         |
| [`FRONTMATTER_HEAD_BYTES`](_autosummary/ir.find.html.md#ir.find.FRONTMATTER_HEAD_BYTES) | Bytes read from the head of a file to find its frontmatter.                           |
| [`SHIPPED_CASES`](_autosummary/ir.find.html.md#ir.find.SHIPPED_CASES)          | public examples only.                                                                 |

### Functions

| [`add_find_case`](_autosummary/ir.find.html.md#ir.find.add_find_case)(path, query, gold, \*[, scope, ...])   | Append a case (one target: `gold`'s aliases) unless `query` is one already.                                                                                       |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`cases_path`](_autosummary/ir.find.html.md#ir.find.cases_path)(cases)                                    | `"shipped"` / `"local"` or a path, as a path.                                                                                                                     |
| [`corpus_modes`](_autosummary/ir.find.html.md#ir.find.corpus_modes)(corpora, \*, scopes, kinds[, mode])     | `{corpus: mode}`: `mode` when given, else its scope's `mode`, else hybrid.                                                                                        |
| [`drop_excluded`](_autosummary/ir.find.html.md#ir.find.drop_excluded)(hits, patterns)                        | Hits whose local path is not under an excluded pattern, and how many were dropped.                                                                                |
| [`evaluate_find`](_autosummary/ir.find.html.md#ir.find.evaluate_find)(cases, \*[, k, find])                  | Score `find` on `cases` (MRR, recall@1, recall@k over targets); nothing is logged.                                                                                |
| [`federated_discover`](_autosummary/ir.find.html.md#ir.find.federated_discover)(corpora, query, \*, k, ...)       | The default engine: federated `ir.select.discover()`, a ranked top-k commit.                                                                                      |
| [`find`](_autosummary/ir.find.html.md#ir.find.find)(query, \*[, scope, k, caller, session, ...])    | Find `query` among the corpora of `scope` (default: the configured scopes).                                                                                       |
| [`find_by_id`](_autosummary/ir.find.html.md#ir.find.find_by_id)(query, corpora, \*, kinds[, ...])         | The things of `corpora` whose full id was typed.                                                                                                                  |
| [`frontmatter_description`](_autosummary/ir.find.html.md#ir.find.frontmatter_description)(text)                        | The `description` of a Markdown file's YAML frontmatter (`""` if none).                                                                                           |
| [`git_origin`](_autosummary/ir.find.html.md#ir.find.git_origin)(path)                                     | `owner/name` (lowercased) of a checkout's `origin` remote, if it is on GitHub.                                                                                    |
| [`has_find_case`](_autosummary/ir.find.html.md#ir.find.has_find_case)(path, query, \*[, scope])              | Whether the case file at `path` already holds `query` (in `scope`).                                                                                               |
| [`identity_keys`](_autosummary/ir.find.html.md#ir.find.identity_keys)(hit)                                   | Keys under which two hits are the same thing: a local directory, a GitHub repo or issue.                                                                          |
| [`live_redactor`](_autosummary/ir.find.html.md#ir.find.live_redactor)(corpus)                                | What to apply to text read from a source file of `corpus` before showing it.                                                                                      |
| [`load_find_cases`](_autosummary/ir.find.html.md#ir.find.load_find_cases)(cases)                               | Read a find case file (JSON lines: `{"query", "gold", "scope"?, "note"?}`).                                                                                       |
| [`local_cases_path`](_autosummary/ir.find.html.md#ir.find.local_cases_path)()                                   | An install's own find cases: `<data dir>/find_cases.jsonl`.                                                                                                       |
| [`merge_same_thing`](_autosummary/ir.find.html.md#ir.find.merge_same_thing)(hits, \*[, keys])                   | Collapse hits that share an identity key; each result keeps its best rank.                                                                                        |
| [`open_built_corpus`](_autosummary/ir.find.html.md#ir.find.open_built_corpus)(name)                              | The built corpus `name`, or `None` when it is not registered or not built.                                                                                        |
| [`target_ranks`](_autosummary/ir.find.html.md#ir.find.target_ranks)(hits, gold)                             | The 1-based rank of the first result holding any alias of each target (or None).                                                                                  |
| [`to_find_hit`](_autosummary/ir.find.html.md#ir.find.to_find_hit)(disclosure, \*, kinds[, redact, ...])    | A [`Disclosure`](_autosummary/ir.html.md#ir.Disclosure) as a [`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit) (kind from its corpus). |

### Classes

| [`FindCase`](_autosummary/ir.find.html.md#ir.find.FindCase)(query, gold[, scope, note])            | A query, its scope (`None`: the default scopes) and its gold targets in order.                                          |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| [`FindEvalReport`](_autosummary/ir.find.html.md#ir.find.FindEvalReport)(k, mrr, recall_at_1, ...)        | MRR and recall@k of `find` over the scored cases, with each case's first rank.                                          |
| [`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit)(id, kind, title[, description, ...])    | One result: possibly several hits (one per corpus) for the same thing.                                                  |
| [`FindResult`](_autosummary/ir.find.html.md#ir.find.FindResult)(query, query_id, hits, outcome, ...) | What [`find()`](_autosummary/ir.find.html.md#ir.find.find) returns; `str()` is the human rendering, `to_dict()` JSON. |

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

What [`find()`](_autosummary/ir.find.html.md#ir.find.find) returns; `str()` is the human rendering, `to_dict()` JSON.

`strength` says, for each corpus where something was found, whether its best match is
good enough: `{corpus: {"weak": bool or None, "top_score": float or None, "floor":
float or None}}`. `weak` is `None` when there is no telling, which is not the same
as good: the corpus has no floor for its scores ([`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score)),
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
[`ir.querylog.JsonlLog`](_autosummary/ir.querylog.html.md#ir.querylog.JsonlLog)). Returns whether a case was added.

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
projects folder (`~/.config/ir/exclude`, [`ir.config.excluded_patterns()`](_autosummary/ir.config.html.md#ir.config.excluded_patterns)):
what must never be indexed must not be shown either, even from a stale index.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### ir.find.evaluate_find(cases, \*, k=8, find=<function find>, \*\*find_kw)

Score `find` on `cases` (MRR, recall@1, recall@k over targets); nothing is logged.

A result counts for a target when it carries any of the target’s aliases, so a
package and its repository, merged or not, are one target found once. Scopes get
no time budget unless `budget_s` is passed: an eval measures ranking, not load.
Queries are not expanded from the synonym ledger unless `formulate` is passed,
so the numbers do not depend on an install’s ledger. A case naming an unknown
scope is listed as unscored, not raised.

* **Return type:**
  [`FindEvalReport`](_autosummary/ir.find.html.md#ir.find.FindEvalReport)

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
the scope’s `budget_s`, else [`DFLT_BUDGET_S`](_autosummary/ir.find.html.md#ir.find.DFLT_BUDGET_S); `0`: no limit). A scope
over its budget is named in `timed_out` and not waited on. Hits whose local path
matches `exclude` (default: `~/.config/ir/exclude`) are never shown.

`formulate` turns the query into the queries actually searched (fused, the
original first). The default expands it from the synonym ledger
([`ir.synonyms.make_synonym_formulator()`](_autosummary/ir.synonyms.html.md#ir.synonyms.make_synonym_formulator), re-read on each call): the query
alone while the ledger is empty or names none of its words, so the default changes
nothing until an entry exists. `None` searches the query alone. Variants used are
named in `note` and logged.

`lookup(query, corpora, kinds=...)` adds the things whose id was typed that
retrieval did not return ([`find_by_id()`](_autosummary/ir.find.html.md#ir.find.find_by_id)), from the corpora that answered;
`order` then puts them first. `None` adds nothing.

`order(query, hits)` reorders the merged results before the cut to `k`. The
default ([`ir.tiers.order_by_tiers()`](_autosummary/ir.tiers.html.md#ir.tiers.order_by_tiers)) puts first the result whose id the
query names or starts, then title matches, and leaves the rest in fused order.
`None` keeps the fused order throughout.

`audience` (`"owner"`, `"relay"` or `"public"`) says who will see the
result, and leaves out every corpus not open to them ([`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility): a corpus
nobody labelled is the owner’s). `None` leaves out none. For an audience other than
the owner the result says how many corpora were left out, not which, and gives no
detail of a failure or of the query variants; the log has them. It still names the
scopes it searched and gives the local paths of its hits.

Nothing is left out for being a weak match, it is marked: a result is `weak`, and
`strength` says of which corpora, when the best score is under the floor calibrated
for that corpus and mode. A corpus that cannot be judged is named.

`fetch_factor` times `k` candidates are read of each corpus, and at least
[`MIN_FETCH`](_autosummary/ir.find.html.md#ir.find.MIN_FETCH).

`verb` names what the search is a step of (`"related"`), for the log: such a search
is not taken for a reformulation of the one before it.

A failed search is returned (`outcome="error"`, `error`), not raised. One record
goes to `log` (default: the install’s query log; `None`: no record); its id is
`result.query_id`. A log that cannot be written never costs the search: it warns
and `query_id` is `None`.

* **Return type:**
  [`FindResult`](_autosummary/ir.find.html.md#ir.find.FindResult)

### ir.find.find_by_id(query, corpora, `*`, kinds, read_files=True)

The things of `corpora` whose full id was typed.

Retrieval can leave out the very thing that was typed (a short name matches
little text). Only a one-word query, or a word shaped like an identifier, is
looked up, so “time budget” does not fetch a thing called `time`. One ledger
read per word and corpus: no scan.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit)]

### ir.find.frontmatter_description(text)

The `description` of a Markdown file’s YAML frontmatter (`""` if none).

Reads a plain, quoted, folded (`>-`) or literal (`|`) value, on one line or
continued on indented lines, without a YAML parser. `text` must start at the
top of the file: a chunk from the middle that opens with a `---` rule is not
frontmatter, which is why [`to_find_hit()`](_autosummary/ir.find.html.md#ir.find.to_find_hit) reads the file itself first.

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
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindCase`](_autosummary/ir.find.html.md#ir.find.FindCase)]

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
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit)]

### ir.find.open_built_corpus(name)

The built corpus `name`, or `None` when it is not registered or not built.

Never creates anything: an unregistered or never-built name returns `None`
without touching the store. A
store that exists but cannot be opened raises: it is broken, not absent, and
[`find()`](_autosummary/ir.find.html.md#ir.find.find) reports it as such.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.find.target_ranks(hits, gold)

The 1-based rank of the first result holding any alias of each target (or None).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)

### ir.find.to_find_hit(disclosure, \*, kinds, redact=<function redact_secrets>, read_files=True)

A [`Disclosure`](_autosummary/ir.html.md#ir.Disclosure) as a [`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit) (kind from its corpus).

`redact` is applied to a description read from the file itself, which never went
through the build’s redaction (see [`live_redactor()`](_autosummary/ir.find.html.md#ir.find.live_redactor)). `read_files=False` reads
none: the description is then what was indexed.

* **Return type:**
  [`FindHit`](_autosummary/ir.find.html.md#ir.find.FindHit)


# _autosummary/ir.formulate.html.md

# ir.formulate

Query formulation — the Formulator seam (ir_09 §3).

Turn a user query into one or more concrete low-level queries *before* retrieval:
rewrite, expand, paraphrase, HyDE. This is the single most-acknowledged gap in
ir’s standalone retrieval — the raw query is otherwise embedded as-is — and a
good formulation lifts recall on short, identifier-heavy capability text with
**no agent and no loop**.

The seam is **opt-in and identity by default**: `ir.search(corpus, q)` with no
`formulate=` embeds `q` verbatim (exactly today’s behavior). A formulator
returns a `str` (one query) or a sequence of strings (multi-query fan-out);
when it returns several, [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) runs each and fuses the
candidate lists (best surface per artifact across all queries).

LOAD-BEARING BOUNDARY: a [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) returns **queries, never SubTasks**.
Decomposing a goal into sub-tasks + source selection is the *Planner’s* job — that
lives in the agent layer (`raglab`), not here.

[`make_llm_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.make_llm_formulator) mirrors `ir.select.make_llm_selector()`: an
injectable `rewriter` callable, built lazily on `aix` when omitted (so
importing ir stays offline), falling back to identity on any failure — a
formulator must never make retrieval *worse* than the raw query.

### Module Attributes

| [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator)                 | a query string -> one query (`str`) or several (`Sequence[str]`).                                                           |
|-----------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`FORMULATION_PROMPT`](_autosummary/ir.formulate.html.md#ir.formulate.FORMULATION_PROMPT)         | Default prompt for [`make_llm_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.make_llm_formulator) — diverse paraphrases for recall. |
| [`KEYWORD_FORMULATION_PROMPT`](_autosummary/ir.formulate.html.md#ir.formulate.KEYWORD_FORMULATION_PROMPT) | term lists for BM25 / grep, not fluent paraphrases (ir_13 §1.3).                                                            |

### Functions

| [`identity_formulator`](_autosummary/ir.formulate.html.md#ir.formulate.identity_formulator)(query)                       | The default formulator: return the query unchanged (embed it verbatim).                                             |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------|
| [`make_keyword_formulator`](_autosummary/ir.formulate.html.md#ir.formulate.make_keyword_formulator)(\*[, rewriter, n, ...])  | An LLM [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) that writes **keyword** queries for BM25 / grep. |
| [`make_llm_formulator`](_autosummary/ir.formulate.html.md#ir.formulate.make_llm_formulator)(\*[, rewriter, prompt, ...]) | An LLM-backed [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) (rewrite / expand / multi-query).         |

### ir.formulate.FORMULATION_PROMPT *= 'Rewrite the search query into {n} short, diverse alternative search queries that would retrieve the same target documents: fix typos, expand jargon, and add synonyms, but keep each a terse search phrase. One query per line, no numbering.\\n\\nQuery: {query}'*

Default prompt for [`make_llm_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.make_llm_formulator) — diverse paraphrases for recall.

### ir.formulate.Formulator

a query string -> one query (`str`) or several
(`Sequence[str]`). Identity by default; an LLM rewriter / HyDE / multi-query
producer when injected.

* **Type:**
  A formulator

alias of `Callable`[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], `str | Sequence[str]`]

### ir.formulate.KEYWORD_FORMULATION_PROMPT *= 'You are writing queries for a keyword (BM25 / grep) search, not a semantic one. For the request below, output {n} short keyword queries, one per line, no numbering. Each is a few terms that would literally appear in a matching document: spelling and morphological variants (deploy, deploys, deployment), synonyms and aliases, and the artifacts the answer would leave behind (file names, commands, identifiers, error messages). Never a sentence.\\n\\nRequest: {query}'*

term lists for BM25 / grep, not
fluent paraphrases (ir_13 §1.3).

* **Type:**
  Prompt for [`make_keyword_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.make_keyword_formulator)

### ir.formulate.identity_formulator(query)

The default formulator: return the query unchanged (embed it verbatim).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.formulate.make_keyword_formulator(`*`, rewriter=None, n=4, include_original=True, \*\*kwargs)

An LLM [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) that writes **keyword** queries for BM25 / grep.

Like [`make_llm_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.make_llm_formulator) (same injectable `rewriter`, lazy `aix`,
identity fallback), but its default prompt asks for term lists (variants and
the artifacts an answer would leave behind) instead of fluent paraphrases,
which is what a lexical first stage can match. With `include_original` the
query itself is always one of the produced queries, so a bad rewrite can add
noise but never drop the literal request; pair it with
`search(variant_weight=...)` to keep the original on top.

```pycon
>>> f = make_keyword_formulator(rewriter=lambda q: ["deploy deployment", "ci.yml"])
>>> f("how do we ship")
['how do we ship', 'deploy deployment', 'ci.yml']
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.formulate.make_llm_formulator(`*`, rewriter=None, prompt='Rewrite the search query into {n} short, diverse alternative search queries that would retrieve the same target documents: fix typos, expand jargon, and add synonyms, but keep each a terse search phrase. One query per line, no numbering.\\n\\nQuery: {query}', n=3, fallback=None, \*\*prompt_function_kwargs)

An LLM-backed [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) (rewrite / expand / multi-query).

`rewriter` is an injectable `query -> str | [str, ...]` callable (a test
double, or your own router); when omitted it is built lazily on `aix`
(`aix.prompt_func`), so importing this module stays offline. `n` is the
multi-query fan-out width. Any error or empty reply falls back to `fallback`
(default: [`identity_formulator()`](_autosummary/ir.formulate.html.md#ir.formulate.identity_formulator)).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]


# _autosummary/ir.front_matter.html.md

# ir.front_matter

The fields at the head of a Markdown file, read without a YAML parser.

Notes, agents and catalogue cards often begin with a block of fields between two
`---` lines. [`split_front_matter()`](_autosummary/ir.front_matter.html.md#ir.front_matter.split_front_matter) reads it into a dict, and [`lift()`](_autosummary/ir.front_matter.html.md#ir.front_matter.lift) picks
the fields a corpus keeps, renamed or put into a pattern:

```pycon
>>> fields, body = split_front_matter('''---
... name: acme/rope
... about: Ropes: strong ones.
... tags: [knots, "sails, big"]
... stars: 12
... ---
... # Rope
... ''')
>>> fields
{'name': 'acme/rope', 'about': 'Ropes: strong ones.', 'tags': ['knots', 'sails, big'], 'stars': 12}
>>> body
'# Rope\n'
>>> lift(fields, ["tags", "description=about", "url=https://example.org/{name}", "gone"])
{'tags': ['knots', 'sails, big'], 'description': 'Ropes: strong ones.', 'url': 'https://example.org/acme/rope'}
```

It reads the flat part of YAML that people write by hand, and more kindly than YAML
does: a value may hold `: `` or start with a backtick. Whole numbers are numbers; a
decimal stays text, since ``1.10` is as often a version. A nested mapping is not read.

### Functions

| [`lift`](_autosummary/ir.front_matter.html.md#ir.front_matter.lift)(fields, keys)       | The `keys` of `fields`, each `name`, `name=other` or `name=pattern {other}`.        |
|---------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`lifted_names`](_autosummary/ir.front_matter.html.md#ir.front_matter.lifted_names)(keys)       | The names [`lift()`](_autosummary/ir.front_matter.html.md#ir.front_matter.lift) gives its fields. |
| [`split_front_matter`](_autosummary/ir.front_matter.html.md#ir.front_matter.split_front_matter)(text) | `(fields, body)` of a Markdown text (`({}, text)` when it has no front matter).     |
| [`unquote`](_autosummary/ir.front_matter.html.md#ir.front_matter.unquote)(value)           | `value` without one matched pair of YAML quotes (`''` inside single quotes is `'`). |
| [`written_text`](_autosummary/ir.front_matter.html.md#ir.front_matter.written_text)(text, key)  | The text of one field as it is written, never a list or a number (`""` if none).    |

### ir.front_matter.lift(fields, keys)

The `keys` of `fields`, each `name`, `name=other` or `name=pattern {other}`.

A key whose field is missing or empty is left out, also when a pattern names it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.front_matter.lifted_names(keys)

The names [`lift()`](_autosummary/ir.front_matter.html.md#ir.front_matter.lift) gives its fields.

```pycon
>>> lifted_names(["tags", "description=about"])
['tags', 'description']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.front_matter.split_front_matter(text)

`(fields, body)` of a Markdown text (`({}, text)` when it has no front matter).

`text` must start at the top of the file: a `---` rule further down is not front
matter, and neither is a block that is never closed.

```pycon
>>> split_front_matter("---\ntags:\n- a\n- b\nnote: >-\n  two\n  lines\n---\nbody")
({'tags': ['a', 'b'], 'note': 'two lines'}, 'body')
>>> split_front_matter("no fields here")
({}, 'no fields here')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.front_matter.unquote(value)

`value` without one matched pair of YAML quotes (`''` inside single quotes is `'`).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.front_matter.written_text(text, key)

The text of one field as it is written, never a list or a number (`""` if none).

Unlike [`split_front_matter()`](_autosummary/ir.front_matter.html.md#ir.front_matter.split_front_matter) it reads the head of a file that was cut off before
the end of its front matter.

```pycon
>>> written_text("---\nnote: >-\n  two\n  lines\nother: 1", "note")
'two lines'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.graph.html.md

# ir.graph

The semantic link graph — typed edges between artifacts (report 12).

ir indexes artifacts that *refer to each other*: a package depends on other
packages, a skill belongs to a parent, a chunk follows the previous one, a
report cites another. This module models those references as **typed, directed
edges** between nodes identified by `(source, artifact_id)` (ir’s canonical
node identity since 0.1.16), queryable at retrieval time — the substrate the
traversal operator (`traverse`, follow-up) walks.

Two pieces:

- the [`GraphStore`](_autosummary/ir.graph.html.md#ir.graph.GraphStore) **protocol** — a minimal `__getitem__` +
  `neighbors` structural contract, so a traversal operator binds to *any*
  conforming store, not only ir’s;
- [`CorpusGraph`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph) — the corpus-backed implementation. Node payloads are
  the artifact’s stored records (via [`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact));
  neighbors come from the `links` view on [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore).

Edges are **regenerable derived state** (persisted in the `links` view, like
`calibration`) — never part of build identity. They are ingested at build
time by an injectable [`EdgeExtractor`](_autosummary/ir.graph.html.md#ir.graph.EdgeExtractor); the shipped
[`default_edge_extractor()`](_autosummary/ir.graph.html.md#ir.graph.default_edge_extractor) turns the edge data already latent in the index
(`Package` `deps` → `REF`, `Skill` `parent` → `PARENT`) into edges.

Vocabulary (documented, **not** enforced): [`NEXT`](_autosummary/ir.graph.html.md#ir.graph.NEXT) / [`PREV`](_autosummary/ir.graph.html.md#ir.graph.PREV) /
[`PARENT`](_autosummary/ir.graph.html.md#ir.graph.PARENT) / [`CHILD`](_autosummary/ir.graph.html.md#ir.graph.CHILD) / [`REF`](_autosummary/ir.graph.html.md#ir.graph.REF). `NEXT` / `PREV` are *not*
materialized — they are derivable from the ledger’s surface order (#44); the
view stores only what isn’t derivable.

**Naming guard** (ADR #43): this is the **semantic link graph** — directed,
**possibly cyclic** (citations, cross-references), traversed at query time. It
is *not* `ef.artifact_graph`, which is an acyclic build-time
derivation/lineage DAG. The id conventions are kept compatible so a later
unification stays open, but the two are distinct substrates.

### Module Attributes

| [`NEXT`](_autosummary/ir.graph.html.md#ir.graph.NEXT)          | Next sibling surface in sequence (derivable from the ledger — not stored).     |
|----------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`PREV`](_autosummary/ir.graph.html.md#ir.graph.PREV)          | Previous sibling surface in sequence (derivable from the ledger — not stored). |
| [`PARENT`](_autosummary/ir.graph.html.md#ir.graph.PARENT)        | a child points at its parent (e.g. a skill → its package).                     |
| [`CHILD`](_autosummary/ir.graph.html.md#ir.graph.CHILD)         | a parent points at a child.                                                    |
| [`REF`](_autosummary/ir.graph.html.md#ir.graph.REF)           | A generic reference / dependency / citation (e.g. a package → its deps).       |
| [`NodeId`](_autosummary/ir.graph.html.md#ir.graph.NodeId)        | `artifact_id` within one corpus, or `(source, artifact_id)` across corpora.    |
| [`EdgeExtractor`](_autosummary/ir.graph.html.md#ir.graph.EdgeExtractor) | `(artifact_id, filter_fields) -> {edge_type: [target]}`.                       |

### Functions

| [`canonical_node_id`](_autosummary/ir.graph.html.md#ir.graph.canonical_node_id)(target, \*, source)    | Canonicalize a neighbor *target* to a `(source, artifact_id)` node id.       |
|-------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`default_edge_extractor`](_autosummary/ir.graph.html.md#ir.graph.default_edge_extractor)(artifact_id, ...) | Edges latent in the standard filter fields: `deps` → REF, `parent` → PARENT. |
| [`normalize_dist_name`](_autosummary/ir.graph.html.md#ir.graph.normalize_dist_name)(name)                | A dependency spec's bare name, PEP 503-normalized (`-`/`_`/`.` -> `-`).      |

### Classes

| [`CorpusGraph`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph)(store_or_corpus)   | A [`GraphStore`](_autosummary/ir.graph.html.md#ir.graph.GraphStore) over one corpus — artifact nodes, `links` edges.   |
|---------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------|
| [`GraphStore`](_autosummary/ir.graph.html.md#ir.graph.GraphStore)(\*args, \*\*kwargs) | Structural contract a traversal operator binds to — node + neighbors.                                            |

### ir.graph.CHILD *= 'CHILD'*

a parent points at a child.

* **Type:**
  Containment down

### *class* ir.graph.CorpusGraph(store_or_corpus)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A [`GraphStore`](_autosummary/ir.graph.html.md#ir.graph.GraphStore) over one corpus — artifact nodes, `links` edges.

`node_id` is an `artifact_id`. `graph[aid]` is the artifact’s stored
records (its scorable surfaces, in plan order); `graph.neighbors(aid,
edge_type=...)` reads the corpus store’s `links` view. Single-corpus, so
it resolves **intra-corpus** targets; cross-corpus `[source, artifact_id]`
targets are returned by [`neighbors()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.neighbors) verbatim but `__getitem__` only
dereferences ids in *this* corpus (federated traversal is a follow-up).

#### edge_types(node_id)

The edge types present on *node_id* (`[]` if none).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### fan_in(node_id, `*`, edge_type='REF')

How many artifacts point at *node_id* by *edge_type* (its in-degree).

With `REF` dependency edges this is the number of dependents, a
PageRank-style centrality prior: a widely depended-on library is central
to the corpus.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### max_fan_in(`*`, edge_type='REF')

The largest [`fan_in()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.fan_in) over all targets (`0` without edges).

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### neighbors(node_id, `*`, edge_type=None)

Outgoing neighbor ids of *node_id*, optionally of one *edge_type*.

Returns target ids in stored form (a bare `artifact_id`, whose source
is *this* graph’s [`source`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.source); or a `[source, artifact_id]` list
for a cross-corpus edge), de-duplicated with first-seen order
preserved. An artifact with no edges — or a store without a links view —
yields `[]`. Pass a canonical `(source, artifact_id)` to
[`canonical_node_id()`](_autosummary/ir.graph.html.md#ir.graph.canonical_node_id) for a traversal’s visited-set.

*node_id* is an intra-corpus `artifact_id` (a `str`); a cross-corpus
target fetched from another graph is out of contract here (it has no
edges *in this corpus*).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)

#### resolve(node_id, `*`, edge_type='REF')

The node id *node_id* names here, as [`reverse_neighbors()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.reverse_neighbors) keys it.

A `(source, artifact_id)` pair whose *source* is this graph’s
[`source`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.source) is read as its bare `artifact_id`. An id naming an artifact
of this corpus (through the *edge_type* reverse-index key, so for `REF`
case and `-`/`_`/`.` are ignored) resolves to that artifact’s id;
anything else (a third-party library, another corpus’s pair) resolves to its
own reverse-index key. When several artifacts share a key (`My_Lib` and
`my-lib`), an exact match wins, else the first in sorted order, whatever
the backend’s ledger order. A bare store (no [`source`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.source)) cannot tell
its own `(source, artifact_id)` pairs from foreign ones, so every pair
resolves as foreign (itself); name the corpus to resolve its own pairs.

```pycon
>>> CorpusGraph({}).resolve("Scikit_Learn")
'scikit-learn'
>>> CorpusGraph({}).resolve(["other", "Meshed"])
('other', 'Meshed')
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

#### reverse_neighbors(node_id, `*`, edge_type='REF')

The artifact ids whose *edge_type* edges point **at** *node_id*.

The reverse of [`neighbors()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.neighbors): with the default [`REF`](_autosummary/ir.graph.html.md#ir.graph.REF) edges of
[`default_edge_extractor()`](_autosummary/ir.graph.html.md#ir.graph.default_edge_extractor) (`package -> its deps`), this lists a
library’s dependents. *node_id* may name an artifact of this corpus or a
target outside it (a third-party dependency). For `REF` edges, string
ids match through [`normalize_dist_name()`](_autosummary/ir.graph.html.md#ir.graph.normalize_dist_name) (case, and `-`/`_`/`.`,
are ignored), so `"scikit_learn"` finds the dependents of
`"scikit-learn"`; other edge types match ids exactly. A cross-corpus
target is a `(source, artifact_id)` pair, matched exactly. Order is
first-seen over the links view, de-duplicated.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### source

The corpus name, when known — the `source` half of this graph’s
node identities (`None` for a bare store).

### ir.graph.EdgeExtractor

`(artifact_id, filter_fields) -> {edge_type: [target]}`.
An injectable build-time seam (like [`Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator)) that
turns an artifact’s filter fields into outgoing edges. `build(...,
edge_extractor=...)` runs it; [`default_edge_extractor()`](_autosummary/ir.graph.html.md#ir.graph.default_edge_extractor) is shipped.

* **Type:**
  An edge extractor

alias of `Callable`[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], `Mapping[str, list]`]

### *class* ir.graph.GraphStore(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Structural contract a traversal operator binds to — node + neighbors.

Deliberately minimal (two methods) so it is satisfied by ir’s
[`CorpusGraph`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph) *and* by any external graph: `__getitem__` resolves
a node id to its scorable payload, `neighbors` lists adjacent node ids
(optionally of one edge type). Granularity-agnostic on purpose — an
artifact graph and a surface-level tree are both `GraphStore` objects.

`runtime_checkable` makes `isinstance(x, GraphStore)` a *structural*
check on attribute **names** only (not signatures) — enough to tell a
conforming adapter from an arbitrary object, but it cannot validate that
`neighbors` takes the right arguments; treat it as a smoke check.

### ir.graph.NEXT *= 'NEXT'*

Next sibling surface in sequence (derivable from the ledger — not stored).

### ir.graph.NodeId *= 'str | tuple[str, str]'*

`artifact_id` within one corpus, or `(source,
artifact_id)` across corpora. The visited-set of a traversal keys on this.

* **Type:**
  A node’s identity

### ir.graph.PARENT *= 'PARENT'*

a child points at its parent (e.g. a skill → its package).

* **Type:**
  Containment up

### ir.graph.PREV *= 'PREV'*

Previous sibling surface in sequence (derivable from the ledger — not stored).

### ir.graph.REF *= 'REF'*

A generic reference / dependency / citation (e.g. a package → its deps).

### ir.graph.canonical_node_id(target, `*`, source)

Canonicalize a neighbor *target* to a `(source, artifact_id)` node id.

The repo’s node identity is `(source, artifact_id)` — the key a traversal
visited-set must use so the same id in two corpora stays two nodes.
[`CorpusGraph.neighbors()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.neighbors) returns targets in stored form: a bare
`artifact_id` (implicitly in *source*, the graph it came from) or a
`[source, artifact_id]` cross-corpus pair. This resolves either to the
canonical tuple.

```pycon
>>> canonical_node_id("dol", source="packages")
('packages', 'dol')
>>> canonical_node_id(["skills", "deploy"], source="packages")
('skills', 'deploy')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.graph.default_edge_extractor(artifact_id, filter_fields)

Edges latent in the standard filter fields: `deps` → REF, `parent` → PARENT.

- `deps` (Package) → [`REF`](_autosummary/ir.graph.html.md#ir.graph.REF) edges to each dependency’s bare name
  (version specifiers / extras / markers stripped). Self-edges and blanks
  are dropped.
- `parent` (Skill) → a single [`PARENT`](_autosummary/ir.graph.html.md#ir.graph.PARENT) edge.

A package whose `deps` name other packages in the same corpus gets
intra-corpus REF edges; third-party deps become REF edges to ids not in the
corpus (harmless — [`CorpusGraph.neighbors()`](_autosummary/ir.graph.html.md#ir.graph.CorpusGraph.neighbors) lists them, and a
traversal simply finds no node to expand).

Self-edges are dropped case-insensitively (`_dep_name` lower-cases, so a
package `"AA"` depending on `"aa"` is recognized as a self-reference).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### ir.graph.normalize_dist_name(name)

A dependency spec’s bare name, PEP 503-normalized (`-`/`_`/`.` -> `-`).

The one comparison key for library names: the reverse dependency index and
[`ir.dependency_evidence_boost()`](_autosummary/ir.html.md#ir.dependency_evidence_boost) both match through it, so
`"scikit_learn"` finds a package that depends on `"Scikit-Learn>=1"`.

```pycon
>>> normalize_dist_name("Scikit_Learn[extra]>=1.2")
'scikit-learn'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.grep.html.md

# ir.grep

The grep Retriever leaf: an index-free first stage over a corpus’s raw files.

Embedding indexes find paraphrases but miss the exact things a keyword search is for
(a name, an identifier, an error string) and need a build step that may be stale. This
leaf reads the files where they lie: it runs a regex (`rg` when available, else
Python `re`) over the files under some roots and returns
[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)s, so it can be fused with a dense or BM25 ranking like
any other Retriever ([`ir.retrieve.Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever)).

Python’s `re` is the authority: `pattern` is a Python regex, lines are split on
`\n` only (a trailing `\r` is ignored), and counts and snippets come from Python,
so scores never depend on whether `rg` is installed. `rg` is only a prefilter that
skips files with no possible match, and it is used **only when that is provably safe**:
an ASCII *literal* pattern (no regex metacharacters, see [`rg_can_prefilter()`](_autosummary/ir.grep.html.md#ir.grep.rg_can_prefilter)),
since `rg` and Python read `\w`, `\s`, `.`, character classes and Unicode case
folding differently and a prefilter that disagrees would silently drop files. Any
other pattern is read in Python (`use_rg=True` then raises).

Scoring is explicit and tunable: a file’s score is its **matching-line count** (or, with
`score_line`, the sum of each matching line’s score: a heading or a title field can
count more than body text, see [`markdown_heading_score()`](_autosummary/ir.grep.html.md#ir.grep.markdown_heading_score) and
[`json_field_score()`](_autosummary/ir.grep.html.md#ir.grep.json_field_score)), times a per-file weight (`weight_of`: e.g. a title or a recent folder counts more), times an
optional recency decay (`recency_half_life_days`: a file’s weight halves for each
half-life of age). Metadata filters are pushed into the scan: `metadata_of(path)`
derives a file’s metadata and a Mongo-style `filter` (the same one
[`ir.search()`](_autosummary/ir.html.md#ir.search) takes) drops files **before** they are read.

The files are either everything under `roots` (filtered by `glob`) or, with
`paths`, an explicit `{artifact_id: path}` mapping: [`corpus_paths()`](_autosummary/ir.grep.html.md#ir.grep.corpus_paths) reads one
from a built corpus, which is how `ir.search(corpus, pattern, mode="grep")` greps the
files a corpus indexed, under the corpus’s own artifact ids.

Hit metadata carries only the id-relative `path` and `filename` (never an absolute
local path, which would leak into anything published) unless `absolute_paths=True`.

It returns hits, never a loop and never a plan; whether to grep or to use the index is
the caller’s (or the agent layer’s) choice.

```pycon
>>> import tempfile, pathlib
>>> with tempfile.TemporaryDirectory() as d:
...     _ = pathlib.Path(d, "a.md").write_text("Acme invoice\nnothing\nacme again")
...     _ = pathlib.Path(d, "b.md").write_text("unrelated")
...     hits = grep_hits("acme", roots=d, use_rg=False)
>>> [(h.artifact_id, h.score, h.metadata["n_matches"]) for h in hits]
[('a.md', 2.0, 2)]
```

### Module Attributes

| [`DFLT_RG_BATCH`](_autosummary/ir.grep.html.md#ir.grep.DFLT_RG_BATCH)      | How many files one `rg` call is handed (keeps argv under the OS limit).                 |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`DFLT_SNIPPET_CHARS`](_autosummary/ir.grep.html.md#ir.grep.DFLT_SNIPPET_CHARS) | Longest snippet kept per hit (the first matching line, trimmed).                        |
| [`DFLT_EXCLUDE_DIRS`](_autosummary/ir.grep.html.md#ir.grep.DFLT_EXCLUDE_DIRS)  | Directories never descended into (VCS and tooling noise; override with `exclude_dirs`). |
| [`GREP_KIND`](_autosummary/ir.grep.html.md#ir.grep.GREP_KIND)          | The `surface_kind` of a grep hit.                                                       |
| [`LineScore`](_autosummary/ir.grep.html.md#ir.grep.LineScore)          | the score one matching line adds to its file.                                           |

### Functions

| [`corpus_paths`](_autosummary/ir.grep.html.md#ir.grep.corpus_paths)(corpus)                              | `{artifact_id: file}` for the artifacts of a built corpus that are files.                                                                          |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| [`grep_hits`](_autosummary/ir.grep.html.md#ir.grep.grep_hits)(pattern, \*[, roots, paths, glob, ...]) | The top-`k` files under `roots` whose lines match `pattern`, as hits.                                                                              |
| [`json_field_score`](_autosummary/ir.grep.html.md#ir.grep.json_field_score)(weights, \*[, default, ...])     | A `score_line` seam for JSONL records: field weights, for title-over-body.                                                                         |
| [`make_grep_retriever`](_autosummary/ir.grep.html.md#ir.grep.make_grep_retriever)(roots, \*\*grep_defaults)     | Bind roots (and defaults) to the uniform [`ir.retrieve.Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract.    |
| [`markdown_heading_score`](_autosummary/ir.grep.html.md#ir.grep.markdown_heading_score)([heading, body])           | A `score_line` seam: a match on a markdown heading line counts `heading`.                                                                          |
| [`recency_weight`](_autosummary/ir.grep.html.md#ir.grep.recency_weight)(half_life_days, \*[, now])         | A composable `weight_of` seam: a file's weight halves per `half_life_days` of age.                                                                 |
| [`rg_can_prefilter`](_autosummary/ir.grep.html.md#ir.grep.rg_can_prefilter)(pattern, \*[, ignore_case, ...]) | Whether `rg` is guaranteed to select a superset of the files Python matches.                                                                       |
| [`rg_prefilter`](_autosummary/ir.grep.html.md#ir.grep.rg_prefilter)(files, pattern, \*[, ...])           | The files `rg` says may match, or `None` if `rg` is missing or cannot be used for this pattern/batch (the caller then reads every file in Python). |

### ir.grep.DFLT_EXCLUDE_DIRS *= ('.git', 'node_modules', '_\_pycache_\_', '.venv')*

Directories never descended into (VCS and tooling noise; override with `exclude_dirs`).

### ir.grep.DFLT_RG_BATCH *= 500*

How many files one `rg` call is handed (keeps argv under the OS limit).

### ir.grep.DFLT_SNIPPET_CHARS *= 200*

Longest snippet kept per hit (the first matching line, trimmed).

### ir.grep.GREP_KIND *= 'grep'*

The `surface_kind` of a grep hit.

### ir.grep.LineScore

the score one matching line adds to its file.

* **Type:**
  `score_line(line, rx) -> float`

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Pattern`](https://docs.python.org/3/library/re.html#re.Pattern)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.grep.corpus_paths(corpus)

`{artifact_id: file}` for the artifacts of a built corpus that are files.

Read from the metadata the corpus stored at build time (the `path` that
file-backed sources such as `from_files` and `from_md_reports` record), so
no source is walked again; the files themselves are read live by
[`grep_hits()`](_autosummary/ir.grep.html.md#ir.grep.grep_hits). Artifacts without a stored path (records, packages, skills)
are left out.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### ir.grep.grep_hits(pattern, `*`, roots=None, paths=None, glob='\*', k=10, ignore_case=True, fixed=False, filter=None, metadata_of=None, weight_of=None, score_line=None, recency_half_life_days=None, id_of=None, use_rg=None, rg_batch=500, exclude_dirs=('.git', 'node_modules', '_\_pycache_\_', '.venv'), absolute_paths=False, snippet_chars=200, source=None, now=None)

The top-`k` files under `roots` whose lines match `pattern`, as hits.

`pattern` is a Python regex (`fixed=True`: a literal). Files are those whose
root-relative posix path matches the fnmatch `glob` (`*` crosses `/`, so
`"*.md"` means every markdown file below the root); a root that is a file
stands for itself. `filter` is applied to `metadata_of(path)` *before* any file
is read (a filter without `metadata_of` sees `{"path", "filename"}`, the path
relative to its root). `id_of(root, path)` names the artifact (default: the
relative path); two files with the same id raise `ValueError` (several roots with
a common relative path: pass `id_of`). `use_rg`: `None` = prefilter with
`rg` if installed, `True` = require it (`RuntimeError` otherwise), `False` =
Python only. The score is described in the module docstring.

`paths` replaces `roots`: an explicit `{artifact_id: path}` mapping (e.g.
[`corpus_paths()`](_autosummary/ir.grep.html.md#ir.grep.corpus_paths)), its keys used as ids and matched against `glob`; a path
that is not a file any more is skipped. Give exactly one of `roots` and `paths`.
`score_line(line, rx)` scores each matching line (default 1, so the score is
the count); see [`markdown_heading_score()`](_autosummary/ir.grep.html.md#ir.grep.markdown_heading_score) and [`json_field_score()`](_autosummary/ir.grep.html.md#ir.grep.json_field_score).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]

### ir.grep.json_field_score(weights, `*`, default=1.0, other_lines=1.0)

A `score_line` seam for JSONL records: field weights, for title-over-body.

Each line is read as one JSON object; the line scores the sum of `weights[f]`
over the top-level fields `f` whose (string) value matches, `default` for a
matching field not in `weights`. A match only in a key, or in a non-string
value, scores 0. A line that is not a JSON object scores `other_lines`.

```pycon
>>> score = json_field_score({"title": 3.0, "body": 1.0})
>>> rx = re.compile("acme", re.I)
>>> score('{"title": "Acme", "body": "acme again"}', rx)
4.0
>>> score('{"title": "Other", "body": "about acme"}', rx)
1.0
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Pattern`](https://docs.python.org/3/library/re.html#re.Pattern)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.grep.make_grep_retriever(roots, \*\*grep_defaults)

Bind roots (and defaults) to the uniform [`ir.retrieve.Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract.

The result is `retrieve(pattern, **overrides) -> list[SearchHit]` (`roots` may
be overridden per call too), the same shape as [`ir.as_retriever()`](_autosummary/ir.html.md#ir.as_retriever), so a grep
leaf can sit in a `Mapping[name, Retriever]` registry beside index-backed
corpora. Overrides are the keywords of [`grep_hits()`](_autosummary/ir.grep.html.md#ir.grep.grep_hits); an unknown one
(`mode=`) is a `TypeError`, not silently dropped.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]

### ir.grep.markdown_heading_score(heading=3.0, `*`, body=1.0)

A `score_line` seam: a match on a markdown heading line counts `heading`.

Any other matching line counts `body`, so a document whose title names the
pattern outranks one that only mentions it in passing.

```pycon
>>> score = markdown_heading_score(3.0)
>>> rx = re.compile("acme", re.I)
>>> score("# Acme invoices", rx), score("paid acme today", rx)
(3.0, 1.0)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Pattern`](https://docs.python.org/3/library/re.html#re.Pattern)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.grep.recency_weight(half_life_days, `*`, now=None)

A composable `weight_of` seam: a file’s weight halves per `half_life_days` of age.

`now` pins the clock (default: the time of each call). Multiply it into your own
`weight_of` to combine it with other weights; it is what
`recency_half_life_days` uses.

```pycon
>>> import os, tempfile, time
>>> from pathlib import Path
>>> with tempfile.TemporaryDirectory() as d:
...     f = Path(d, "a.md"); _ = f.write_text("x")
...     os.utime(f, (0, 0))
...     recency_weight(10, now=10 * _SECONDS_PER_DAY)(f)
0.5
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.grep.rg_can_prefilter(pattern, `*`, ignore_case=False, fixed=False)

Whether `rg` is guaranteed to select a superset of the files Python matches.

Public so other tools (e.g. astern) can share the one safety rule.

```pycon
>>> rg_can_prefilter("acme")
True
>>> rg_can_prefilter(r"ac\w+")
False
>>> rg_can_prefilter(r"ac\w+", fixed=True)
True
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.grep.rg_prefilter(files, pattern, `*`, ignore_case=False, fixed=False, batch=500)

The files `rg` says may match, or `None` if `rg` is missing or cannot be
used for this pattern/batch (the caller then reads every file in Python).

Guard the call with [`rg_can_prefilter()`](_autosummary/ir.grep.html.md#ir.grep.rg_can_prefilter): `rg` is a safe prefilter only for
the patterns it accepts. Files are handed to `rg` *batch* at a time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ir.improve.html.md

# ir.improve

`improve`: turn the query log’s misses into fixes, measured before and after.

`ir find` logs every search and `ir feedback` / `ir misses` say which ones missed
([`ir.querylog`](_autosummary/ir.querylog.html.md#module-ir.querylog)). [`improve()`](_autosummary/ir.improve.html.md#ir.improve.improve) is the maintenance run that acts on that report,
between searches, the way [`ir.synonyms_eval.replay_ledger()`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.replay_ledger) does for the ledger:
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
   searches, reformulation chains ([`ir.querylog.misses()`](_autosummary/ir.querylog.html.md#ir.querylog.misses)).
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
   ir’s own JSON-lines file; [`equerry_proposer()`](_autosummary/ir.improve.html.md#ir.improve.equerry_proposer) submits desk Items instead, on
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

| [`FIXED`](_autosummary/ir.improve.html.md#ir.improve.FIXED)       | Miss classes.   |
|--------------------------------------------------------------|-----------------|
| [`RANKED_LOW`](_autosummary/ir.improve.html.md#ir.improve.RANKED_LOW)  | Miss classes.   |
| [`STALE_ALIAS`](_autosummary/ir.improve.html.md#ir.improve.STALE_ALIAS) | Miss classes.   |
| [`INDEX_GAP`](_autosummary/ir.improve.html.md#ir.improve.INDEX_GAP)   | Miss classes.   |
| [`UNJUDGED`](_autosummary/ir.improve.html.md#ir.improve.UNJUDGED)    | Miss classes.   |

### Functions

| [`improve`](_autosummary/ir.improve.html.md#ir.improve.improve)(\*[, since, window, apply, k, mode, ...])   | One improvement run over the misses of the last `since` (see the module doc).                                                                 |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| [`collect_misses`](_autosummary/ir.improve.html.md#ir.improve.collect_misses)(report, \*[, max_misses])            | The misses of a [`MissReport`](_autosummary/ir.querylog.html.md#ir.querylog.MissReport), feedback first, each search once.         |
| [`regressed_misses`](_autosummary/ir.improve.html.md#ir.improve.regressed_misses)(before, previous_ranks)            | Cases that rank worse than in the last run: their fix was lost.                                                                               |
| [`gap_words`](_autosummary/ir.improve.html.md#ir.improve.gap_words)(query, item_text)                         | The query's content words that the wanted item's text lacks, in query order.                                                                  |
| [`name_of`](_autosummary/ir.improve.html.md#ir.improve.name_of)(artifact_id)                                | The plain name of an artifact id: no owner, `@parent`, folder or extension.                                                                   |
| [`log_source`](_autosummary/ir.improve.html.md#ir.improve.log_source)([log, window, max_misses])               | The default miss source: [`ir.querylog.misses()`](_autosummary/ir.querylog.html.md#ir.querylog.misses) over `log` (the install's). |
| [`proposals_path`](_autosummary/ir.improve.html.md#ir.improve.proposals_path)()                                    | Proposals in ir's own words: `$IR_IMPROVE_PROPOSALS` or `<data dir>/improve_proposals.jsonl`.                                                 |
| [`desk_item`](_autosummary/ir.improve.html.md#ir.improve.desk_item)(proposal, \*[, raised_by])                | A proposal as a desk Item (the `equerry` contract's fields), not yet validated.                                                               |
| [`proposal_of`](_autosummary/ir.improve.html.md#ir.improve.proposal_of)(verdict)                                | The proposal a verdict implies, in ir's own words (a plain dict).                                                                             |
| [`jsonl_proposer`](_autosummary/ir.improve.html.md#ir.improve.jsonl_proposer)(path)                                | A proposer that appends each proposal as one JSON line to `path`.                                                                             |
| [`equerry_proposer`](_autosummary/ir.improve.html.md#ir.improve.equerry_proposer)(\*[, rootdir, machine])            | A proposer that submits each proposal to the `equerry` desk as an Item.                                                                       |
| [`default_proposer`](_autosummary/ir.improve.html.md#ir.improve.default_proposer)()                                  | ir's own JSON-lines file of proposals ([`proposals_path()`](_autosummary/ir.improve.html.md#ir.improve.proposals_path)).                                    |
| [`metrics_path`](_autosummary/ir.improve.html.md#ir.improve.metrics_path)()                                      | One JSON line per run: `$IR_IMPROVE_METRICS` or `<data dir>/improve_metrics.jsonl`.                                                           |

### Classes

| [`Miss`](_autosummary/ir.improve.html.md#ir.improve.Miss)(query, signal[, wanted, scope, ...])        | One search that missed: what was asked, and what was wanted when someone said.        |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`Verdict`](_autosummary/ir.improve.html.md#ir.improve.Verdict)(miss, kind[, rank, rank_after, ...])     | What a replay found for one miss, and what was done about it.                         |
| [`ImproveReport`](_autosummary/ir.improve.html.md#ir.improve.ImproveReport)(verdicts, before, after, row, ...) | One run: each miss's verdict, the case-file scores before and after, the metrics row. |
| [`MissBatch`](_autosummary/ir.improve.html.md#ir.improve.MissBatch)(misses[, n_searches, n_zero, ...])     | Misses to handle, with the window's search counts when the source knows them.         |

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

The misses of a [`MissReport`](_autosummary/ir.querylog.html.md#ir.querylog.MissReport), feedback first, each search once.

Feedback with `wanted` ids gives one miss per wanted id; a chain gives one miss
(its first query, the last search’s top hit as `likely`); a failed search gives
one miss unless feedback or a chain already covers it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Miss`](_autosummary/ir.improve.html.md#ir.improve.Miss)]

### ir.improve.default_proposer()

ir’s own JSON-lines file of proposals ([`proposals_path()`](_autosummary/ir.improve.html.md#ir.improve.proposals_path)).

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
misses (default: [`log_source()`](_autosummary/ir.improve.html.md#ir.improve.log_source) over `log`, the install’s query log);
`ledger`, `cases` (default: the install’s `find_cases.jsonl`), `metrics`
and `propose` (default: [`default_proposer()`](_autosummary/ir.improve.html.md#ir.improve.default_proposer)) are where it reads and
writes; `scopes`, `open_corpus`, `mode` and `find_kw` go to every `find`
it runs.

* **Return type:**
  [`ImproveReport`](_autosummary/ir.improve.html.md#ir.improve.ImproveReport)

### ir.improve.jsonl_proposer(path)

A proposer that appends each proposal as one JSON line to `path`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.improve.log_source(log=None, `*`, window='5m', max_misses=50)

The default miss source: [`ir.querylog.misses()`](_autosummary/ir.querylog.html.md#ir.querylog.misses) over `log` (the install’s).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`MissBatch`](_autosummary/ir.improve.html.md#ir.improve.MissBatch)]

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
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Miss`](_autosummary/ir.improve.html.md#ir.improve.Miss)]


# _autosummary/ir.index.html.md

# ir.index

The indexing pipeline and incremental maintenance.

[`build()`](_autosummary/ir.index.html.md#ir.index.build) turns a [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource) into a queryable
[`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus), persisting records through a
[`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore). It is **incremental and idempotent**: each
artifact’s change signal is compared to the ledger, and only new, changed, or
re-modeled artifacts are decomposed and embedded. Artifacts that vanished from
the source are pruned (full-refresh). Re-running `build` on an unchanged
source is a near-no-op.

This is the light maintenance path — content-hash CRUD over a flat store, which
is the right tool for the small corpora `ir` targets. The heavier
content-addressed artifact-graph (`ef.artifact_graph`) is the documented
upgrade for corpora large enough that recomputing surfaces is the bottleneck.

### Module Attributes

| [`DFLT_BATCH_SIZE`](_autosummary/ir.index.html.md#ir.index.DFLT_BATCH_SIZE)   | Texts that a build gives the embedder at once.                                                                                                                            |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`REUSE_MAX_RECORDS`](_autosummary/ir.index.html.md#ir.index.REUSE_MAX_RECORDS) | Records [`open_corpus_reused()`](_autosummary/ir.index.html.md#ir.index.open_corpus_reused) keeps open in total, least recently used going first (the one just asked for always stays). |

### Functions

| [`build`](_autosummary/ir.index.html.md#ir.index.build)(source, \*[, store, embedder, full, ...])    | Build or incrementally update *source* into a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus).                           |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| [`build_registered`](_autosummary/ir.index.html.md#ir.index.build_registered)(name, \*[, store, prepare])       | [`build()`](_autosummary/ir.index.html.md#ir.index.build) the registered (or preset) corpus `name`, from what it says now.        |
| [`has_begun`](_autosummary/ir.index.html.md#ir.index.has_begun)(name)                                    | Whether a build of `name` has begun here, though it may have stored nothing yet.                                                 |
| [`keep_word_index`](_autosummary/ir.index.html.md#ir.index.keep_word_index)(name, \*[, keep])                  | Keep the word (lexical) index of corpus `name` on disk, up to date after each build.                                             |
| [`keeps_word_index`](_autosummary/ir.index.html.md#ir.index.keeps_word_index)(store)                            | Whether the corpus of `store` keeps its word index on disk ([`keep_word_index()`](_autosummary/ir.index.html.md#ir.index.keep_word_index)). |
| [`open_corpus`](_autosummary/ir.index.html.md#ir.index.open_corpus)(name, \*[, embedder, query_normalize]) | Reopen a previously built corpus by name.                                                                                        |
| [`open_corpus_reused`](_autosummary/ir.index.html.md#ir.index.open_corpus_reused)(name)                           | [`open_corpus()`](_autosummary/ir.index.html.md#ir.index.open_corpus), but the same object while the stored corpus is unchanged.        |
| [`redaction_of`](_autosummary/ir.index.html.md#ir.index.redaction_of)(store)                                | What the records of `store` went through: `"default"`, `"custom"` or `None`.                                                     |
| [`withdraw`](_autosummary/ir.index.html.md#ir.index.withdraw)(name)                                     | Take back that the index of `name` is what its definition says, until it is built again.                                         |

### Classes

| [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)(name, store, embedder, embedder_id[, ...])   | A built, queryable corpus: a store plus its embedder.   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### *class* ir.index.Corpus(name, store, embedder, embedder_id, query_normalize=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A built, queryable corpus: a store plus its embedder.

`query_normalize` is the `str -> str` function the corpus’s indexing
strategy applied to the indexed text (e.g. `Fields(normalize=fold_text)`),
or `None`. [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) applies it to every query, so folded
text is matched by a folded query.

`skipped` is `{name: reason}` for the files that the build which made this object
could not read (empty for a corpus that was opened, not built), and `left_out` names
the nested git repositories it was told to leave out. `incomplete` is
`{artifact_id: reason}` for those that lack a surface which could not be had this
time (a synopsis that the LLM failed to write): a later build tries again.

#### search(query, \*\*kwargs)

Search this corpus for *query*.

`**kwargs` (`k` / `mode` / `filter` / `surfaces` /
`per_artifact` / …) are forwarded to [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).

### ir.index.DFLT_BATCH_SIZE *= 256*

Texts that a build gives the embedder at once.

### ir.index.REUSE_MAX_RECORDS *= 250000*

Records [`open_corpus_reused()`](_autosummary/ir.index.html.md#ir.index.open_corpus_reused) keeps open in total, least recently used
going first (the one just asked for always stays). A kept corpus holds its
texts, vectors and lexical indexes in memory; `0` disables reuse.

### ir.index.build(source, \*, store=None, embedder=None, full=True, batch_size=256, edge_extractor=None, redact=<function redact_secrets>)

Build or incrementally update *source* into a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus).

* **Parameters:**
  * **store** ([`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore) | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **embedder** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any))
  * **full** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – of a file or a folder that cannot be read now stays until it can be or is gone
    (unless the embedder changed); a missing source folder fails the build when
    anything is indexed. When the registered definition or the redaction changed too,
    the corpus is its owner’s until then, whatever its label.
  * **batch_size** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – batches, so a build that is killed, or whose source raises, is continued by the
    next one (all at the end when the embedder or the normalizer changed, which
    keeps the old index searchable until then).
  * **redact** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – artifact before they are embedded and stored (default: credential-shaped
    strings are replaced, see [`ir.secret_scan`](_autosummary/ir.secret_scan.html.md#module-ir.secret_scan)); `None` stores them as
    they are. An artifact indexed under other redaction is looked at once and
    redone only if what is stored would change, whether it was redacted too little
    or too much; with `None`, what is indexed stays as it is, except an artifact
    that a stopped build left unfinished. While anything in the index is stored with
    `None`, the corpus is its owner’s, whatever its label. Artifact ids are never
    changed. The links of an artifact are redacted as its records are.
  * **edge_extractor** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – (`(artifact_id, filter_fields) -> {edge_type: [target]}`) that
    populates the corpus’s semantic `links` graph (see [`ir.graph`](_autosummary/ir.graph.html.md#module-ir.graph);
    pass [`ir.default_edge_extractor()`](_autosummary/ir.html.md#ir.default_edge_extractor) for the latent deps/parent
    edges). Ingest is **eager** — edges are (re)written for *every*
    in-scope artifact, a decompose-only pass with no embedding, so the
    graph never goes partially stale — while embedding stays fully
    incremental. Edges are derived state, **not** part of build identity.
    A rebuild *without* an extractor leaves existing edges untouched
    (they are only refreshed by re-running with one, redacted when the
    redaction changes, and only cleared per
    artifact by the `full` prune below) — so dropping `edge_extractor`
    does not wipe a graph.
  * **time** (*One build* *of* *a corpus on disk runs at a*)
  * **apart** (*from another process. Where the disk has no file locks they are not kept*)
  * **and**
  * **definition** (*then the index is not taken to be that* *of* *the registered*)
* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

:param ([`ir.registry.awaits_build()`](_autosummary/ir.registry.html.md#ir.registry.awaits_build)).:

### ir.index.build_registered(name, \*, store=None, prepare=<function <lambda>>, \*\*options)

[`build()`](_autosummary/ir.index.html.md#ir.index.build) the registered (or preset) corpus `name`, from what it says now.

What a source reads when it is made (the issues of a repository, say) is read once no
other build of the corpus runs, so the last build to end is also the last that read:
an older text, or a repository since closed, does not come back. (The source of a
first build is read, and `prepare` called, once before that too.) `prepare`
changes the source before it is built; `options` are those of [`build()`](_autosummary/ir.index.html.md#ir.index.build).

* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

### ir.index.has_begun(name)

Whether a build of `name` has begun here, though it may have stored nothing yet.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.index.keep_word_index(name, `*`, keep=True)

Keep the word (lexical) index of corpus `name` on disk, up to date after each build.

Without it, the first lexical search of every process reads all the corpus’s records
and indexes them in memory: about 0.4 s per 1000 records, so minutes for a few hundred
thousand, and a search that waits 30 s for a scope never gets its answer. With it, a
lexical search asks the file ([`ir.word_index`](_autosummary/ir.word_index.html.md#module-ir.word_index)) and reads only what it returns.
Costs disk: about twice the text, and as much again while a build writes it.

What changes in the results: words are stemmed (“metrics” finds “metric”), function
words do not count, and scores are SQLite’s `bm25()`. Records written by other means
than a build are found after the next one. Searches that are restricted (`filter`,
`surfaces`, `doc_filter`), that name a `lexical` backend or its options, or that
have a score floor go on loading the records.

`keep=False` goes back to indexing in memory and deletes the file. Returns what was
`{added, changed, removed}`. The choice is stored with the corpus’s data, so
registering it again keeps it. Keeping an index there is already compares it with every
record and checks the file.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.index.keeps_word_index(store)

Whether the corpus of `store` keeps its word index on disk ([`keep_word_index()`](_autosummary/ir.index.html.md#ir.index.keep_word_index)).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.index.open_corpus(name, `*`, embedder=None, query_normalize=None)

Reopen a previously built corpus by name.

The embedding model is **lazily** resolved (see `_LazyEmbedder`): the
returned corpus knows its `embedder_id` from stored config immediately, but
only loads the model when a dense/hybrid query actually embeds. So `ir ls`,
`ir info`, and lexical-only search open a corpus without the model-load
cost. Pass `embedder=` to override the stored spec.

Without an override the corpus is **pinned to the embedder it was built
with** (its stored `embedder_id`), not re-resolved from the spec: a spec
like `"default"` means different models on machines with and without
`sentence-transformers`, which would make the query vectors incompatible
with the index.

The query normalizer the corpus was built with (see [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)) is
reopened from its stored `"module:attr"` reference; pass
`query_normalize=` (a callable or a reference) to override it.

* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

### ir.index.open_corpus_reused(name)

[`open_corpus()`](_autosummary/ir.index.html.md#ir.index.open_corpus), but the same object while the stored corpus is unchanged.

A [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) keeps its vectors and lexical index once a query has built
them, so asking by name many times in one process pays for them once. The
object is replaced when records are written (by any process) or the corpus
config changes. For read-only use: `discover`, `search` and `find` by
name use it.

* **Return type:**
  [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)

### ir.index.redaction_of(store)

What the records of `store` went through: `"default"`, `"custom"` or `None`.

A reader of the source files applies the same before showing a file’s text. Read from
the ledger, not from the last build: `redact=None` leaves what an earlier build
redacted as it is.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.index.withdraw(name)

Take back that the index of `name` is what its definition says, until it is built again.

Its owner still searches it; whoever else its label opens it to does not
([`ir.registry.awaits_build()`](_autosummary/ir.registry.html.md#ir.registry.awaits_build)).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ir.issues.html.md

# ir.issues

GitHub issues as records of a corpus, with the relations GitHub itself keeps between them.

An issue says more than its text: GitHub records which issues block it and which issue it
is a sub-issue of. [`issue_records()`](_autosummary/ir.issues.html.md#ir.issues.issue_records) reads both, so that the issues can be searched
like any corpus and [`ir.links`](_autosummary/ir.links.html.md#module-ir.links) can walk from one to the next:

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

| [`Ask`](_autosummary/ir.issues.html.md#ir.issues.Ask)        | `(query, variables) -> the "data" of the answer`; raises when the answer is not whole.   |
|-------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`ISSUE_KEYS`](_autosummary/ir.issues.html.md#ir.issues.ISSUE_KEYS) | The fields of a record kept as metadata of the indexed issue.                            |

### Functions

| [`ask_github`](_autosummary/ir.issues.html.md#ir.issues.ask_github)(query, variables)                   | The `data` of GitHub's answer to a GraphQL `query`, asked with the `gh` command.      |
|-------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`issue_records`](_autosummary/ir.issues.html.md#ir.issues.issue_records)(repos, \*[, allow_private, ask]) | One record per issue of `repos` (`owner/name`; a text may hold several, with commas). |

### Exceptions

| [`CannotBeSeen`](_autosummary/ir.issues.html.md#ir.issues.CannotBeSeen)              | A repository that is not there, or that this account may not see.                                                                                                                    |
|----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`ReadInPart`](_autosummary/ir.issues.html.md#ir.issues.ReadInPart)(message, data) | An answer that came with errors; `data` is what it holds all the same.                                                                                                               |
| [`Withheld`](_autosummary/ir.issues.html.md#ir.issues.Withheld)                  | A repository that a corpus may not hold, or no longer: [`ir.registry.source_for()`](_autosummary/ir.registry.html.md#ir.registry.source_for) closes the corpus to others. |

### ir.issues.Ask

`(query, variables) -> the "data" of the answer`; raises when the answer is not whole.

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### *exception* ir.issues.CannotBeSeen

Bases: [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError), [`Withheld`](_autosummary/ir.issues.html.md#ir.issues.Withheld)

A repository that is not there, or that this account may not see.

### ir.issues.ISSUE_KEYS *= ('github_issue', 'repo', 'number', 'title', 'url', 'state', 'labels', 'created_at', 'blocked_by', 'blocks', 'sub_issue_of', 'sub_issues')*

The fields of a record kept as metadata of the indexed issue.

### *exception* ir.issues.ReadInPart(message, data)

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

An answer that came with errors; `data` is what it holds all the same.

### *exception* ir.issues.Withheld

Bases: [`PermissionError`](https://docs.python.org/3/builtins/exceptions.html#PermissionError)

A repository that a corpus may not hold, or no longer: [`ir.registry.source_for()`](_autosummary/ir.registry.html.md#ir.registry.source_for) closes the corpus to others.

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
one that cannot be seen are [`Withheld`](_autosummary/ir.issues.html.md#ir.issues.Withheld), whatever else went wrong, on which [`ir.registry.source_for()`](_autosummary/ir.registry.html.md#ir.registry.source_for)
closes the corpus to others; reading them without the registry closes nothing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]


# _autosummary/ir.lexical_fts5.html.md

# ir.lexical_fts5

A persisted, incremental lexical backend on SQLite FTS5 (`search(lexical="fts5")`).

The default lexical leg (`ir.retrieve._bm25_backend()`) tokenizes every
candidate document in memory the first time a process queries a corpus and matches
whole tokens. This backend keeps the index in one SQLite file next to the corpus
(standard library only), brings it up to date incrementally, and matches
Porter-stemmed words, optionally with the last word as a prefix (search-as-you-type).

How it stays current: a query *syncs* the index whenever the corpus’s records are not
the ones it last synced from (the first query on an open corpus, or after the store was
rebuilt into). Each record’s stamp is the SHA-1 of its text; records whose stamp differs
from the file’s are rewritten, records gone from the corpus are deleted, the rest are not
touched. The diff and the writes are one `BEGIN IMMEDIATE` transaction, so processes
sharing the file take turns and a killed sync leaves the previous index intact. Results are
always cut to the current candidates. A store with no directory (an in-memory corpus) gets
an in-memory index with the same behaviour. A file written with another schema or
tokenizer is rebuilt.

Scores are SQLite’s `bm25()` negated (higher is better); they are on a different
scale from the `vd` Okapi scores, so a floor calibrated for `lexical="bm25"` does
not apply to `lexical="fts5"`. A search restricted to some records (a `filter`, a
`doc_filter`, `surfaces`) scores them as an index of those records alone would:
`bm25()` counts every row of the file, so its statistics are taken again over the
candidates (`_ranked_among()`).

Options (`search(..., lexical_options={...})`): `prefix` (bool, default False: the
last query word also matches longer words), `match` (`"any"`, default, or
`"all"`: whether a document needs one or every query word).

### Module Attributes

| [`INDEX_FILENAME`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.INDEX_FILENAME)   | The index file's name inside a corpus directory.                              |
|-------------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`TOKENIZER`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.TOKENIZER)        | Unicode word characters, folded, stemmed.                                     |
| [`SCHEMA_VERSION`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.SCHEMA_VERSION)   | Bumped when the table layout changes; a file with another version is rebuilt. |

### Functions

| [`apply_changes`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.apply_changes)(index_dir, record_ids, \*, text_of)   | Bring the index file in `index_dir`, if there is one, up to a build's changes.                                                          |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| [`drop_index`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.drop_index)(index_dir)                               | Delete the index file (and its journal files) in `index_dir`; it is derived.                                                            |
| [`fts5_backend`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.fts5_backend)(corpus, ids, metas, candidates, ...)   | A [`ir.retrieve.LexicalBackend`](_autosummary/ir.retrieve.html.md#ir.retrieve.LexicalBackend) over the persisted FTS5 index. |
| [`match_expression`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.match_expression)(query, \*[, prefix, match])        | The FTS5 `MATCH` text for *query* (`_phrases()`), or `None` when it has no words.                                                       |
| [`sync`](_autosummary/ir.lexical_fts5.html.md#ir.lexical_fts5.sync)(db, ids, metas)                                | Make the index equal to `(ids, metas)`; returns `{added, changed, removed, kept}`.                                                      |

### ir.lexical_fts5.INDEX_FILENAME *= 'lexical_fts5.sqlite'*

The index file’s name inside a corpus directory.

### ir.lexical_fts5.SCHEMA_VERSION *= 1*

Bumped when the table layout changes; a file with another version is rebuilt.

### ir.lexical_fts5.TOKENIZER *= 'porter unicode61 remove_diacritics 2'*

Unicode word characters, folded, stemmed.

* **Type:**
  The FTS5 tokenizer

### ir.lexical_fts5.apply_changes(index_dir, record_ids, `*`, text_of)

Bring the index file in `index_dir`, if there is one, up to a build’s changes.

`record_ids` were removed or rewritten; `text_of(record_id)` is the text one has
now (a `KeyError` when it is gone). Only records the file holds are touched: the
words of a pruned or edited document leave it now and not at the next
`lexical="fts5"` search, which adds the new records. A record whose text is the same
is left alone, so a corpus already open keeps finding it. A file that another process
holds locked is left to that next search; one that cannot be read is dropped, since it
is derived.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.drop_index(index_dir)

Delete the index file (and its journal files) in `index_dir`; it is derived.

Used when records were rewritten, so that text the corpus no longer holds (a
secret redacted by a later build) does not stay in the file’s pages.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.fts5_backend(corpus, ids, metas, candidates, query, `*`, fetch, cache_key=None, options=None)

A [`ir.retrieve.LexicalBackend`](_autosummary/ir.retrieve.html.md#ir.retrieve.LexicalBackend) over the persisted FTS5 index.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]

### ir.lexical_fts5.match_expression(query, `*`, prefix=False, match='any')

The FTS5 `MATCH` text for *query* (`_phrases()`), or `None` when it has no words.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.lexical_fts5.sync(db, ids, metas)

Make the index equal to `(ids, metas)`; returns `{added, changed, removed, kept}`.

The whole diff runs inside one `BEGIN IMMEDIATE` transaction, read included, so
two processes syncing the same file take turns (the second finds nothing to do)
and a killed sync leaves the previous index intact.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/ir.links.html.md

# ir.links

Typed links between indexed things, read from what they already say (issue #241).

A document names others: a Markdown link, a `[[wiki link]]`, a GitHub issue, the
decision it supersedes, a skill it relies on. This module reads those links, with no
model, so that whoever found one thing can ask what is around it:

```default
from ir.links import ego

ego("reports:my_repo/docs/adr/0012-storage.md")
```

Three steps, each usable alone:

- a [`LinkExtractor`](_autosummary/ir.links.html.md#ir.links.LinkExtractor) turns one [`LinkDocument`](_autosummary/ir.links.html.md#ir.links.LinkDocument) into [`Link`](_autosummary/ir.links.html.md#ir.links.Link) records that
  keep the file and the line they were read from;
- [`link_graph()`](_autosummary/ir.links.html.md#ir.links.link_graph) runs the extractors over the built corpora and matches what they name
  with what is indexed. A target nothing answers to stays in the graph, marked
  `dangling`, and so does a name several things answer to, marked `ambiguous`: a
  broken link is worth seeing;
- [`ego()`](_autosummary/ir.links.html.md#ir.links.ego) cuts out one node with its neighbours, as a nodes-and-links document any
  graph renderer or agent can read.

Nothing here changes what a search returns. The graph is derived: it is kept in the cache
folder until a build changes one of its corpora, so it can be older than the files
(`refresh=True` reads them again).

Link types are documented, not enforced. This module writes `mentions`, `supersedes`,
`amends`, `depends_on`, `part_of` and, between GitHub issues, `blocked_by`; an
extractor of your own can add others, for which these names map to existing vocabularies
(PROV-O, Dublin Core, OSLC, GitHub): `closes`, `implements`, `verifies`, `duplicate_of`,
`derived_from`, `generated_by`, `attributed_to`, `replies_to`, `answers`,
`discusses`, `uses`. A link is stored once, at the end made later: “superseded by X”
is read as X `supersedes` this.

`how` says how much to trust a link: `recorded` (written as a link or a field),
`observed` (named in the text), `inferred` (completed by a guess, such as the
repository of a bare `#12`).

### Module Attributes

| [`HOW`](_autosummary/ir.links.html.md#ir.links.HOW)           | Values of `Link.how`, most to least certain.                                                               |
|----------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| [`DFLT_LIMIT`](_autosummary/ir.links.html.md#ir.links.DFLT_LIMIT)    | Neighbours an [`ego()`](_autosummary/ir.links.html.md#ir.links.ego) document holds unless told otherwise. |
| [`LinkExtractor`](_autosummary/ir.links.html.md#ir.links.LinkExtractor) | `(document) -> links`.                                                                                     |

### Functions

| [`decision_links`](_autosummary/ir.links.html.md#ir.links.decision_links)(doc)                              | `Supersedes` / `Amends` lines, in either direction, with whatever they name.                                                                                          |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`describe`](_autosummary/ir.links.html.md#ir.links.describe)(around)                                 | An [`ego()`](_autosummary/ir.links.html.md#ir.links.ego) document as text: one line per link, with where it was read.                                                |
| [`documents`](_autosummary/ir.links.html.md#ir.links.documents)(corpora, \*[, exclude, read_files])    | `(document, node)` for each artifact of `corpora` (`{name: corpus}`).                                                                                                 |
| [`ego`](_autosummary/ir.links.html.md#ir.links.ego)(node_id, \*[, depth, types, limit, graph])   | [`LinkGraph.ego()`](_autosummary/ir.links.html.md#ir.links.LinkGraph.ego) in `graph` (default: [`link_graph()`](_autosummary/ir.links.html.md#ir.links.link_graph) of every corpus). |
| [`exclusion`](_autosummary/ir.links.html.md#ir.links.exclusion)(patterns)                              | `(path) -> whether it is under one of the exclude ``patterns`.                                                                                                        |
| [`field_links`](_autosummary/ir.links.html.md#ir.links.field_links)(doc)                                 | What the index records as a field: a package's `deps`, a skill's `parent`.                                                                                            |
| [`github_links`](_autosummary/ir.links.html.md#ir.links.github_links)(doc)                                | Issues, pull requests and discussions: their URL, `owner/repo#12`, or `#12`.                                                                                          |
| [`issue_links`](_autosummary/ir.links.html.md#ir.links.issue_links)(doc)                                 | What GitHub records between issues ([`ir.issues`](_autosummary/ir.issues.html.md#module-ir.issues)): what blocks one, its parent.                        |
| [`link_graph`](_autosummary/ir.links.html.md#ir.links.link_graph)([corpora, refresh, open_corpus, ...]) | The links of the built `corpora` (default: every registered one).                                                                                                     |
| [`link_rank`](_autosummary/ir.links.html.md#ir.links.link_rank)(link)                                  | What orders links, the most telling first: typed before `mentions`, then the more certain.                                                                            |
| [`link_record`](_autosummary/ir.links.html.md#ir.links.link_record)(link)                                | `link` as an entry of a nodes-and-links document.                                                                                                                     |
| [`links_of`](_autosummary/ir.links.html.md#ir.links.links_of)(doc, \*[, extractors])                  | The links of one document: each target once per type, at its first line.                                                                                              |
| [`make_graph`](_autosummary/ir.links.html.md#ir.links.make_graph)(docs, \*[, extractors, exclude, ...]) | The [`LinkGraph`](_autosummary/ir.links.html.md#ir.links.LinkGraph) of `docs` (`(document, node)` pairs).                                                                  |
| [`markdown_links`](_autosummary/ir.links.html.md#ir.links.markdown_links)(doc)                              | `[text](other.md)` and `[text]: other.md`, for targets that are local files.                                                                                          |
| [`notes_on`](_autosummary/ir.links.html.md#ir.links.notes_on)(node)                                   | What a reader has to know of a node that is not simply an indexed thing.                                                                                              |
| [`other_copies`](_autosummary/ir.links.html.md#ir.links.other_copies)(nodes)                              | The nodes of an issue that another corpus holds too, where its links are.                                                                                             |
| [`real_path`](_autosummary/ir.links.html.md#ir.links.real_path)(path)                                  | Where the symbolic links of `path` lead; itself when no file can have that name.                                                                                      |
| [`skill_mentions`](_autosummary/ir.links.html.md#ir.links.skill_mentions)(doc)                              | A skill named as one: "the `x` skill", "skill `x`", `skills/x/SKILL.md`.                                                                                              |
| [`wiki_links`](_autosummary/ir.links.html.md#ir.links.wiki_links)(doc)                                  | `[[name]]`, `[[name|text]]` and `[[name#section]]`.                                                                                                                   |

### Classes

| [`Link`](_autosummary/ir.links.html.md#ir.links.Link)(src, dst[, type, source_file, ...])         | One typed link.                                                                                          |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`LinkDocument`](_autosummary/ir.links.html.md#ir.links.LinkDocument)(id, text[, path, place, repo, ...]) | What an extractor reads: one artifact's text, and where it comes from.                                   |
| [`LinkGraph`](_autosummary/ir.links.html.md#ir.links.LinkGraph)(nodes, links[, unread])                | Nodes (`{id: node}`) and the [`Link`](_autosummary/ir.links.html.md#ir.links.Link) records between them. |

### ir.links.DFLT_LIMIT *= 50*

Neighbours an [`ego()`](_autosummary/ir.links.html.md#ir.links.ego) document holds unless told otherwise.

### ir.links.HOW *= ('recorded', 'observed', 'inferred')*

Values of `Link.how`, most to least certain.

### *class* ir.links.Link(src, dst, type='mentions', source_file=None, source_line=None, how='recorded', label='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One typed link. `dst` is a node id, or what the text names (see `_NAMED`).

#### label *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

What the text calls the target, if anything.

### *class* ir.links.LinkDocument(id, text, path=None, place=None, repo=None, fields=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What an extractor reads: one artifact’s text, and where it comes from.

#### link(dst, `*`, line=None, \*\*kw)

A [`Link`](_autosummary/ir.links.html.md#ir.links.Link) from this document, with its provenance.

* **Return type:**
  [`Link`](_autosummary/ir.links.html.md#ir.links.Link)

#### path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

The file `text` was read from; `None` when it comes from the index.

#### place *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Where its relative links start from when `text` comes from the index and nothing
may be looked up on the disk: what they name is then told by the path alone.

#### *property* prose *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[int](https://docs.python.org/3/builtins/functions.html#int), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]]*

`(line number, line)` outside fenced code, whose links are examples.

#### repo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`owner/name` of the GitHub repository the file is in, which a bare `#12` needs.

### ir.links.LinkExtractor

`(document) -> links`. A target is written as a node id or in a `_NAMED` form.

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`LinkDocument`](_autosummary/ir.links.html.md#ir.links.LinkDocument)], [`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]]

### *class* ir.links.LinkGraph(nodes, links, unread=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Nodes (`{id: node}`) and the [`Link`](_autosummary/ir.links.html.md#ir.links.Link) records between them.

It has the methods of a [`GraphStore`](_autosummary/ir.graph.html.md#ir.graph.GraphStore). `unread` maps each corpus
that could not be opened to the reason.

#### ego(node_id, `*`, depth=1, types=None, limit=50)

`node_id` and what is at most `depth` links away, in either direction.

Returns `{"focus", "nodes", "links", "omitted", "unread"}`: a JSON-ready
nodes-and-links document. Only links of `types` are followed and given (default: all). At most
`limit` neighbours are kept, the nearest first, then typed links before
`mentions` and the more certain before the less; `omitted` counts the others
that were reached.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### links_at(node_id)

The links with `node_id` at either end.

* **Return type:**
  [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

#### neighbors(node_id, `*`, edge_type=None)

The ids `node_id` links to, by links of `edge_type` if given.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### resolve(name)

The id of the node `name` stands for.

`name` is a node id, an artifact id, a file path, an issue (its URL or
`owner/repo#12`) or a title. Raises `LookupError` when nothing answers to it,
or when several things do; the message then names them.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.links.decision_links(doc)

`Supersedes` / `Amends` lines, in either direction, with whatever they name.

The targets are on the same line, or in the list under it: a Markdown or wiki link, a
GitHub issue, or `ADR 12` (the decision with that number in the same folder).
`recorded` when the line starts with the word. In running text, `observed`, and
only when the sentence is about this document (“this amends ADR 2”, “Status: accepted,
superseded by #4”): one about anything else (“ADR 5 supersedes ADR 2”, “none of this
supersedes it”) is left out. A sentence with no subject (“Amends ADR 2.”) is read as
about this document, except inside a table; a question or a condition is not told
from a statement.

```pycon
>>> d = LinkDocument("r:a", "- **Status**: superseded by ADR-0012", path="/d/3-a.md")
>>> [(link.src, link.type, link.dst) for link in decision_links(d)]
[('adr:/d#12', 'supersedes', 'r:a')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.describe(around)

An [`ego()`](_autosummary/ir.links.html.md#ir.links.ego) document as text: one line per link, with where it was read.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.links.documents(corpora, `*`, exclude=(), read_files=True)

`(document, node)` for each artifact of `corpora` (`{name: corpus}`).

The text is the file’s, so that a link has a line; the indexed text when there is no
readable file, or when the corpus was built with a redaction that cannot be repeated
here. A file’s text is as it is on disk; what [`make_graph()`](_autosummary/ir.links.html.md#ir.links.make_graph) keeps of it is
redacted. Artifacts under an `exclude` pattern are left out.

`read_files=False` gives the indexed text of them all, and looks nothing up on the
disk: a file can hold more than was indexed, or be a link to another corpus’s.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`LinkDocument`](_autosummary/ir.links.html.md#ir.links.LinkDocument), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

### ir.links.ego(node_id, `*`, depth=1, types=None, limit=50, graph=None)

[`LinkGraph.ego()`](_autosummary/ir.links.html.md#ir.links.LinkGraph.ego) in `graph` (default: [`link_graph()`](_autosummary/ir.links.html.md#ir.links.link_graph) of every corpus).

```pycon
>>> docs = [LinkDocument("n:a", "see [[b]]"), LinkDocument("n:b", "# The other")]
>>> node = lambda d: _node_of(d, "n", d.id[2:], path=None)
>>> around = ego("n:b", graph=make_graph([(d, node(d)) for d in docs]))
>>> [n["title"] for n in around["nodes"]]
['The other', 'a']
>>> [(x["source"], x["type"], x["target"]) for x in around["links"]]
[('n:a', 'mentions', 'n:b')]
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.links.exclusion(patterns)

`(path) -> whether it is under one of the exclude ``patterns`.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ir.links.field_links(doc)

What the index records as a field: a package’s `deps`, a skill’s `parent`.

No line of a file says it, so these links have no `source_file`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.github_links(doc)

Issues, pull requests and discussions: their URL, `owner/repo#12`, or `#12`.

A bare `#12` is read in the document’s own repository, and left out when that is
not known: nothing then says which issue it is.

```pycon
>>> d = LinkDocument("r:a", "after acme/tool#7 and #12", repo="acme/app")
>>> [(link.dst, link.how) for link in github_links(d)]
[('github:acme/tool#7', 'recorded'), ('github:acme/app#12', 'inferred')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.issue_links(doc)

What GitHub records between issues ([`ir.issues`](_autosummary/ir.issues.html.md#module-ir.issues)): what blocks one, its parent.

Each is read from either end, so one issue of the two is enough. No line of a file
says it, so these links have no `source_file`.

```pycon
>>> d = LinkDocument("i:acme/app#1", "", fields={
...     "github_issue": "acme/app#1", "blocked_by": ["acme/tool#7"], "sub_issues": ["acme/app#2"]})
>>> [(x.src, x.type, x.dst) for x in issue_links(d)]
[('i:acme/app#1', 'blocked_by', 'github:acme/tool#7'), ('github:acme/app#2', 'part_of', 'i:acme/app#1')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.link_graph(corpora=None, \*, refresh=False, open_corpus=<function open_built_corpus>, audience=None)

The links of the built `corpora` (default: every registered one).

Kept in the cache folder, and read again from the sources when a build changed a
corpus or the exclude file was edited since, or with `refresh=True`. A corpus that
cannot be opened is left out and named in `unread`. `LookupError` when one of
`corpora` is not built.

`audience` (`"relay"`, `"public"`) says who will see it: only the corpora open to
them are read, and naming another in `corpora` is refused
([`ir.visibility.NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen)). Only what was indexed is then read, not the files, so
a link has no line, and a bare `#12` no repository (but in an issue, which knows its own). A link to a file that is in none of
the corpora is left out, whether the file is there or not.

* **Return type:**
  [`LinkGraph`](_autosummary/ir.links.html.md#ir.links.LinkGraph)

### ir.links.link_rank(link)

What orders links, the most telling first: typed before `mentions`, then the more certain.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)

### ir.links.link_record(link)

`link` as an entry of a nodes-and-links document.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.links.links_of(doc, \*, extractors=(<function field_links>, <function issue_links>, <function decision_links>, <function markdown_links>, <function wiki_links>, <function github_links>, <function skill_mentions>))

The links of one document: each target once per type, at its first line.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.make_graph(docs, \*, extractors=(<function field_links>, <function issue_links>, <function decision_links>, <function markdown_links>, <function wiki_links>, <function github_links>, <function skill_mentions>), exclude=(), follow=True)

The [`LinkGraph`](_autosummary/ir.links.html.md#ir.links.LinkGraph) of `docs` (`(document, node)` pairs).

Links to files under an `exclude` pattern are left out, and secrets redacted from
what the graph keeps of a text: the names of its targets and their labels. With
`follow=False` a target is matched by its path as written, not by where symbolic
links lead.

* **Return type:**
  [`LinkGraph`](_autosummary/ir.links.html.md#ir.links.LinkGraph)

### ir.links.markdown_links(doc)

`[text](other.md)` and `[text]: other.md`, for targets that are local files.

```pycon
>>> d = LinkDocument("r:a", "see [the plan](../plan.md#why)", path="/d/x/a.md")
>>> [(link.dst, link.source_line, link.label) for link in markdown_links(d)]
[('file:/d/plan.md', 1, 'the plan')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.notes_on(node)

What a reader has to know of a node that is not simply an indexed thing.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.links.other_copies(nodes)

The nodes of an issue that another corpus holds too, where its links are.

A note about an issue (a file whose `github_issue` names it) is not a copy of it.

* **Return type:**
  [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.links.real_path(path)

Where the symbolic links of `path` lead; itself when no file can have that name.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.links.skill_mentions(doc)

A skill named as one: “the `x` skill”, “skill `x`”, `skills/x/SKILL.md`.

```pycon
>>> [link.dst for link in skill_mentions(LinkDocument("s:a", "use the `tidy-up` skill"))]
['skill:tidy-up']
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]

### ir.links.wiki_links(doc)

`[[name]]`, `[[name|text]]` and `[[name#section]]`.

```pycon
>>> d = LinkDocument("r:a", "as in [[storage-choice|that note]], not `[[form]]`")
>>> [(link.dst, link.label) for link in wiki_links(d)]
[('wiki:storage-choice', 'that note')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](_autosummary/ir.links.html.md#ir.links.Link)]


# _autosummary/ir.links_page.html.md

# ir.links_page

One web page to look around the links between indexed things (issue #241).

[`page()`](_autosummary/ir.links_page.html.md#ir.links_page.page) returns the page as text, a pure function of the graph: whoever has a server
mounts it, whoever has none writes it to a file:

```default
from pathlib import Path
from ir.links_page import page

Path("links.html").write_text(page(focus="owner/repo#12"), encoding="utf-8")
```

The page fetches nothing: its data, its script and the library that draws it (Cytoscape.js,
MIT, in `ir/data/links_page`) are all inside. It shows one item by its title, with what
links to it at the left and what it links to at the right, then each link with the file and
the line it was read from, if it was read from a file. A tap on a neighbour moves there,
and Back comes back.

Like `ir neighbors`, it shows paths and titles of the machine’s own files, so it is as
private as they are. `ir neighbors NAME --page links.html` writes one.

### Module Attributes

| [`DFLT_DEPTH`](_autosummary/ir.links_page.html.md#ir.links_page.DFLT_DEPTH)   | How far from `focus`, and how many items, its page goes.   |
|---------------------------------------------------------------|------------------------------------------------------------|

### Functions

| [`page`](_autosummary/ir.links_page.html.md#ir.links_page.page)(\*[, focus, graph, depth, limit])      | A self-contained HTML page of `graph` (default: [`link_graph()`](_autosummary/ir.links.html.md#ir.links.link_graph)).   |
|----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`page_data`](_autosummary/ir.links_page.html.md#ir.links_page.page_data)(graph, \*[, focus, depth, limit]) | What the page reads: `{"focus", "nodes", "links", "files", "unread"}`, compact.                                                       |

### ir.links_page.DFLT_DEPTH *= 2*

How far from `focus`, and how many items, its page goes.

### ir.links_page.page(`*`, focus=None, graph=None, depth=2, limit=500)

A self-contained HTML page of `graph` (default: [`link_graph()`](_autosummary/ir.links.html.md#ir.links.link_graph)).

With `focus` (an id, a path, a title or `owner/repo#12`) it opens on that item and
holds only what is at most `depth` links from it, the `limit` nearest; an item with
more links than the page holds says how many are left out. Without, it holds the whole
graph and opens on a search box. Raises `LookupError` when no item, or more than one,
answers to `focus`.

```pycon
>>> text = page(graph=LinkGraph({}, []))
>>> text.startswith("<!doctype html>"), "https://cdn" in text
(True, False)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.links_page.page_data(graph, `*`, focus=None, depth=2, limit=500)

What the page reads: `{"focus", "nodes", "links", "files", "unread"}`, compact.

A node is `[id, title, kind, notes, number of links in the graph]`; a link is
`[source, target, type, how, file, line]`, its ends and file by position. `unread`
names the corpora that could not be opened.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/ir.maintenance.html.md

# ir.maintenance

Idempotent background-work runner — `ir maintain` (issue #58).

The *executing* half of ir’s maintenance story (the declarative half is
[`ir.policy`](_autosummary/ir.policy.html.md#module-ir.policy)). [`maintain()`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain) reads each corpus’s resolved
[`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) and does the work that is **due**:

- an **incremental rebuild** when reindex is due (`source-change` is always
  due — the build is a near-no-op when nothing changed; `interval` only when
  stale; `manual` never);
- when `synopsis.enabled`, the rebuild gives new / changed artifacts an LLM synopsis
  ([`ir.policy.with_policy_synopsis()`](_autosummary/ir.policy.html.md#ir.policy.with_policy_synopsis), as any build of the registered corpus does) —
  and because that build may call an LLM, it is run **only inside the policy’s
  downtime window**.

It is safe to call as often as a scheduler likes: it no-ops when nothing is due,
and records `last_maintained` so interval policies converge. ir runs the work;
*scheduling* it is external — a cron / launchd entry calls `ir maintain --all`
every N minutes, and the downtime window lives in the policy (data), not in ir.

[`ir.schedule`](_autosummary/ir.schedule.html.md#module-ir.schedule) installs that entry for you (`ir schedule`) and reports on it;
it writes a definition and exits, so the executor is still cron / launchd:

```default
# what `ir schedule --every 15m` writes on a cron machine:
*/15 * * * *  <python> -m ir maintain --all >> ~/.cache/ir/maintain.log 2>&1
```

Because a scheduled run has nobody watching it, [`maintain()`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain) is fault-isolated
per corpus: one corpus failing is recorded on its own result and the sweep carries
on, rather than aborting and leaving the corpora after it silently unmaintained.
Within a corpus of files, one that cannot be read is skipped and named on the result;
that is not a failure, unless most of them cannot be.

### Module Attributes

| [`DFLT_STALE_LOCK_AFTER`](_autosummary/ir.maintenance.html.md#ir.maintenance.DFLT_STALE_LOCK_AFTER)   | A lock older than this is assumed to belong to a run that was killed rather than one still working.                                          |
|--------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_STUCK_INTERVALS`](_autosummary/ir.maintenance.html.md#ir.maintenance.DFLT_STUCK_INTERVALS)    | A run holding the lock for more than this many scheduled intervals is reported as possibly stuck (an hourly job should not run for 3 hours). |

### Functions

| [`lock_path`](_autosummary/ir.maintenance.html.md#ir.maintenance.lock_path)()                                       | Where the single-run lock lives (regenerable, so the cache dir).                                      |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| [`maintain`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain)([name, all, now, dry_run, progress])     | Run due background work for one corpus (*name*) or every registered one (*all*).                      |
| [`maintain_corpus`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain_corpus)(name, \*[, now, dry_run, full])   | Do the due background work for one corpus (idempotent).                                               |
| [`single_run`](_autosummary/ir.maintenance.html.md#ir.maintenance.single_run)(\*[, path, stale_after])               | Hold the maintenance lock, or raise [`MaintenanceBusy`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceBusy). |
| [`stuck_run_problem`](_autosummary/ir.maintenance.html.md#ir.maintenance.stuck_run_problem)(every_minutes, \*[, path, ...]) | A warning if a live maintenance run has outlived *stuck_intervals* intervals.                         |

### Classes

| [`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult)(name, ran, reason[, ...])   | What [`maintain_corpus()`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain_corpus) did (or would do) for one corpus.   |
|------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|

### Exceptions

| [`MaintenanceBusy`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceBusy)   | Another maintenance run holds the lock.   |
|--------------------------------------------------------------------|-------------------------------------------|

### ir.maintenance.DFLT_STALE_LOCK_AFTER *= datetime.timedelta(seconds=21600)*

A lock older than this is assumed to belong to a run that was killed rather
than one still working. Generous, because a first full build of a large corpus
legitimately takes a long time and reclaiming a *live* lock is the bad outcome.

### ir.maintenance.DFLT_STUCK_INTERVALS *= 3*

A run holding the lock for more than this many scheduled intervals is
reported as possibly stuck (an hourly job should not run for 3 hours).

### *exception* ir.maintenance.MaintenanceBusy

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Another maintenance run holds the lock.

### *class* ir.maintenance.MaintenanceResult(name, ran, reason, reindex=False, synopsis=False, records=None, error=None, skipped=dict(), left_out=(), incomplete=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`maintain_corpus()`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain_corpus) did (or would do) for one corpus.

#### incomplete *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{artifact: reason}` of the synopses that could not be written.

#### left_out *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ()*

The nested git repositories that the corpus is told to leave out.

#### skipped *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`{name: reason}` of the files that could not be read; the rest is indexed.

### ir.maintenance.lock_path()

Where the single-run lock lives (regenerable, so the cache dir).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.maintenance.maintain(name=None, `*`, all=False, now=None, dry_run=False, progress=None)

Run due background work for one corpus (*name*) or every registered one (*all*).

With neither, defaults to all registered corpora. Returns one
[`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult) per corpus considered.

**A named corpus raises; a sweep records.** Asking for one corpus by name is a
direct request, and swallowing its error would turn a typo’d name into a
result that reads as success to any caller written before `error` existed.
A sweep is the unattended case, where the opposite is true: one corpus
failing must not leave every corpus after it stale with nothing to say so.

*progress*, when given, is called with a heartbeat line as each corpus starts
and finishes, so a long run leaves a trail in the scheduled job’s log.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult)]

### ir.maintenance.maintain_corpus(name, `*`, now=None, dry_run=False, full=True)

Do the due background work for one corpus (idempotent).

Reads the corpus’s resolved policy and its `last_maintained` time, decides
whether a (synopsis-aware) reindex is due *and* permitted now, and — unless
`dry_run` — runs the incremental build and records the run.

* **Return type:**
  [`MaintenanceResult`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceResult)

### ir.maintenance.single_run(`*`, path=None, stale_after=None)

Hold the maintenance lock, or raise [`MaintenanceBusy`](_autosummary/ir.maintenance.html.md#ir.maintenance.MaintenanceBusy).

Two maintenance runs on one corpus store are not safe: the packed store
rewrites `matrix`/`ids`/`metas` as separate files, so interleaved
writers can leave a matrix whose rows no longer line up with its ids — an
index that answers confidently and wrongly, with nothing raised. launchd
already runs one instance per label, but that does not cover cron (which
happily stacks runs) or the manual `ir maintain --all` this tool’s own
menu suggests while the agent may be mid-run.

A lock whose owning process is gone, or which is older than *stale_after*, is
reclaimed — a killed run must not wedge maintenance forever.

### ir.maintenance.stuck_run_problem(every_minutes, `*`, path=None, now=None, stuck_intervals=3)

A warning if a live maintenance run has outlived *stuck_intervals* intervals.

Reads the single-run lock (pid + start time); `None` when there is no lock,
its holder is gone, the interval is unknown, or the run is within bounds.
Read-only: it never kills or reclaims anything.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ir.miss.html.md

# ir.miss

Lexical miss signals: did a keyword search actually find what was asked for?

A deterministic search returns *something* for almost any query, so “got hits”
says little about whether the right thing was found. These are model-free,
auditable facts an agent’s Evaluator (raglab) can use to decide to reformulate
(ir_13 §1.3, ir_09 §3):

- `zero_hits`: retrieval returned nothing;
- `missing_required`: terms the answer must mention (an entity the user named)
  that appear in none of the committed hits;
- `missing_in_candidates`: the subset of those absent from every *retrieved*
  candidate too, which separates “retrieval missed it, reformulate” from “the
  selection was too tight, widen it”.

Matching is whole-word, case-insensitive, per `\w` boundary. Known limits: no
word boundaries in CJK text (`東京` is not found inside a sentence), no plural or
spelling folding (`invoice` vs `invoices`, `ci-cd` vs `CI/CD`), no Unicode
normalisation. Fold both sides first if that matters.

They are **signals, never directives**: ir reports them (`Selection.signals`,
`Selection.sufficient`) and never re-queries; the back-edge belongs to the
agent layer.

### Functions

| [`lexical_miss`](_autosummary/ir.miss.html.md#ir.miss.lexical_miss)(hits, \*[, required, candidates])   | Miss signals for the committed `hits`; `{"miss": bool, ...}`.                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`mentions_term`](_autosummary/ir.miss.html.md#ir.miss.mentions_term)(haystack, term)                    | Whole-word, case-insensitive containment (a multi-word term must appear as a phrase). |

### ir.miss.lexical_miss(hits, `*`, required=(), candidates=None)

Miss signals for the committed `hits`; `{"miss": bool, ...}`.

`required` are terms the answer must mention. `candidates` (all retrieved
hits, a superset of `hits`) enables `zero_hits` over retrieval and
`missing_in_candidates`; without it the committed hits stand in for both.

```pycon
>>> hit = SearchHit("a", "doc", 1.0, "the acme invoice")
>>> lexical_miss([hit], required=["acme", "globex"])["missing_required"]
['globex']
>>> lexical_miss([])["miss"]
True
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.miss.mentions_term(haystack, term)

Whole-word, case-insensitive containment (a multi-word term must appear as a phrase).

`haystack` must already be case-folded.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/ir.policy.html.md

# ir.policy

Per-corpus policy — how a corpus is segmented/stored and what background work it gets.

This is the *declarative* half of ir’s maintenance story (issue #58): a corpus’s
policy lives as **data** in its registry entry, and ir resolves an effective
policy by layering `entry` over per-`kind` defaults over a global default.
An idempotent [`ir.maintenance.maintain()`](_autosummary/ir.maintenance.html.md#ir.maintenance.maintain) reads the policy and does the due
work; *scheduling* that work (cron / launchd, or an orchestration layer’s budget
governor) stays **external** — ir never imports an orchestration layer, and there
is no global `Settings` singleton (policy is per-corpus data, injected, not a
process-wide mutable). The light path stays a one-liner: every field has a smart
default, so `ir build skills` needs no policy at all.

The three policy axes:

- **reindex** — *when* to rebuild: `"source-change"` (default; rebuild is a
  near-no-op when nothing changed, so it is always safe to run), `"interval"`
  (only when older than `every_hours`), or `"manual"` (never automatic).
- **synopsis** — *whether/when* to attach LLM synopses (the expensive,
  off-by-default work): only the `recent` slice, and by `ir maintain` only during
  `downtime_hours` (`ir build` writes the missing ones whenever it is run).
  Synopsis is realized as a strategy wrapper ([`ir.with_synopsis()`](_autosummary/ir.html.md#ir.with_synopsis)), so it is
  incremental — only new/changed artifacts are synthesized.
- **storage** — the persistence backend. Today only `"local"` (the file store);
  a `vd.Collection` backend is the documented future seam (issue #28).

### Module Attributes

| [`REINDEX_TRIGGERS`](_autosummary/ir.policy.html.md#ir.policy.REINDEX_TRIGGERS)   | Accepted `reindex.on` triggers.                                   |
|---------------------------------------------------------------------|-------------------------------------------------------------------|
| [`STORAGE_BACKENDS`](_autosummary/ir.policy.html.md#ir.policy.STORAGE_BACKENDS)   | Storage backends ir can resolve today.                            |
| [`SYNOPSIS_SCOPES`](_autosummary/ir.policy.html.md#ir.policy.SYNOPSIS_SCOPES)    | those of its window, or every one.                                |
| [`KINDS_WITH_TIME`](_autosummary/ir.policy.html.md#ir.policy.KINDS_WITH_TIME)    | The kinds of corpus whose artifacts can say when they were made.  |
| [`GLOBAL_DEFAULT`](_autosummary/ir.policy.html.md#ir.policy.GLOBAL_DEFAULT)     | The global fallback policy (any kind without a specific default). |
| [`DEFAULTS_BY_KIND`](_autosummary/ir.policy.html.md#ir.policy.DEFAULTS_BY_KIND)   | Per-kind maintenance defaults.                                    |

### Functions

| [`default_policy_for_kind`](_autosummary/ir.policy.html.md#ir.policy.default_policy_for_kind)(kind)                | The smart-default [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for a corpus `kind`.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| [`in_downtime`](_autosummary/ir.policy.html.md#ir.policy.in_downtime)(policy, now)                     | Whether `now` falls inside the synopsis `downtime_hours` window.                                            |
| [`is_reindex_due`](_autosummary/ir.policy.html.md#ir.policy.is_reindex_due)(policy, last_maintained, now) | Whether a reindex is due under `policy` given the last-maintained time.                                     |
| [`resolve_policy`](_autosummary/ir.policy.html.md#ir.policy.resolve_policy)(entry)                        | The effective policy for a registry `entry`: entry over kind over global.                                   |
| [`resolve_storage`](_autosummary/ir.policy.html.md#ir.policy.resolve_storage)(entry)                       | The effective storage spec for an `entry` (default `{"backend": "local"}`).                                 |
| [`with_policy_synopsis`](_autosummary/ir.policy.html.md#ir.policy.with_policy_synopsis)(strategy, entry)        | `strategy` with the synopses that the policy of `entry` asks for, if any.                                   |

### Classes

| [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)([reindex, synopsis])   | The background-work policy for one corpus (reindex + synopsis).   |
|-------------------------------------------------------------------------------------------|-------------------------------------------------------------------|
| [`ReindexPolicy`](_autosummary/ir.policy.html.md#ir.policy.ReindexPolicy)([on, every_hours])         | When to (incrementally) rebuild a corpus.                         |
| [`SynopsisPolicy`](_autosummary/ir.policy.html.md#ir.policy.SynopsisPolicy)([enabled, scope, ...])    | Whether/when to attach (expensive, LLM-generated) synopses.       |

### ir.policy.DEFAULTS_BY_KIND *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)]* *= {'files': {'reindex': {'on': 'source-change'}}, 'issues': {'reindex': {'every_hours': 24, 'on': 'interval'}}, 'packages': {'reindex': {'on': 'source-change'}}, 'records': {'reindex': {'every_hours': 24, 'on': 'interval'}}, 'reports': {'reindex': {'on': 'source-change'}}, 'sessions': {'reindex': {'every_hours': 24, 'on': 'interval'}, 'synopsis': {'downtime_hours': [2, 6], 'enabled': False, 'scope': 'recent', 'window_days': 30}}, 'skills': {'reindex': {'on': 'source-change'}}}*

Per-kind maintenance defaults. The rule of thumb encoded here:
*small, fully-enumerable* corpora (skills/packages/reports/files) rebuild on
source change (cheap, exact); *large, append-mostly, time-stamped* corpora
(sessions) rebuild on an interval and keep synopsis off by default, with a
downtime window ready for when it is turned on. New kinds register here.

### ir.policy.GLOBAL_DEFAULT *= MaintenancePolicy(reindex=ReindexPolicy(on='source-change', every_hours=None), synopsis=SynopsisPolicy(enabled=False, scope='recent', window_days=30, downtime_hours=None))*

The global fallback policy (any kind without a specific default).

### ir.policy.KINDS_WITH_TIME *= ('sessions', 'records', 'issues')*

The kinds of corpus whose artifacts can say when they were made.

### *class* ir.policy.MaintenancePolicy(reindex=ReindexPolicy(), synopsis=SynopsisPolicy())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The background-work policy for one corpus (reindex + synopsis).

#### merged(override)

Layer an `override` dict on top of this policy (entry over defaults).

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### ir.policy.REINDEX_TRIGGERS *= ('source-change', 'interval', 'manual')*

Accepted `reindex.on` triggers.

### *class* ir.policy.ReindexPolicy(on='source-change', every_hours=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

When to (incrementally) rebuild a corpus.

### ir.policy.STORAGE_BACKENDS *= ('local',)*

Storage backends ir can resolve today. `"vd"` (vd.Collection) is the
documented future backend, gated on issue #28.

### ir.policy.SYNOPSIS_SCOPES *= ('recent', 'all')*

those of its window, or every one.

* **Type:**
  The artifacts a synopsis policy is for

### *class* ir.policy.SynopsisPolicy(enabled=False, scope='recent', window_days=30, downtime_hours=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Whether/when to attach (expensive, LLM-generated) synopses.

`downtime_hours` is a `[start, end)` pair of local-clock hours
(wrapping past midnight is allowed, e.g. `(22, 6)`); `None` means
“any time”. `scope="recent"` limits synthesis to artifacts whose
timestamp is within `window_days` when it is indexed (in the kinds that have
one, [`KINDS_WITH_TIME`](_autosummary/ir.policy.html.md#ir.policy.KINDS_WITH_TIME); the others are synthesized whole);
`scope="all"` synthesizes every artifact (bounded by incrementality).

### ir.policy.default_policy_for_kind(kind)

The smart-default [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for a corpus `kind`.

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### ir.policy.in_downtime(policy, now)

Whether `now` falls inside the synopsis `downtime_hours` window.

`None` window means “any time”. A window whose start hour is greater than
its end hour wraps past midnight (e.g. `(22, 6)` is 22:00–06:00).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.policy.is_reindex_due(policy, last_maintained, now)

Whether a reindex is due under `policy` given the last-maintained time.

- `source-change` is always due (the build is incremental and a no-op when
  nothing changed, so running it cannot do harm).
- `interval` is due when never maintained or older than `every_hours`.
- `manual` is never automatically due.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.policy.resolve_policy(entry)

The effective policy for a registry `entry`: entry over kind over global.

A v1 entry (no `maintenance` key) resolves to its kind’s smart default, so
existing corpora gain a sensible policy without a migration.

* **Return type:**
  [`MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)

### ir.policy.resolve_storage(entry)

The effective storage spec for an `entry` (default `{"backend": "local"}`).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.policy.with_policy_synopsis(strategy, entry)

`strategy` with the synopses that the policy of `entry` asks for, if any.

The one place that turns the policy into a strategy, so that every build of a corpus
has the same one and none redoes, or drops, what another wrote.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)


# _autosummary/ir.querylog.html.md

# ir.querylog

The query log: one record per search, the explicit feedback on it, and the miss report.

A search that fails says nothing unless someone writes it down. `ir find` (and, opt-in,
`ir discover --log`) appends one JSON record per query; `ir feedback` appends the
explicit signal that a search missed; `ir misses` reads both back as the input to an
improvement loop (synonym-ledger entries, eval cases, index gaps). `ir` only records
and reports: deciding what to change belongs to the loop that consumes the report.

Record kinds, one JSON object per line:

- `find`: `query_id, ts, caller, session, query, scopes, corpora, k, mode, hits
  [{source, id, score}], outcome (hits | abstained | zero | timeout | error), skipped_scopes,
  skipped_corpora, latency_ms` (and `error` when the outcome is one; `verb` when the
  search was a step of another verb, as `related`; `audience` when it was asked for
  someone else than the owner, and `withheld_corpora`, those not open to them);
- `feedback`: `query_id, ts, caller, wanted, wrong, found_elsewhere`.

The log is a seam (`log=`): anything with `append(record)` and iteration over
records. The default, [`JsonlLog`](_autosummary/ir.querylog.html.md#ir.querylog.JsonlLog), appends to `<data dir>/querylog.jsonl`
(`$IR_QUERY_LOG` overrides the path); a `dol` store or a database drops in.

```pycon
>>> log = MemoryLog()
>>> rec = log_find(log, query="x", caller="t", hits=[], outcome="zero", now=0.0)
>>> rec["outcome"], len(list(log))
('zero', 1)
```

### Module Attributes

| [`DFLT_CHAIN_WINDOW_S`](_autosummary/ir.querylog.html.md#ir.querylog.DFLT_CHAIN_WINDOW_S)   | How close (seconds) two finds by the same caller must be to count as one chain of reformulations: the person or assistant asked again because the first missed.   |
|------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MISS_OUTCOMES`](_autosummary/ir.querylog.html.md#ir.querylog.MISS_OUTCOMES)         | Outcomes that count as a miss by themselves (no feedback needed).                                                                                                 |

### Functions

| [`default_caller`](_autosummary/ir.querylog.html.md#ir.querylog.default_caller)()                               | Who is asking, when the caller does not say: `$IR_CALLER`, else `cli`.          |
|-------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`default_log`](_autosummary/ir.querylog.html.md#ir.querylog.default_log)()                                  | The install's query log.                                                        |
| [`default_session`](_autosummary/ir.querylog.html.md#ir.querylog.default_session)()                              | The session asking, when known: `$IR_SESSION`, else Claude Code's session id.   |
| [`find_record`](_autosummary/ir.querylog.html.md#ir.querylog.find_record)(log, query_id)                     | The search record with `query_id` (`None` if absent).                           |
| [`log_feedback`](_autosummary/ir.querylog.html.md#ir.querylog.log_feedback)(log, query_id, \*[, wanted, ...]) | Append the explicit signal that search `query_id` missed; return the record.    |
| [`log_find`](_autosummary/ir.querylog.html.md#ir.querylog.log_find)(log, \*, query, hits, outcome[, ...]) | Append one search record to `log` and return it.                                |
| [`misses`](_autosummary/ir.querylog.html.md#ir.querylog.misses)([log, since, window, now])              | The searches that missed in the last `since`: failed, chained, or flagged.      |
| [`new_query_id`](_autosummary/ir.querylog.html.md#ir.querylog.new_query_id)()                                 | A short, unique, copyable id (`q-` + 10 hex digits).                            |
| [`parse_duration`](_autosummary/ir.querylog.html.md#ir.querylog.parse_duration)(text, \*[, unit])               | Seconds in `"90s"`, `"5m"`, `"2h"`, `"7d"`, `"1w"`; a bare number is in `unit`. |
| [`query_log_path`](_autosummary/ir.querylog.html.md#ir.querylog.query_log_path)()                               | The default log file: `$IR_QUERY_LOG` or `<data dir>/querylog.jsonl`.           |

### Classes

| [`JsonlLog`](_autosummary/ir.querylog.html.md#ir.querylog.JsonlLog)(path)                                   | Append-only JSON-lines file; each record is one `write` of one line.       |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| [`MemoryLog`](_autosummary/ir.querylog.html.md#ir.querylog.MemoryLog)([records])                             | An in-memory log (tests, and callers that only want the records back).     |
| [`MissReport`](_autosummary/ir.querylog.html.md#ir.querylog.MissReport)(since_s, window_s, n_searches[, ...]) | What went wrong in the window: each list holds query-log records.          |
| [`QueryLog`](_autosummary/ir.querylog.html.md#ir.querylog.QueryLog)(\*args, \*\*kwargs)                     | What `ir` needs from a log: append a record, iterate records oldest first. |

### ir.querylog.DFLT_CHAIN_WINDOW_S *= 300*

How close (seconds) two finds by the same caller must be to count as one chain of
reformulations: the person or assistant asked again because the first missed.

### *class* ir.querylog.JsonlLog(path)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Append-only JSON-lines file; each record is one `write` of one line.

### ir.querylog.MISS_OUTCOMES *= ('zero', 'abstained', 'timeout', 'error')*

Outcomes that count as a miss by themselves (no feedback needed).

### *class* ir.querylog.MemoryLog(records=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An in-memory log (tests, and callers that only want the records back).

### *class* ir.querylog.MissReport(since_s, window_s, n_searches, failed=list(), chains=list(), feedback=list(), cut_short=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What went wrong in the window: each list holds query-log records.

- `failed`: searches whose outcome is a miss by itself (zero, abstained, error);
- `chains`: reformulation chains, each a list of 2+ searches by one caller (and
  session) within `window_s` of each other, oldest first, where each search after
  the first follows a miss or shares a word with the one before: the person asked
  again;
- `feedback`: each explicit feedback record, with its search under `"search"`;
- `cut_short`: `{scope: searches}` in which that scope was asked and did not
  answer within its time budget. Such a search often has hits from its other scopes,
  so it is not in `failed`, though what was wanted may be in the silent one.

#### *property* n_misses *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Distinct searches implicated by any signal.

### *class* ir.querylog.QueryLog(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

What `ir` needs from a log: append a record, iterate records oldest first.

### ir.querylog.default_caller()

Who is asking, when the caller does not say: `$IR_CALLER`, else `cli`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.querylog.default_log()

The install’s query log.

* **Return type:**
  [`JsonlLog`](_autosummary/ir.querylog.html.md#ir.querylog.JsonlLog)

### ir.querylog.default_session()

The session asking, when known: `$IR_SESSION`, else Claude Code’s session id.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.querylog.find_record(log, query_id)

The search record with `query_id` (`None` if absent).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.querylog.log_feedback(log, query_id, `*`, wanted=(), wrong=(), found_elsewhere=None, caller=None, now=None, require_known=True)

Append the explicit signal that search `query_id` missed; return the record.

`wanted`: ids that should have come back; `wrong`: ids that came back and are
not it; `found_elsewhere`: where the thing was finally found (free text). Raises
`LookupError` for an unknown `query_id` unless `require_known=False`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.querylog.log_find(log, `*`, query, hits, outcome, caller=None, session=None, scopes=(), corpora=(), k=None, mode=None, skipped_scopes=(), skipped_corpora=(), latency_ms=None, query_id=None, now=None, kind='find', \*\*extra)

Append one search record to `log` and return it.

`hits` are `{source, id, score}` mappings, best first.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.querylog.misses(log=None, `*`, since='7d', window=300, now=None)

The searches that missed in the last `since`: failed, chained, or flagged.

`since`: a duration (a bare number is days). `window`: how close two searches by
one caller must be to form a reformulation chain (a bare number is seconds).

```pycon
>>> log = MemoryLog()
>>> a = log_find(log, query="acme", caller="x", hits=[], outcome="zero", now=100)
>>> b = log_find(log, query="acme corp", caller="x", hits=[{"id": "y"}],
...              outcome="hits", now=160)
>>> report = misses(log, since="1d", now=200)
>>> [r["query"] for r in report.failed], [len(c) for c in report.chains]
(['acme'], [2])
```

* **Return type:**
  [`MissReport`](_autosummary/ir.querylog.html.md#ir.querylog.MissReport)

### ir.querylog.new_query_id()

A short, unique, copyable id (`q-` + 10 hex digits).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.querylog.parse_duration(text, `*`, unit='d')

Seconds in `"90s"`, `"5m"`, `"2h"`, `"7d"`, `"1w"`; a bare number is in `unit`.

```pycon
>>> parse_duration("7d"), parse_duration("5m"), parse_duration(2)
(604800.0, 300.0, 172800.0)
>>> parse_duration("300", unit="s")
300.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### ir.querylog.query_log_path()

The default log file: `$IR_QUERY_LOG` or `<data dir>/querylog.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)


# _autosummary/ir.registry.html.md

# ir.registry

Named-corpus registry — persistent, reusable corpus definitions.

A registry entry records *how* to (re)build a corpus — its `kind` (a source
preset), parameters, and embedder spec — so a corpus becomes a stable name you
can build once and query across sessions. The registry is a single JSON file
under the config dir (`~/.config/ir/corpora.json`).

Presets map to [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource) constructors:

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

| [`PARAMETRIC_KINDS`](_autosummary/ir.registry.html.md#ir.registry.PARAMETRIC_KINDS)   | Kinds that need parameters, so they are never auto-registered from a bare name.   |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### Functions

| [`awaits_build`](_autosummary/ir.registry.html.md#ir.registry.awaits_build)(name, entry)                 | Whether the index of `name` is not known to hold only what `entry` defines.                                                                            |
|--------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`built_presets`](_autosummary/ir.registry.html.md#ir.registry.built_presets)()                           | The presets with a built corpus on this machine, registered or not.                                                                                    |
| [`closed_by`](_autosummary/ir.registry.html.md#ir.registry.closed_by)(name, entry)                    | The files that keep `name` awaiting a build (the first, and how many more).                                                                            |
| [`definition_id`](_autosummary/ir.registry.html.md#ir.registry.definition_id)(entry)                      | What `entry` says a build is to read, as a digest that a full build leaves in its index.                                                               |
| [`get`](_autosummary/ir.registry.html.md#ir.registry.get)(name)                                 | The registry entry for *name*, or `None`.                                                                                                              |
| [`is_built`](_autosummary/ir.registry.html.md#ir.registry.is_built)(name)                            | Whether a build of `name` has left an index here ([`ir.store.holds_an_index()`](_autosummary/ir.store.html.md#ir.store.holds_an_index)). |
| [`policy_for`](_autosummary/ir.registry.html.md#ir.registry.policy_for)(name)                          | The effective [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.              |
| [`register`](_autosummary/ir.registry.html.md#ir.registry.register)(name, kind, \*[, embedder, ...]) | Register (or overwrite) a named corpus definition.                                                                                                     |
| [`registered`](_autosummary/ir.registry.html.md#ir.registry.registered)()                              | All registered corpus definitions, keyed by name.                                                                                                      |
| [`retriever_for`](_autosummary/ir.registry.html.md#ir.registry.retriever_for)(name, \*\*search_defaults)  | A [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.                              |
| [`retrievers`](_autosummary/ir.registry.html.md#ir.registry.retrievers)(\*\*search_defaults)           | A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).                                                                                   |
| [`set_visibility`](_autosummary/ir.registry.html.md#ir.registry.set_visibility)(name, visibility)          | Label the corpus `name` with the widest audience it is for.                                                                                            |
| [`source_for`](_autosummary/ir.registry.html.md#ir.registry.source_for)(name, \*[, withdraw])          | Resolve *name* to a source, auto-registering a preset if needed.                                                                                       |
| [`source_from_entry`](_autosummary/ir.registry.html.md#ir.registry.source_from_entry)(name, entry)            | Reconstruct a `CorpusSource` from a registry entry.                                                                                                    |
| [`unregister`](_autosummary/ir.registry.html.md#ir.registry.unregister)(name)                          | Remove *name* from the registry (does not delete built data).                                                                                          |

### ir.registry.PARAMETRIC_KINDS *= ('files', 'records', 'issues')*

Kinds that need parameters, so they are never auto-registered from a bare name.

### ir.registry.awaits_build(name, entry)

Whether the index of `name` is not known to hold only what `entry` defines.

It is known when the last full build that ended read this very definition, as
[`source_for()`](_autosummary/ir.registry.html.md#ir.registry.source_for) gives it. So an index of an earlier definition, one that Python code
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

Whether a build of `name` has left an index here ([`ir.store.holds_an_index()`](_autosummary/ir.store.html.md#ir.store.holds_an_index)).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.registry.policy_for(name)

The effective [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy) for corpus *name*.

Resolves the registered entry’s `maintenance` over its kind’s smart default
over the global default (see [`ir.policy.resolve_policy()`](_autosummary/ir.policy.html.md#ir.policy.resolve_policy)). An unregistered
name resolves to the global default policy.

### ir.registry.register(name, kind, `*`, embedder='default', strategy=None, maintenance=None, storage=None, search_defaults=None, visibility=None, \*\*params)

Register (or overwrite) a named corpus definition.

Beyond the v1 `kind` / `embedder` / `params`, an entry may now carry
(all optional, with smart per-kind defaults applied at resolution time — see
[`ir.policy`](_autosummary/ir.policy.html.md#module-ir.policy)):

- `strategy` — an [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) (or a
  `{"name", "params"}` spec) persisted so the corpus’s *segmentation* is
  stable across rebuilds. `None` keeps the preset’s default strategy.
- `maintenance` — the background-work policy dict (`reindex` / `synopsis`;
  validated here, see [`ir.policy.MaintenancePolicy`](_autosummary/ir.policy.html.md#ir.policy.MaintenancePolicy)).
- `storage` — the persistence backend (default `{"backend": "local"}`).
- `search_defaults` — this user’s preferred `search` keywords for the corpus
  (`fusion`, `surface_weights`), used when a caller passes none; unknown keys
  are rejected here (see [`ir.search_defaults`](_autosummary/ir.search_defaults.html.md#module-ir.search_defaults)).
- `visibility` — the widest audience the corpus is for (`owner`, `relay` or
  `public`; see [`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)). Registering a corpus again without it keeps
  the label if what is read stays the same (`kind`, `params`, `strategy`, `storage`); a labelled corpus
  that is redefined becomes its owner’s until it is labelled again. A corpus that has an index already is opened
  by [`set_visibility()`](_autosummary/ir.registry.html.md#ir.registry.set_visibility) only: build, then label.

Entries written by older `ir` (none of these keys) keep working unchanged.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.registry.registered()

All registered corpus definitions, keyed by name.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.registry.retriever_for(name, \*\*search_defaults)

A [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) bound to the registered corpus *name*.

Opens the corpus (it must have been built) and wraps it with
[`ir.as_retriever()`](_autosummary/ir.html.md#ir.as_retriever); `search_defaults` (e.g. `mode="hybrid"`) bind to
every call.

### ir.registry.retrievers(\*\*search_defaults)

A lazy `Mapping[name, Retriever]` view over the registry (ir_09 §8).

The query-time projection of the build-recipe registry: each value is a
ready-to-call [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever). This is the source-registry
facade an orchestration layer (`raglab`) consumes — it never opens a corpus
until the key is accessed, and always reflects the current [`registered()`](_autosummary/ir.registry.html.md#ir.registry.registered)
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

When the corpus may no longer hold what it reads ([`ir.issues.Withheld`](_autosummary/ir.issues.html.md#ir.issues.Withheld): a
repository that has turned private), the index made of it stays, and is its owner’s
until a full build of it succeeds, whatever its label. `withdraw` is what says so
of the index (default: [`ir.index.withdraw()`](_autosummary/ir.index.html.md#ir.index.withdraw), which waits for a build that runs).

Its strategy writes the synopses that the corpus’s policy asks for (with an LLM, when
the source is built). To build it, [`ir.index.build_registered()`](_autosummary/ir.index.html.md#ir.index.build_registered) reads it at the
right time.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

### ir.registry.source_from_entry(name, entry)

Reconstruct a `CorpusSource` from a registry entry.

A persisted `strategy` spec (registry v2) is reconstructed and passed to
the preset constructor, so a corpus’s segmentation survives across rebuilds.
A v1 entry (no `strategy`) passes `strategy=None` and keeps the preset’s
default — unchanged behavior.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

### ir.registry.unregister(name)

Remove *name* from the registry (does not delete built data).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ir.related.html.md

# ir.related

What is related to what a search finds: the search picks the start, the links go on (issue #241).

A search returns what matches the words. What it should have led to (the decision that
replaced this one, the issue two notes discuss, the package both build on) often shares no
word with the query, but it is linked. [`related()`](_autosummary/ir.related.html.md#ir.related.related) starts from the first hits of
[`ir.find.find()`](_autosummary/ir.find.html.md#ir.find.find) and ranks what the links of [`ir.links`](_autosummary/ir.links.html.md#module-ir.links) reach from there:

```default
from ir.related import related

related("where do we keep uploads")["related"]
```

The ranking is a personalised PageRank ([`walk_scores()`](_autosummary/ir.related.html.md#ir.related.walk_scores)): the chance of standing on a
thing during a walk that follows links at random, in either direction, and often starts
over at a hit. Something close to several hits comes first; a thing with a hundred links
passes little on to each. ([`ir.traverse`](_autosummary/ir.html.md#ir.traverse) spends a budget on a walk through one
corpus and scores what it meets against the query; here only the links count.)

Nothing here changes what `ir find` returns. Without an `audience` the links go to every
built corpus, whatever its label ([`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)): the result is for the owner of the
machine.

### Module Attributes

| [`DFLT_K`](_autosummary/ir.related.html.md#ir.related.DFLT_K)       | How many related things are given, and from how many hits the walk starts.   |
|---------------------------------------------------------------|------------------------------------------------------------------------------|
| [`DFLT_RESTART`](_autosummary/ir.related.html.md#ir.related.DFLT_RESTART) | The chance, at each step, that the walk starts over at a hit.                |

### Functions

| [`describe_related`](_autosummary/ir.related.html.md#ir.related.describe_related)(document)                        | A [`related()`](_autosummary/ir.related.html.md#ir.related.related) document as text: each related thing, and the links that lead to it.   |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| [`related`](_autosummary/ir.related.html.md#ir.related.related)(query, \*[, k, seeds, types, graph, ...]) | The `k` things most linked to the first `seeds` hits of `query`, and how.                                                           |
| [`walk_scores`](_autosummary/ir.related.html.md#ir.related.walk_scores)(pairs, starts, \*[, restart])         | The personalised PageRank of every node reached from `starts` (`{node: weight}`).                                                   |

### ir.related.DFLT_K *= 10*

How many related things are given, and from how many hits the walk starts.

### ir.related.DFLT_RESTART *= 0.5*

The chance, at each step, that the walk starts over at a hit. Half keeps it near them:
a thing three links away gets an eighth of the walks, before they are shared out.

### ir.related.describe_related(document)

A [`related()`](_autosummary/ir.related.html.md#ir.related.related) document as text: each related thing, and the links that lead to it.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.related.related(query, \*, k=10, seeds=5, types=None, graph=None, find=functools.partial(<function find>, verb='related'), rank=<function walk_scores>, audience=None)

The `k` things most linked to the first `seeds` hits of `query`, and how.

Returns a nodes-and-links document, as [`ir.links.ego()`](_autosummary/ir.links.html.md#ir.links.ego) does, with `found` (the
ids of the hits the walk started from) and `related` (ids, best first). A related
node has its `score` and its `way`: the numbers, in `links`, of the steps of one
shortest way to it from a hit. So `nodes` can also hold what lies between.
`unlinked` are the hits the graph does not know.

One file indexed in two corpora is one thing here, under the id that was found, else
the first by name; the records one corpus keeps in one file stay apart. A target
nothing answers to is walked through and never given, and so is a package no corpus
holds; a name several things answer to is not walked at all.

`types` keeps only those link types. `find(query, k=)` is the search, so
`functools.partial(ir.find.find, scope="research", verb="related")` narrows the
start, and only the start: the links are followed into every corpus of `graph`
(default: every built one).
`audience` (`"relay"`, `"public"`) says who will see the result: it is given to
`find`, and only the links of the corpora open to them are followed. It cannot go with
a `graph` of one’s own, which may hold more: make that with
`link_graph(audience=...)`, and give `find` the audience. An audience given to
`find` alone (`partial(find, audience=...)`) narrows the start and not the links:
the result can then hold what is closed to them.
`rank(pairs, starts)` gives the scores (`{id: score}`) from the list of links and
`{id: weight}` of the hits; what it scores that no link leads to is left out, and
counted in `note`. For a walk that goes further,
`functools.partial(walk_scores, restart=0.2)`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.related.walk_scores(pairs, starts, `*`, restart=0.5)

The personalised PageRank of every node reached from `starts` (`{node: weight}`).

`pairs` are links, followed in both directions, each pair once however often it is
given. The scores sum to 1. A smaller `restart` goes further and takes longer: some
30 steps at 0.5, 24,000 at 0.001.

```pycon
>>> scores = walk_scores([("a", "b"), ("b", "c"), ("x", "y")], {"a": 1.0})
>>> sorted(scores, key=scores.get, reverse=True)
['a', 'b', 'c']
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]


# _autosummary/ir.requirements.html.md

# ir.requirements

Dependency check for `ir`: name what is missing and how to install it.

`ir` imports its dependencies deep inside `ir/base.py` and friends; on an
interpreter that lacks them (a fresh server’s system `python3`) that surfaces
as a bare `ModuleNotFoundError: No module named 'numpy'` that says nothing
about `ir` or the fix. [`check_requirements()`](_autosummary/ir.requirements.html.md#ir.requirements.check_requirements) runs first, from
`ir/__init__.py`, using only the standard library, and raises
[`MissingRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.MissingRequirements) (a [`ModuleNotFoundError`](https://docs.python.org/3/builtins/exceptions.html#ModuleNotFoundError)) listing every
missing import, the interpreter it was looked up in, and the install commands.
It also checks the version bounds `ir` declares for them (`cw>=0.1.1,<0.2`),
read from `ir`’s installed metadata, and raises [`UnsatisfiedRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.UnsatisfiedRequirements)
for an installed dependency outside them, instead of an opaque error later.

### Module Attributes

| [`DIST`](_autosummary/ir.requirements.html.md#ir.requirements.DIST)     | the distribution whose declared requirements hold the version bounds   |
|-----------------------------------------------------------|------------------------------------------------------------------------|
| [`REQUIRED`](_autosummary/ir.requirements.html.md#ir.requirements.REQUIRED) | import name -> distribution name, for everything `import ir` needs.    |

### Functions

| [`check_requirements`](_autosummary/ir.requirements.html.md#ir.requirements.check_requirements)([required, bounds])       | Raise [`MissingRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.MissingRequirements) unless every dependency is importable, then [`UnsatisfiedRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.UnsatisfiedRequirements) unless each is within the bounds `ir` declares (*bounds*: `{name: specifier}`, default read from `ir`'s metadata).   |
|-----------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`declared_bounds`](_autosummary/ir.requirements.html.md#ir.requirements.declared_bounds)([dist])                      | `{normalized dependency name: specifier}` that *dist*'s installed metadata declares for this environment (extras excluded; the specifiers of repeated names are joined); empty when *dist* is not installed or has none.                                                                                             |
| [`missing_requirements`](_autosummary/ir.requirements.html.md#ir.requirements.missing_requirements)([required])             | Distribution names in *required* whose import name cannot be found.                                                                                                                                                                                                                                                  |
| [`requirements_message`](_autosummary/ir.requirements.html.md#ir.requirements.requirements_message)(missing)                | The actionable message for *missing* distributions.                                                                                                                                                                                                                                                                  |
| [`unsatisfied_message`](_autosummary/ir.requirements.html.md#ir.requirements.unsatisfied_message)(unsatisfied)             | The actionable message for *unsatisfied* `(dist, installed, specifier)`.                                                                                                                                                                                                                                             |
| [`unsatisfied_requirements`](_autosummary/ir.requirements.html.md#ir.requirements.unsatisfied_requirements)([required, bounds]) | `(distribution, installed version, specifier)` of each dependency in *required* that is installed outside its declared bounds.                                                                                                                                                                                       |
| [`version_satisfies`](_autosummary/ir.requirements.html.md#ir.requirements.version_satisfies)(installed, specifier)      | Whether *installed* meets *specifier* (`'>=0.1.1,<0.2'`).                                                                                                                                                                                                                                                            |

### Exceptions

| [`MissingRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.MissingRequirements)     | `ir`'s dependencies are missing from the running interpreter.            |
|--------------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`UnsatisfiedRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.UnsatisfiedRequirements) | A dependency is installed in a version outside the bounds `ir` declares. |

### ir.requirements.DIST *= 'ir'*

the distribution whose declared requirements hold the version bounds

### *exception* ir.requirements.MissingRequirements

Bases: [`ModuleNotFoundError`](https://docs.python.org/3/builtins/exceptions.html#ModuleNotFoundError)

`ir`’s dependencies are missing from the running interpreter.

### ir.requirements.REQUIRED *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= {'cw': 'cw', 'dol': 'dol', 'ef': 'ef', 'numpy': 'numpy', 'vd': 'vd'}*

import name -> distribution name, for everything `import ir` needs.

### *exception* ir.requirements.UnsatisfiedRequirements

Bases: [`ImportError`](https://docs.python.org/3/builtins/exceptions.html#ImportError)

A dependency is installed in a version outside the bounds `ir` declares.

### ir.requirements.check_requirements(required={'cw': 'cw', 'dol': 'dol', 'ef': 'ef', 'numpy': 'numpy', 'vd': 'vd'}, `*`, bounds=None)

Raise [`MissingRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.MissingRequirements) unless every dependency is importable, then
[`UnsatisfiedRequirements`](_autosummary/ir.requirements.html.md#ir.requirements.UnsatisfiedRequirements) unless each is within the bounds `ir` declares
(*bounds*: `{name: specifier}`, default read from `ir`’s metadata).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.requirements.declared_bounds(dist='ir')

`{normalized dependency name: specifier}` that *dist*’s installed metadata
declares for this environment (extras excluded; the specifiers of repeated names
are joined); empty when *dist* is not installed or has none.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.requirements.missing_requirements(required={'cw': 'cw', 'dol': 'dol', 'ef': 'ef', 'numpy': 'numpy', 'vd': 'vd'})

Distribution names in *required* whose import name cannot be found.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.requirements.requirements_message(missing)

The actionable message for *missing* distributions.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.requirements.unsatisfied_message(unsatisfied)

The actionable message for *unsatisfied* `(dist, installed, specifier)`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.requirements.unsatisfied_requirements(required={'cw': 'cw', 'dol': 'dol', 'ef': 'ef', 'numpy': 'numpy', 'vd': 'vd'}, `*`, bounds=None)

`(distribution, installed version, specifier)` of each dependency in
*required* that is installed outside its declared bounds.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.requirements.version_satisfies(installed, specifier)

Whether *installed* meets *specifier* (`'>=0.1.1,<0.2'`).

Uses `packaging` when it is installed. Without it, plain releases (`1.2.3`)
are compared with the standard library, and anything it cannot judge (a
pre-release, `dev`, `post` or local version, an unreadable specifier) is taken
to hold: this check must never block `import ir` on a doubt.

```pycon
>>> version_satisfies("0.1.6", ">=0.1.1,<0.2"), version_satisfies("0.2.0", "<0.2")
(True, False)
>>> version_satisfies("1.4", "~=1.2"), version_satisfies("2.0", "~=1.2")
(True, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/ir.rerank.html.md

# ir.rerank

The precision stage: a cross-encoder rerank over the first-stage candidates.

First-stage retrieval (dense / lexical / hybrid) is tuned for *recall*; many of its worst
false positives are artefacts a joint `(query, passage)` scorer catches – a package
whose single “DAG” bullet inflates its pooled-vector cosine, or a pair of siblings that
share jargon rather than topic. [`ir.search()`](_autosummary/ir.html.md#ir.search) therefore takes `rerank=`: it
over-fetches `fetch_k` candidates, hands them to the reranker, and keeps the top `k`.
This is single-shot and agent-free: a better *one* search, not the evaluator back-edge
(that belongs to `raglab`).

`ir` composes `ef` here and adds no reranker class. `ef.cross_encoder_reranker` is the
implementation; this module adds the three things `ef` cannot know about an `ir` corpus:

- **What the reranker reads.** `rerank_text="surface"` (default) scores the matched
  surface, exactly as before. `"artifact"` scores the artifact’s *whole* stored text –
  its sibling surfaces (name + description + README chunks) joined in plan order – so a
  thin description is judged against the full README. A callable
  `(corpus, meta) -> str` replaces both.
- **Opt-in, with a graceful fallback.** `rerank="cross-encoder"` (or
  `"cross-encoder:<model>"`) names the ef cross-encoder without importing it, so
  `import ir` needs no torch. When `sentence-transformers` (the `ir[rerank]` extra) is
  missing, the search warns once and returns the first-stage ranking rather than failing.
- **Calibration that stays honest.** A reranked hit’s score is the reranker’s, on a scale
  unrelated to cosine / RRF / BM25, so an abstention floor calibrated for `hybrid` would
  be mis-scaled if applied to it. [`calibration_key()`](_autosummary/ir.rerank.html.md#ir.rerank.calibration_key) gives a reranked configuration its
  own key (`hybrid+rerank-<model>+artifact`), so `calibrate_min_score(...,
  rerank=...)` and `discover(..., min_score="auto", rerank=...)` read and write a floor
  for *that* configuration, and fall back to “no floor” (with the usual warning) rather
  than a wrong one. The fallback to first-stage ranking maps back to the plain key.

Relative selection strategies (`rel_threshold`, `score_gap`…) compare score *ratios*,
so a reranker used with them must return non-negative scores. The `"cross-encoder"` spec
guarantees that: most cross-encoders (including ef’s default ms-marco model) return raw
logits that run negative, so ir passes them through a sigmoid into `(0, 1)`. (A model that already applies a sigmoid would be squashed a second time, which keeps the
order but compresses the scale until relative selectors can no longer tell hits apart: use
such a model as a callable, `ef.cross_encoder_reranker(model)` with a `rerank_id`.) A callable you pass yourself is used as is: keep it in
`[0, 1]`, or give it a stable `rerank_id` attribute so its calibrated floor is kept apart.

```pycon
>>> resolve_reranker(None) is None
True
>>> calibration_key("hybrid", None)
'hybrid'
>>> calibration_key("hybrid", rerank_tag(lambda q, s: [], "artifact"))
'hybrid+rerank-~anonymous+artifact'
```

### Module Attributes

| [`RERANK_TEXTS`](_autosummary/ir.rerank.html.md#ir.rerank.RERANK_TEXTS)          | The built-in `rerank_text` choices (a callable is also accepted).      |
|------------------------------------------------------------------------|------------------------------------------------------------------------|
| [`DFLT_RERANK_MODEL`](_autosummary/ir.rerank.html.md#ir.rerank.DFLT_RERANK_MODEL)     | The cross-encoder `rerank="cross-encoder"` resolves to (ef's default). |
| [`DFLT_RERANK_MAX_CHARS`](_autosummary/ir.rerank.html.md#ir.rerank.DFLT_RERANK_MAX_CHARS) | Cap on the characters of one `rerank_text="artifact"` passage.         |
| [`CROSS_ENCODER`](_autosummary/ir.rerank.html.md#ir.rerank.CROSS_ENCODER)         | The `rerank=` string that names ef's cross-encoder.                    |

### Functions

| [`resolve_reranker`](_autosummary/ir.rerank.html.md#ir.rerank.resolve_reranker)(spec)                         | The reranker `spec` names, or `None` when there is none to apply.                                                                                         |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`rerank_tag`](_autosummary/ir.rerank.html.md#ir.rerank.rerank_tag)(reranker[, rerank_text, max_chars]) | A short, key-safe identity for one reranked configuration (`None` if no rerank).                                                                          |
| [`is_anonymous`](_autosummary/ir.rerank.html.md#ir.rerank.is_anonymous)(tag)                              | Does `tag` rest on an unnamed callable (so its calibration key may collide)?                                                                              |
| [`spec_tag`](_autosummary/ir.rerank.html.md#ir.rerank.spec_tag)(spec[, rerank_text, max_chars])       | The tag a `rerank` spec *would* get, without loading a model; `None` if the spec cannot run here (a `"cross-encoder"` spec whose extra is not installed). |
| [`calibration_key`](_autosummary/ir.rerank.html.md#ir.rerank.calibration_key)(mode[, tag, fusion, weights])  | The key an abstention floor is stored and loaded under.                                                                                                   |
| [`weights_tag`](_autosummary/ir.rerank.html.md#ir.rerank.weights_tag)(weights)                           | A short stable name for a `surface_weights` mapping, or `None` when it changes nothing.                                                                   |
| [`passage_texts`](_autosummary/ir.rerank.html.md#ir.rerank.passage_texts)(corpus, candidates[, ...])       | The text the reranker scores for each candidate's store `meta` row.                                                                                       |

### ir.rerank.CROSS_ENCODER *= 'cross-encoder'*

The `rerank=` string that names ef’s cross-encoder.

### ir.rerank.DFLT_RERANK_MAX_CHARS *= 2000*

Cap on the characters of one `rerank_text="artifact"` passage. Cross-encoders truncate
at ~512 tokens anyway; the cap keeps the pair list cheap to build and the cut at a
surface boundary-agnostic, front-loaded point (name + description come first).

### ir.rerank.DFLT_RERANK_MODEL *= 'cross-encoder/ms-marco-MiniLM-L-6-v2'*

The cross-encoder `rerank="cross-encoder"` resolves to (ef’s default).

### ir.rerank.RERANK_TEXTS *= ('surface', 'artifact')*

The built-in `rerank_text` choices (a callable is also accepted).

### ir.rerank.calibration_key(mode, tag=None, `*`, fusion=None, weights=None)

The key an abstention floor is stored and loaded under.

`mode` alone for a first-stage ranking (today’s behaviour, so existing floors keep
working); `"<mode>+<tag>"` for a reranked one. A hybrid ranking fused other than
by the default `"rrf"` scores on another scale, so its floor gets its own
`"<mode>~<fusion>"` key (a reranked search is scored by the reranker, so its key
ignores `fusion` and `weights`). `surface_weights` rescale a first-stage score,
so a weighted ranking’s floor gets its own `"...@<weights tag>"` key (see
[`weights_tag()`](_autosummary/ir.rerank.html.md#ir.rerank.weights_tag)); no weights, no suffix, so existing floors keep working.

```pycon
>>> calibration_key("hybrid")
'hybrid'
>>> calibration_key("hybrid", "rerank-m+artifact")
'hybrid+rerank-m+artifact'
>>> calibration_key("hybrid", fusion="blend"), calibration_key("hybrid", fusion="rrf")
('hybrid~blend', 'hybrid')
>>> calibration_key("hybrid", weights={"deps": 2.0}) == "hybrid@" + weights_tag({"deps": 2.0})
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.rerank.is_anonymous(tag)

Does `tag` rest on an unnamed callable (so its calibration key may collide)?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.rerank.passage_texts(corpus, candidates, rerank_text='surface', `*`, max_chars=2000)

The text the reranker scores for each candidate’s store `meta` row.

`"surface"` is the matched surface’s own text. `"artifact"` stitches every stored
surface of the candidate’s artifact in plan order (chunk overlap deduped, as in
[`ir.expand`](_autosummary/ir.html.md#ir.expand)) (siblings looked up once per
artifact, through the ledger) and cuts at `max_chars`; an artifact the ledger does not
know falls back to its matched surface. A callable is called as `rerank_text(corpus,
meta)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.rerank.rerank_tag(reranker, rerank_text='surface', `*`, max_chars=2000)

A short, key-safe identity for one reranked configuration (`None` if no rerank).

Built from the reranker’s identity (see `_identity()`), the `rerank_text` choice
and, for `"artifact"`, a non-default `max_chars` – everything that changes the
score scale. An unnamed reranker or text callable puts `~anonymous` in its tag, which
ir refuses to persist a floor under ([`is_anonymous()`](_autosummary/ir.rerank.html.md#ir.rerank.is_anonymous)). A tag longer than
`MAX_TAG_CHARS` is shortened with a hash of the whole, so it stays a usable file name.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.rerank.resolve_reranker(spec)

The reranker `spec` names, or `None` when there is none to apply.

`spec` is `None` (no rerank), any `ef.Reranker` callable (returned as is), or the
string `"cross-encoder"` / `"cross-encoder:<model>"` – ef’s sentence-transformers
cross-encoder, built lazily and cached per model name (loading one is the expensive
part). If its optional dependency is absent this warns once and returns `None`, so
the caller degrades to first-stage ranking; resolve *before* deriving a calibration key
so the degraded run uses the plain key.

```pycon
>>> resolve_reranker(len) is len
True
>>> resolve_reranker("nope")
Traceback (most recent call last):
    ...
ValueError: unknown rerank spec 'nope'; expected a callable, 'cross-encoder' or 'cross-encoder:<model>'.
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.rerank.spec_tag(spec, rerank_text='surface', `*`, max_chars=2000)

The tag a `rerank` spec *would* get, without loading a model; `None` if the
spec cannot run here (a `"cross-encoder"` spec whose extra is not installed).

For lookups such as [`ir.eval.load_calibration()`](_autosummary/ir.eval.html.md#ir.eval.load_calibration), which need the key, not the model.

### ir.rerank.weights_tag(weights)

A short stable name for a `surface_weights` mapping, or `None` when it changes nothing.

Weights equal to 1.0 are the default, so they are left out; the rest are sorted by
kind, so the same weights always give the same tag.

```pycon
>>> weights_tag(None), weights_tag({}), weights_tag({"deps": 1.0})
(None, None, None)
>>> weights_tag({"deps": 2.0}) == weights_tag({"deps": 2})
True
>>> weights_tag({"deps": 2.0}) == weights_tag({"deps": 3.0})
False
```

Weights on a kind the corpus lacks still change the tag (their floor is calibrated
separately, which costs one calibration and changes no result), and `1.1` and
`np.float32(1.1)` differ as the scores do.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ir.retrieve.html.md

# ir.retrieve

Retrieval — hard metadata filtering + dense / lexical / hybrid ranking.

[`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) embeds the query, applies a hard metadata filter to narrow the
candidate set (the `vd` Mongo-style filter language — ownership, name, tags),
then ranks the survivors. Three ranking modes share that one filtered candidate
set:

- `"dense"` (default) — exact brute-force cosine over the embedding matrix.
- `"lexical"` — Okapi BM25 over the candidates’ text (`vd.bm25_lexical_search`).
- `"hybrid"` — dense and lexical fused, either by Reciprocal Rank Fusion
  (`fusion="rrf"`, the default `vd.reciprocal_rank_fusion` rank-based fuse
  that sidesteps the cosine/BM25 score-scale mismatch) or by a
  magnitude-preserving convex blend (`fusion="blend"`) that keeps the dense
  cosine’s absolute scale for better abstention separability (see ir_08).

Hybrid matters for short, identifier-heavy capability text (skill / package /
tool names), the regime where dense-only retrieval fails silently on exact
identifiers and rare terms. An optional `rerank` hook (any
`ef.Reranker`) re-scores the top fused candidates with a cross-encoder;
it defaults to `None` so retrieval stays offline and API-free out of the box.

All ranking is exact brute force — correct and instant at `ir`’s corpus
sizes — and surface-hits collapse to the best surface per artifact. Lexical and
fusion reuse `vd`; if `vd` is unavailable, hybrid degrades to dense and
lexical returns no results (both with a warning), so a missing optional dep
never hard-fails a search.

Beyond the within-corpus channel fusion above, [`fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits) merges ranked
hit lists from **different sources** (corpora / embedders / modes) by weighted
Reciprocal Rank Fusion — raw scores never cross a source boundary, only ranks
do. It is the shared cross-source merge primitive consumed by federated
[`ir.discover()`](_autosummary/ir.html.md#ir.discover) and by an orchestration layer’s fan-in reranker (ir_09 §3).
Every search hit carries its corpus name as `source`
and its surface’s plan position as `surface_index`.

Two optional ranking signals act inside [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search): `surface_weights`
multiplies the first-stage score per surface kind, and `dep_boost` adds a
structural score per candidate after the reranker (the shipped
[`dependency_evidence_boost()`](_autosummary/ir.retrieve.html.md#ir.retrieve.dependency_evidence_boost) rewards dependencies on a caller-supplied
library set). Both default to off.

[`records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact) is the hit-operation beneath retrieval-time
context expansion: given a hit’s `artifact_id`, it returns *all* of that
artifact’s stored records (its sibling surfaces), ordered — resolved through
the ledger, never by re-deriving record ids. The expansion operator itself
(`ir.expand.expand()` — retrieve → expand → rerank) builds on it.

### Module Attributes

| [`MODES`](_autosummary/ir.retrieve.html.md#ir.retrieve.MODES)              | Ranking modes accepted by [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).                                                                                                                                                                                                                                                                                                         |
|---------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`FUSIONS`](_autosummary/ir.retrieve.html.md#ir.retrieve.FUSIONS)            | Hybrid fusion methods accepted by [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) (`mode="hybrid"`).                                                                                                                                                                                                                                                                               |
| [`DFLT_RRF_K`](_autosummary/ir.retrieve.html.md#ir.retrieve.DFLT_RRF_K)         | RRF rank constant — the `k` of `1 / (k + rank)` (standard default 60).                                                                                                                                                                                                                                                                                                                       |
| [`DFLT_BLEND_ALPHA`](_autosummary/ir.retrieve.html.md#ir.retrieve.DFLT_BLEND_ALPHA)   | Dense weight in the `"blend"` fusion convex combination (`1-alpha` on the bounded lexical term).                                                                                                                                                                                                                                                                                             |
| [`DFLT_BM25_SAT_K`](_autosummary/ir.retrieve.html.md#ir.retrieve.DFLT_BM25_SAT_K)    | `bm25 -> bm25/(bm25+k)`, a bounded squash to `[0, 1)` that needs no *per-query* normalization (which would erase the absolute-magnitude signal abstention calibration depends on).                                                                                                                                                                                                           |
| [`BM25_CACHE_MAXSIZE`](_autosummary/ir.retrieve.html.md#ir.retrieve.BM25_CACHE_MAXSIZE) | How many per-candidate-set BM25 indexes a corpus keeps (least recently used evicted first).                                                                                                                                                                                                                                                                                                  |
| [`BM25_ENGINE`](_autosummary/ir.retrieve.html.md#ir.retrieve.BM25_ENGINE)        | Which `vd.BM25Index` engine scores lexical queries.                                                                                                                                                                                                                                                                                                                                          |
| [`LexicalBackend`](_autosummary/ir.retrieve.html.md#ir.retrieve.LexicalBackend)     | ranks the candidates against a query and returns the top `fetch` `(record_id, score)` pairs, best first.                                                                                                                                                                                                                                                                                     |
| [`LEXICAL_BACKENDS`](_autosummary/ir.retrieve.html.md#ir.retrieve.LEXICAL_BACKENDS)   | The backends `search(lexical=...)` accepts by name.                                                                                                                                                                                                                                                                                                                                          |
| [`ScoreBoost`](_autosummary/ir.retrieve.html.md#ir.retrieve.ScoreBoost)         | `hit -> float`, added to each candidate's score after fusion and the reranker, before the per-artifact collapse.                                                                                                                                                                                                                                                                             |
| [`Identity`](_autosummary/ir.retrieve.html.md#ir.retrieve.Identity)           | `None` (default — hits from different sources never merge; same id, different corpus = different artifact), the string `"pointer"` (merge hits whose [`pointer`](_autosummary/ir.base.html.md#ir.base.SearchHit.pointer) match — opt-in, for corpora that genuinely index the same files), or any `hit -> hashable` callable (a falsy key falls back to per-source identity). |
| [`Ties`](_autosummary/ir.retrieve.html.md#ir.retrieve.Ties)               | How [`fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits) ranks one source's equal raw scores (the names are `scipy.stats.rankdata`'s): `"ordinal"` numbers them 1, 2, 3 in list order; `"min"` gives them the best rank they share, 1, 1, 3 (competition ranking).                                                                                                                   |
| [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever)          | `(query, **overrides) -> list[SearchHit]` — ir_09's Retriever leaf (one query, one corpus) as a swappable callable.                                                                                                                                                                                                                                                                          |

### Functions

| [`as_retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.as_retriever)(corpus_or_name, \*\*search_defaults)   | Bind ONE corpus to the uniform [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract.                  |
|------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| [`dependency_evidence_boost`](_autosummary/ir.retrieve.html.md#ir.retrieve.dependency_evidence_boost)(relevant_libs, \*, ...)   | A `dep_boost` for [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search): reward dependencies on *relevant_libs*. |
| [`fuse_hits`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits)(hits_by_source, \*[, rrf_k, ...])         | Merge per-source ranked hit lists into one ranking — by rank, not score.                                             |
| [`records_for_artifact`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)(store_or_corpus, ...[, ...])   | All stored records of *artifact_id*, ordered by `surface_index`.                                                     |
| [`search`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)(corpus, query, \*[, k, filter, ...])         | Return the top-*k* [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) for *query*.         |

### Exceptions

| [`NoLedgerEntry`](_autosummary/ir.retrieve.html.md#ir.retrieve.NoLedgerEntry)   | The corpus has no ledger entry for the requested artifact.   |
|------------------------------------------------------------------|--------------------------------------------------------------|

### ir.retrieve.BM25_CACHE_MAXSIZE *= 8*

How many per-candidate-set BM25 indexes a corpus keeps (least recently used
evicted first). Each is a full tokenized copy of its slice, so this bounds memory.

### ir.retrieve.BM25_ENGINE *= 'auto'*

Which `vd.BM25Index` engine scores lexical queries. `"auto"` uses vd’s
`"bm25s"` engine when the `bm25s` package imports (same ranking as the
pure-Python engine, scores equal to float32 rounding, queries several times
faster, more on larger corpora; it comes with ir’s `bm25s` extra) and the pure-Python engine
otherwise. Set `"python"` for bit-identical scores across machines, or name
any engine in `vd.search.BM25_ENGINES`.

### ir.retrieve.DFLT_BLEND_ALPHA *= 0.5*

Dense weight in the `"blend"` fusion convex combination (`1-alpha` on the
bounded lexical term). `0.5` weighs the two equally.

### ir.retrieve.DFLT_BM25_SAT_K *= 8.0*

`bm25 -> bm25/(bm25+k)`, a
bounded squash to `[0, 1)` that needs no *per-query* normalization (which
would erase the absolute-magnitude signal abstention calibration depends on).

* **Type:**
  BM25 saturation constant for `"blend"` fusion

### ir.retrieve.DFLT_RRF_K *= 60*

RRF rank constant — the `k` of `1 / (k + rank)` (standard default 60).

### ir.retrieve.FUSIONS *= ('rrf', 'blend')*

Hybrid fusion methods accepted by [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) (`mode="hybrid"`).
`"rrf"` is the rank-based default; `"blend"` preserves score magnitude
(see `_blend_fuse()` and ir_08) for better abstention separability.

### ir.retrieve.Identity

`None`
(default — hits from different sources never merge; same id, different
corpus = different artifact), the string `"pointer"` (merge hits whose
[`pointer`](_autosummary/ir.base.html.md#ir.base.SearchHit.pointer) match — opt-in, for corpora that
genuinely index the same files), or any `hit -> hashable` callable (a
falsy key falls back to per-source identity).

* **Type:**
  How cross-source duplicates are detected in [`fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits)

alias of `Callable`[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.retrieve.LEXICAL_BACKENDS *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/typing.html#typing.Callable)[..., [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [float](https://docs.python.org/3/builtins/functions.html#float)]]]]* *= {'bm25': <function \_bm25_backend>, 'fts5': <function \_fts5_backend>}*

The backends `search(lexical=...)` accepts by name. Register another with
`LEXICAL_BACKENDS["name"] = backend`; a callable passed as `lexical=` is used as is.

### ir.retrieve.LexicalBackend

ranks the candidates against a query and returns the top
`fetch` `(record_id, score)` pairs, best first. `cache_key` identifies the
candidate set (`_candidate_key()`; `None` = do not cache), `options` is
the backend’s own parameters (for `"bm25"`, the `bm25=` Okapi parameters).

* **Type:**
  A lexical backend

alias of `Callable`[[…], `list[tuple[str, float]]`]

### ir.retrieve.MODES *= ('dense', 'lexical', 'hybrid', 'grep')*

Ranking modes accepted by [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search).

### *exception* ir.retrieve.NoLedgerEntry

Bases: [`KeyError`](https://docs.python.org/3/builtins/exceptions.html#KeyError)

The corpus has no ledger entry for the requested artifact.

The *benign* miss (unknown artifact, or a corpus built without ledger
bookkeeping) — distinct from a stale/torn ledger, which raises a plain
`KeyError` describing the corruption. A `KeyError` subclass so
existing `except KeyError` callers keep working; the disclosure seam
catches this one specifically and tolerates it per hit.

### ir.retrieve.Retriever

`(query, **overrides) -> list[SearchHit]` — ir_09’s Retriever
leaf (one query, one corpus) as a swappable callable. [`as_retriever()`](_autosummary/ir.retrieve.html.md#ir.retrieve.as_retriever)
binds one corpus to this contract so an orchestration layer (e.g. `raglab`)
can register an ir corpus as one source key without importing ir internals.

* **Type:**
  A retriever

alias of `Callable`[[…], `list[SearchHit]`]

### ir.retrieve.ScoreBoost

`hit -> float`, added to each candidate’s score
after fusion and the reranker, before the per-artifact collapse. See
[`dependency_evidence_boost()`](_autosummary/ir.retrieve.html.md#ir.retrieve.dependency_evidence_boost).

* **Type:**
  A ranking-time score boost

alias of `Callable`[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.retrieve.Ties

How [`fuse_hits()`](_autosummary/ir.retrieve.html.md#ir.retrieve.fuse_hits) ranks one source’s equal raw scores (the names are
`scipy.stats.rankdata`’s): `"ordinal"` numbers them 1, 2, 3 in list order;
`"min"` gives them the best rank they share, 1, 1, 3 (competition ranking).

alias of [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[‘ordinal’, ‘min’]

### ir.retrieve.as_retriever(corpus_or_name, \*\*search_defaults)

Bind ONE corpus to the uniform [`Retriever`](_autosummary/ir.retrieve.html.md#ir.retrieve.Retriever) contract.

Returns `retrieve(query, **overrides) -> list[SearchHit]` that calls
[`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search) with `search_defaults` (a per-call kwarg overrides a bound
default). A corpus *name* is resolved once via [`ir.open_corpus()`](_autosummary/ir.html.md#ir.open_corpus); pass
an open [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus) to skip that. The returned callable carries
the bound corpus on `.corpus` for introspection.

```pycon
>>> retr = as_retriever(corpus, mode="hybrid", k=20)
>>> hits = retr("how do I deploy the app")
>>> hits = retr("deploy", filter={"owner": "me"})
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]

### ir.retrieve.dependency_evidence_boost(relevant_libs, `*`, weight, saturate=1, deps_field='deps')

A `dep_boost` for [`search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search): reward dependencies on *relevant_libs*.

Reads the candidate’s `deps` filter field (as [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package)
stores it), reduces each spec to its bare, PEP 503-normalized name, and
returns `weight * min(n, saturate) / saturate` where `n` counts the
dependencies found in *relevant_libs*. With the default `saturate=1` a
single relevant dependency earns the full `weight`. A structural signal,
cheap and model-free, that a prose reranker cannot be fooled out of: an
async-task package whose README says “DAG” does not depend on graph
libraries.

*relevant_libs* is the **caller’s** call: which libraries matter for a goal is
a planning decision that belongs to the agent layer, never to `ir`.
`weight` is added to the score on the search’s scale (an RRF fused score is
near `0.03`, a cosine near `0.5`, a sigmoid reranker in `(0, 1)`), so
tune it per configuration.

```pycon
>>> from ir.base import SearchHit
>>> boost = dependency_evidence_boost({"networkx"}, weight=0.1)
>>> boost(SearchHit("unbox", "description", 0.4, "", {"deps": ["networkx>=3"]}))
0.1
>>> boost(SearchHit("au", "description", 0.5, "", {"deps": ["anyio"]}))
0.0
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### ir.retrieve.fuse_hits(hits_by_source, `*`, rrf_k=60, weights=None, identity=None, ties='ordinal', k=None)

Merge per-source ranked hit lists into one ranking — by rank, not score.

The cross-source counterpart of the within-corpus hybrid fusion: scores
from different (corpus, mode, embedder) tuples live on incommensurable
scales (ir_07: “a different model re-scales everything”), so **raw scores
never cross the source boundary** — within each source they order and
dedup that source’s hits (one scale, sound), and across sources only ranks
interact, via weighted Reciprocal Rank Fusion: each hit contributes
`weights[source] / (rrf_k + rank)`.

* **Parameters:**
  * **hits_by_source** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]]) – `{source_name: ranked hits}`. Hits without a
    `source` are stamped with their mapping key (existing tags win,
    so one corpus bound under two keys still counts as one source).
    A `None` key is the *untagged pseudo-source*: its hits fuse as
    one rank group and stay unattributed (`source=None`). Within
    each list, duplicate artifacts — and, when `identity` is given,
    identity-duplicates — collapse to their best raw score before
    ranking, so a multi-query / multi-round pool can never
    double-count one artifact’s RRF mass.
  * **rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – the RRF rank constant (standard default 60).
  * **weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional per-source trust dial (default 1.0 each) — a
    source’s contribution scales linearly, no score comparability
    needed. Keys naming sources absent from `hits_by_source` are
    ignored (a per-round pool may legitimately lack a configured
    source); callers with a closed source set should validate keys
    upfront, as federated [`ir.discover()`](_autosummary/ir.html.md#ir.discover) does.
  * **identity** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – how cross-source duplicates merge — see [`Identity`](_autosummary/ir.retrieve.html.md#ir.retrieve.Identity).
    Default `None`: never; each `(source, artifact_id)` stays a
    distinct result.
  * **ties** ([`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'ordinal'`, `'min'`]) – how a source’s equal raw scores rank. `"ordinal"` (default):
    1, 2, 3 in list order, which keeps sources that share no item
    interleaved one by one, but lets the input order (often time or id)
    decide who leads once `identity` merges the sources. `"min"`:
    equal scores share their best rank (1, 1, 3), so a source that
    cannot tell its items apart has no say between them, nor has the
    order in which tied artifacts are listed. Use it with an
    `identity`, when sources score the same items and one ties often
    (a word-overlap score that is 0.0 for most). Between sources that
    share few items it lets a mostly tied one fill the top `k` with
    its tied hits.
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – truncate the fused ranking to this many hits.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]
* **Returns:**
  the fused hits, best-first. Each carries the fused score in `score`
  and keeps its pre-fusion magnitude as `metadata["source_score"]` (+
  `"source_rank"`), so downstream consumers (abstention gates, LLM
  judges) never lose the per-source signal. When an `identity` merge
  combined several sources’ hits, `metadata["fused_sources"]` lists
  them and the representative hit is the one with the best rank (for
  `ties="min"`, see the end of this section).
  **Single-source input passes through with raw scores** (RRF of one
  list is that list’s order — same convention as the hybrid fusion’s
  single-channel fallback), so the fused-score rescaling only happens
  when there is genuinely something to fuse. The post-fusion `score`
  is ordinal: valid for ordering and relative cuts, meaningless against
  absolute floors — apply calibrated `min_score` floors per source,
  *before* fusing (see ir_07/ir_08 and `ir.discover`’s federated form).

  Equal fused scores are ordered by best per-source rank, then the order
  of `hits_by_source`, then `artifact_id`. Under `ties="min"` a tied
  hit counts here as the last of its group (of two such, the one in the
  smaller group is better), for the representative of an `identity` merge
  too: a source that ranked the item stands for it before one that did not.

```pycon
>>> def hits(*scores):
...     return [SearchHit(i, "text", s, "") for i, s in zip("abc", scores)]
>>> sources = {"overlap": hits(0.0, 0.0, 0.0), "dense": hits(0.7, 0.8, 0.9)}
>>> same_id = lambda h: h.artifact_id
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id)]  # list order wins
['a', 'c', 'b']
>>> [h.artifact_id for h in fuse_hits(sources, identity=same_id, ties="min")]
['c', 'b', 'a']
```

### ir.retrieve.records_for_artifact(store_or_corpus, artifact_id, `*`, surface_kind=None)

All stored records of *artifact_id*, ordered by `surface_index`.

The sibling-addressing primitive beneath retrieval-time context expansion:
a [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) names its artifact (and, via
`surface_index`, which surface of it matched);
this returns every surface of that artifact, in plan order, so an expansion
policy can stitch neighbors / parents around the hit.

Resolution is **ledger-backed only**: the artifact’s ledger entry lists its
`record_ids`. Record ids are never re-derived from a per-kind index like
`metadata["chunk_index"]` — on multi-kind strategies that index differs
from the plan-global `surface_index` baked into the id (see
[`ir.base.Record.make_id()`](_autosummary/ir.base.html.md#ir.base.Record.make_id)), so derivation would fetch wrong or missing
siblings.

* **Parameters:**
  * **store_or_corpus** – a [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore), anything carrying
    one as `.store` (e.g. a [`Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)), or a corpus
    *name* — resolved straight to its local store: sibling lookup
    never embeds, so unlike [`ir.open_corpus()`](_autosummary/ir.html.md#ir.open_corpus) no embedder is
    loaded.
  * **artifact_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the artifact whose surfaces to fetch.
  * **surface_kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – restrict to one surface kind (e.g. `"readme_chunk"`);
    a known artifact with no surfaces of that kind yields `[]`.
* **Raises:**
  * [**NoLedgerEntry**](_autosummary/ir.retrieve.html.md#ir.retrieve.NoLedgerEntry) – the ledger has no entry for *artifact_id* (an unknown
        artifact, or a corpus built without [`ir.index.build()`](_autosummary/ir.index.html.md#ir.index.build)’s
        ledger bookkeeping), or a build has not written any of its records
        yet. A `KeyError` subclass. While a build is writing them, or after it
        was stopped, those written so far are returned.
  * [**KeyError**](https://docs.python.org/3/builtins/exceptions.html#KeyError) – an entry exists but lists a record missing from the store
        (a stale ledger: interrupted build or out-of-band
        `delete_record`) — data corruption, named in the message.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Record`](_autosummary/ir.base.html.md#ir.base.Record)]

### ir.retrieve.search(corpus, query, `*`, k=10, filter=None, surfaces=None, per_artifact=True, mode='dense', fusion=None, rrf_k=60, alpha=0.5, bm25_sat_k=8.0, fetch_k=None, rerank=None, rerank_text='surface', rerank_max_chars=2000, bm25=None, formulate=None, surface_weights=None, dep_boost=None, variant_weight=1.0, grep=None, doc_filter=None, lexical=None, lexical_options=None)

Return the top-*k* [`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit) for *query*.

* **Parameters:**
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **filter** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **surfaces** ([`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None))
  * **per_artifact** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool))
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – (dense + BM25 fused). Hybrid is the strongest default for short,
    identifier-heavy text; `"dense"` is the historical behavior and is
    kept as the default for backward compatibility. `"grep"` treats *query*
    as a regex and reads the files the corpus indexed, live (no index, so it
    finds exact names and strings the index may miss or hold stale), under the
    corpus’s artifact ids, one hit per file: see [`ir.grep.grep_hits()`](_autosummary/ir.grep.html.md#ir.grep.grep_hits).
    Only `k`, `filter` and `grep` apply to it; it needs a file-backed
    corpus (`from_files`, `from_md_reports`).
  * **fusion** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `search_defaults`, else `"rrf"`) — `"rrf"` (the global default,
    rank-based Reciprocal Rank Fusion) or `"blend"` (magnitude-preserving
    convex blend; better abstention separability — see ir_08). Ignored for
    non-hybrid modes.
  * **rrf_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **alpha** ([`float`](https://docs.python.org/3/builtins/functions.html#float))
  * **bm25_sat_k** ([`float`](https://docs.python.org/3/builtins/functions.html#float))
  * **fetch_k** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (default `max(k*5, 50)` when collapsing per artifact or reranking, else `k`);
    with `formulate`, that of each query.
  * **rerank** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – that re-scores the ranked candidates after fusion – the precision stage.
    The reranker sees the full candidate list (up to `fetch_k` items) and may
    reorder it; reranked hits carry the *reranker’s* score, which is on its own
    scale (see [`ir.rerank`](_autosummary/ir.rerank.html.md#module-ir.rerank), and [`ir.rerank.calibration_key()`](_autosummary/ir.rerank.html.md#ir.rerank.calibration_key) for
    abstention floors). Pass `"cross-encoder"` (or `"cross-encoder:<model>"`)
    for ef’s sentence-transformers cross-encoder, imported lazily; when that
    extra (`ir[rerank]`) is missing the search warns once and keeps the
    first-stage ranking. Default `None` keeps retrieval offline (no model
    download / API call).
  * **rerank_text** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)]) – (default; the matched surface’s text), `"artifact"` (the artifact’s
    sibling surfaces joined in plan order, so a thin description is judged
    against its full README), or a callable `(corpus, meta) -> str`.
  * **rerank_max_chars** ([`int`](https://docs.python.org/3/builtins/functions.html#int))
  * **bm25** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (e.g. `{"k1": 1.5, "b": 0.75}`).
  * **lexical** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]], [`None`](https://docs.python.org/3/builtins/constants.html#None)]) – a key of [`LEXICAL_BACKENDS`](_autosummary/ir.retrieve.html.md#ir.retrieve.LEXICAL_BACKENDS) or a [`LexicalBackend`](_autosummary/ir.retrieve.html.md#ir.retrieve.LexicalBackend) callable
    `"bm25"` is the in-memory `vd` BM25; `"fts5"` is the
    persisted, incremental SQLite FTS5 index ([`ir.lexical_fts5`](_autosummary/ir.lexical_fts5.html.md#module-ir.lexical_fts5)). Left out, it is
    `"bm25"`, except in a corpus that keeps its word index
    ([`ir.keep_word_index()`](_autosummary/ir.html.md#ir.keep_word_index)): `mode="lexical"` then asks that file and loads no
    other record, unless the search is restricted (`filter`, `surfaces`,
    `doc_filter`) or given `lexical_options` or `bm25`.
  * **lexical_options** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `match`). For `"bm25"` they default to `bm25`.
  * **formulate** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]]) – [str, …]\`\`) applied *before* retrieval — rewrite / expand / HyDE
    (ir_09 §3). Identity by default (embed the query verbatim). When it
    returns several queries, ir runs each and fuses the results (best surface
    per artifact). See [`ir.make_llm_formulator()`](_autosummary/ir.html.md#ir.make_llm_formulator).
  * **surface_weights** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `{"deps": 2.0}` to let a high-precision `deps` surface outrank prose
    chunks. Each surface-hit’s first-stage score (the fused score in hybrid
    mode) is multiplied by its kind’s weight (default 1.0). Each channel
    still retrieves its own top `fetch_k`; the weights reorder those
    candidates (in hybrid mode, the whole fused union) before the cut to
    `fetch_k`, the reranker and the per-artifact collapse. Setting them
    makes the search over-fetch like `rerank` does, and formulated
    sub-searches inherit them. Kinds the corpus lacks are ignored; weights
    must be finite and non-negative. Meant for the non-negative scores of
    hybrid fusion and BM25 (a negative dense cosine moves *down* when
    multiplied by a weight above 1). Weighted scores are on a different scale
    from unweighted ones, so they have a calibrated floor of their own:
    calibrate with the same `surface_weights` (`discover(min_score="auto")`
    warns and does not abstain by score until you have). Default `None`
    weighs every surface equally, as before.
  * **variant_weight** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – *variants* (every produced query other than `query`, compared trimmed
    and case-folded) before the cross-query merge takes the best score per
    surface. `1.0` (default) keeps today’s merge; below `1.0` the original
    outranks its formulations unless a variant matches clearly better, which
    guards against query drift (cf. RM3’s interpolation, query2doc’s repeated
    query). Negative scores (a dense cosine) move down, not up. It only helps
    when the formulator returns the original among its queries (a formulator
    that returns only variants, or one rewritten query, is scaled uniformly or
    not at all), and a `rerank` stage replaces the scores it weighted.
    Weighted scores are on a different scale from unweighted ones, so
    `discover(min_score="auto")` warns and skips the calibrated floor.
    No effect without `formulate`.
  * **dep_boost** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – added to each fetched candidate’s score after fusion and the reranker,
    before the per-artifact collapse – a structural signal next to the
    reranker’s textual one. [`dependency_evidence_boost()`](_autosummary/ir.retrieve.html.md#ir.retrieve.dependency_evidence_boost) builds one from
    a caller-supplied library set. It reorders the fetched candidates (raise
    `fetch_k` to show it more); boosted scores need their own abstention
    floor (`discover(min_score="auto")` warns and skips it). Like
    `rerank` and `surface_weights`, it makes the search
    over-fetch (`max(k*5, 50)`) even with `per_artifact=False`, so pin
    `fetch_k` when comparing runs with and without it. Default `None`:
    no boost.
  * **grep** ([`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – (e.g. `{"fixed": True, "score_line": ir.grep.markdown_heading_score()}`).
  * **doc_filter** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]]) – anything is ranked, which records the caller may see. It runs ahead of the BM25
    index build, so a record it rejects takes no part in any score, term statistic,
    rank or count: results are identical to searching a corpus that never held it.
    This is ir’s one seam for access control; the vocabulary of who may see what
    (users, roles, ACLs) stays with the caller, who turns it into this predicate.
    A search with a `doc_filter` builds its BM25 index fresh each time (the
    cached index is keyed by data, and a predicate’s answers can change);
    `lexical="fts5"` keeps its index and takes its statistics over the records
    left, in about 1 ms per 1000 records of the corpus (up to 15 ms when every
    word is a very common one); scores are then the same to 12 digits. Not
    available with `mode="grep"`, which reads files live.
* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SearchHit`](_autosummary/ir.base.html.md#ir.base.SearchHit)]


# _autosummary/ir.schedule.html.md

# ir.schedule

Install and operate the OS job that runs `ir maintain` — `ir schedule` (issue #75).

`ir maintain` is idempotent and cron-shaped, but something has to *call* it.
This module manages that caller: it writes a **definition** (a launchd plist or a
crontab line), hands it to the OS, and exits.

**\`\`ir\`\` still does not run a scheduler.** The boundary from issue #58 — “ir holds
the declarative policy as data and exposes an idempotent `ir maintain`; it does
not run a scheduler” — is preserved exactly. There is no daemon here, no event
loop, no in-process timer, and no orchestration import: launchd/cron remain the
executor, and this module is the *installer* for the crontab snippet
[`ir.maintenance`](_autosummary/ir.maintenance.html.md#module-ir.maintenance) already prescribes in its docstring. Turning that snippet
into a command is packaging, not a change of architecture.

The command is idempotent and tells you how to operate what it finds:

```default
ir schedule                # ensure a schedule exists; report + menu if one does
ir schedule --status       # report only, never mutates
ir schedule --every 30m    # set/change the interval
ir schedule --restart      # reload the definition, re-pinning the interpreter
ir schedule --remove       # stop it and delete the definition
ir schedule --dry-run      # print what would be written
```

**An existing definition is data, not a template to re-derive.** Only a *fresh*
install snapshots the calling shell’s environment. Every operation on a schedule
that already exists (`--every`, `--restart`) carries the stored environment
forward untouched, because the alternative silently re-points a working job at a
different corpus store the first time you operate it from a shell that happens to
lack `$PP` — which is the exact failure this module exists to prevent. Only
`--restart` re-pins the interpreter, and only because repairing a dead
interpreter is what it is for.

Two seams, both one keyword argument:

- `backend` — which OS scheduler holds the definition. Feature-detected
  (`launchctl` then `crontab`), never hardcoded per-platform; `systemd
  --user` timers are the documented next backend. A backend owns its own
  definition format, its own preview, and whether “loaded” means anything for it,
  so adding one touches [`BACKENDS`](_autosummary/ir.schedule.html.md#ir.schedule.BACKENDS) and nothing else.
- [`ScheduleSpec.args`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleSpec.args) — the command the job runs, defaulting to
  `-m ir maintain --all` pinned to the installing interpreter. An orchestration
  layer’s own entry point (#58 / ADR #43) drops in here without touching backends.

Everything else — the plist keys, the crontab line syntax, interval parsing,
output formatting — is written directly, on purpose.

### Module Attributes

| [`DFLT_LABEL`](_autosummary/ir.schedule.html.md#ir.schedule.DFLT_LABEL)            | Reverse-DNS job identifier.                                                                 |
|------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| [`DFLT_EVERY_MINUTES`](_autosummary/ir.schedule.html.md#ir.schedule.DFLT_EVERY_MINUTES)    | How often the job fires, in minutes.                                                        |
| [`INHERITED_ENV_VARS`](_autosummary/ir.schedule.html.md#ir.schedule.INHERITED_ENV_VARS)    | Variables a job must inherit to see what the shell that installed it sees.                  |
| [`LOAD_BEARING_ENV_VARS`](_autosummary/ir.schedule.html.md#ir.schedule.LOAD_BEARING_ENV_VARS) | Of those, the ones whose absence breaks a corpus outright rather than merely relocating it. |
| [`WHENTHEN_INTENT_FILE`](_autosummary/ir.schedule.html.md#ir.schedule.WHENTHEN_INTENT_FILE)  | The whenthen vocabulary entry for the default command, shipped as package data.             |
| [`BACKENDS`](_autosummary/ir.schedule.html.md#ir.schedule.BACKENDS)              | Backends in preference order.                                                               |

### Functions

| [`cron_expression`](_autosummary/ir.schedule.html.md#ir.schedule.cron_expression)(minutes)                           | The five-field cron time spec for an every-*minutes* schedule.                        |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`cron_line`](_autosummary/ir.schedule.html.md#ir.schedule.cron_line)(spec)                                    | ir's crontab entry for *spec* — deliberately **one self-contained line**.             |
| [`cron_marker`](_autosummary/ir.schedule.html.md#ir.schedule.cron_marker)(label)                                 | The trailing comment that identifies ir's crontab line.                               |
| [`crontab_with_line`](_autosummary/ir.schedule.html.md#ir.schedule.crontab_with_line)(text, spec)                      | *text* with ir's line replaced by (or appended as) *spec*'s line.                     |
| [`crontab_without_line`](_autosummary/ir.schedule.html.md#ir.schedule.crontab_without_line)(text[, label])                | *text* with ir's line removed (unchanged if there is none).                           |
| [`ensure`](_autosummary/ir.schedule.html.md#ir.schedule.ensure)(\*[, every, backend, label, source, quote]) | Make sure a schedule exists — the idempotent front door.                              |
| [`format_every`](_autosummary/ir.schedule.html.md#ir.schedule.format_every)(minutes)                              | Human rendering of an interval (`90` -> `'1h30m'`).                                   |
| [`install`](_autosummary/ir.schedule.html.md#ir.schedule.install)(\*[, every, backend, label, python, ...])  | Install (or overwrite) the schedule, and return the resulting status.                 |
| [`parse_every`](_autosummary/ir.schedule.html.md#ir.schedule.parse_every)(value)                                 | Minutes from `"30m"` / `"2h"` / `"1d"` / `"45"` (`None` passes through).              |
| [`plist_bytes`](_autosummary/ir.schedule.html.md#ir.schedule.plist_bytes)(spec)                                  | *spec* rendered as launchd plist XML.                                                 |
| [`plist_dict`](_autosummary/ir.schedule.html.md#ir.schedule.plist_dict)(spec)                                   | The launchd job description for *spec*, as a plist-ready dict.                        |
| [`remove`](_autosummary/ir.schedule.html.md#ir.schedule.remove)(\*[, backend, label])                       | Stop the schedule and delete its definition.                                          |
| [`render`](_autosummary/ir.schedule.html.md#ir.schedule.render)(state)                                      | A human report of *state*, including how to operate what was found.                   |
| [`resolve_backend`](_autosummary/ir.schedule.html.md#ir.schedule.resolve_backend)([backend, require_available])      | The backend named *backend*, or the first available one.                              |
| [`restart`](_autosummary/ir.schedule.html.md#ir.schedule.restart)(\*[, backend, label, source, quote])       | Reload the existing definition, re-pinning it to the current interpreter.             |
| [`status`](_autosummary/ir.schedule.html.md#ir.schedule.status)(\*[, backend, label])                       | Report the current schedule without changing anything.                                |
| [`whenthen_job_name`](_autosummary/ir.schedule.html.md#ir.schedule.whenthen_job_name)([label])                         | The whenthen job that stands for *label* (`com.i2mint.ir.maintain` -> `ir-maintain`). |

### Classes

| [`ScheduleSpec`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleSpec)([every_minutes, python, args, ...])   | What to run and how often — backend-independent.               |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------|
| [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)(installed, backend[, label, ...])   | What the scheduler holds for ir, and what just happened to it. |

### Exceptions

| [`ScheduleError`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleError)   | A schedule could not be read, written, or expressed on this platform.   |
|------------------------------------------------------------------|-------------------------------------------------------------------------|

### ir.schedule.BACKENDS *= (<class 'ir.schedule._WhenthenBackend'>, <class 'ir.schedule._LaunchdBackend'>, <class 'ir.schedule._CronBackend'>)*

Backends in preference order. launchd first on macOS because a LaunchAgent
survives reboots and logs where the OS expects; cron is the POSIX fallback and
also works on macOS if asked for by name.

This tuple is the whole seam. A backend owns its definition format, its
`preview`, and its `reports_loaded` answer, so adding `systemd --user`
means adding a class here and nothing else — no branch in the renderer, the
previewer, or the CLI.

### ir.schedule.DFLT_EVERY_MINUTES *= 60*

How often the job fires, in minutes. Hourly rather than the docstring
example’s 15 minutes: a `source-change` rebuild is a near-no-op only *after*
it has walked the sources, and a large corpus (tens of thousands of records)
makes that walk worth an hour’s spacing. `--every` moves it either way.

### ir.schedule.DFLT_LABEL *= 'com.i2mint.ir.maintain'*

Reverse-DNS job identifier. Also the launchd `Label` and the token that marks
ir’s line in the user crontab, so both backends find their own work and never
touch anybody else’s.

### ir.schedule.INHERITED_ENV_VARS *= ('IR_CONFIG_DIR', 'IR_DATA_DIR', 'IR_CACHE_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'PP', 'PTH_FILEPATH')*

Variables a job must inherit to see what the shell that installed it sees.
launchd starts jobs with a near-empty environment and cron with a minimal one,
so anything ir reads from the environment has to be carried into the
definition or the job maintains a *different* (or empty) set of corpora.

`IR_*`/`XDG_*` locate the stores ([`ir.config`](_autosummary/ir.config.html.md#module-ir.config)); `PP` and
`PTH_FILEPATH` are read by [`ir.sources`](_autosummary/ir.sources.html.md#module-ir.sources) itself to find the package
manifest and the projects root, and without them the `packages` and
`reports` corpora fail outright — which is precisely how a scheduled job
ends up “running fine” while two of three corpora go stale.

### ir.schedule.LOAD_BEARING_ENV_VARS *= ('PP', 'PTH_FILEPATH')*

Of those, the ones whose absence breaks a corpus outright rather than merely
relocating it. [`status()`](_autosummary/ir.schedule.html.md#ir.schedule.status) reports a job that lacks one the current shell
has, because that job is failing silently right now.

### *exception* ir.schedule.ScheduleError

Bases: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

A schedule could not be read, written, or expressed on this platform.

### *class* ir.schedule.ScheduleSpec(every_minutes=60, python=<factory>, args=('-u', '-m', 'ir', 'maintain', '--all'), label='com.i2mint.ir.maintain', log_path=<factory>, env=\_job_env(), source='ir schedule', quote='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What to run and how often — backend-independent.

`python` is pinned to an absolute interpreter path (by default the one
installing the schedule) because neither launchd nor cron inherits the shell’s
`PATH`-resolved `ir`. Pinning is also what makes staleness *detectable*:
[`status()`](_autosummary/ir.schedule.html.md#ir.schedule.status) can check the recorded interpreter still exists.

#### args *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ('-u', '-m', 'ir', 'maintain', '--all')*

Python block-buffers stdout when it is not a tty, so
without it a scheduled run’s log stays empty until the process exits —
exactly when you most want to watch a slow rebuild.

* **Type:**
  `-u` matters

#### *property* command *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The argv the scheduler executes.

#### *property* env_dict *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The job environment as a plain dict.

#### source *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'ir schedule'*

Recorded with a whenthen job (who asked, in whose words); other backends ignore them.

### *class* ir.schedule.ScheduleStatus(installed, backend, label='com.i2mint.ir.maintain', action='reported', every_minutes=None, definition=None, command=None, python=None, env=(), log_path=None, loaded=None, last_run=None, last_log_line=None, problems=(), detail='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the scheduler holds for ir, and what just happened to it.

One return type for every operation: `action` says what the call did, so a
caller never has to pair a status with a separate “did it change?” flag.

#### *property* changed *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether this call actually mutated the schedule.

#### to_dict()

JSON-ready view (the shape a non-CLI surface would consume).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.schedule.WHENTHEN_INTENT_FILE *= PosixPath('/home/runner/work/ir/ir/ir/data/intents/ir-maintain.json')*

The whenthen vocabulary entry for the default command, shipped as package data.

### ir.schedule.cron_expression(minutes)

The five-field cron time spec for an every-*minutes* schedule.

cron restarts its `*/n` count each hour (and each day), so only intervals
that divide evenly fire evenly. Rejecting the rest with the valid values named
beats installing a job that quietly skips.

```pycon
>>> cron_expression(15), cron_expression(60), cron_expression(360)
('*/15 * * * *', '0 * * * *', '0 */6 * * *')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.cron_line(spec)

ir’s crontab entry for *spec* — deliberately **one self-contained line**.

An earlier design used a begin/end marker block with the environment on its
own `NAME=value` crontab lines. Both halves of that were wrong:

- a block has an *interior*, and anything that lands in it (a job the user
  typed just above the end marker, or everything after a begin marker whose
  end marker got lost) is deleted the next time ir rewrites its block;
- crontab-scope `NAME=value` lines apply to **every command after them in
  the file**, so ir’s `HOME` and `PATH` would silently attach themselves
  to whatever job the user appends next — and detach again the next time ir
  moved its block. A cron job whose environment depends on when you last ran
  `ir schedule` is close to undiagnosable.

One line with an inline `env` prefix has no interior to corrupt and no
scope beyond itself. `%` is escaped because cron reads an unescaped one as
a newline that terminates the command.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.cron_marker(label)

The trailing comment that identifies ir’s crontab line.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.crontab_with_line(text, spec)

*text* with ir’s line replaced by (or appended as) *spec*’s line.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.crontab_without_line(text, label='com.i2mint.ir.maintain')

*text* with ir’s line removed (unchanged if there is none).

Only lines ir itself wrote are dropped, identified by the trailing marker.
Nothing else in the file is read, moved, or rewritten.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.ensure(`*`, every=None, backend=None, label='com.i2mint.ir.maintain', source=None, quote=None)

Make sure a schedule exists — the idempotent front door.

Installs when there is none. When one already exists it changes nothing
unless *every* differs, so running it twice is safe and running it out of
habit never silently reinstalls over a schedule you tuned.

* **Return type:**
  [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)

### ir.schedule.format_every(minutes)

Human rendering of an interval (`90` -> `'1h30m'`).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.install(`*`, every=None, backend=None, label='com.i2mint.ir.maintain', python=None, inherit=True, dry_run=False, source=None, quote=None)

Install (or overwrite) the schedule, and return the resulting status.

*source* and *quote* (who asked, in whose words) are recorded with a whenthen job.

*inherit* carries an existing definition’s environment, interpreter and log
path forward; pass `False` to re-snapshot them from this process.

* **Return type:**
  [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)

### ir.schedule.parse_every(value)

Minutes from `"30m"` / `"2h"` / `"1d"` / `"45"` (`None` passes through).

```pycon
>>> parse_every("30m"), parse_every("2h"), parse_every("1d"), parse_every(45)
(30, 120, 1440, 45)
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.schedule.plist_bytes(spec)

*spec* rendered as launchd plist XML.

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### ir.schedule.plist_dict(spec)

The launchd job description for *spec*, as a plist-ready dict.

`StartInterval` (seconds) and `EnvironmentVariables` are what make the
interval and the job environment readable back out of an installed job, so
[`status()`](_autosummary/ir.schedule.html.md#ir.schedule.status) needs no separate bookkeeping file.

`ProcessType` is deliberately `Standard` rather than `Background`:
launchd throttles a `Background` job’s CPU and I/O to keep it from
disrupting the user, and a corpus rebuild is exactly the file-walking,
embedding-heavy work that throttling would stretch past its own interval.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.schedule.remove(`*`, backend=None, label='com.i2mint.ir.maintain')

Stop the schedule and delete its definition.

* **Return type:**
  [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)

### ir.schedule.render(state)

A human report of *state*, including how to operate what was found.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.schedule.resolve_backend(backend=None, `*`, require_available=True)

The backend named *backend*, or the first available one.

Naming one this machine cannot run is an error rather than a half-install:
`--backend launchd` on Linux would otherwise write a plist into a directory
nothing reads. Pass `require_available=False` to obtain a backend purely to
render its definition format.

```pycon
>>> resolve_backend("cron", require_available=False).name
'cron'
```

### ir.schedule.restart(`*`, backend=None, label='com.i2mint.ir.maintain', source=None, quote=None)

Reload the existing definition, re-pinning it to the current interpreter.

This is the repair for a schedule left pointing at a rebuilt or deleted
interpreter. The stored environment is carried forward untouched — restarting
from a shell that lacks `$PP` must not quietly re-point a working job at a
different (or empty) set of corpora.

* **Return type:**
  [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)

### ir.schedule.status(`*`, backend=None, label='com.i2mint.ir.maintain')

Report the current schedule without changing anything.

* **Return type:**
  [`ScheduleStatus`](_autosummary/ir.schedule.html.md#ir.schedule.ScheduleStatus)

### ir.schedule.whenthen_job_name(label='com.i2mint.ir.maintain')

The whenthen job that stands for *label* (`com.i2mint.ir.maintain` -> `ir-maintain`).

```pycon
>>> whenthen_job_name()
'ir-maintain'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.scopes.html.md

# ir.scopes

Named search scopes: the words a person or an assistant uses instead of corpus names.

`ir find` asks “find X among my things” without naming corpora. A **scope** maps a
plain word (`repos`, `packages`, `research`) to the corpora that answer it. The
mapping is per-install configuration, with defaults shipped here:

> shipped defaults ([`DFLT_SCOPES`](_autosummary/ir.scopes.html.md#ir.scopes.DFLT_SCOPES))  <  `<config dir>/scopes.toml`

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

| [`ALL`](_autosummary/ir.scopes.html.md#ir.scopes.ALL)                 | The scope name that means "every defined scope".   |
|----------------------------------------------------------------------|----------------------------------------------------|
| [`DFLT_SCOPES`](_autosummary/ir.scopes.html.md#ir.scopes.DFLT_SCOPES)         | Shipped scopes.                                    |
| [`DFLT_DEFAULT_SCOPES`](_autosummary/ir.scopes.html.md#ir.scopes.DFLT_DEFAULT_SCOPES) | the small, fast ones.                              |

### Functions

| [`corpus_kinds`](_autosummary/ir.scopes.html.md#ir.scopes.corpus_kinds)(scopes, scope_names)                | `{corpus: scope}`: the first requested scope naming each corpus (its "kind").       |
|---------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`default_scope_names`](_autosummary/ir.scopes.html.md#ir.scopes.default_scope_names)(\*[, scopes, path])          | The scopes a scope-less `find` searches.                                            |
| [`expand_scope_names`](_autosummary/ir.scopes.html.md#ir.scopes.expand_scope_names)(names, \*, scopes[, default]) | Scope names with `all` expanded and an empty request replaced by `default`.         |
| [`load_config`](_autosummary/ir.scopes.html.md#ir.scopes.load_config)([path])                              | The raw scopes config (`{}` when the file is absent; `path=None` skips it).         |
| [`load_scopes`](_autosummary/ir.scopes.html.md#ir.scopes.load_scopes)(\*[, path])                          | Shipped scopes overlaid with the config file's (`path=None`: shipped only).         |
| [`resolve_scopes`](_autosummary/ir.scopes.html.md#ir.scopes.resolve_scopes)(names, \*[, scopes, default])     | The corpora of the named scopes, deduplicated, in scope then corpus order.          |
| [`scopes_path`](_autosummary/ir.scopes.html.md#ir.scopes.scopes_path)()                                    | Where the per-install scopes config lives (`$IR_SCOPES` or `<config>/scopes.toml`). |
| [`split_names`](_autosummary/ir.scopes.html.md#ir.scopes.split_names)(names)                               | `"a, b"` or `["a", "b"]` -> `["a", "b"]` (`None` -> `[]`).                          |

### Classes

| [`Scope`](_autosummary/ir.scopes.html.md#ir.scopes.Scope)(name, corpora[, description, mode, ...])   | A named set of corpora (`corpora` in priority order, used for rank ties).   |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|

### ir.scopes.ALL *= 'all'*

The scope name that means “every defined scope”.

### ir.scopes.DFLT_DEFAULT_SCOPES *= ('repos', 'packages', 'skills')*

the
small, fast ones. Research and sessions are large and hold working notes; ask for
them by name (`--scope research`).

* **Type:**
  The scopes a scope-less `find` searches when the config sets no `default`

### ir.scopes.DFLT_SCOPES *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Scope](_autosummary/ir.scopes.html.md#ir.scopes.Scope)]* *= {'packages': Scope(name='packages', corpora=('packages',), description='local packages and repos on disk', mode=None, budget_s=None, visibility=None), 'repos': Scope(name='repos', corpora=('gh_repos',), description='GitHub repositories, cloned or not (ghir)', mode=None, budget_s=None, visibility=None), 'research': Scope(name='research', corpora=('reports', 'agent_work'), description='reports and research notes', mode='lexical', budget_s=None, visibility=None), 'sessions': Scope(name='sessions', corpora=('session_synopses',), description='past agent sessions', mode='lexical', budget_s=None, visibility=None), 'skills': Scope(name='skills', corpora=('skills', 'agents'), description='agent skills and subagents', mode=None, budget_s=None, visibility=None)}*

Shipped scopes. Corpus names are the ones ir’s presets and its known record
providers register (`gh_repos` is registered by `ghir refresh`); a corpus this
install has not built is skipped at search time.

### *class* ir.scopes.Scope(name, corpora, description='', mode=None, budget_s=None, visibility=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A named set of corpora (`corpora` in priority order, used for rank ties).

`mode` is the ranking mode for its corpora (`None`: the caller’s, else hybrid),
e.g. `"lexical"` for a scope served where no embedding model is installed.
`visibility` is the widest audience its corpora are for ([`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)).

### ir.scopes.corpus_kinds(scopes, scope_names)

`{corpus: scope}`: the first requested scope naming each corpus (its “kind”).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.scopes.default_scope_names(`*`, scopes=None, path=Ellipsis)

The scopes a scope-less `find` searches.

The config’s `default`; else the shipped [`DFLT_DEFAULT_SCOPES`](_autosummary/ir.scopes.html.md#ir.scopes.DFLT_DEFAULT_SCOPES) that are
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
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Scope`](_autosummary/ir.scopes.html.md#ir.scopes.Scope)]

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


# _autosummary/ir.search_defaults.html.md

# ir.search_defaults

Per-corpus search defaults: what `search` / `discover` use when the caller says nothing.

Some defaults are right for one corpus and wrong for another (`fusion="blend"` for a
text-rich corpus, `surface_weights={"deps": 2.0}` for `packages`). A corpus can carry
them, in two homes with one precedence:

> explicit argument  >  registry entry  >  corpus store config  >  global default
- the **store config** (`CorpusStore.set_search_defaults`) travels with the data: use it
  for settings tied to how the corpus was *built* (`surface_weights` for a `deps`
  surface exists only if it was built with `embed_deps=True`);
- the **registry entry** (`register(..., search_defaults=...)`) is per machine: use it
  for a user’s preference.

Nothing ships populated: a corpus with no defaults, an unregistered one and an
in-memory one behave exactly as before. Unknown keys are rejected where they are set,
so a typo fails at registration rather than being silently ignored at search time.

### Module Attributes

| [`SEARCH_DEFAULT_KEYS`](_autosummary/ir.search_defaults.html.md#ir.search_defaults.SEARCH_DEFAULT_KEYS)   | add a key here (the SSOT) when a measured result wants one.   |
|------------------------------------------------------------------------|---------------------------------------------------------------|

### Functions

| [`apply_search_defaults`](_autosummary/ir.search_defaults.html.md#ir.search_defaults.apply_search_defaults)(corpus, given, \*[, mode])   | Fill, in place, each key of `corpus`'s defaults that `given` leaves out.          |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`corpus_search_defaults`](_autosummary/ir.search_defaults.html.md#ir.search_defaults.corpus_search_defaults)(corpus)                     | The defaults of `corpus`: its registry entry over its store config; `{}` if none. |
| [`validate_search_defaults`](_autosummary/ir.search_defaults.html.md#ir.search_defaults.validate_search_defaults)(defaults)                 | The normalized `defaults` dict; raises `ValueError` on an unknown key or value.   |

### ir.search_defaults.SEARCH_DEFAULT_KEYS *= ('fusion', 'surface_weights')*

add a key here
(the SSOT) when a measured result wants one.

* **Type:**
  The `search` keywords a corpus may default. Kept short on purpose

### ir.search_defaults.apply_search_defaults(corpus, given, `*`, mode=None)

Fill, in place, each key of `corpus`’s defaults that `given` leaves out.

“Left out” means absent or `None`; an explicit value (even a falsy one such as
`{}`) always wins. `mode="grep"` takes none of these keywords, so nothing is
filled for it. Returns `given`.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.search_defaults.corpus_search_defaults(corpus)

The defaults of `corpus`: its registry entry over its store config; `{}` if none.

Never raises for a corpus that has neither (an in-memory corpus, an unregistered name,
a store without the accessor).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.search_defaults.validate_search_defaults(defaults)

The normalized `defaults` dict; raises `ValueError` on an unknown key or value.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/ir.secret_scan.html.md

# ir.secret_scan

Find and redact credential-shaped strings in text that is about to be indexed.

Only formats with a recognisable prefix are matched, so ordinary prose, hashes and
identifiers are left alone. This is a floor against a token pasted into a note, not
a guarantee that an index holds no secret: a password in a sentence is not seen.
Text is redacted whole, before it is cut into chunks, so a key or token cannot be
split across chunks.

### Module Attributes

| [`SECRET_PATTERNS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.SECRET_PATTERNS)    | `kind -> pattern`.                                                                                                                                                    |
|---------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`REDACTED_MARK`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.REDACTED_MARK)      | `[redacted <kind>]`.                                                                                                                                                  |
| [`DEFAULT_REDACT_ID`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.DEFAULT_REDACT_ID)  | How the identity of every version of the default redaction starts.                                                                                                    |
| [`LOCATION_KEYS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.LOCATION_KEYS)      | Metadata keys whose value is a filesystem path or a link.                                                                                                             |
| [`LOCATION_REDACTORS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.LOCATION_REDACTORS) | The `by_key` for [`redact_values()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_values) when `redact` is [`redact_secrets()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets). |

### Functions

| [`mask_random_strings`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.mask_random_strings)(text)                  | `text` with each long random string replaced by the start of its hash.                                                    |
|---------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|
| [`redact_location`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_location)(text)                      | [`redact_secrets()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets) for a path or a link: only formats a location can hold. |
| [`redact_secrets`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets)(text, \*[, patterns])       | `text` with each secret replaced by `[redacted <kind>]`.                                                                  |
| [`redact_values`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_values)(value, redact, \*[, by_key]) | `redact` applied to every string inside `value` (keys included).                                                          |
| [`secret_kinds`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.secret_kinds)(text, \*[, patterns])         | The kinds of secret found in `text` (never the secrets themselves).                                                       |
| [`suspect_kinds`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.suspect_kinds)(text)                        | What in `text` may be a secret that [`SECRET_PATTERNS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.SECRET_PATTERNS) does not name.       |

### ir.secret_scan.DEFAULT_REDACT_ID *= 'secrets-'*

How the identity of every version of the default redaction starts.

### ir.secret_scan.LOCATION_KEYS *= ('local_path', 'path', 'skill_path', 'filename', 'url', 'html_url', 'link')*

Metadata keys whose value is a filesystem path or a link.

### ir.secret_scan.LOCATION_REDACTORS *= {'filename': <function redact_location>, 'html_url': <function redact_location>, 'link': <function redact_location>, 'local_path': <function redact_location>, 'path': <function redact_location>, 'skill_path': <function redact_location>, 'url': <function redact_location>}*

The `by_key` for [`redact_values()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_values) when `redact` is [`redact_secrets()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets).

### ir.secret_scan.REDACTED_MARK *= 'redacted'*

`[redacted <kind>]`.

* **Type:**
  The word [`redact_secrets()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets) leaves in place of a secret

### ir.secret_scan.SECRET_PATTERNS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Pattern](https://docs.python.org/3/library/re.html#re.Pattern)]* *= {'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(?=[A-Za-z_-]{0,64}\\\\d)(?!(?=[a-z0-9_-]{32,300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0,100}?(?<![a-z0-9])[a-z]{3,}(?![a-z0-9])){3})(?![a-z0-9_-]{0,300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20,}'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\\\\.eyJ[A-Za-z0-9_-]{10,}\\\\.[A-Za-z0-9_-]{10,}'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(?=[A-Za-z]{0,35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(?=[^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40,76}[ \\\\t]\*\\\\r?\\\\n){3,}(?:[ \\\\t>#]\*[A-Za-z0-9+/]{2,76}={0,2}[ \\\\t]\*\\\\r?(?:\\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/=]{16,}(?:(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20,}'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20,}'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24,}'), 'url-credentials': re.compile('(?<=://)[^\\\\s/:@\\\\[\\\\]]{1,128}:(?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3,})|\\\\\*{3,}|\\\\.{3,}|<[A-Za-z_][A-Za-z0-9_-]{0,63}>|\\\\{[A-Za-z_][A-Za-z)}*

`kind -> pattern`. Extend by passing your own mapping as `patterns=`.

### ir.secret_scan.mask_random_strings(text)

`text` with each long random string replaced by the start of its hash.

A string joined to a word is masked too, when 32 letters and digits or more of it
stand without a separator. Not masked: a joined token whose own `-`, `_`, `+` or
`/` leaves no 32 in a row (one is enough in a token of 40 characters; about half of
the base64 ones), which reads as a path; when 32 do stand in a row, only they are
masked, and the rest of the token stays. Masked without need: a file id of 44
characters, a hash glued to letters, or a long name with a digit and no separator.

```pycon
>>> mask_random_strings("a plain title")
'a plain title'
>>> mask_random_strings("notes/" + "Zk3vQ9tLw8XbR2mN" + "c7YpJ5sHd4GfUa1E" + ".md")
'notes/[random string, sha1 7e394d90].md'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_location(text)

[`redact_secrets()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.redact_secrets) for a path or a link: only formats a location can hold.

The part before any `?` or `#` is a path, which cannot hold a key-shaped slug or a
PEM body; a query string or fragment can carry a real key, and gets every pattern.

```pycon
>>> redact_location("docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md")
'docs/sk-learn-pipeline-1-2-3-a-very-long-slug-indeed/readme.md'
>>> redact_location("https://bob:" + "hunter" + "2@example.org/x")
'https://[redacted url-credentials]@example.org/x'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_secrets(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)(?!(?=[a-z0-9_-]{32, 300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0, 100}?(?<![a-z0-9])[a-z]{3, }(?![a-z0-9])){3})(?![a-z0-9_-]{0, 300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: (?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3, })|\\\\\*{3, }|\\\\.{3, }|<[A-Za-z_][A-Za-z0-9_-]{0, 63}>|\\\\{[A-Za-z_][A-Za-z)})

`text` with each secret replaced by `[redacted <kind>]`.

```pycon
>>> redact_secrets("use AKIA" + "A" * 16 + " here")
'use [redacted aws-access-key] here'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.secret_scan.redact_values(value, redact, `*`, by_key=None)

`redact` applied to every string inside `value` (keys included).

A string held under a key of `by_key` goes through that key’s own redactor
instead (see [`LOCATION_REDACTORS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.LOCATION_REDACTORS)). Sets become lists, as they would when stored.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.secret_scan.secret_kinds(text, \*, patterns={'age-secret-key': re.compile('AGE-SECRET-KEY-1[0-9A-Z]{58}'), 'api-key-sk': re.compile('(?<![A-Za-z0-9])sk-(? = [A-Za-z_-]{0, 64}\\\\d)(?!(?=[a-z0-9_-]{32, 300}(?![A-Za-z0-9_-]))(?=(?:[a-z0-9_-]{0, 100}?(?<![a-z0-9])[a-z]{3, }(?![a-z0-9])){3})(?![a-z0-9_-]{0, 300}?(?<![a-z0-9])(?=[a-z0-9]{7})(?=), 'aws-access-key': re.compile('(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}\\\\b'), 'elevenlabs-key': re.compile('(?<![A-Za-z0-9])sk_[a-f0-9]{48}\\\\b'), 'github-token': re.compile('(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{36, }|github_pat_[A-Za-z0-9_]{60, })'), 'gitlab-token': re.compile('(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20, }'), 'google-api-key': re.compile('(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}'), 'huggingface-token': re.compile('(?<![A-Za-z0-9])hf_[A-Za-z0-9]{34}(?![A-Za-z0-9])'), 'jwt': re.compile('(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10, }\\\\.eyJ[A-Za-z0-9_-]{10, }\\\\.[A-Za-z0-9_-]{10, }'), 'npm-token': re.compile('(?<![A-Za-z0-9])npm_(? = [A-Za-z]{0, 35}\\\\d)[A-Za-z0-9]{36}(?![A-Za-z0-9])'), 'pem-body': re.compile('(?m)^(? = [^\\\\n]\*[A-Z])(?=[^\\\\n]\*[a-z])(?:[ \\\\t>#]\*[A-Za-z0-9+/]{40, 76}[ \\\\t]\*\\\\r?\\\\n){3, }(?: [ \\\\t>#]\*[A-Za-z0-9+/]{2, 76}={0, 2}[ \\\\t]\*\\\\r?(?: \\\\n|\\\\Z))?', re.MULTILINE), 'private-key': re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY(?: BLOCK)?-----(?:\\\\\\\\n|\\\\\\\\r|\\\\s)+(?:[A-Za-z-]+: [^\\\\n\\\\\\\\\\\\r]\*(?:\\\\\\\\r\\\\\\\\n|\\\\\\\\n|\\\\r\\\\n|\\\\n)(?:\\\\\\\\n|\\\\\\\\r|\\\\s)\*)\*(?:[A-Za-z0-9+/ = ]{16, }(?: (?:\\\\\\\\n|\\\\\\\\r|\\\\s)+|(?![A-), 'pypi-token': re.compile('(?<![A-Za-z0-9])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50, }'), 'slack-token': re.compile('(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{20, }'), 'slack-webhook': re.compile('https://hooks\\\\.slack\\\\.com/(?:services|workflows)/[A-Za-z0-9/_-]{20, }'), 'stripe-key': re.compile('(?<![A-Za-z0-9])[sr]k_live_[0-9a-zA-Z]{24, }'), 'url-credentials': re.compile('(?< = ://)[^\\\\s/:@\\\\[\\\\]]{1, 128}: (?!(?:(?i:pass(?:word|wd)?|secret|changeme|example|your[-_]?(?:password|pass|secret|key|token)|x{3, })|\\\\\*{3, }|\\\\.{3, }|<[A-Za-z_][A-Za-z0-9_-]{0, 63}>|\\\\{[A-Za-z_][A-Za-z)})

The kinds of secret found in `text` (never the secrets themselves).

```pycon
>>> secret_kinds("key = AKIA" + "A" * 16), secret_kinds("nothing here")
(['aws-access-key'], [])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.secret_scan.suspect_kinds(text)

What in `text` may be a secret that [`SECRET_PATTERNS`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.SECRET_PATTERNS) does not name.

Broad on purpose, so it reports things that are no secret; for an audit a person
reads ([`ir.audit.audit_corpus()`](_autosummary/ir.audit.html.md#ir.audit.audit_corpus)), never for redacting. What a known pattern
finds is left out. The kinds: `named-value` (a value with a digit, given to
something called a password, token, secret or key), `random-string` (a long run of
high entropy; a hash is not one) and `key-line` (a full base64 line on its own).
A password made of letters only is not seen: it reads as any other word. Nor is one
made of digits only after a word and `pass:` (`db pass: <digits>`), which reads as
`second pass: 1000000 rows`, or after `passed`, `passing` or `passenger`, or
given to a `pass` in the shape of a decimal, a date or a time. Nor is any after a
`pass` joined to a word (`DBPASS`), which could be `bypass` or `compass`.

Nor are these seen: a value under 6 characters; what follows `secrets:`,
`tokens:` or `api_keys:` (often names or counts); a list under any name, or a
mapping whose keys are not password-like names (`credentials:` then `bob: <x>`);
and a random string joined by `/`, `-`, `_` or `=` to a lower-case word of
three letters or more (`notes/<token>.md`, `session=<token>`), or, when it has no
capitals, to anything (`a1-<token>`), which is how links and file names are made.
[`mask_random_strings()`](_autosummary/ir.secret_scan.html.md#ir.secret_scan.mask_random_strings) does mask most of those. A long random string of its own
is seen wherever it stands, under `secrets:` or in a list as well.

```pycon
>>> suspect_kinds("db password: " + "hunter" + "2x")
['named-value']
>>> suspect_kinds("password: ${DB_PASSWORD}, token = config.token, max_tokens=4096")
[]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ir.sources.html.md

# ir.sources

Defining a corpus source — an abstract strategy plus parameters.

A [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource) says *what* a corpus is and *how to keep it current*,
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

| [`DFLT_EXCLUDE_DIRS`](_autosummary/ir.sources.html.md#ir.sources.DFLT_EXCLUDE_DIRS)        | Directory names never descended into when walking a docs tree for reports.                                                                                                       |
|---------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_SESSIONS_SINCE_DAYS`](_autosummary/ir.sources.html.md#ir.sources.DFLT_SESSIONS_SINCE_DAYS) | Default look-back window (days) for [`CorpusSource.from_claude_sessions()`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource.from_claude_sessions).                                                        |
| [`MIN_SCAN_FRACTION`](_autosummary/ir.sources.html.md#ir.sources.MIN_SCAN_FRACTION)        | A skill re-scan finding less than this share of the cached index is incomplete.                                                                                                  |
| [`RESERVED_FIELDS`](_autosummary/ir.sources.html.md#ir.sources.RESERVED_FIELDS)          | they say where a file is, what it holds.                                                                                                                                         |
| [`MCP_TOOL_PARAM_KEYS`](_autosummary/ir.sources.html.md#ir.sources.MCP_TOOL_PARAM_KEYS)      | Fields a tool record may carry its parameter schema under, in lookup order: fastmcp's `parameters`, the MCP wire format's `inputSchema`, and the Anthropic API's `input_schema`. |
| [`REPORT_DOC_GLOBS`](_autosummary/ir.sources.html.md#ir.sources.REPORT_DOC_GLOBS)         | The two per-project doc-tree roots reports are drawn from (relative globs).                                                                                                      |
| [`REPO_DOC_SUBDIRS`](_autosummary/ir.sources.html.md#ir.sources.REPO_DOC_SUBDIRS)         | The doc-tree roots inside a repo (relative to the repo folder).                                                                                                                  |
| [`COMPANION_PREFIX`](_autosummary/ir.sources.html.md#ir.sources.COMPANION_PREFIX)         | Folder-name prefix of a private companion repository at the projects root.                                                                                                       |
| [`DFLT_REPORT_PATTERN`](_autosummary/ir.sources.html.md#ir.sources.DFLT_REPORT_PATTERN)      | File pattern of an extra report root that names none.                                                                                                                            |

### Functions

| [`check_front_matter_keys`](_autosummary/ir.sources.html.md#ir.sources.check_front_matter_keys)(metadata_keys)          | The names `metadata_keys` keep fields under; raises when one cannot be used.      |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`content_hash_signal`](_autosummary/ir.sources.html.md#ir.sources.content_hash_signal)(artifact_id, raw)           | Default change signal: a content hash of the raw payload.                         |
| [`iter_companion_repos`](_autosummary/ir.sources.html.md#ir.sources.iter_companion_repos)(root)                      | Yield private companion repos `<root>/_name`: git repos named with a leading `_`. |
| [`iter_extra_report_files`](_autosummary/ir.sources.html.md#ir.sources.iter_extra_report_files)(extra_roots, \*[, ...]) | Yield `(path, folder)` for the report files of the extra roots.                   |
| [`iter_pocket_repos`](_autosummary/ir.sources.html.md#ir.sources.iter_pocket_repos)(root)                         | Yield repos one level deeper than usual: `<letter>/<pocket>/<repo>`.              |
| [`iter_report_doc_folders`](_autosummary/ir.sources.html.md#ir.sources.iter_report_doc_folders)(root)                   | Yield each existing report doc folder under *root*.                               |
| [`mcp_tool_record`](_autosummary/ir.sources.html.md#ir.sources.mcp_tool_record)(tool)                           | Normalize one duck-typed tool to `{name, description, parameters}`.               |
| [`mcp_tool_signal`](_autosummary/ir.sources.html.md#ir.sources.mcp_tool_signal)(artifact_id, raw)               | Change signal for a tool: SHA-256 over `(name, description, parameters)`.         |
| [`package_repo_dirs`](_autosummary/ir.sources.html.md#ir.sources.package_repo_dirs)([manifest])                   | Manifest package directories, then fleet repos the manifest does not name.        |
| [`records_change_signal`](_autosummary/ir.sources.html.md#ir.sources.records_change_signal)(\*[, text_key, ...])      | Change signal for record dicts: covers the text **and** the stored metadata.      |
| [`report_exclude_reason`](_autosummary/ir.sources.html.md#ir.sources.report_exclude_reason)(path, folder, \*[, ...])  | Why a `*.md` under *folder* is excluded from the reports corpus.                  |
| [`report_id`](_autosummary/ir.sources.html.md#ir.sources.report_id)(path, root)                           | A report's id: relative to the projects root, else its absolute path.             |
| [`resolve_fetcher`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)(fetcher)                        | Resolve a fetcher spec to a zero-argument callable returning records.             |

### Classes

| [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)(name, scope[, ...])   | A corpus definition: scope + change signal + strategy + embedder.   |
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

Which registered definition this is ([`ir.registry.definition_id()`](_autosummary/ir.registry.html.md#ir.registry.definition_id)), if it is one.
An index built from it can be opened to others, so a source that `dataclasses.replace`
makes of it with another scope or strategy needs `definition=None`.

#### *classmethod* from_claude_sessions(`*`, name='sessions', since=90, projects=None, include_full=False, include_session_title=True, max_sessions=None, root=None, fetcher=None, strategy=None, \*\*kwargs)

The user’s Claude Code session transcripts as a corpus (turn pairs).

Each artifact is one user→assistant turn pair; the default
[`ClaudeTurn`](_autosummary/ir.strategy.html.md#ir.strategy.ClaudeTurn) strategy indexes the user prompt and the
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
reference ([`resolve_fetcher()`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)), the form a registry entry can carry,
so another package can own the transcripts this corpus indexes. Otherwise
records come from `priv.claude_transcripts.turn_pair_records()`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_documents(root, `*`, name=None, extensions=None, exclude=None, extract=None, cache=True, on_progress=None, strategy=None, \*\*kwargs)

A folder of PDF and Office documents as a corpus (text extracted, cached).

The counterpart of [`from_files()`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource.from_files) for binary documents: `extract` (default
the in-process converters of `contaix`/`dn`, no OCR, no LLM) turns each file into text; the text is
cached outside the folder by path, size and modification time, so a rebuild
re-extracts only changed files. `exclude` (`relative_path -> bool`) is
applied to folders and files before anything is opened. A file that cannot be
read is skipped, not fatal: see [`ir.documents.DocumentTexts`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts) (kept as
`source.scope`) and its `failures`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_files(root, `*`, name=None, pattern='.\*\\\\.md$', exclude=None, strategy=None, metadata_keys=None, id_key=None, exclude_nested_repos=False, \*\*kwargs)

A directory tree of text files as a corpus (lazy `dol` scope).

A file that cannot be read (not UTF-8, no permission) or a sub-folder that cannot
be listed is skipped, not fatal, and what was indexed of it before stays: see
[`ir.text_files.ReadableTexts`](_autosummary/ir.text_files.html.md#ir.text_files.ReadableTexts) (kept as `source.scope`) and its
`failures`. When most files cannot be read, the build fails. So it does when
`root` is missing or cannot be listed, unless nothing is indexed yet.

`exclude_nested_repos` leaves out each folder under `root` that is a git
repository or a worktree of one (`root` itself may be one).

`metadata_keys` names the fields of each file’s front matter to keep as
metadata a search can filter on: `"tags"`, `"description=about"` (renamed)
or `"url=https://example.org/{name}"` (a pattern); see
[`ir.front_matter`](_autosummary/ir.front_matter.html.md#module-ir.front_matter). `id_key` names the one that is the artifact’s id
(default, and for a file without it: its path under `root`). Two files of one
id are an error. With either, the files are read when the source is made, and a
`strategy` such as [`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields) reads by name the fields kept,
and the whole file as `text`.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_github_issues(repos, `*`, name='issues', allow_private=False, ask=None, \*\*kwargs)

The issues of GitHub repositories, with what blocks what and which is part of which.

`repos` are `owner/name`. The text is the title and the body, without the
comments; an issue is read again when these, its labels, its state or its relations
change. A private repository needs `allow_private=True`. [`ir.links`](_autosummary/ir.links.html.md#module-ir.links) follows the relations. Asks GitHub with the `gh` command
unless `ask` answers instead (see [`ir.issues`](_autosummary/ir.issues.html.md#module-ir.issues)).

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_mapping(mapping, `*`, name, strategy=None, \*\*kwargs)

Any mapping `{id -> raw}` (dict, `dol` store) as a corpus.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_mcp_tools(tools, `*`, name='tools', strategy=None, \*\*kwargs)

A catalogue of MCP tools as a corpus, for tool search.

Each tool is indexed on `name + description` only, through the
[`Skill`](_autosummary/ir.strategy.html.md#ir.strategy.Skill) strategy: its parameter schema never enters
the embedded text (ir_02 §4, “the body carries no retrieval
responsibility”). The schema still drives invalidation, through
[`mcp_tool_signal()`](_autosummary/ir.sources.html.md#ir.sources.mcp_tool_signal), so a changed schema re-embeds the tool. Its
top-level argument names ride along as the `param_names` metadata of
every hit, so a caller can see what a tool takes without loading it.

`tools` is an iterable of tool records, a `{name: tool}` mapping (the
key names a record that has no `name`; a record’s own name wins), or
a fetcher (a zero-argument callable or a `"module:attr"` reference,
see [`resolve_fetcher()`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)). A record is duck-typed (see
[`mcp_tool_record()`](_autosummary/ir.sources.html.md#ir.sources.mcp_tool_record)), so `ir` takes no MCP dependency; an adapter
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
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_md_reports(`*`, name='reports', projects_root=None, strategy=None, recursive=True, exclude_dirs=None, extra_roots=None, \*\*kwargs)

Markdown reports under projects’ `docs/` and `misc/docs/` trees.

Walks each `*/*/docs` and `*/*/misc/docs` folder, and those of
pocket repos (`i/_zodals/<repo>/docs`, see [`iter_pocket_repos()`](_autosummary/ir.sources.html.md#ir.sources.iter_pocket_repos)) and
root-level private companions (`_name/docs`, see [`iter_companion_repos()`](_autosummary/ir.sources.html.md#ir.sources.iter_companion_repos)), **recursively**
(`recursive=True`, default) so reports nested one or more levels deep —
`docs/research/…`, `docs/decisions/…`, `docs/adr/…` — are indexed,
not just files sitting directly in the folder. Pass `recursive=False`
for the old shallow (top-level-only) behavior.

Excludes ALL-CAPS filenames (README/CLAUDE/MEMORY/SKILL…) and any file
under a vendored/hidden directory (`exclude_dirs`, default
[`DFLT_EXCLUDE_DIRS`](_autosummary/ir.sources.html.md#ir.sources.DFLT_EXCLUDE_DIRS); a dotted directory is always skipped). Each
record is a project-tagged document; ids are paths relative to the
projects root.

Folders named in the local `ir` exclude file are left out.

`extra_roots` adds folders outside the doc trees (a root that is missing or
cannot be listed fails the build; see
[`iter_extra_report_files()`](_autosummary/ir.sources.html.md#ir.sources.iter_extra_report_files)). The same filename and folder rules apply,
plus the local `ir` exclude file; a file under the projects root keeps
its relative id, any other is known by its absolute path, and its project
is the root’s folder name.

A report that cannot be opened is skipped and what was indexed of it stays, as in
[`from_files()`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource.from_files) (bytes that are not UTF-8 are left out of its text). Not so a
folder under the projects root that is missing or cannot be listed: its reports
leave the index. When it is the root itself, the build fails and the index stays.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_packages(`*`, name='packages', manifest=None, repos=None, exclude=None, readme_chars=20000, strategy=None, \*\*kwargs)

The local repos: the `.pth` manifest plus every fleet repo on disk.

`repos` overrides where the repo directories come from — a
zero-argument callable yielding directory paths, or a `"module:attr"`
reference ([`resolve_fetcher()`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)). The default is
[`package_repo_dirs()`](_autosummary/ir.sources.html.md#ir.sources.package_repo_dirs): manifest packages first, then the repos
`priv.layout.scan_fleet` finds under the letter dirs (JS/TS apps,
data repos), so a repo is findable whether or not it is a Python package.

`exclude` is a list of `fnmatch` patterns for repos never to read
(see [`ir.config.exclude_path()`](_autosummary/ir.config.html.md#ir.config.exclude_path)); the default is that local file’s
patterns, applied to every directory whatever `repos` yields.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_records(`*`, name, fetcher, strategy=None, metadata_keys=None, id_key='id', text_key='text', \*\*kwargs)

Records produced by a **named callable** as a corpus.

The generic, *persistable* counterpart of [`from_mapping()`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource.from_mapping): where
`from_mapping` takes an in-process object (so a registry entry cannot
name it), this takes a `fetcher` — a callable **or** a
`"module:attr"` import reference (see [`resolve_fetcher()`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)) — so a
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
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### *classmethod* from_skills(`*`, name='skills', filter=None, fetcher=None, strategy=None, refresh=True, \*\*kwargs)

The agent-skills corpus, via `priv.skills_index`.

`refresh` (default) re-scans the `SKILL.md` files, so a new skill or
a changed description is seen by this build. `priv` caches its index
and rewrites it only on request. `refresh=False` reads that cache. A
scan that fails or looks incomplete falls back to the cache, with a warning.

`fetcher` overrides the source of skill records (each a mapping with
`name`/`description`/`parent`) — a callable (inject a test double
to avoid the `priv` dependency) or a `"module:attr"` reference
([`resolve_fetcher()`](_autosummary/ir.sources.html.md#ir.sources.resolve_fetcher)), which is the form a registry entry can carry.

* **Return type:**
  [`CorpusSource`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource)

#### items()

Iterate `(artifact_id, raw)` pairs over the corpus scope.

### ir.sources.DFLT_EXCLUDE_DIRS *= frozenset({'.git', '.hg', '.ipynb_checkpoints', '.obsidian', '.svn', '.tox', '.venv', '_\_pycache_\_', 'build', 'dist', 'node_modules', 'site-packages', 'venv'})*

Directory names never descended into when walking a docs tree for reports.
Vendored / build / hidden noise — kept as an SSOT so ingestion and any
coverage diagnostic exclude exactly the same set (see `_md_in()`).

### ir.sources.DFLT_REPORT_PATTERN *= '\*.md'*

File pattern of an extra report root that names none.

### ir.sources.DFLT_SESSIONS_SINCE_DAYS *= 90*

Default look-back window (days) for [`CorpusSource.from_claude_sessions()`](_autosummary/ir.sources.html.md#ir.sources.CorpusSource.from_claude_sessions).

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
docs duplicated elsewhere) stay out, as for [`iter_pocket_repos()`](_autosummary/ir.sources.html.md#ir.sources.iter_pocket_repos).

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
same two folders of every pocket repo ([`iter_pocket_repos()`](_autosummary/ir.sources.html.md#ir.sources.iter_pocket_repos)) and of every
root-level private companion ([`iter_companion_repos()`](_autosummary/ir.sources.html.md#ir.sources.iter_companion_repos)). The single
enumeration both ingestion and [`ir.coverage.reports_coverage()`](_autosummary/ir.coverage.html.md#ir.coverage.reports_coverage) use.

### ir.sources.mcp_tool_record(tool)

Normalize one duck-typed tool to `{name, description, parameters}`.

`tool` is a mapping or an object (a fastmcp or `mcp.types` tool, say)
with a `name`, an optional `description`, and an optional parameter
schema under any of [`MCP_TOOL_PARAM_KEYS`](_autosummary/ir.sources.html.md#ir.sources.MCP_TOOL_PARAM_KEYS). Every other field is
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
[`mcp_tool_record()`](_autosummary/ir.sources.html.md#ir.sources.mcp_tool_record) accepts.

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
stale. `read_keys` (a strategy’s `reads`, e.g. [`Fields`](_autosummary/ir.html.md#ir.Fields)) join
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
([`ir.coverage.reports_coverage()`](_autosummary/ir.coverage.html.md#ir.coverage.reports_coverage)) so the two can never drift. Returns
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


# _autosummary/ir.store.html.md

# ir.store

Persistence for `ir` — the repository layer over `dol` key-value views.

A [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore) bundles three `MutableMapping` views, so *where* and
*how* data is persisted is swappable without touching the rest of `ir`:

- `meta`   : `record_id -> dict`  (text + metadata + filter fields), JSON.
- `vectors`: `record_id -> ndarray` (the embedding), numpy bytes.
- `ledger` : `artifact_id -> dict` (version, embedder id, record ids) —
  drives incremental maintenance.
- `config` : `key -> dict` (one entry: the corpus build settings).
- `calibration` : `mode -> dict` (a per-ranking-mode calibrated record, today
  the abstention `min_score` floor from [`ir.eval.calibrate_min_score()`](_autosummary/ir.eval.html.md#ir.eval.calibrate_min_score)).
  Kept apart from `config` on purpose — a calibration is regenerable, derived
  from an eval run, and not part of the corpus’s build identity, so it must never
  clobber (or be clobbered by) the build settings.
- `links` : `artifact_id -> {edge_type: [target, ...]}` (the semantic link
  graph — typed directed edges between artifacts; see [`ir.graph`](_autosummary/ir.graph.html.md#module-ir.graph)). Like
  `calibration` it is regenerable derived state, kept out of build identity; a
  target is a bare `artifact_id` (intra-corpus) or a `[source, artifact_id]`
  pair (cross-corpus). Optional — an absent view is simply “no edges”.

The default factory [`CorpusStore.local()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.local) roots all six under
`~/.local/share/ir/corpora/<name>` via `dol` file stores;
[`CorpusStore.memory()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.memory) gives a dependency-free in-memory store for tests.
Brute-force search reads vectors into a single normalized matrix
(`matrix()`), cached in-process and invalidated on writes.

### Functions

| [`holds_an_index`](_autosummary/ir.store.html.md#ir.store.holds_an_index)(root)   | Whether a build has left anything in `root`, the folder of a corpus.   |
|-------------------------------------------------------------------------|------------------------------------------------------------------------|

### Classes

| [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore)(meta, vectors, ledger, config[, ...])   | Repository bundling the meta/vectors/ledger/config views of one corpus.   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|

### *class* ir.store.CorpusStore(meta, vectors, ledger, config, calibration=None, links=None, `*`, packed_dir=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Repository bundling the meta/vectors/ledger/config views of one corpus.

#### calibration_modes()

The ranking modes that currently have a stored calibration.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### delete_ledger_entry(key)

Remove a ledger entry; a missing key is tolerated.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### delete_links(artifact_id)

Remove an artifact’s edges; a missing entry is tolerated.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### delete_record(record_id)

Remove a record’s metadata + vector; a missing id is tolerated.

The meta goes first, so the id stops being listed before its vector
disappears. Each removal tolerates the file being gone already (another
process may be deleting the same record).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_calibration(mode)

The stored calibration record for ranking `mode` (`None` if absent).

A deep copy, so a caller cannot mutate the nested `grid` back into the
stored record (in-memory stores share their objects by reference).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_config()

The persisted corpus build settings (empty dict if never written).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_ledger_entry(key)

The ledger entry for *key* (`None` if absent).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### get_links(artifact_id)

The outgoing edges of *artifact_id* — `{edge_type: [target, ...]}`.

Empty dict when the artifact has no stored edges (or no links view).
A copy, so a caller cannot mutate the persisted adjacency in place.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_maintenance_state()

Background-work bookkeeping (e.g. `last_maintained`); `{}` if unset.

Kept under a separate `config`-view key from the build settings: it is
regenerable scheduler state (when `ir maintain` last ran), not part of
the corpus’s build identity, so it must never clobber it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### get_record(record_id)

Reassemble the [`Record`](_autosummary/ir.base.html.md#ir.base.Record) for *record_id* (`KeyError` if absent).

* **Return type:**
  [`Record`](_autosummary/ir.base.html.md#ir.base.Record)

#### get_search_defaults()

The `search` keywords tied to how this corpus was built; `{}` if unset.

Travels with the data (see [`ir.search_defaults`](_autosummary/ir.search_defaults.html.md#module-ir.search_defaults) for the precedence).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

#### *property* index_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [None](https://docs.python.org/3/builtins/constants.html#None)*

The directory for derived on-disk indexes (`None` for an in-memory store).

#### is_empty()

Whether no record is stored, without counting them (a listing per search).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### is_only_writer()

Whether every record written since [`watch_writes()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.watch_writes) was written through this store.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### ledger_items()

Iterate `(key, entry)` ledger pairs (the ledger may be mutated while iterating).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### link_items()

Iterate `(artifact_id, {edge_type: [target]})` adjacency pairs.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### *classmethod* local(name)

File-backed store under `~/.local/share/ir/corpora/<name>`.

Its folders are made by the first write: opening a corpus that was never built
gives an empty store and leaves nothing behind.

* **Return type:**
  [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore)

#### matrix()

Return `(record_ids, normalized_matrix, metas)` for brute force.

Rows are L2-normalized so cosine similarity is a dot product. Empty
corpora return a `(0, 0)` matrix.

Caching is two-tier: an in-process cache (invalidated on the next write)
backed, for file-rooted stores, by an on-disk **packed** cache — one
normalized-matrix `.npy` plus its ids/metas, written once and reloaded
with a single memory-mapped read. The packed cache turns a cold reopen
from a per-record vector-file storm (thousands of tiny reads) into three
file reads; it is cleared by a writer’s first record write, and every
record write replaces a *write stamp* that a packed set must match to be
published or loaded, so a set built before any later write – by this
process or another – is never served (i2mint/ir#86).

Another process may be writing or deleting records while this one
rebuilds. A record that vanishes or is only half-written when read is
left out of the result (it is “not yet written”), with a warning; such
a partial result is cached in-process but never published as the
packed set, so a fresh process reads the records again.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], `ndarray`, [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### *classmethod* memory()

In-memory store (no dependencies); ideal for tests.

* **Return type:**
  [`CorpusStore`](_autosummary/ir.store.html.md#ir.store.CorpusStore)

#### metas()

Return `(record_ids, metas)` **without** loading any vectors.

The vector-free counterpart of [`matrix()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.matrix), for ranking modes that
score on text alone (`mode="lexical"`): they need candidate metadata
(text + filter fields) but never the embedding matrix, so they must not
pay its I/O. Reuses the in-process or packed cache when present; else
reads only the `meta` view (not `vectors`), skipping a record that
vanishes or is half-written mid-read (as [`matrix()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.matrix) does). What was read
is kept, and given again as the same lists, until a record is written, by this
process or another ([`write_stamp()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.write_stamp)).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

#### put_record(record)

Persist *record*’s metadata + vector, invalidating the search matrix.

The vector is written **before** the meta: record ids are listed from
the meta view, so a reader in another process that lists an id always
finds its vector (`delete_record` removes in the reverse order).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### record_ids()

Iterate the record ids currently stored.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### set_calibration(mode, record)

Persist a calibration `record` for ranking `mode` (one per mode).

`mode` keys a file in the calibration store, so it must be a non-empty
string with no path separator (the real modes — `dense` / `lexical` /
`hybrid` — already satisfy this).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_config(settings)

Persist the corpus build *settings* (name / embedder spec + id).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_ledger_entry(key, entry)

Write the ledger *entry* (version / embedder id / record ids) for *key*.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_links(artifact_id, edges)

Persist *artifact_id*’s outgoing *edges* (`{edge_type: [target]}`).

Empty edge-type lists are dropped; an empty result deletes the entry
(no empty adjacency rows linger). Targets are stored verbatim — a bare
`artifact_id` or a `[source, artifact_id]` pair.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_maintenance_state(state)

Persist the maintenance bookkeeping for this corpus.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### set_search_defaults(defaults)

Persist `defaults` (validated; unknown keys raise `ValueError`).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### watch_writes()

The write stamp now; [`is_only_writer()`](_autosummary/ir.store.html.md#ir.store.CorpusStore.is_only_writer) then says whether another wrote since.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### write_stamp()

A token that changes on every record write, by any process.

`None` for an in-memory store, or before the first stamped write.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.store.holds_an_index(root)

Whether a build has left anything in `root`, the folder of a corpus.

A build says who it is (`config`) before it stores a record. An older `ir` did so
last, so what a stopped one left counts too: a ledger entry, a record, links or the
packed records that a search reads (`matrix`). The empty folders that opening a
corpus used to make do not count, nor do settings (search defaults) of a corpus that
is not built yet. What cannot be looked into counts: whatever is in it is not known
to be nothing.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/ir.strategy.html.md

# ir.strategy

Indexing strategies — the “what do we index?” seam.

An [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) decomposes one artifact into an
[`IndexPlan`](_autosummary/ir.base.html.md#ir.base.IndexPlan): the `filter_fields` (hard-filterable metadata,
*not* embedded) and a list of [`Surface`](_autosummary/ir.base.html.md#ir.base.Surface) (embeddable units). This
is the central extensibility point of `ir`: a naive corpus uses
[`WholeText`](_autosummary/ir.strategy.html.md#ir.strategy.WholeText); a structured corpus (a package) decomposes into several
heterogeneous surfaces so a query can match the *right part* of an artifact,
and constrains candidates by metadata *before* semantic ranking.

Shipped strategies:

- [`WholeText`](_autosummary/ir.strategy.html.md#ir.strategy.WholeText) — one surface = the whole text. The out-of-the-box default.
- [`Chunked`](_autosummary/ir.strategy.html.md#ir.strategy.Chunked) — split the text into overlapping chunks (one surface each).
- [`Skill`](_autosummary/ir.strategy.html.md#ir.strategy.Skill) — embed `name + description` only (the body stays on disk,
  per the capability-discovery research); name/parent become filter fields.
- [`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields) — a record’s named text fields (head + body, balanced windows,
  optional normalizer); one surface per record or per field.
- [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package) — `name + description` plus README chunks as surfaces;
  name/owner/deps become filter fields (AI synopsis / problem-class surfaces
  are a documented extension).

Every strategy is a plain callable-ish object with a `decompose` method, so
custom strategies need only match the [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) protocol.

### Module Attributes

| [`DFLT_CHUNK_MAX_TOKENS`](_autosummary/ir.strategy.html.md#ir.strategy.DFLT_CHUNK_MAX_TOKENS)   | Content-token budget for token-aware chunking under the default embedder.                                                                                                    |
|--------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`STRATEGY_REGISTRY`](_autosummary/ir.strategy.html.md#ir.strategy.STRATEGY_REGISTRY)       | Shipped strategies addressable by name, for persisting an [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) in a registry entry and reconstructing it (#58). |

### Functions

| [`balanced_windows`](_autosummary/ir.strategy.html.md#ir.strategy.balanced_windows)(text, \*, size[, overlap])   | Split *text* into the fewest windows of at most *size* chars, **near-equal in length**.                                      |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| [`fold_text`](_autosummary/ir.strategy.html.md#ir.strategy.fold_text)(text)                               | Case-fold *text* and strip accents from Latin and Greek letters only.                                                        |
| [`is_simple_param`](_autosummary/ir.strategy.html.md#ir.strategy.is_simple_param)(value)                        | Whether a constructor parameter is JSON-simple (scalar, or a tuple/list of scalars).                                         |
| [`normalizing_strategy`](_autosummary/ir.strategy.html.md#ir.strategy.normalizing_strategy)(strategy)                | The strategy that normalizes in *strategy*: itself, or one it wraps (else `None`).                                           |
| [`strategy_from_spec`](_autosummary/ir.strategy.html.md#ir.strategy.strategy_from_spec)(spec)                      | Reconstruct a shipped strategy from a `{"name", "params"}` spec.                                                             |
| [`strategy_normalizer`](_autosummary/ir.strategy.html.md#ir.strategy.strategy_normalizer)(strategy)                 | The `normalize` an indexing *strategy* applies to its text, as given.                                                        |
| [`strategy_to_spec`](_autosummary/ir.strategy.html.md#ir.strategy.strategy_to_spec)(strategy)                    | A `{"name", "params"}` spec for a shipped, scalar-param strategy.                                                            |
| [`text_of`](_autosummary/ir.strategy.html.md#ir.strategy.text_of)(raw[, text_key])                      | Best-effort text extraction from a raw artifact payload.                                                                     |
| [`word_windows`](_autosummary/ir.strategy.html.md#ir.strategy.word_windows)(text, \*, size[, overlap])       | Like [`balanced_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.balanced_windows), but each cut moves back to the nearest whitespace. |

### Classes

| [`Chunked`](_autosummary/ir.strategy.html.md#ir.strategy.Chunked)(\*[, chunk_size, overlap, text_key, ...])   | Split the artifact's text into overlapping chunk surfaces.                    |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`ClaudeTurn`](_autosummary/ir.strategy.html.md#ir.strategy.ClaudeTurn)(\*[, include_full])                      | Index a Claude Code session turn-pair: user prompt + assistant summary.       |
| [`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields)(fields, \*[, head, layout, normalize, ...])  | Index a record's named text fields (a catalogue item: name, place, prose...). |
| [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)(\*args, \*\*kwargs)                | Decompose one artifact into filter fields + embeddable surfaces.              |
| [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package)(\*[, chunk_size, overlap, ...])             | Package strategy: `name + description` surface plus README chunks.            |
| [`Skill`](_autosummary/ir.strategy.html.md#ir.strategy.Skill)()                                             | Capability strategy: embed `name + description` only.                         |
| [`WholeText`](_autosummary/ir.strategy.html.md#ir.strategy.WholeText)(\*[, text_key, kind])                     | One surface = the entire text.                                                |

### *class* ir.strategy.Chunked(`*`, chunk_size=1200, overlap=200, text_key=None, kind='chunk', max_tokens=None, token_model=None, split=None, split_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Split the artifact’s text into overlapping chunk surfaces.

By default chunks are packed to ~\`\`chunk_size\`\` **characters**. Set
`max_tokens` to chunk by **tokens** instead — each chunk is bounded to
`max_tokens` tokens of `token_model` (default: the default embedding
model), so no chunk overflows the embedder’s sequence limit and is silently
truncated. Token mode degrades to char mode with a warning if the tokenizer
is unavailable. The char `chunk_size` / `overlap` still set the overlap
*ratio* used in token mode.

`split` swaps the character splitter for a `(text, *, size, overlap) ->
list[str]` callable or `"module:attr"` reference, e.g.
[`balanced_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.balanced_windows) (equal-sized windows, no short tail) or
[`word_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.word_windows) (word-aligned cuts), with `size=chunk_size`. It is
exclusive with `max_tokens`. `split_id` names a lambda/closure for
re-indexing, as for [`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields).

### *class* ir.strategy.ClaudeTurn(`*`, include_full=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Index a Claude Code session turn-pair: user prompt + assistant summary.

Two surfaces by default — `user_prompt` (what the human asked) and
`assistant_summary` (the assistant’s *final* end-of-turn text, the
highest-signal “here’s what I did”; the deliberation before it is mostly
noise) — so a query can target either side via `surfaces={"user_prompt"}` /
`{"assistant_summary"}`. With `include_full=True` a third
`assistant_full` surface (all the turn’s assistant natural-language text)
trades noise for recall — off by default. Session / project / time / model /
tool-use become hard-filter fields.

The raw artifact is a turn-pair record (see
`priv.claude_transcripts.turn_pair_records()`): a mapping with
`user_prompt` / `assistant_summary` / `assistant_full` plus metadata.

### ir.strategy.DFLT_CHUNK_MAX_TOKENS *= 250*

Content-token budget for token-aware chunking under the default embedder.
`all-MiniLM-L6-v2` caps input at 256 tokens and silently truncates beyond
it. We target 250 (not 254) to leave headroom for the two special tokens
(`[CLS]`/`[SEP]`) *and* the ±1–2 token drift when an offset-sliced
substring is re-tokenized on its own — so an embedded chunk stays within
budget and its tail is never silently truncated (see `_chunk_text()`).

### *class* ir.strategy.Fields(fields, `*`, head=(), layout='record', normalize=None, normalize_id=None, max_chars=1200, overlap=200, kind='record', split=None, split_id=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Index a record’s named text fields (a catalogue item: name, place, prose…).

`fields` are the body keys, read in order; `head` are keys (a name, a
place) that lead the record. Two layouts:

- `layout="record"` (default): one surface per window of the body, with the
  head text **prefixed to every window**, so a word in the name and a word in
  the place only score together because they share a surface. Measured on 12
  judged requests over ~44k records: BM25 hit@1 0.92 vs 0.58 for `"fields"`.
- `layout="fields"`: one surface per field (head and body), `kind` = the
  field name, so a query can target one field with `surfaces={...}`.

`normalize` (a `str -> str` callable, or a `"module:attr"` reference to
one, case/accent folding…) is applied to every text before indexing, and
[`ir.build()`](_autosummary/ir.html.md#ir.build) records it on the corpus so every search folds its query
with the same function (see [`ir.index.Corpus`](_autosummary/ir.index.html.md#ir.index.Corpus)). A reference is
persisted in a registry spec and in the built corpus, and is its own
identity; a callable is not persisted (a reopened corpus warns that its
queries are no longer folded, unless `open_corpus(query_normalize=...)`
hands it back), and is identified by its qualified name or an explicit
`normalize_id` (required for a lambda or closure).
`max_chars` / `overlap` window the *body* with [`balanced_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.balanced_windows)
(`split` swaps the splitter: a `(text, *, size, overlap) -> list[str]`
callable or `"module:attr"` reference, e.g. [`word_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.word_windows) for
word-aligned cuts; `split_id` names a lambda/closure for re-indexing) (the head is prefixed to each window and not itself windowed, so keep it short).
`kind` names the surface in the `"record"` layout; `"fields"` uses the
field names. A key listed in both `head` and `fields` is read once.
[`reads`](_autosummary/ir.strategy.html.md#ir.strategy.Fields.reads) lists every key the strategy reads, so a change signal can cover them.

```pycon
>>> plan = Fields(fields=["about"], head=["name", "place"]).decompose(
...     "r1", {"name": "Louvre", "place": "Paris", "about": "A museum."})
>>> [(s.kind, s.text) for s in plan.surfaces]
[('record', 'Louvre\nParis\nA museum.')]
```

#### *property* reads *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

Every record key this strategy reads (for change signals).

#### *property* synopsis_fields *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

The keys a synopsis should summarize (`ir.with_synopsis` reads this).

### *class* ir.strategy.IndexingStrategy(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Decompose one artifact into filter fields + embeddable surfaces.

### *class* ir.strategy.Package(`*`, chunk_size=1500, overlap=200, embed_deps=False, deps_template=None, max_tokens=None, token_model=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Package strategy: `name + description` surface plus README chunks.

Filter fields capture ownership (ours vs third-party), name, deps. AI
synopsis / problem-class surfaces are a documented extension point.

With `embed_deps=True`, `decompose` additionally emits one
`Surface(kind="deps", granularity="field")` whose text is a prefix-form
serialization of the **bare** dependency names (`deps_template`, default
`_default_deps_text()`) — so a query for a domain matches a package by the
libraries it depends on (e.g. `sentence-transformers` -> embeddings,
`networkx` -> graphs), and the BM25 leg picks up exact dep-token matches. The
deps bag is kept **separate from prose** (its own surface) so a rare library
name is not diluted, and deps remain a filter field regardless. `embed_deps`
defaults `False` (today’s behavior); it folds into the strategy id, so
toggling it re-decomposes incrementally. The deps surface is appended **last**,
leaving the `description` (position 0) and `readme_chunk` indices unchanged.

Surface indexing: the `description` surface (kept whenever *name* or
*description* is non-empty) occupies plan position 0, so `readme_chunk`
*j* is stored with
`Record.surface_index == j + 1` while its surface metadata says
`chunk_index == j` — `surface_index` is plan-global, `chunk_index`
per-kind (see [`ir.base.Record.make_id()`](_autosummary/ir.base.html.md#ir.base.Record.make_id)). Never derive sibling record
ids from `chunk_index`; use the ledger
([`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact)). `n_chunks` is stamped on
readme chunks at decompose time, but corpora built before the stamp keep
records without it until the artifact re-indexes (content / embedder /
strategy change) — read it with `metadata.get("n_chunks")`.

#### synopsis_fields *= ('name', 'description', 'readme')*

The record fields a synopsis is written from (see [`ir.synopsis.with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis)):
prose only. The record’s `path` (a local absolute path) and `deps` never go to an LLM.

### ir.strategy.STRATEGY_REGISTRY *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [type](https://docs.python.org/3/builtins/functions.html#type)]* *= {'Chunked': <class 'ir.strategy.Chunked'>, 'ClaudeTurn': <class 'ir.strategy.ClaudeTurn'>, 'Fields': <class 'ir.strategy.Fields'>, 'Package': <class 'ir.strategy.Package'>, 'Skill': <class 'ir.strategy.Skill'>, 'WholeText': <class 'ir.strategy.WholeText'>}*

Shipped strategies addressable by name, for persisting an
[`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) in a registry entry and reconstructing it (#58).
New shipped strategies register here so a corpus can name its segmentation.

### *class* ir.strategy.Skill

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Capability strategy: embed `name + description` only.

The body (SKILL.md) is loaded post-selection and is *not* indexed; name and
parent are filter fields.

### *class* ir.strategy.WholeText(`*`, text_key=None, kind='document')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One surface = the entire text. Sensible default for a naive corpus.

### ir.strategy.balanced_windows(text, `*`, size, overlap=0)

Split *text* into the fewest windows of at most *size* chars, **near-equal in length**.

`n = ceil((L - overlap) / (size - overlap))` windows, each `ceil((L +
(n - 1) * overlap) / n)` long, so a text just past the limit becomes two
halves, not one full window plus a sliver (which length normalisation in
BM25 would favour).

```pycon
>>> balanced_windows("a" * 10, size=10)
['aaaaaaaaaa']
>>> [len(w) for w in balanced_windows("a" * 11, size=10)]
[6, 5]
>>> [len(w) for w in balanced_windows("a" * 25, size=10, overlap=2)]
[10, 10, 9]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.strategy.fold_text(text)

Case-fold *text* and strip accents from Latin and Greek letters only.

Applies NFKC first (full-width letters, ligatures and compatibility forms fold
in), then `casefold`, then removes accents of Latin/Greek letters, mapping
strokes and ligature-letters (`ø đ ł æ œ þ`) to ASCII. Safe for mixed-script
text: marks that carry meaning elsewhere are left alone (kana voicing `が`,
Hangul syllables, Devanagari virama, Thai tone marks, Cyrillic `й`/`ё`).
Use it as a `Fields(normalize=...)` normalizer (by reference:
`"ir.strategy:fold_text"`) **and** apply it to queries, e.g.
`formulate=fold_text` (a `str -> str` is a valid formulator), since folding
acts on whichever side runs it. A synopsis written by an LLM
(`ir.with_synopsis`) is not folded.

```pycon
>>> fold_text("Crème BRÛLÉE Straße Đà Nẵng Łódź")
'creme brulee strasse da nang lodz'
>>> fold_text("Ｃｒèｍｅ")
'creme'
>>> fold_text("Αθήνα")
'αθηνα'
>>> fold_text("がぎ 한국어 हिन्दी Йё ไก่")
'がぎ 한국어 हिन्दी йё ไก่'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.strategy.is_simple_param(value)

Whether a constructor parameter is JSON-simple (scalar, or a tuple/list of scalars).

The shared test behind a strategy’s persisted spec ([`strategy_to_spec()`](_autosummary/ir.strategy.html.md#ir.strategy.strategy_to_spec))
and its build identity (`ir.index._strategy_id`), so a parameter such as
[`Fields`](_autosummary/ir.strategy.html.md#ir.strategy.Fields)’s `fields` both round-trips through the registry and
re-decomposes a corpus when it changes.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.strategy.normalizing_strategy(strategy)

The strategy that normalizes in *strategy*: itself, or one it wraps (else `None`).

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.strategy.strategy_from_spec(spec)

Reconstruct a shipped strategy from a `{"name", "params"}` spec.

`None` (no persisted strategy) returns `None` so the caller falls back to
the source preset’s default strategy — the back-compatible behavior for v1
registry entries.

* **Return type:**
  [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.strategy.strategy_normalizer(strategy)

The `normalize` an indexing *strategy* applies to its text, as given.

That is the strategy’s `normalize` attribute (a callable or a
`"module:attr"` reference), or, for a wrapper such as
[`ir.with_synopsis()`](_autosummary/ir.html.md#ir.with_synopsis), that of the strategy it wraps; `None` when the
indexed text is not normalized. [`ir.build()`](_autosummary/ir.html.md#ir.build) records it so a search can
fold its query with the same function.

```pycon
>>> strategy_normalizer(Fields(fields=["about"], normalize="ir.strategy:fold_text"))
'ir.strategy:fold_text'
>>> strategy_normalizer(Fields(fields=["about"])) is None
True
```

* **Return type:**
  [`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`None`](https://docs.python.org/3/builtins/constants.html#None)]

### ir.strategy.strategy_to_spec(strategy)

A `{"name", "params"}` spec for a shipped, scalar-param strategy.

Captures only scalar constructor parameters (the same identity surface
`ir.index._strategy_id()` stamps), so it round-trips the shipped
strategies. A custom strategy, or one wrapping another (e.g. the
[`ir.with_synopsis()`](_autosummary/ir.html.md#ir.with_synopsis) wrapper), is **not** captured here — those are set
programmatically at build time / by the maintenance layer, not persisted as a
segmentation spec.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.strategy.text_of(raw, text_key=None)

Best-effort text extraction from a raw artifact payload.

The SSOT for turning an opaque `raw` (a `str`, a `Mapping` with a
`text` field or a `text_key`, or anything else) into embeddable text —
reused by the shipped strategies *and* by [`ir.synopsis.make_llm_synthesizer()`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer)
so an injected-free synopsis summarizes the same text a strategy would index.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.strategy.word_windows(text, `*`, size, overlap=0)

Like [`balanced_windows()`](_autosummary/ir.strategy.html.md#ir.strategy.balanced_windows), but each cut moves back to the nearest whitespace.

A window that would end mid-word ends at the last whitespace (a space, a
newline, a tab) inside it instead (when there is one), and the next window
starts at the following word, so no word is split. Windows are therefore *at most* `size` long but not
near-equal. `overlap` is a character target, rounded to word starts.

```pycon
>>> word_windows("alpha beta gamma delta", size=12)
['alpha beta', 'gamma delta']
>>> word_windows("short", size=12)
['short']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ir.synonyms.html.md

# ir.synonyms

The synonym ledger: corpus vocabulary an agent learns, for keyword and regex search.

Lexical search (BM25, grep) misses when the searcher’s word is not the document’s
word. An LLM closes most of that gap on its own by writing variants of the query,
but it cannot know a corpus’s private vocabulary: a project’s nickname, a renamed
package, a person’s handle, in-house jargon. The ledger keeps exactly those, learned
from misses, so the next search starts where the last one ended (research report
`misc/docs/ir_13`).

One JSON object per line in `synonyms.jsonl` under ir’s config dir (override the
path with `$IR_SYNONYMS`):

```default
{"terms": ["acmecorp", "acme corp", "ac"], "note": "client; repo dir ac/", "added": "2026-11-11"}
{"terms": ["vd", "vector database"], "oneway": true, "note": "vd expands, not back"}
```

`terms` are equivalent (each expands to the others); with `oneway` only the first
expands to the rest. `corpus` (optional) limits an entry to one corpus. An entry
may carry `provenance` (`{"miss_query": ..., "found_ids": [...]}`: the search that
missed and what the vocabulary found), which lets [`ir.synonyms_eval.replay_ledger()`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.replay_ledger)
re-test it; `verified` (the number of replays it won) and `status` (`"demoted"` entries are not
loaded by default) are maintained by that replay. The ledger
is the user’s private data: it lives in their config dir, never in a repo.

Three uses, one source: [`term_regex()`](_autosummary/ir.synonyms.html.md#ir.synonyms.term_regex) builds an alternation for grep,
[`expand_query()`](_autosummary/ir.synonyms.html.md#ir.synonyms.expand_query) produces query variants, and [`make_synonym_formulator()`](_autosummary/ir.synonyms.html.md#ir.synonyms.make_synonym_formulator)
plugs those into [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)’s `formulate=` seam (deterministic, no
LLM; the original query always comes first).

```pycon
>>> entries = [SynonymEntry(("acmecorp", "acme corp", "ac"))]
>>> aliases("Acme Corp", entries)
['Acme Corp', 'acmecorp', 'ac']
>>> term_regex(aliases("acmecorp", entries))
'acme[-_ ]?corp|acmecorp|\\bac\\b'
>>> expand_query("acme corp invoice", entries)
['acme corp invoice', 'acmecorp invoice', 'ac invoice']
```

### Module Attributes

| [`ACTIVE`](_autosummary/ir.synonyms.html.md#ir.synonyms.ACTIVE)            | `DEMOTED` entries are kept (for audit) but not loaded.                                                                      |
|--------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`DEMOTED`](_autosummary/ir.synonyms.html.md#ir.synonyms.DEMOTED)           | `DEMOTED` entries are kept (for audit) but not loaded.                                                                      |
| [`DFLT_LEDGER_NAME`](_autosummary/ir.synonyms.html.md#ir.synonyms.DFLT_LEDGER_NAME)  | The ledger's file name inside [`ir.config.config_dir()`](_autosummary/ir.config.html.md#ir.config.config_dir). |
| [`SHORT_TERM_CHARS`](_autosummary/ir.synonyms.html.md#ir.synonyms.SHORT_TERM_CHARS)  | Terms at most this long that are plain word characters get `\b` guards in a regex, so `ac` does not match inside `react`.   |
| [`DFLT_MAX_VARIANTS`](_autosummary/ir.synonyms.html.md#ir.synonyms.DFLT_MAX_VARIANTS) | Default cap on the number of query variants (the original included).                                                        |

### Functions

| [`add_synonyms`](_autosummary/ir.synonyms.html.md#ir.synonyms.add_synonyms)(terms, \*[, note, oneway, ...])     | Append one entry to the ledger (creating it) and return it.                                                                                    |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|
| [`aliases`](_autosummary/ir.synonyms.html.md#ir.synonyms.aliases)(term, entries)                           | `term` first, then every term the ledger makes equivalent to it (deduped).                                                                     |
| [`expand_query`](_autosummary/ir.synonyms.html.md#ir.synonyms.expand_query)(query, entries, \*[, max_variants]) | `query` first, then variants with one known term swapped for an alias.                                                                         |
| [`ledger_path`](_autosummary/ir.synonyms.html.md#ir.synonyms.ledger_path)()                                    | Where the ledger lives: `$IR_SYNONYMS`, else `<config_dir>/synonyms.jsonl`.                                                                    |
| [`load_synonyms`](_autosummary/ir.synonyms.html.md#ir.synonyms.load_synonyms)([path, corpus, include_demoted])   | The ledger's entries (those for all corpora, plus `corpus`'s own).                                                                             |
| [`make_synonym_formulator`](_autosummary/ir.synonyms.html.md#ir.synonyms.make_synonym_formulator)([entries, path, ...])    | A deterministic [`ir.formulate.Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) that expands from the ledger. |
| [`term_regex`](_autosummary/ir.synonyms.html.md#ir.synonyms.term_regex)(terms)                                | One alternation matching any of `terms`, tolerant of `-`/`_`/space.                                                                            |
| [`update_entries`](_autosummary/ir.synonyms.html.md#ir.synonyms.update_entries)(changes[, path])                  | Rewrite the ledger with `(old, new)` entry changes; every other line stays verbatim.                                                           |

### Classes

| [`SynonymEntry`](_autosummary/ir.synonyms.html.md#ir.synonyms.SynonymEntry)(terms[, oneway, note, added, ...])   | One ledger line: equivalent `terms` (or `oneway` from the first).   |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------|

### ir.synonyms.ACTIVE *= 'active'*

`DEMOTED` entries are kept (for audit) but not loaded.

* **Type:**
  Ledger entry statuses

### ir.synonyms.DEMOTED *= 'demoted'*

`DEMOTED` entries are kept (for audit) but not loaded.

* **Type:**
  Ledger entry statuses

### ir.synonyms.DFLT_LEDGER_NAME *= 'synonyms.jsonl'*

The ledger’s file name inside [`ir.config.config_dir()`](_autosummary/ir.config.html.md#ir.config.config_dir).

### ir.synonyms.DFLT_MAX_VARIANTS *= 6*

Default cap on the number of query variants (the original included).

### ir.synonyms.SHORT_TERM_CHARS *= 4*

Terms at most this long that are plain word characters get `\b` guards in a
regex, so `ac` does not match inside `react`.

### *class* ir.synonyms.SynonymEntry(terms, oneway=False, note='', added='', corpus=None, provenance=None, verified=0, status='active', source_line='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One ledger line: equivalent `terms` (or `oneway` from the first).

#### source_line *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

the ledger line this entry was read from (`""` if built in code); lets
[`update_entries()`](_autosummary/ir.synonyms.html.md#ir.synonyms.update_entries) patch exactly that line and leave the rest verbatim.

### ir.synonyms.add_synonyms(terms, `*`, note='', oneway=False, corpus=None, provenance=None, path=None, verified=0)

Append one entry to the ledger (creating it) and return it.

`provenance` records the miss that prompted the entry
(`{"miss_query": ..., "found_ids": [...]}`, optionally `"fix_query"`) so a
later replay can verify the entry still helps. `verified` counts wins already
measured (`ir improve` keeps an entry only after one), so a later replay that
sees no effect does not demote it.

Add an entry only after a verified find that the corpus-specific word made
possible; general-language synonyms are the searcher’s job, not the ledger’s.

* **Return type:**
  [`SynonymEntry`](_autosummary/ir.synonyms.html.md#ir.synonyms.SynonymEntry)

### ir.synonyms.aliases(term, entries)

`term` first, then every term the ledger makes equivalent to it (deduped).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.synonyms.expand_query(query, entries, `*`, max_variants=6)

`query` first, then variants with one known term swapped for an alias.

Terms are matched as whole words, case-insensitively, separator-tolerant.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.synonyms.ledger_path()

Where the ledger lives: `$IR_SYNONYMS`, else `<config_dir>/synonyms.jsonl`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ir.synonyms.load_synonyms(path=None, `*`, corpus=None, include_demoted=False)

The ledger’s entries (those for all corpora, plus `corpus`’s own).

Demoted entries are skipped unless `include_demoted`.

A missing ledger is an empty one; a malformed line is skipped, so a hand edit
gone wrong never breaks search.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`SynonymEntry`](_autosummary/ir.synonyms.html.md#ir.synonyms.SynonymEntry)]

### ir.synonyms.make_synonym_formulator(entries=None, `*`, path=None, corpus=None, max_variants=6)

A deterministic [`ir.formulate.Formulator`](_autosummary/ir.formulate.html.md#ir.formulate.Formulator) that expands from the ledger.

With `entries=None` the ledger is re-read on every call, so an entry an agent
just added applies to its next search. Returns the original query alone when
nothing in it is in the ledger (identity, the seam’s default behavior).

### ir.synonyms.term_regex(terms)

One alternation matching any of `terms`, tolerant of `-`/`_`/space.

Longest first (so a regex engine prefers the full phrase); short plain words get
word boundaries.

```pycon
>>> term_regex(["db", "data base"])
'data[-_ ]?base|\\bdb\\b'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.synonyms.update_entries(changes, path=None)

Rewrite the ledger with `(old, new)` entry changes; every other line stays verbatim.

`old` must come from [`load_synonyms()`](_autosummary/ir.synonyms.html.md#ir.synonyms.load_synonyms) (it carries the line it was read
from). Only `verified` and `status` are taken from `new`, and they are
patched into the original JSON object, so comments, malformed lines and unknown
keys a user hand-wrote survive. A line that changed since it was read (an edit
or another writer) is left alone. The file is replaced atomically (unique temp
file, then rename); an `ir synonyms-add` append landing between the final read
and the rename could still be lost, so keep replays out of concurrent writers.
Returns the number of lines patched.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)


# _autosummary/ir.synonyms_eval.html.md

# ir.synonyms_eval

Replay the synonym ledger through `ir.eval`: keep the entries that earn their place.

A ledger entry is added after one verified find. Whether it keeps helping is testable:
an entry’s `provenance` names the query that missed and the artifact ids the
vocabulary found (see [`ir.synonyms`](_autosummary/ir.synonyms.html.md#module-ir.synonyms)), which is a [`ir.eval.DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase).
[`replay_ledger()`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.replay_ledger) scores each such case twice, with and without the entry’s
expansion, through [`ir.eval.evaluate_discovery()`](_autosummary/ir.eval.html.md#ir.eval.evaluate_discovery) (so the numbers are the
harness’s), and says whether the entry `helps`, has `no_effect` or `hurts`.

What it will not do is judge on thin evidence: an entry is `unverifiable` when it has
no provenance, when its gold ids are not in this corpus (a global entry replayed on
the wrong corpus, or a corpus rebuilt since), or when `vd` is unavailable so lexical
scores are not the real ones. With `apply=True` the verdicts are written back
([`apply_verdicts()`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.apply_verdicts)): a win bumps `verified` and re-activates a demoted entry; a
`hurts` demotes; a `no_effect` demotes only an entry that has never won a replay
(the miss may simply be fixed by now). Demoted entries stay in the file and are no
longer loaded by default. Replay returns verdicts and optionally patches the ledger; it
never searches on its own initiative and holds no loop (ir/raglab boundary).

### Module Attributes

| [`HELPS`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.HELPS)        | Verdicts of one entry's replay.                                               |
|---------------------------------------------------------------|-------------------------------------------------------------------------------|
| [`NO_EFFECT`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.NO_EFFECT)    | Verdicts of one entry's replay.                                               |
| [`HURTS`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.HURTS)        | Verdicts of one entry's replay.                                               |
| [`UNVERIFIABLE`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.UNVERIFIABLE) | Verdicts of one entry's replay.                                               |
| [`DFLT_EPSILON`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.DFLT_EPSILON) | A replay score gain at or below this counts as no change (float noise guard). |

### Functions

| [`apply_verdicts`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.apply_verdicts)(verdicts)                        | The `(old, new)` entry changes a set of verdicts implies (pure; no I/O).                                                             |
|--------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------|
| [`case_of`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.case_of)(entry)                                  | The [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase) an entry's provenance encodes, if complete. |
| [`replay_entry`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.replay_entry)(corpus, entry, \*[, mode, k, ...]) | Replay one entry: NDCG@k of its miss case without, then with, its expansion.                                                         |
| [`replay_ledger`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.replay_ledger)(corpus, \*[, entries, path, ...]) | Replay the ledger's entries for `corpus` (demoted ones too, so a win re-activates).                                                  |

### Classes

| [`EntryVerdict`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.EntryVerdict)(entry, verdict[, without, ...])   | One entry's replay: scores of its miss case without and with the expansion.   |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|

### ir.synonyms_eval.DFLT_EPSILON *= 1e-09*

A replay score gain at or below this counts as no change (float noise guard).

### *class* ir.synonyms_eval.EntryVerdict(entry, verdict, without=None, with_entry=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One entry’s replay: scores of its miss case without and with the expansion.

### ir.synonyms_eval.HELPS *= 'helps'*

Verdicts of one entry’s replay.

### ir.synonyms_eval.HURTS *= 'hurts'*

Verdicts of one entry’s replay.

### ir.synonyms_eval.NO_EFFECT *= 'no_effect'*

Verdicts of one entry’s replay.

### ir.synonyms_eval.UNVERIFIABLE *= 'unverifiable'*

Verdicts of one entry’s replay.

### ir.synonyms_eval.apply_verdicts(verdicts)

The `(old, new)` entry changes a set of verdicts implies (pure; no I/O).

```pycon
>>> e = SynonymEntry(("a1", "b1"))
>>> [(n.verified, n.status) for _, n in apply_verdicts([EntryVerdict(e, HELPS)])]
[(1, 'active')]
>>> [(n.verified, n.status) for _, n in apply_verdicts([EntryVerdict(e, HURTS)])]
[(0, 'demoted')]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`SynonymEntry`](_autosummary/ir.synonyms.html.md#ir.synonyms.SynonymEntry), [`SynonymEntry`](_autosummary/ir.synonyms.html.md#ir.synonyms.SynonymEntry)]]

### ir.synonyms_eval.case_of(entry)

The [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase) an entry’s provenance encodes, if complete.

* **Return type:**
  [`DiscoveryCase`](_autosummary/ir.eval.html.md#ir.eval.DiscoveryCase) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.synonyms_eval.replay_entry(corpus, entry, `*`, mode='lexical', k=10, epsilon=1e-09, \*\*search_kw)

Replay one entry: NDCG@k of its miss case without, then with, its expansion.

`mode` defaults to `lexical` (the ledger serves keyword search; `ir.eval`
itself defaults to `hybrid`). `formulate` cannot be passed: the entry’s own
expansion is the thing under test.

* **Return type:**
  [`EntryVerdict`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.EntryVerdict)

### ir.synonyms_eval.replay_ledger(corpus, `*`, entries=None, path=None, apply=False, mode='lexical', k=10, \*\*search_kw)

Replay the ledger’s entries for `corpus` (demoted ones too, so a win re-activates).

`entries` overrides what to replay (a dry run only: `apply` with it raises,
since the ledger lines are then not the ones being judged). With `apply=True`
the verdicts are patched into the ledger at `path` line by line
([`ir.synonyms.update_entries()`](_autosummary/ir.synonyms.html.md#ir.synonyms.update_entries)); unverifiable entries, entries of other
corpora and every line this code does not understand are left untouched.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`EntryVerdict`](_autosummary/ir.synonyms_eval.html.md#ir.synonyms_eval.EntryVerdict)]


# _autosummary/ir.synopsis.html.md

# ir.synopsis

Synopsis surfaces — LLM-derived summaries as an indexed surface (report 12).

The document-summary-index / collapsed-tree *fuel* (ADR #43): run a summarizer
over each artifact at **build time** to produce a short *synopsis*, index it as a
`"synopsis"` surface, and let the collapsed-tree policy ([`ir.traverse()`](_autosummary/ir.html.md#ir.traverse))
route a synopsis match down to that artifact’s chunks. Build-time cost, ≈free at
query time — and incremental, so only new / changed artifacts are re-synthesized.

[`with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis) wraps *any* [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) and adds
one synopsis surface per artifact:

```default
strat  = ir.with_synopsis(ir.Chunked(), synthesize=my_summarizer)
corpus = ir.build(ir.CorpusSource.from_mapping(docs, name="d", strategy=strat))
hits   = ir.traverse(q, corpus, policy=ir.collapsed_tree_policy())  # routes via synopsis
```

The synopsis is **prepended** (plan position 0) so it is the *first* summary
surface — hence the collapsed-tree *router* (on `with_synopsis(Package())` the
synopsis, not the terse `description`, routes). An empty synopsis is dropped, so
a synth that returns `""` simply leaves the artifact with its other surfaces.

`synthesize: Callable[[Artifact], str]` is **injectable** (a test double, or
your own summarizer); omitted, it is built lazily on `aix` (the
multi-provider LLM facade) via [`make_llm_synthesizer()`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer) (the `make_llm_*`
idiom — `import ir` stays offline, `aix` is imported only on the first
synthesis).

**Staleness.** The wrapper exposes its identity as scalar attributes
(`synthesizer_id`, `synopsis_kind`) and holds the inner strategy, so
`ir.index._strategy_id()` (which recurses into nested strategies) folds both
the inner strategy’s parameters *and* the synthesizer identity into the corpus’s
`strategy_id`. A prompt / model change — or an inner-strategy change — therefore
re-synthesizes exactly the affected artifacts, the same way an `embedder_id`
change does; no silent staleness. (An injected *unnamed* synthesizer — a lambda
or a local closure — has no stable identity to fold in, so `with_synopsis`
**warns** and disables its staleness tracking unless you pass `synthesizer_id=`.)

**Routing needs no edges.** collapsed-tree descends synopsis→chunks *within* an
artifact via [`ir.retrieve.records_for_artifact()`](_autosummary/ir.retrieve.html.md#ir.retrieve.records_for_artifact) (shared `artifact_id`), so
synopsis routing works with no entries in the [`ir.graph`](_autosummary/ir.graph.html.md#module-ir.graph) `links` view —
that view models *cross-artifact* edges (REF / PARENT between artifacts), a
different grain than surface→surface within one artifact.

**Conditional synopsis.** `when=` (default `"always"`) restricts synthesis to the
artifacts a predicate selects, so LLM cost is paid only where a synopsis helps —
e.g. `with_synopsis(ir.Package(), when=thin_description_predicate)` synthesizes
only for packages whose `[project].description` is empty or short (their
README is the only topical signal), and skips the rest *without calling the
synthesizer*. The predicate’s identity folds into `strategy_id` (`when_id`)
like the synthesizer’s, so changing it re-processes the corpus (`strategy_id` is
corpus-wide) and re-synthesizes every artifact the new gate selects.

**What is written stays, in a registered corpus.** There ([`ir.registry.source_for()`](_autosummary/ir.registry.html.md#ir.registry.source_for))
the synopsis that the same synthesizer wrote of the very text it would be given now is
kept: not paid for again, nor dropped because the artifact is out of the window by now. A
digest of that text is stored with it ([`WRITTEN_OF`](_autosummary/ir.synopsis.html.md#ir.synopsis.WRITTEN_OF)). Refreshing links
(`build(edge_extractor=...)`) synthesizes nothing for an unchanged artifact.

### Module Attributes

| [`Synthesizer`](_autosummary/ir.synopsis.html.md#ir.synopsis.Synthesizer)                          | an [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → its synopsis text (`""` to skip — no synopsis surface is added for that artifact).                                     |
|---------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`Predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.Predicate)                            | an [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → whether to synthesize for it.                                                                                          |
| [`ALWAYS`](_autosummary/ir.synopsis.html.md#ir.synopsis.ALWAYS)                               | `when` value meaning "synthesize for every artifact" (the default).                                                                                                                                    |
| [`DFLT_THIN_DESCRIPTION_CHARS`](_autosummary/ir.synopsis.html.md#ir.synopsis.DFLT_THIN_DESCRIPTION_CHARS)          | Descriptions shorter than this many characters count as thin by default.                                                                                                                               |
| [`SYNOPSIS_KIND`](_autosummary/ir.synopsis.html.md#ir.synopsis.SYNOPSIS_KIND)                        | The surface kind a synopsis is indexed under — a member of `ir.traverse.DFLT_SUMMARY_KINDS`, so collapsed-tree routes from it.                                                                         |
| [`SYNOPSIS_PROMPT`](_autosummary/ir.synopsis.html.md#ir.synopsis.SYNOPSIS_PROMPT)                      | Default prompt for [`make_llm_synthesizer()`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer) (a routing-oriented summary).                                                                               |
| [`TOPICAL_SYNOPSIS_PROMPT`](_autosummary/ir.synopsis.html.md#ir.synopsis.TOPICAL_SYNOPSIS_PROMPT)              | A topical / classification-oriented alternative to [`SYNOPSIS_PROMPT`](_autosummary/ir.synopsis.html.md#ir.synopsis.SYNOPSIS_PROMPT), suited to thin-description packages (opt-in: `make_llm_synthesizer(prompt=...)`). |
| [`WRITTEN_OF`](_autosummary/ir.synopsis.html.md#ir.synopsis.WRITTEN_OF)                           | The metadata key of a synopsis with the digest of the text it was written of.                                                                                                                          |
| [`thin_description_predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.thin_description_predicate)(artifact) | Ready-made gate: synthesize only for packages with an empty / short description.                                                                                                                       |
| [`TIME_KEYS`](_autosummary/ir.synopsis.html.md#ir.synopsis.TIME_KEYS)                            | The fields that say when an artifact was made, the first that can be read counting.                                                                                                                    |

### Functions

| [`make_llm_synthesizer`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer)(\*[, summarize, prompt, ...])   | An LLM-backed [`Synthesizer`](_autosummary/ir.synopsis.html.md#ir.synopsis.Synthesizer) ([`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → synopsis).   |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`make_recent_predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_recent_predicate)(window_days, \*[, ...])        | A [`Predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.Predicate) true when the artifact is at most `window_days` old.                                                     |
| [`make_thin_description_predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_thin_description_predicate)(\*[, ...])           | A [`Predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.Predicate) true when the artifact's `field` is empty or thin.                                                       |
| [`thin_description_predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.thin_description_predicate)(artifact)                 | Ready-made gate: synthesize only for packages with an empty / short description.                                                                                      |
| [`with_synopsis`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis)(strategy, \*[, synthesize, ...])       | Wrap *strategy* to add one LLM-derived `synopsis` surface per artifact.                                                                                               |
| [`without_synopsis`](_autosummary/ir.synopsis.html.md#ir.synopsis.without_synopsis)(strategy)                           | `strategy` without what [`with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis) adds: it calls no synthesizer.                                               |

### ir.synopsis.ALWAYS *= 'always'*

`when` value meaning “synthesize for every artifact” (the default).

### ir.synopsis.DFLT_THIN_DESCRIPTION_CHARS *= 40*

Descriptions shorter than this many characters count as thin by default.

### ir.synopsis.Predicate

an [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → whether to synthesize for it.

* **Type:**
  A synthesis gate

alias of `Callable`[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ir.synopsis.SYNOPSIS_KIND *= 'synopsis'*

The surface kind a synopsis is indexed under — a member of
`ir.traverse.DFLT_SUMMARY_KINDS`, so collapsed-tree routes from it.

### ir.synopsis.SYNOPSIS_PROMPT *= 'Write a concise synopsis (2-4 sentences) of the document below: what it is about and what questions it answers, so that a search over synopses can route to it. Output only the synopsis, no preamble.\\n\\nDocument:\\n{text}'*

Default prompt for [`make_llm_synthesizer()`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer) (a routing-oriented summary).

### ir.synopsis.Synthesizer

an [`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → its synopsis text (`""` to
skip — no synopsis surface is added for that artifact).

* **Type:**
  A synthesizer

alias of `Callable`[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.synopsis.TIME_KEYS *= ('timestamp', 'time', 'created_at')*

The fields that say when an artifact was made, the first that can be read counting.

### ir.synopsis.TOPICAL_SYNOPSIS_PROMPT *= 'Write a concise synopsis (2-3 sentences) of the software package described below: which domain or problem class it belongs to (e.g. audio, graphs, http clients, data validation) and what it is used for, so that a search for that domain finds it. Output only the synopsis, no preamble.\\n\\nPackage:\\n{text}'*

A topical / classification-oriented alternative to [`SYNOPSIS_PROMPT`](_autosummary/ir.synopsis.html.md#ir.synopsis.SYNOPSIS_PROMPT),
suited to thin-description packages (opt-in: `make_llm_synthesizer(prompt=...)`).

### ir.synopsis.WRITTEN_OF *= 'synopsis_of'*

The metadata key of a synopsis with the digest of the text it was written of.

### ir.synopsis.make_llm_synthesizer(`*`, summarize=None, prompt='Write a concise synopsis (2-4 sentences) of the document below: what it is about and what questions it answers, so that a search over synopses can route to it. Output only the synopsis, no preamble.\\n\\nDocument:\\n{text}', model=None, synthesizer_id=None, text_key=None, text_fields=None, \*\*prompt_function_kwargs)

An LLM-backed [`Synthesizer`](_autosummary/ir.synopsis.html.md#ir.synopsis.Synthesizer) ([`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact) → synopsis).

`summarize` is an injectable `text -> str` callable (a test double, or
your own summarizer); when omitted it is built lazily on `aix`
(`aix.prompt_func`) on the **first** synthesis and reused — so importing
this module, and even constructing the synthesizer, stays offline. The
artifact’s text is extracted with [`ir.strategy.text_of()`](_autosummary/ir.strategy.html.md#ir.strategy.text_of) using
`text_key` — which [`with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis) threads from the inner strategy, so
the synopsis summarizes the *same* field the strategy indexes.

`text_fields` (mutually exclusive with `text_key`) names the fields of a
mapping artifact whose text is sent to the LLM, and **only those**: without it,
a mapping with no `text` / `text_key` has *every* string field joined and
sent (see [`ir.strategy.text_of()`](_autosummary/ir.strategy.html.md#ir.strategy.text_of)) — including, for a
[`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package) record, its local `path`. `with_synopsis`
threads the inner strategy’s `synopsis_fields` (`Package` declares
`("name", "description", "readme")`), so the Package default never leaks the
path. The fields fold into the default `synthesizer_id`, so changing them
re-synthesizes. An empty text,
or any synthesis error, yields `""` (the surface is then skipped, never a
fabricated summary). After an error [`ir.build()`](_autosummary/ir.html.md#ir.build) reports the artifact
(`Corpus.incomplete`), and a later build tries it again.

The returned callable carries a `synthesizer_id` attribute (default
`"aix:{model}:{sha(prompt)[:12]}"`) that [`with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis) reads into the
corpus’s `strategy_id` for staleness — a prompt or model change re-synthesizes.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.synopsis.make_recent_predicate(window_days, `*`, time_keys=('timestamp', 'time', 'created_at'))

A [`Predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.Predicate) true when the artifact is at most `window_days` old.

Its time is the first of `time_keys` that holds an ISO 8601 text (or a `date`), in
its metadata or in a mapping `raw`; one without a time counts as recent. The
`when_id` stamp holds the window and not the date, so nothing is judged again
because a day has passed.

```pycon
>>> recent = make_recent_predicate(30)
>>> recent(Artifact("a", {"timestamp": "2001-01-01T00:00:00Z"})), recent(Artifact("b", "x"))
(False, True)
>>> recent.when_id
'recent:30d'
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ir.synopsis.make_thin_description_predicate(`*`, min_chars=40, field='description')

A [`Predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.Predicate) true when the artifact’s `field` is empty or thin.

Reads `artifact.raw[field]` (a [`Package`](_autosummary/ir.strategy.html.md#ir.strategy.Package) record’s
`description`); a raw that is not a mapping is a thin source when its text
is shorter than `min_chars`. Whitespace is ignored. The returned callable
carries a `when_id` stamp so the threshold folds into `strategy_id`.

```pycon
>>> thin = make_thin_description_predicate(min_chars=10)
>>> thin(Artifact(id="a", raw={"name": "a", "description": ""}))
True
>>> thin(Artifact(id="b", raw={"name": "b", "description": "Tools to parse dates"}))
False
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ir.synopsis.thin_description_predicate(artifact)

Ready-made gate: synthesize only for packages with an empty / short description.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.synopsis.with_synopsis(strategy, `*`, synthesize=None, synthesizer_id=None, synopsis_kind='synopsis', when='always', when_id=None)

Wrap *strategy* to add one LLM-derived `synopsis` surface per artifact.

* **Parameters:**
  * **strategy** ([`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)) – the inner [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) (`Chunked`,
    `Package`, …). Its surfaces are kept; the synopsis is prepended.
  * **synthesize** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]) – an injectable `Artifact -> str` (test double / custom
    summarizer). Omitted → [`make_llm_synthesizer()`](_autosummary/ir.synopsis.html.md#ir.synopsis.make_llm_synthesizer) (lazy `aix`).
  * **synthesizer_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – explicit identity stamp for staleness (recommended when
    injecting an unnamed callable / lambda). Omitted → the synthesizer’s
    own `synthesizer_id` / `__qualname__`.
  * **synopsis_kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the surface kind (default `"synopsis"`, a summary kind).
  * **when** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Artifact`](_autosummary/ir.base.html.md#ir.base.Artifact)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]]) – `"always"` (default: every artifact) or a predicate
    `Artifact -> bool`; the synthesizer is called, and a synopsis
    surface added, only where it returns true (e.g.
    [`thin_description_predicate`](_autosummary/ir.synopsis.html.md#ir.synopsis.thin_description_predicate)). A predicate that raises
    propagates.
  * **when_id** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – explicit identity stamp for an unnamed predicate (staleness);
    omitted → the predicate’s `when_id` / `__qualname__`.
* **Return type:**
  [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy)
* **Returns:**
  an [`IndexingStrategy`](_autosummary/ir.strategy.html.md#ir.strategy.IndexingStrategy) usable anywhere a strategy is —
  `ir.CorpusSource.from_mapping(docs, name=..., strategy=with_synopsis(...))`.

```pycon
>>> strat = with_synopsis(Chunked(), synthesize=lambda a: "a summary")
```

### ir.synopsis.without_synopsis(strategy)

`strategy` without what [`with_synopsis()`](_autosummary/ir.synopsis.html.md#ir.synopsis.with_synopsis) adds: it calls no synthesizer.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)


# _autosummary/ir.text_files.html.md

# ir.text_files

A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.

[`ReadableTexts`](_autosummary/ir.text_files.html.md#ir.text_files.ReadableTexts) stands between a mapping of files ([`TextFolder`](_autosummary/ir.text_files.html.md#ir.text_files.TextFolder)) and a build.
A pass over its `items()` gives every file that can be read and notes the others in
`failures`: bytes that are not UTF-8, no permission, a file gone since the folder was
listed, a sub-folder that cannot be listed. When most files cannot be read the cause is not
a file, so the pass ends in an error, and the build removes nothing from the index.

A scope tells a build what it could not read by these attributes, all optional
([`ir.documents.DocumentTexts`](_autosummary/ir.documents.html.md#ir.documents.DocumentTexts) has some too):

- `failures`: `{name: reason}`, what is reported as skipped (a folder’s name ends with
  the separator of the system);
- `held`: ids of artifacts whose earlier records are to stay;
- `held_paths`: the same by the `path` stored with them, as a container to ask with
  `in`. A file is known by it also when its id is a field written in it, and the same name
  under another root is another file. With it, `held` is only for records without a path;
- `lost_links`: `{name: reason}`, links that cannot be followed. `held_paths` has
  them, and they are reported only when the index holds something of them;
- `left_out`: folders that the corpus is told not to take, which a run counts;
- `root`: the folder that the ids are relative to, unless they are written in the files;
- `unlisted_root`: why the whole folder could not be listed (it is not there, say), or
  `None`. A `full` build then fails if the index holds anything, and is an empty one
  if not.

```pycon
>>> class Files(dict):
...     def __getitem__(self, name):
...         return super().__getitem__(name).decode("utf-8")
>>> files = Files({"a.md": b"one", "b.md": b"two", "c.md": bytes([0xBF])})
>>> texts = ReadableTexts(files, root="notes")
>>> dict(texts.items())
{'a.md': 'one', 'b.md': 'two'}
>>> print(describe_skipped(texts.failures))
1 file skipped (it cannot be read):
  c.md: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xbf in position 0: invalid start byte
```

### Module Attributes

| [`MAX_UNREAD_SHARE`](_autosummary/ir.text_files.html.md#ir.text_files.MAX_UNREAD_SHARE)   | A pass that could not read more than this share of the files is a failed one.   |
|---------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`MAX_NAMED`](_autosummary/ir.text_files.html.md#ir.text_files.MAX_NAMED)          | Skipped files that a report names; the others are counted.                      |

### Functions

| [`describe_incomplete`](_autosummary/ir.text_files.html.md#ir.text_files.describe_incomplete)(artifacts, \*[, max_named])   | How many artifacts lack a synopsis that was asked for, and why for the first ones.     |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`describe_left_out`](_autosummary/ir.text_files.html.md#ir.text_files.describe_left_out)(folders)                        | How many nested git repositories a build left out.                                     |
| [`describe_skipped`](_autosummary/ir.text_files.html.md#ir.text_files.describe_skipped)(failures, \*[, max_named])       | How many files and folders were skipped, and the first `max_named` with their reasons. |

### Classes

| [`ReadableTexts`](_autosummary/ir.text_files.html.md#ir.text_files.ReadableTexts)(files, \*, root[, max_unread_share])   | `files`, but `items()` leaves out what cannot be read and notes it in `failures`.   |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`TextFolder`](_autosummary/ir.text_files.html.md#ir.text_files.TextFolder)(root, \*, keep[, exclude_nested_repos])   | `{path relative to root: text}` of the files under `root` that `keep` accepts.      |
| [`TextRecords`](_autosummary/ir.text_files.html.md#ir.text_files.TextRecords)(records, \*, texts)                      | The records made of the files of `texts`, and which of these could not be read.     |

### ir.text_files.MAX_NAMED *= 10*

Skipped files that a report names; the others are counted.

### ir.text_files.MAX_UNREAD_SHARE *= 0.5*

A pass that could not read more than this share of the files is a failed one.

### *class* ir.text_files.ReadableTexts(files, `*`, root, max_unread_share=0.5)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`files`, but `items()` leaves out what cannot be read and notes it in `failures`.

`files` are named relative to `root`; a [`TextFolder`](_autosummary/ir.text_files.html.md#ir.text_files.TextFolder) also tells which
folders it could not list. `failures` is of the last pass. Asking for one file by
name still raises its error.

#### *property* held_paths *: [Container](https://docs.python.org/3/library/collections.abc.html#collections.abc.Container)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

the earlier index records of it stay.

* **Type:**
  What the last pass could not read

#### items()

`(name, text)` of each file that can be read.

Raises `RuntimeError` after the last one when most could not be.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

#### *property* unlisted_root *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)*

Why the last pass could not list `root` at all, if it could not.

### *class* ir.text_files.TextFolder(root, `*`, keep, exclude_nested_repos=False)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`{path relative to root: text}` of the files under `root` that `keep` accepts.

Files and folders whose name starts with a dot are left out; links are followed. Of the
last listing, by relative path and with the reason: `unlisted`, the folders it could
not list (`""` is `root` itself), and `lost_links`, those it could not follow.

With `exclude_nested_repos`, a folder under `root` that holds a `.git` (a folder,
or the file of a worktree) is left out whole; `left_out` names those of the last
listing.

### *class* ir.text_files.TextRecords(records, `*`, texts)

Bases: [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

The records made of the files of `texts`, and which of these could not be read.

### ir.text_files.describe_incomplete(artifacts, `*`, max_named=10)

How many artifacts lack a synopsis that was asked for, and why for the first ones.

```pycon
>>> print(describe_incomplete({"a.md": "TimeoutError: no answer"}))
1 synopsis not written (a later build tries again):
  a.md: TimeoutError: no answer
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.text_files.describe_left_out(folders)

How many nested git repositories a build left out.

```pycon
>>> describe_left_out(["tools/viewer", "old"])
'2 nested git repositories left out'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.text_files.describe_skipped(failures, `*`, max_named=10)

How many files and folders were skipped, and the first `max_named` with their reasons.

```pycon
>>> print(describe_skipped({"a.md": "OSError: x", "b.md": "OSError: y"}, max_named=1))
2 files skipped (they cannot be read):
  a.md: OSError: x
  and 1 more
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ir.tiers.html.md

# ir.tiers

Ordered tiers in front of the fused ranking of [`ir.find.find()`](_autosummary/ir.find.html.md#ir.find.find).

Someone looking for a thing they know types one or two words, often its identifier or
the start of it, and expects it first. Fused ranks cannot promise that: scores from
different kinds of corpora are not comparable. So results are put in tiers:

1. a query word **is** the id, or the name in `owner/name` (`dol` for
   `i2mint/dol`);
2. a query word starts exactly one result’s id ([`MIN_PREFIX_CHARS`](_autosummary/ir.tiers.html.md#ir.tiers.MIN_PREFIX_CHARS) or more
   characters);
3. every query word is a word of the title, or ([`MIN_PREFIX_CHARS`](_autosummary/ir.tiers.html.md#ir.tiers.MIN_PREFIX_CHARS) or more
   characters) starts one;
4. everything else, in the fused order it came in.

Inside the first three tiers, open items come before closed ones, then newest first
when every one of them is dated; several items matching equally are all listed. A query longer than
[`MAX_LOOKUP_WORDS`](_autosummary/ir.tiers.html.md#ir.tiers.MAX_LOOKUP_WORDS) is a description, not a lookup: only words shaped like an
identifier (`/ - _ . #` or a digit) are matched against ids, so that “how to run the
tests” does not jump to a thing called `run`.

The pass reorders the candidates it is given; [`ir.find.find_by_id()`](_autosummary/ir.find.html.md#ir.find.find_by_id) adds the
thing whose full id was typed when retrieval did not return it. Ids with
inner structure (`session:turn`, `skill@parent`) are matched whole only.

### Module Attributes

| [`MAX_LOOKUP_WORDS`](_autosummary/ir.tiers.html.md#ir.tiers.MAX_LOOKUP_WORDS)   | Longest query (in words) treated as a lookup of a known thing.          |
|---------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`MIN_PREFIX_CHARS`](_autosummary/ir.tiers.html.md#ir.tiers.MIN_PREFIX_CHARS)   | Shortest query word that can match as the start of an id or title word. |

### Functions

| [`id_forms`](_autosummary/ir.tiers.html.md#ir.tiers.id_forms)(id_)                   | An id, and the name of an `owner/name` id.                                              |
|----------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`is_identifier_shaped`](_autosummary/ir.tiers.html.md#ir.tiers.is_identifier_shaped)(word)      | Whether `word` looks like an identifier: <br/><br/>```<br/>``<br/>```<br/><br/>/ - \_ . |
| [`lookup_words`](_autosummary/ir.tiers.html.md#ir.tiers.lookup_words)(query)             | The words of `query` that may name a thing by its id.                                   |
| [`order_by_tiers`](_autosummary/ir.tiers.html.md#ir.tiers.order_by_tiers)(query, hits)     | `hits` in tier order; the last tier keeps the order it came in.                         |
| [`query_words`](_autosummary/ir.tiers.html.md#ir.tiers.query_words)(query, \*[, lower]) | The words of `query` without surrounding punctuation, lowercased by default.            |
| [`tier_of`](_autosummary/ir.tiers.html.md#ir.tiers.tier_of)(query, hits)            | The tier of each hit (anything with `ids`/`id` and `title`) for `query`.                |

### ir.tiers.MAX_LOOKUP_WORDS *= 2*

Longest query (in words) treated as a lookup of a known thing.

### ir.tiers.MIN_PREFIX_CHARS *= 4*

Shortest query word that can match as the start of an id or title word.

### ir.tiers.id_forms(id_)

An id, and the name of an `owner/name` id.

Deeper paths and URLs get no short form: every `.../docs/roadmap.md` or
`.../issues/12` would answer to the same word.

```pycon
>>> id_forms("i2mint/dol")
('i2mint/dol', 'dol')
>>> id_forms("a/docs/Notes.md")
('a/docs/notes.md',)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### ir.tiers.is_identifier_shaped(word)

Whether `word` looks like an identifier: `/ - _ . #` or a digit.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.tiers.lookup_words(query)

The words of `query` that may name a thing by its id.

```pycon
>>> lookup_words("py2mcp"), lookup_words("how to run the tests with py2mcp")
(['py2mcp'], ['py2mcp'])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.tiers.order_by_tiers(query, hits)

`hits` in tier order; the last tier keeps the order it came in.

Reads `state` and `time` (ISO 8601 text) from hits that have them.

```pycon
>>> from ir.find import FindHit
>>> hits = [FindHit(i, "packages", i) for i in ("lkj", "dolphin", "dol")]
>>> [h.id for h in order_by_tiers("dol", hits)]
['dol', 'lkj', 'dolphin']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.tiers.query_words(query, `*`, lower=True)

The words of `query` without surrounding punctuation, lowercased by default.

```pycon
>>> query_words("Where is `py2mcp`?"), query_words("`WidgetLib`?", lower=False)
(['where', 'is', 'py2mcp'], ['WidgetLib'])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.tiers.tier_of(query, hits)

The tier of each hit (anything with `ids`/`id` and `title`) for `query`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]


# _autosummary/ir.tools.html.md

# ir.tools

Agent-callable tool surface over `ir` — plain functions returning JSON-ready
dicts, deliberately MCP/HTTP-agnostic.

`ir` knows nothing about MCP, HTTP, or any agent host. This module is the SSOT
for “expose ir’s retrieval as a single agent-callable tool”: a wrapper
(`py2mcp`, `qh`, a hand-written agent tool) references e.g. `ir.tools:search`
and gets a clean JSON `dict` back. The corpus is a **parameter**, so one
function serves every corpus with no per-corpus code — and [`make_search()`](_autosummary/ir.tools.html.md#ir.tools.make_search)
returns a *corpus-bound* tool when a connector should expose exactly one corpus.

This pairs with `ir.discover` (which `ir` already calls “the single
agent-callable tool”); [`search()`](_autosummary/ir.tools.html.md#ir.tools.search) is just its JSON-returning, tool-shaped
front door.

### Functions

| [`search`](_autosummary/ir.tools.html.md#ir.tools.search)(query, \*, corpus[, k, mode, filter, ...])   | Search a named `ir` corpus and return a JSON-serializable result dict.   |
|------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`make_search`](_autosummary/ir.tools.html.md#ir.tools.make_search)(corpus, \*[, name, description, ...])   | Return a **corpus-bound** `search(query, k=...) -> dict` tool.           |

### ir.tools.make_search(corpus, `*`, name=None, description=None, k=8, mode='hybrid', filter=None, expose_filter=False, rerank=None, rerank_text='surface', audience=None)

Return a **corpus-bound** `search(query, k=...) -> dict` tool.

The returned function exposes only `query` (and `k`) — the corpus is fixed
— so a connector built over it surfaces exactly one corpus and nothing else.
Its `__name__` / `__doc__` are set so an MCP/agent host shows a clean tool
name and description. Use this when wiring a single-corpus connector; use
[`search()`](_autosummary/ir.tools.html.md#ir.tools.search) when the caller should choose the corpus.

`filter` is a metadata filter bound into the tool (e.g. one project of a
shared corpus). With `expose_filter=True` the tool also takes a per-call
`filter`, ANDed with the bound one.

`audience` is bound into the tool too, and is not one of its parameters: each call is
refused while the corpus is not open to it, in words that name the tool and not the corpus.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### ir.tools.search(query, `*`, corpus, k=8, mode='hybrid', filter=None, rerank=None, rerank_text='surface', audience=None)

Search a named `ir` corpus and return a JSON-serializable result dict.

Thin agent-callable wrapper over [`ir.discover()`](_autosummary/ir.html.md#ir.discover) — returns its
`.to_dict()` (committed results, scores, disclosures), fit to hand straight
back from an MCP tool or HTTP endpoint. The *corpus* is a parameter, so this
single function serves any corpus.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – the natural-language query.
  * **corpus** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – a registered corpus **name** (str), a list of names (federated
    search), or a built [`ir.Corpus`](_autosummary/ir.html.md#ir.Corpus).
  * **k** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – maximum number of results. Fewer come back when the others score much less
    than the best one. Where scores come from ranks (`"hybrid"` mode,
    and several corpora in any mode), that leaves about seven of each corpus
    however well the rest match.
  * **mode** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"dense"` | `"lexical"` | `"hybrid"`.
  * **filter** ([`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – optional `vd` Mongo-style metadata filter (hard pre-filter).
  * **rerank** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – optional second-stage reranker (e.g. `"cross-encoder"`); off by
    default. `rerank_text` picks the text it reads.
  * **audience** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – who will see the result, `"relay"` or `"public"`: a corpus not open
    to them is refused ([`ir.visibility`](_autosummary/ir.visibility.html.md#module-ir.visibility)). The caller of a tool can leave it
    out: to hold a connector to one audience, bind it with [`make_search()`](_autosummary/ir.tools.html.md#ir.tools.make_search).
* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)


# _autosummary/ir.visibility.html.md

# ir.visibility

Who may see a corpus, and which corpora an audience may search (issue #215).

Three audiences, each seeing less than the one before it:

- `owner`: the person whose machine this is, and tools that answer only to them;
- `relay`: an assistant that may pass on to other people what it finds;
- `public`: anyone.

A corpus is labelled with the widest audience it is for: `public` is open to all three,
`owner` to its owner alone. The label is set on the corpus (`ir visibility NAME relay`,
or `ir.registry.register(..., visibility=)`) or on a scope that names it (`visibility`
in `scopes.toml`). Where several apply the strictest holds. What nobody labelled is the owner’s, and so are a
corpus missing from the registry and a label that cannot be read.

A label speaks of what is in the index. A corpus that is then defined otherwise goes back
to its owner, and cannot be labelled until a full build of its registered definition
(`ir build NAME`) has ended, since until then the index holds what the old one read. The
same goes for an index made by an ir from before this check, and for one that Python code
built from a source of its own. One that only a scope labels is its owner’s meanwhile.
A corpus also closes, until its next full build that succeeds, when a build finds that its
source may no longer be read (a repository that has turned private), and when something in
it was stored without redaction (`build(..., redact=None)`).

Who is asking is for the caller to say, with `audience="relay"` or `"public"`:

- `find`, `related` and `link_graph`, which search what there is, leave out every
  corpus not open to that audience, before opening it;
- `search` and `discover`, which are told their corpora, refuse one that is not
  ([`NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen)), in the words they use for one that does not exist.

Only what was indexed is then read, not the files as they are now: one can hold more than
was indexed, or be a link to a file of another corpus. So `mode="grep"` is refused, and
`find` searches a scope that has it in its own default mode. The links are those between things
in open corpora, or to what is not a file (an issue, a package): whether another file is
there is not told.

What the exclude file names (`~/.config/ir/exclude`) is not shown to them either, even
when it was indexed before it was excluded.

Without `audience` nothing is left out, whatever the labels. A label is per corpus: it
does not tell the private items of a mixed corpus from the others. `ir info`, `ir ls`,
`ir audit` and the other commands that look after the corpora are for their owner and
read no label.

### Module Attributes

| [`AUDIENCES`](_autosummary/ir.visibility.html.md#ir.visibility.AUDIENCES)       | The audiences, from the one that sees most to the one that sees least.       |
|------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`DFLT_VISIBILITY`](_autosummary/ir.visibility.html.md#ir.visibility.DFLT_VISIBILITY) | What a corpus nobody labelled is.                                            |
| [`LIVE_MODES`](_autosummary/ir.visibility.html.md#ir.visibility.LIVE_MODES)      | Ranking modes that read the files as they are now, and not what was indexed. |

### Functions

| [`check_mode`](_autosummary/ir.visibility.html.md#ir.visibility.check_mode)(audience, mode)                      | `ValueError` when `mode` reads files and `audience` is someone else than the owner.                                                              |
|--------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------|
| [`is_for_others`](_autosummary/ir.visibility.html.md#ir.visibility.is_for_others)(audience)                         | Whether `audience` is someone else than the owner; `ValueError` if there is no such.                                                             |
| [`is_open_to`](_autosummary/ir.visibility.html.md#ir.visibility.is_open_to)(visibility, audience)                | Whether a corpus labelled `visibility` may be shown to `audience`.                                                                               |
| [`opened_to`](_autosummary/ir.visibility.html.md#ir.visibility.opened_to)(audience, corpora, \*[, mode])        | `corpora` as `audience` may search them, or [`NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen) if one is not open to it.                   |
| [`shown_to`](_autosummary/ir.visibility.html.md#ir.visibility.shown_to)(audience[, doc_filter, patterns])      | `doc_filter` (of [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)), and for others not what is excluded. |
| [`validate_audience`](_autosummary/ir.visibility.html.md#ir.visibility.validate_audience)(value, \*[, what])            | `value` if it is one of [`AUDIENCES`](_autosummary/ir.visibility.html.md#ir.visibility.AUDIENCES), else a `ValueError` naming them.                             |
| [`visibility_of`](_autosummary/ir.visibility.html.md#ir.visibility.visibility_of)(corpus, \*[, scopes, registered]) | The label of `corpus`: the strictest of its own and of the scopes naming it.                                                                     |
| [`withheld_from`](_autosummary/ir.visibility.html.md#ir.visibility.withheld_from)(audience, corpora, \*[, scopes])  | Those of `corpora` that `audience` may not see; none for the owner or `None`.                                                                    |

### Exceptions

| [`NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen)   | A corpus that was named is not open to the audience, or does not exist.   |
|------------------------------------------------------------|---------------------------------------------------------------------------|

### ir.visibility.AUDIENCES *= ('owner', 'relay', 'public')*

The audiences, from the one that sees most to the one that sees least.

### ir.visibility.DFLT_VISIBILITY *= 'owner'*

What a corpus nobody labelled is.

### ir.visibility.LIVE_MODES *= ('grep',)*

Ranking modes that read the files as they are now, and not what was indexed.

### *exception* ir.visibility.NotOpen

Bases: [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError)

A corpus that was named is not open to the audience, or does not exist.

### ir.visibility.check_mode(audience, mode)

`ValueError` when `mode` reads files and `audience` is someone else than the owner.

```pycon
>>> check_mode("owner", "grep"), check_mode("relay", "lexical")
(None, None)
```

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.visibility.is_for_others(audience)

Whether `audience` is someone else than the owner; `ValueError` if there is no such.

```pycon
>>> [is_for_others(audience) for audience in (None, *AUDIENCES)]
[False, False, True, True]
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.visibility.is_open_to(visibility, audience)

Whether a corpus labelled `visibility` may be shown to `audience`.

A label this version does not know is read as the owner’s.

```pycon
>>> [is_open_to("relay", audience) for audience in AUDIENCES]
[True, True, False]
>>> is_open_to("everybody?", "relay")
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.visibility.opened_to(audience, corpora, `*`, mode=None)

`corpora` as `audience` may search them, or [`NotOpen`](_autosummary/ir.visibility.html.md#ir.visibility.NotOpen) if one is not open to it.

`corpora` is a corpus or several, each by its name or opened. For someone else than
the owner an opened one is given back by its name, to be opened again: it goes by the
label of its name, and it may still hold what was read before that label was given. So
one that was never registered is its owner’s. `mode` is checked too
([`check_mode()`](_autosummary/ir.visibility.html.md#ir.visibility.check_mode)).

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.visibility.shown_to(audience, doc_filter=None, `*`, patterns=None)

`doc_filter` (of [`ir.retrieve.search()`](_autosummary/ir.retrieve.html.md#ir.retrieve.search)), and for others not what is excluded.

A file that was indexed and then named in the exclude file is in the index until the
next build. `patterns`: instead of those of the exclude file.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.visibility.validate_audience(value, `*`, what='audience')

`value` if it is one of [`AUDIENCES`](_autosummary/ir.visibility.html.md#ir.visibility.AUDIENCES), else a `ValueError` naming them.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.visibility.visibility_of(corpus, `*`, scopes=None, registered=None)

The label of `corpus`: the strictest of its own and of the scopes naming it.

`scopes` (default: the configured ones) and `registered` (default: the registry)
are what is read. Two names that are kept in one folder are one corpus here,
which needs a label under each.

```pycon
>>> from ir.scopes import Scope
>>> scopes = [Scope("s", ("demo_a", "demo_b", "demo_c"), visibility="public")]
>>> entries = {"demo_a": {"visibility": "relay"}, "demo_b": {}}
>>> [visibility_of(c, scopes=scopes, registered=entries) for c in scopes[0].corpora]
['relay', 'public', 'owner']
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.visibility.withheld_from(audience, corpora, `*`, scopes=())

Those of `corpora` that `audience` may not see; none for the owner or `None`.

`scopes` are read besides the configured ones, whose labels hold in any case.
`ValueError` when the labels cannot be read, in words that quote nothing: the reason
can name a scope or a path.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ir.word_index.html.md

# ir.word_index

A corpus’s word index, kept on disk: a lexical search that loads no other record.

Every process that searches a corpus by words reads all its records first and indexes them
in memory. That is nothing for a few hundred and minutes for a few hundred thousand. A
corpus told to keep its word index ([`ir.keep_word_index()`](_autosummary/ir.html.md#ir.keep_word_index), `ir word-index NAME`) has
it in a file of its own instead, SQLite’s FTS5 like [`ir.lexical_fts5`](_autosummary/ir.lexical_fts5.html.md#module-ir.lexical_fts5), and an
unrestricted `search(mode="lexical")` asks that file ([`ranked()`](_autosummary/ir.word_index.html.md#ir.word_index.ranked)).

One rule keeps it right: **only a build writes the file, and it is replaced whole**.
[`refresh()`](_autosummary/ir.word_index.html.md#ir.word_index.refresh) changes a copy and moves it into place, so a search never waits for a
lock, never sees half of a build and needs no right to write; a stopped build leaves the
file there was; and once the new one is in place, no words of a removed record are left on
disk. (The file of `lexical="fts5"` is another one: searches write that.)

The file is signed with the store’s write stamp. The next build reads only its own changes
when the signature is the one it began with, and compares every record when it is not.

### Module Attributes

| [`FUNCTION_WORDS`](_autosummary/ir.word_index.html.md#ir.word_index.FUNCTION_WORDS)   | English words that say how a question is put, not what it is about.   |
|-------------------------------------------------------------------|-----------------------------------------------------------------------|

### Functions

| [`answers`](_autosummary/ir.word_index.html.md#ir.word_index.answers)(index_dir)                               | Whether [`ranked()`](_autosummary/ir.word_index.html.md#ir.word_index.ranked) can answer from the index: there is one, and it can be read.   |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| [`drop`](_autosummary/ir.word_index.html.md#ir.word_index.drop)(index_dir, \*[, is_alone])                  | Delete the index file; it is derived from the records.                                                                           |
| [`index_path`](_autosummary/ir.word_index.html.md#ir.word_index.index_path)(index_dir)                            | The index file of a corpus stored in `index_dir`; `None` when there is none.                                                     |
| [`query_expression`](_autosummary/ir.word_index.html.md#ir.word_index.query_expression)(query)                          | The FTS5 `MATCH` text for *query*: any of its words, but for its function words.                                                 |
| [`ranked`](_autosummary/ir.word_index.html.md#ir.word_index.ranked)(index_dir, query, \*, fetch)              | The best `fetch` `(record id, score)` for *query*, best first.                                                                   |
| [`refresh`](_autosummary/ir.word_index.html.md#ir.word_index.refresh)(index_dir, \*, record_ids, text_of, ...) | Make the index agree with the store's records; `{added, changed, removed}`.                                                      |
| [`signature`](_autosummary/ir.word_index.html.md#ir.word_index.signature)(index_dir)                             | The write stamp the index is known to agree with, or `None`.                                                                     |
| [`size`](_autosummary/ir.word_index.html.md#ir.word_index.size)(index_dir)                                  | How many records the index holds (`None`: there is none, or it cannot be read).                                                  |

### ir.word_index.FUNCTION_WORDS *= frozenset({'a', 'an', 'and', 'are', 'as', 'at', 'be', 'been', 'but', 'by', 'can', 'could', 'did', 'do', 'does', 'for', 'from', 'had', 'has', 'have', 'how', 'i', 'if', 'in', 'into', 'is', 'it', 'its', 'me', 'my', 'of', 'on', 'or', 'our', 'so', 'than', 'that', 'the', 'their', 'them', 'then', 'there', 'these', 'they', 'this', 'to', 'us', 'was', 'we', 'were', 'what', 'when', 'where', 'which', 'who', 'why', 'will', 'with', 'would', 'you', 'your'})*

English words that say how a question is put, not what it is about. In a corpus of
thousands of records they still score, and a long question is then answered by the
records that share its grammar. Measured on 98 known-answer questions: MRR 0.53 to 0.55
and 0.81 to 0.83, with the same answers found.

### ir.word_index.answers(index_dir)

Whether [`ranked()`](_autosummary/ir.word_index.html.md#ir.word_index.ranked) can answer from the index: there is one, and it can be read.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.word_index.drop(index_dir, `*`, is_alone=False)

Delete the index file; it is derived from the records.

`is_alone`: no other process is writing one, so any draft was left by a killed one,
and goes too.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.index_path(index_dir)

The index file of a corpus stored in `index_dir`; `None` when there is none.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.query_expression(query)

The FTS5 `MATCH` text for *query*: any of its words, but for its function words.

```pycon
>>> query_expression("how do I feed my starter")
'"feed" OR "starter"'
>>> query_expression("to be or not to be")  # "not" is kept: it can be the point
'"not"'
>>> query_expression("who is it")  # nothing else to go by
'"who" OR "is" OR "it"'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.ranked(index_dir, query, `*`, fetch)

The best `fetch` `(record id, score)` for *query*, best first.

`None` when the index cannot answer (there is none, it is damaged, or another version
wrote it), and the records have to be searched themselves.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.refresh(index_dir, `*`, record_ids, text_of, write_stamp, changed=None, since=None, until=None, is_alone=False)

Make the index agree with the store’s records; `{added, changed, removed}`.

Writes the file if there is none. `changed` are the records a build removed or
rewrote between the write stamps `since` and `until`, when nothing else wrote: if
the index is signed with the first and the store still has the second, only those and
the ones it lacks are read. Without them every record is read and compared, and the file is
checked. A file that SQLite cannot read is written anew. `is_alone`: see [`drop()`](_autosummary/ir.word_index.html.md#ir.word_index.drop).

A record that cannot be read is left out. The index is then not signed, nor when a
record was written meanwhile, so that the next build compares it in full.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### ir.word_index.signature(index_dir)

The write stamp the index is known to agree with, or `None`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.word_index.size(index_dir)

How many records the index holds (`None`: there is none, or it cannot be read).

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# ai-agents.html.md

# For AI agents

`ir` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `ir-search`

Find specific documents, packages, skills, or past work with the `ir` retrieval engine — and have the results reviewed for real relevance before they come back. Use whenever the user wants to search/look-up over their own corpora: “find the docs/report about X”, “use ir (or ir discover) to find …”, “which of my packages does Y”, “search my reports/notes/sessions for Z”, “what do I have written about …”, “is there a doc on …”. Covers the `ir` CLI (build/search/discover), the corpus map, the mode/scoring gotchas, and when to delegate to the `ir-discover-agent` subagent for a reviewed, reformulated search vs. running a quick inline lookup, which route (grep, lexical, dense, hybrid) fits which query, and the synonym ledger (`ir synonyms`) that widens keyword search with the corpus’s own vocabulary. For past Claude Code sessions (“we did X”, “that old session”) use the `astern-recall` skill, which also searches the other machines and accounts.

```bash
gh skill install i2mint/ir ir-search --agent claude-code
```

Source: [`ir/data/skills/ir-search`](https://github.com/i2mint/ir/tree/HEAD/ir/data/skills/ir-search) (bundled with the pip package).

### `search-improve`

Run ir’s search-improvement loop and judge what its code cannot: turn the searches that missed (zero results, reformulation chains, `ir feedback`) into synonym-ledger entries, find cases, and proposals for the owner, measured with `ir eval find` before and after. Use when asked to “improve search”, “work through the search misses”, “why did search miss X”, “run ir improve”, “review the weekly search report”, “add a synonym for”, “the search keeps failing on”, or when `ir improve` lists unjudged misses. Covers reading `ir improve` output, deciding what a chain or a zero-result search was looking for, writing a ledger entry by hand when the automatic ones fail, and when a miss belongs to the owner (an index gap, a stale name) rather than to the ledger.

```bash
gh skill install i2mint/ir search-improve --agent claude-code
```

Source: [`ir/data/skills/search-improve`](https://github.com/i2mint/ir/tree/HEAD/ir/data/skills/search-improve) (bundled with the pip package).

### `ir-dev-workflow`

How to work ON the `ir` package (i2mint/ir): the module map, the hermetic test recipe, the CLI grammar golden, the lint and doc rules CI enforces, the ir-vs-raglab boundary every change must respect, and how a merge publishes. Use when contributing to, fixing, reviewing, or extending `ir` itself: “add a search option to ir”, “fix this ir test”, “where does fusion happen in ir”, “update the ir CLI”, “review this ir PR”, “does this belong in ir or raglab”. Not for USING ir to search corpora (that is the `ir-search` skill).

```bash
gh skill install i2mint/ir ir-dev-workflow --agent claude-code
```

Source: [`skills/ir-dev-workflow`](https://github.com/i2mint/ir/tree/HEAD/skills/ir-dev-workflow).

The bundled skills are also on disk after `pip install ir`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Subagents

Subagents are Markdown files with a frontmatter (`name`, `description`, `tools`) and a system prompt as the body. Copy one into your project’s `.claude/agents/` (or your agent host’s equivalent) to delegate the task it describes.

### `ir-discover-agent`

A reviewing search agent over `ir` corpora (reports, packages, skills, sessions, or any registered corpus). Use it whenever the user wants to FIND specific documents, packages, skills, or past work with `ir` / `ir discover` AND wants the results actually checked for relevance before they come back — i.e. “find the docs about X”, “which of my packages does Y”, “search my reports/notes/sessions for Z”, “use ir discover to find …”. It formulates several queries, retrieves candidates, READS and JUDGES each against the real intent, reformulates when results fall short, and returns only the genuinely relevant few (or an honest “nothing sufficiently relevant”). This is a lightweight, Claude-Code-native stand-in for the coded `raglab` search agent: `ir` itself is a deterministic retrieval substrate with no agent of its own — this subagent supplies the query intelligence, the relevance review, and the reformulate loop.

Source: [`.claude/agents/ir-discover-agent.md`](https://github.com/i2mint/ir/tree/HEAD/.claude/agents/ir-discover-agent.md); tools: `Bash, Read, Grep, Glob`.

## Instruction files

Files agents read before working in this repository.

- [`.claude/CLAUDE.md`](https://github.com/i2mint/ir/tree/HEAD/.claude/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://i2mint.github.io/ir/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`ir.md`](https://i2mint.github.io/ir/ir.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://i2mint.github.io/ir/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-28 10:13 UTC** from commit f4d9049 on branch master, for **ir 0.1.162** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | f4d9049a8d1b5e4e6596ca33711017edc6fc461e |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/ir             |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/ir                                                                     |
| Run          | 52272989624                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | f4d9049a8d1b5e4e6596ca33711017edc6fc461e (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #006e4b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.1.162, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/i2mint/ir && cd ir
git checkout f4d9049a8d1b5e4e6596ca33711017edc6fc461e
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


