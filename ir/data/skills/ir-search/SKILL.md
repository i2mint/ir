---
name: ir-search
description: >-
  Find specific documents, packages, skills, or past work with the `ir`
  retrieval engine — and have the results reviewed for real relevance before
  they come back. Use whenever the user wants to search/look-up over their own
  corpora: "find the docs/report about X", "use ir (or ir discover) to find …",
  "which of my packages does Y", "search my reports/notes/sessions for Z", "what
  do I have written about …", "is there a doc on …". Covers the `ir` CLI
  (build/search/discover), the corpus map, the mode/scoring gotchas, and when to
  delegate to the `ir-discover-agent` subagent for a reviewed, reformulated
  search vs. running a quick inline lookup, which route (grep, lexical, dense,
  hybrid) fits which query, and the synonym ledger (`ir synonyms`) that widens
  keyword search with the corpus's own vocabulary. For past Claude Code sessions
  ("we did X", "that old session") use the `astern-recall` skill, which also
  searches the other machines and accounts.
metadata:
  audience: users
---

# ir-search — agentic lookup over your `ir` corpora

`ir` retrieves and commits; it does **not** rewrite queries or read results for
relevance. This skill adds that intelligence via Claude Code.

## Decide: inline lookup vs. the reviewing subagent

- **Quick, unambiguous lookup** (you basically know it's there, you want the id/
  path fast) → run the inline recipe below yourself.
- **"Find what I actually mean, and check it"** — the user wants candidates
  *filtered by real relevance*, the need is fuzzy, spans multiple corpora, or the
  first search may miss → **delegate to the `ir-discover-agent` subagent**
  (via the Agent tool, `subagent_type: "ir-discover-agent"`). It formulates
  several queries, reads and grades candidates, reformulates, and returns only
  the verified few — keeping all the candidate-reading out of your main context.
  This is the default for "help me find …" asks.

## The corpora

| Corpus | What's in it |
|---|---|
| `reports` | Project docs / research / design notes / ADRs — Markdown under every project's `docs/` and `misc/docs/` **and their subdirectories** (`research/`, `decisions/`, `adr/`, …), including private companion repos (`_name` at the projects root). |
| `packages` | The local Python package ecosystem — one card per package (name + description + README). |
| `skills` | Agent skills (`SKILL.md` capabilities). |
| `session_synopses`, `session_turns`, `subagent_turns` | Past Claude Code sessions, fed by `astern` from every account and machine it syncs. Prefer the `astern-recall` skill (`astern grep` / `astern recall`): it refreshes the sources first and adds a no-index regex route. |
| `sessions` | Legacy preset: this machine's `~/.claude` turn pairs only. |
| *(registered)* | Any custom `files` corpus the user registered. |

`ir ls` lists them with record counts; `ir info <corpus>` shows config, freshness,
and any calibrated abstention floors.

## Pick the route by the shape of the query

Research and measurements behind this: `misc/docs/ir_13` (keyword/regex vs embeddings) and `ir_05` (dense vs lexical vs hybrid).

| The query has… | First move | If it misses |
|---|---|---|
| a rare token: identifier, path, name, error string, issue number, quoted phrase | grep over the raw files (`rg`, or `astern grep` for sessions), else `--mode lexical` | separator/case variants, the synonym ledger, then hybrid |
| a name with known aliases (a renamed package, a nickname) | `ir synonyms <term>` → use its regex in grep, or `--expand` on `ir search` | LLM-proposed variants; add a ledger entry if one hits |
| stable topical vocabulary | `--mode lexical` or `rg -i` with 3–6 expanded terms | `--mode hybrid` |
| a paraphrase or concept ("when did we decide not to…") | `--mode hybrid` (or dense), several phrasings | grep for the artifacts the top hits name (files, issues) |
| "have I ever…" (needs recall) | grep with a broad alternation, then hybrid as a second net | union both |

**Expand every query** into 3–6 variants: synonyms, morphological variants (`deploy\w*`), separator and case variants (`acme[-_ ]?corp`), and the artifacts the answer would leave behind (file names, commands, issue numbers). General-English synonyms you produce yourself; the **synonym ledger** holds only what you can't know, the corpus's private vocabulary:

```bash
ir synonyms acmecorp                         # aliases + a ready grep regex
ir search reports "acmecorp invoice" -m lexical --expand   # the variants, fused, original first (-v 0.5 / --variant-weight 0.5 demotes the variants)
ir search reports "invoice" -m lexical --filter '{"project": "dol"}'   # hard metadata filter (JSON; $in/$ne/$and... ; same on discover)
ir synonyms-add "acmecorp, acme corp, ac" --note "client nickname" --miss-query "ac invoice" --found "<id>" --corpus reports   # the miss + what it found, so it can be re-tested
ir synonyms-replay reports                   # which entries still help (dry run; --apply demotes the ones that do not)
```

