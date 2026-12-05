---
name: search-improve
description: >-
  Run ir's search-improvement loop and judge what its code cannot: turn the searches
  that missed (zero results, reformulation chains, `ir feedback`) into synonym-ledger
  entries, find cases, and proposals for the owner, measured with `ir eval find`
  before and after. Use when asked to "improve search", "work through the search
  misses", "why did search miss X", "run ir improve", "review the weekly search
  report", "add a synonym for", "the search keeps failing on", or when `ir improve`
  lists unjudged misses. Covers reading `ir improve` output, deciding what a chain or
  a zero-result search was looking for, writing a ledger entry by hand when the
  automatic ones fail, and when a miss belongs to the owner (an index gap, a stale
  name) rather than to the ledger.
metadata:
  audience: users
---

# search-improve: fix the searches that missed

`ir find` logs every search; `ir feedback` records "that wasn't it, I wanted X";
`ir misses` lists what failed. `ir improve` is the deterministic half of the loop;
you are the half that judges.

## 1. Run the loop (dry run first)

```bash
ir improve --since 7d          # replays each miss, classifies it, says what it would write
ir improve --since 7d --apply  # writes ledger entries, cases, proposals, one metrics row
ir improve --json              # the same, for reading verdicts and trials in detail
```

Each miss gets one class:

| class | meaning | what the code did | what you do |
|---|---|---|---|
| `fixed` | the wanted item now ranks first | added the case (a recurrence guard) | nothing |
| `ranked_low` | indexed, ranks lower | tried a ledger entry mapping the query to itself plus the item's name; kept it if it raised the item and no case of `ir eval find local` ranked worse | if none was kept, write one by hand (section 3) |
| `stale_alias` | no item by that name; a close name is indexed | wrote a proposal for the owner | confirm the rename; if certain, add `old name -> new name` to the ledger |
| `index_gap` | no corpus holds it | wrote a proposal for the owner | say which scope or corpus should hold it (file an issue on ir if ir's own coverage is the gap) |
| `unjudged` | nobody said what was wanted | replayed it | judge it (section 2) |

`--apply` is safe to run unattended: every write is one line in a JSON-lines file
(`~/.config/ir/synonyms.jsonl`, `<data dir>/find_cases.jsonl`,
`<data dir>/improve_metrics.jsonl`), and a ledger entry is kept only after the
measured check. These files hold people's queries (a ledger entry's provenance names the query that missed): they are created private, and must never be committed (keep `~/.config/ir` out of a dotfiles repository). A scheduled run does exactly this; you are needed for
the rows it could not judge.

## 2. Judge an unjudged miss

A zero-result search or a reformulation chain has no wanted id. Decide it:

1. Read the query (and for a chain, every query in it: the last one with hits is
   usually where the person ended up; `ir improve` shows it as `likely answer`).
2. Run `ir find "<query>"` and read the top hits (open the file or link). Is the
   answer there? Is the likely answer actually right?
3. If you can name the wanted item with confidence, record it and rerun the loop:

   ```bash
   ir feedback <query id> --wanted <id as ir find prints it>
   ir improve --apply
   ```

   If you cannot, leave it: a guess written as feedback becomes a wrong case.

## 3. Write a ledger entry by hand

When no automatic entry was kept, look at the `trials` in `ir improve --json`:
each says which terms were tried and why they were refused ("the miss did not rank
higher", "the cases dropped"). The loop writes whole-query entries only; a word entry (`improve(max_word_trials=3)`, or by hand) widens every query holding that word, so check it against more than the cases. A good entry maps **the corpus's private vocabulary**
(a project nickname, a renamed package, in-house jargon) to the word the item uses.
General-language synonyms are the searcher's job, not the ledger's.

```bash
ir synonyms-add "acmecorp, acme corp" --oneway --note "client nickname" \
  --miss-query "<the query>" --found <wanted id> --corpus <its corpus>
ir eval find local          # must not drop: compare MRR and recall@k with the last metrics row
ir synonyms-replay <corpus> # helps / no_effect / hurts per entry; --apply demotes the losers
```

## 4. The owner's part

Index gaps and stale aliases are written to `<data dir>/improve_proposals.jsonl`;
on the machine that holds the owner's equerry desk, `ir improve --apply --desk`
submits them there instead. Do not fix another repository, a memory
note or a registry yourself from this loop: name the file and the line in the
proposal and let the owner decide. A recurring miss merges into its open desk item
instead of adding another.

## 5. Read the trend

`<data dir>/improve_metrics.jsonl` has one row per run: cases scored, MRR and
recall@k before and after, zero-result rate, entries, cases, proposals, and which
cases regressed since the last run (a regressed case is reopened as a miss, so a
lost fix is not lost silently). Report the week's line, not the whole file.
