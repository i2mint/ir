"""Should a preset ship its own search defaults? Phase 2 of ir#183, under calibrated floors.

For each corpus, today's default (hybrid, ``fusion="rrf"``) against the candidate:

- ``packages``: ``Package(embed_deps=True)`` with ``surface_weights={"deps": w}``;
- ``skills`` and ``reports``: ``fusion="blend"``.

Columns, all over the same top 10 of each query:

- ``J``: Youden's J of a ``min_score`` floor, as :func:`ir.eval.calibrate_min_score` fits
  it: fitted on a random half of the cases and scored on the other half, over
  ``N_SPLITS`` splits, the same for every arm;
- ``answered`` / ``silent``: the share of in-scope queries whose gold is in the top 10 and
  passes that floor, and of out-of-scope queries that get no answer;
- ``precision`` / ``gold kept``: what ``ir.discover`` commits to with its defaults and no
  floor (its own steps, on the hits already found), for in-scope queries.

A copy of the gold counts as the gold where ``ir.discover`` takes copies for one thing
(skills of one name).

Differences to the default come with a 95% paired bootstrap interval over the queries. The
floors are not fitted again for each resample, so those of ``answered`` and ``silent``
are somewhat too narrow.
Cases whose gold is not in the corpus are left out, and counted.

Aggregates only on stdout; the case files hold queries about private corpora.

Run: ``python misc/evals/preset_defaults.py <folder> [corpus ...]``, where the folder has
``<corpus>_cases.jsonl`` files (``{"query", "gold": [ids]}``, empty gold: out of scope).
``packages`` and ``skills`` are built in memory (``priv`` must be importable: it names the
packages and the skills); ``reports`` is the built corpus.
"""

from __future__ import annotations

import argparse
import math
import random
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import ir
from ir import eval as ev
from ir.index import open_corpus
from ir.select import DFLT_DEDUP_BY, _dedup_hits, select
from ir.store import CorpusStore

K = 10
N_SPLITS = 200
N_BOOTSTRAP = 2000
COLUMNS = (
    "recall@10",
    "nDCG@10",
    "hit@1",
    "answered",
    "silent",
    "precision",
    "gold kept",
)


def _built(source):
    return ir.build(source, store=CorpusStore.memory())


def arms_of(name):
    """``{arm: (corpus, search keywords)}``, the default first."""
    if name == "packages":
        plain = _built(ir.CorpusSource.from_packages(strategy=ir.Package()))
        deps = _built(
            ir.CorpusSource.from_packages(strategy=ir.Package(embed_deps=True))
        )
        weighted = {
            f"deps, w={w}": (deps, {"fusion": "rrf", "surface_weights": {"deps": w}})
            for w in (1.5, 2.0)
        }
        return {"rrf (default)": (plain, {"fusion": "rrf"}), **weighted}
    if name == "skills":
        corpus = _built(ir.CorpusSource.from_skills())
    else:
        corpus = open_corpus(name)
    return {
        "rrf (default)": (corpus, {"fusion": "rrf"}),
        "blend": (corpus, {"fusion": "blend"}),
    }


def _floor(cases, tops, found):
    """The floor ``calibrate_min_score`` would pick from these cases' top scores."""
    # its own steps, so that each case is searched once and not twice
    pos = [t for c, t, f in zip(cases, tops, found, strict=True) if c.gold and f]
    neg = [t for c, t in zip(cases, tops, strict=True) if c.gold_is_none]
    grid = [ev._score_floor(f, pos, neg) for f in ev._candidate_floors(pos + neg)]
    return ev._pick_floor(grid, ev.DFLT_CALIB_SENSITIVITY_WEIGHT)["min_score"]


def score(corpus, cases, kw):
    """``({column: {case index: value}}, held-out J)`` of one arm."""
    hits = [ir.search(corpus, c.query, k=K, mode="hybrid", **kw) for c in cases]
    tops = [h[0].score if h else -math.inf for h in hits]
    ranks = [
        next((r for r, h in enumerate(hh, 1) if h.artifact_id in c.gold), None)
        for c, hh in zip(cases, hits, strict=True)
    ]
    share = _passing(cases, tops, ranks)
    rows = {c: {} for c in COLUMNS}
    for i, (case, rank) in enumerate(zip(cases, ranks, strict=True)):
        if case.gold_is_none:
            rows["silent"][i] = 1 - share[i]
            continue
        kept = [
            h.artifact_id for h in select(_dedup_hits(hits[i], "auto", corpus)).selected
        ]
        n_right = len(set(kept) & set(case.gold))
        rows["recall@10"][i] = float(rank is not None)
        rows["nDCG@10"][i] = 1 / math.log2(rank + 1) if rank else 0.0
        rows["hit@1"][i] = float(rank == 1)
        rows["answered"][i] = share[i] if rank else 0.0
        rows["precision"][i] = n_right / len(kept) if kept else 0.0
        rows["gold kept"][i] = float(n_right > 0)
    sensitivity = _mean(share[i] for i, rank in enumerate(ranks) if rank)
    return rows, sensitivity + _mean(rows["silent"].values()) - 1