Add an entry only when all four hold: a query missed, a reformulation found the target, you read and verified it, and the bridging word is corpus-specific (you would not have produced it unprompted). `--oneway` for renames and acronyms (old name finds new content, not the reverse). The ledger lives in the user's config dir (`ir synonyms` prints its path); it is private, never commit it.

**Judge misses and stop**: a miss is no hit whose text mentions the thing, not "fewer than k". After three rounds with no new candidates, switch route instead of writing a fourth pattern, and report what you searched.

## Inline recipe

```bash
ir find "<intent>"                                 # no corpus to name: scoped, federated, logged
ir find "<intent>" --scope repos,packages --json   # a package and its repo come back as one result
ir neighbors "<id, path, title or owner/repo#12>"  # found one thing: what it links to, what links to it
ir neighbors "<the same>" --page links.html        # the same, as a web page for a person to look around
ir find "<words>" --audience relay                  # for someone other than the owner: only what is labelled for them; also on related, neighbors, search, discover (`ir ls` and `ir info` name every corpus: the owner's only)
ir related "<intent>"                              # what the hits' links lead to: what replaced it, what else touches it
ir ls                                              # what corpora exist + how big
ir search reports "<intent, in natural language>" --k 15 --mode dense
ir search reports "<exact terms / identifiers>"   --k 15 --mode lexical
ir discover reports "<best query>" --disclose      # commit to a few + load their bodies
ir search packages "<intent>" -k 15 --mode hybrid --rerank cross-encoder --rerank-text artifact
```

`--rerank cross-encoder` re-scores the fetched candidates with a cross-encoder
reading each artifact's full text (`--rerank-text artifact`). It needs the
`ir[rerank]` extra; without it `ir` warns and keeps the first-stage ranking.

Then **read** the top hits (`--disclose`, or `Read` the file at the hit's path)
and judge relevance yourself before reporting — a title/score is not relevance.

`ir find` prints a query id on its last line. When the person says the answer was
something else, record it: `ir feedback <query id> --wanted <id>` (or `--wrong <id>`,
`--found-elsewhere "<where>"`). `ir misses` lists what failed; `ir improve` turns
those misses into ledger entries, cases and proposals (the `search-improve` skill).

## Gotchas (these bit us; encode them)

- **Mode matters, and default hybrid can under-use lexical.** Natural-language
  needs usually rank best under `--mode dense`; identifier/exact-term needs under
  `--mode lexical`. In some installs `--mode hybrid` (RRF) mirrors dense and
  under-weights BM25 — so compare **dense vs lexical explicitly** rather than
  trusting hybrid alone. `--mode hybrid --fusion blend` is a good third net when
  precision/abstention matters.
- **Scores order *within* a mode, and don't compare across modes** (dense cosine
  ≈0.3–0.7, BM25 ≈10–40, RRF ≈0.01–0.05, blend ≈0.5–0.7). Decide relevance by
  reading, not by number.
- **Coverage / freshness.** `ir` only returns what was indexed; an index can lag.
  Run `ir coverage reports` to see, at a glance, how many reports on disk are
  actually indexed and which are missing (it lists on-disk-but-unindexed files);
  rebuild to fix: `ir build <corpus>`. If a search still comes up empty for
  something you believe exists, cross-check with `rg`. (The `reports` corpus
  indexes nested subdirs — if yours predates that, rebuild once.)
- **"INCOMPLETE: … NOT searched" in the first line of `ir find`** means a scope did not
  answer in time: say so, never "nothing exists". If it is a large corpus searched by
  words, `ir word-index <corpus>` (once) keeps its index on disk and fixes it.
- **"WEAK: …" in the first line of `ir find`** means that every match is under the
  calibrated floor of its corpus: treat it as "not found" unless reading one says
  otherwise. `(weak)` marks a single result. A corpus named under "no calibrated floor"
  was not judged, so a match there may be weak too.
- **Abstention is opt-in.** `ir discover … --min-score auto` abstains when nothing
  clears the corpus's calibrated floor (needs a prior `ir calibrate-min-score`).

## Keeping it fresh

`ir build <corpus>` is incremental (content-hash cached) — cheap to re-run to pick
up new/changed docs. `ir maintain --all` runs due background work idempotently
(cron/launchd friendly).

## Want the full coded agent?

This skill + `ir-discover-agent` are a lightweight "raglab-in-instructions". The
real thing — a coded Planner, LLM query formulator, and the evaluator→reformulate
control loop over `ir` corpora — is **[`raglab`](https://github.com/thorwhalen/raglab)**,
built on top of `ir`. Reach for it when you want the loop in code (a service, a
connector, batch runs) rather than driven turn-by-turn from Claude Code.
