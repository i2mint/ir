"""Should a preset ship its own search defaults? Phase 2 of ir#183, under calibrated floors.

For each corpus, today's default (hybrid, ``fusion="rrf"``) against the candidate:

- ``packages``: ``Package(embed_deps=True)`` with ``surface_weights={"deps": w}``;
- ``skills`` and ``reports``: ``fusion="blend"``.

Each arm gets its own floor (:func:`ir.eval.calibrate_min_score`), fitted on one half of
the cases and scored on the other, then the halves swap: ``answered`` is the share of
in-scope queries whose gold is in the top 10 and passes the floor, ``silent`` the share of
out-of-scope queries that get no answer. Differences to the default come with a 95%
paired bootstrap interval; one that holds 0 supports no change.

Aggregates only on stdout; the case files hold queries about private corpora.

Run: ``python misc/evals/preset_defaults.py <folder> [corpus ...]``, where the folder has
``<corpus>_cases.jsonl`` files (``{"query", "gold": [ids]}``, empty gold: out of scope).
``packages`` and ``skills`` are built in memory; ``reports`` is the built corpus.
"""

from __future__ import annotations

import argparse
import math
import random
import time
from pathlib import Path

import ir
from ir import eval as ev
from ir.index import open_corpus
from ir.store import CorpusStore

K = 10
N_BOOTSTRAP = 2000
COLUMNS = ("recall@10", "nDCG@10", "hit@1", "answered", "silent")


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
            f"deps, w={w}": (deps, {"surface_weights": {"deps": w}}) for w in (1.5, 2.0)
        }
        return {"rrf (default)": (plain, {}), **weighted}
    if name == "skills":
        corpus = _built(ir.CorpusSource.from_skills())
    else:
        corpus = open_corpus(name)
    return {
        "rrf (default)": (corpus, {"fusion": "rrf"}),
        "blend": (corpus, {"fusion": "blend"}),
    }


def score(corpus, cases, kw):
    """One row of per-case values: ``{column: {case index: value}}`` and the mean J."""
    hits = [ir.search(corpus, c.query, k=K * 3, mode="hybrid", **kw) for c in cases]
    rows = {c: {} for c in COLUMNS}
    js = []
    for fold in (0, 1):
        fitted = ev.calibrate_min_score(
            corpus, cases[1 - fold :: 2], mode="hybrid", k=K, **kw
        )
        js.append(fitted.youden_j)
        for i in range(fold, len(cases), 2):
            case, found = cases[i], hits[i]
            top = found[0].score if found else -math.inf
            passes = fitted.min_score is None or top >= fitted.min_score
            if case.gold_is_none:
                rows["silent"][i] = float(not passes)
                continue
            ranking = list(dict.fromkeys(h.artifact_id for h in found))[:K]
            rank = next((r for r, a in enumerate(ranking, 1) if a in case.gold), None)
            rows["recall@10"][i] = float(rank is not None)
            rows["nDCG@10"][i] = 1 / math.log2(rank + 1) if rank else 0.0
            rows["hit@1"][i] = float(rank == 1)
            rows["answered"][i] = float(rank is not None and passes)
    return rows, sum(js) / len(js)


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else math.nan


def interval(a, b, *, rng):
    """The 95% bootstrap interval of the mean paired difference ``b - a``."""
    d = [b[i] - a[i] for i in a]
    means = sorted(_mean(rng.choices(d, k=len(d))) for _ in range(N_BOOTSTRAP))
    return means[int(0.025 * N_BOOTSTRAP)], means[int(0.975 * N_BOOTSTRAP) - 1]


def report(name, cases):
    n_none = sum(c.gold_is_none for c in cases)
    out = [
        f"### {name} ({len(cases) - n_none} in scope, {n_none} out of scope)",
        "",
        "| arm | Youden's J | " + " | ".join(COLUMNS) + " |",
        "|---" * (len(COLUMNS) + 2) + "|",
    ]
    base = None
    for arm, (corpus, kw) in arms_of(name).items():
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
        # in and out of scope alternate, so that each half holds both
        cases = sorted(
            ev.load_cases(args.folder / f"{name}_cases.jsonl"),
            key=lambda c: c.gold_is_none,
        )
        print(report(name, cases), flush=True)


if __name__ == "__main__":
    main()