def _passing(cases, tops, ranks):
    """Per case, the share of the splits in which its top score passes the floor."""
    rng = random.Random(0)  # the same splits for every arm
    kinds = [
        [i for i, c in enumerate(cases) if c.gold_is_none == k] for k in (False, True)
    ]
    n_passes = [0] * len(cases)
    for _ in range(N_SPLITS):
        halves = [], []
        for of_kind in kinds:
            shuffled = rng.sample(of_kind, len(of_kind))
            halves[0].extend(shuffled[::2])
            halves[1].extend(shuffled[1::2])
        for fitted_on, scored in (halves, halves[::-1]):
            floor = _floor(*([x[i] for i in fitted_on] for x in (cases, tops, ranks)))
            for i in scored:
                n_passes[i] += tops[i] >= floor
    return [n / N_SPLITS for n in n_passes]


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else math.nan


def interval(a, b, *, rng):
    """The 95% bootstrap interval of the mean paired difference ``b - a``."""
    d = [b[i] - a[i] for i in a]
    means = sorted(_mean(rng.choices(d, k=len(d))) for _ in range(N_BOOTSTRAP))
    return means[int(0.025 * N_BOOTSTRAP)], means[int(0.975 * N_BOOTSTRAP) - 1]


def _with_copies(corpus, cases):
    """The cases, their gold extended to its copies: same value of the de-dup key."""
    key = DFLT_DEDUP_BY.get(corpus.name)
    if not key:
        return cases
    values = {
        m["artifact_id"]: m["metadata"].get(key) for m in corpus.store.matrix()[2]
    }
    copies = defaultdict(set)
    for artifact_id, value in values.items():
        # as in ``ir.discover``, what has no key is a copy of nothing
        copies[artifact_id if value is None else value].add(artifact_id)
    return [
        replace(
            c,
            gold=type(c.gold)(
                set().union(
                    *(copies[g if values[g] is None else values[g]] for g in c.gold)
                )
            ),
        )
        for c in cases
    ]


def report(name, cases):
    arms = arms_of(name)
    absent = set().union(*(ev.validate_cases(c, cases) for c, _ in arms.values()))
    cases = [c for i, c in enumerate(cases) if i not in absent]
    n_none = sum(c.gold_is_none for c in cases)
    if n_none == len(cases):
        raise SystemExit(f"{name}: no case has its gold in the corpus ({len(absent)})")
    cases = _with_copies(next(iter(arms.values()))[0], cases)
    n_things = len(ev.corpus_artifact_ids(next(iter(arms.values()))[0]))
    out = [
        f"### {name} ({n_things} artifacts; {len(cases) - n_none} queries in scope, "
        f"{n_none} out of scope; {len(absent)} left out, their gold is not indexed)",
        "",
        "| arm | J | " + " | ".join(COLUMNS) + " |",
        "|---" * (len(COLUMNS) + 2) + "|",
    ]
    base = None
    for arm, (corpus, kw) in arms.items():
        started = time.time()
        rows, j = score(corpus, cases, kw)
        cells = []
        for column in COLUMNS:
            cell = f"{_mean(rows[column].values()):.3f}"
            if base:
                low, high = interval(
                    base[column], rows[column], rng=random.Random(column)
                )
                cell += f" [{low:+.3f}, {high:+.3f}]"
            cells.append(cell)
        out.append(f"| {arm} | {j:.3f} | " + " | ".join(cells) + " |")
        print(f"  {name}, {arm}: {time.time() - started:.0f} s", flush=True)
        base = base or rows
    return "\n".join([*out, ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("corpora", nargs="*", default=["packages", "skills", "reports"])
    args = parser.parse_args()
    for name in args.corpora:
        cases = ev.load_cases(args.folder / f"{name}_cases.jsonl")
        print(report(name, cases), flush=True)


if __name__ == "__main__":
    main()
