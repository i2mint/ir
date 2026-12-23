"""What is related to what a search finds: the search picks the start, the links go on (issue #241).

A search returns what matches the words. What it should have led to (the decision that
replaced this one, the issue two notes discuss, the package both build on) often shares no
word with the query, but it is linked. :func:`related` starts from the first hits of
:func:`ir.find.find` and ranks what the links of :mod:`ir.links` reach from there::

    from ir.related import related

    related("where do we keep uploads")["related"]

The ranking is a personalised PageRank (:func:`walk_scores`): the chance of standing on a
thing during a walk that follows links at random, in either direction, and often starts
over at a hit. Something close to several hits comes first; a thing with a hundred links
passes little on to each. (:mod:`ir.traverse` spends a budget on a walk through one
corpus and scores what it meets against the query; here only the links count.)

Nothing here changes what ``ir find`` returns. Without an ``audience`` the links go to every
built corpus, whatever its label (:mod:`ir.visibility`): the result is for the owner of the
machine.
"""

from __future__ import annotations

import math
import os
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import Any

import numpy as np

from .find import find as _find
from .links import (
    HOW,
    Link,
    LinkGraph,
    link_graph,
    link_rank,
    link_record,
    real_path,
    notes_on,
)
from .scopes import split_names

#: How many related things are given, and from how many hits the walk starts.
DFLT_K = 10
DFLT_SEEDS = 5

#: The chance, at each step, that the walk starts over at a hit. Half keeps it near them:
#: a thing three links away gets an eighth of the walks, before they are shared out.
DFLT_RESTART = 0.5
_LEAST_RESTART = 1e-4  # some 240,000 steps

#: How far from the exact scores the walk may stop, and the significant digits that order
#: two things: what differs by less is a tie, settled by name.
_TOLERANCE = 1e-10
_DIGITS = 9


#: :func:`ir.find.find`, logged as a step of this verb.
_search = partial(_find, verb="related")


def walk_scores(
    pairs: Iterable[tuple[str, str]],
    starts: Mapping[str, float],
    *,
    restart: float = DFLT_RESTART,
) -> dict[str, float]:
    """The personalised PageRank of every node reached from ``starts`` (``{node: weight}``).

    ``pairs`` are links, followed in both directions, each pair once however often it is
    given. The scores sum to 1. A smaller ``restart`` goes further and takes longer: some
    30 steps at 0.5, 24,000 at 0.001.

    >>> scores = walk_scores([("a", "b"), ("b", "c"), ("x", "y")], {"a": 1.0})
    >>> sorted(scores, key=scores.get, reverse=True)
    ['a', 'b', 'c']
    """
    if not _LEAST_RESTART <= restart <= 1:
        raise ValueError(f"restart is from {_LEAST_RESTART} to 1, not {restart}")
    if not starts:
        return {}
    if min(starts.values()) < 0 or not 0 < sum(starts.values()) < math.inf:
        raise ValueError("the weights of the starts are 0 or more, and not all 0")
    ends = sorted({tuple(sorted(pair)) for pair in pairs if pair[0] != pair[1]})
    names = sorted({*starts, *(name for pair in ends for name in pair)})
    number = {name: i for i, name in enumerate(names)}
    one, other = (np.array([number[p[i]] for p in ends], dtype=int) for i in (0, 1))
    source, target = np.concatenate([one, other]), np.concatenate([other, one])
    n_links = np.bincount(source, minlength=len(names))
    home = np.zeros(len(names))
    for name, weight in starts.items():
        home[number[name]] = weight
    home /= home.sum()
    scores = home
    # Each step leaves at most ``1 - restart`` of the error, which starts at 2 or less. The
    # count is what ends the walk for certain: rounding can keep ``error`` from falling.
    kept = 1 - restart
    n_steps = math.ceil(math.log(_TOLERANCE / 2) / math.log(kept)) if kept else 1
    for _ in range(n_steps):
        shared = scores[source] / n_links[source]
        moved = np.bincount(target, weights=shared, minlength=len(names))
        stuck = scores[n_links == 0].sum()  # a hit with no link: the walk starts over
        after = restart * home + kept * (moved + stuck * home)
        error = np.abs(after - scores).sum() * kept / restart
        scores = after
        if error <= _TOLERANCE:
            break
    return {name: float(scores[i]) for name, i in number.items() if scores[i] > 0}


def related(
    query: str,
    *,
    k: int = DFLT_K,
    seeds: int = DFLT_SEEDS,
    types: str | Iterable[str] | None = None,
    graph: LinkGraph | None = None,
    find: Callable[..., Any] = _search,
    rank: Callable[..., Mapping[str, float]] = walk_scores,
    audience: str | None = None,
) -> dict:
    """The ``k`` things most linked to the first ``seeds`` hits of ``query``, and how.

    Returns a nodes-and-links document, as :func:`ir.links.ego` does, with ``found`` (the
    ids of the hits the walk started from) and ``related`` (ids, best first). A related
    node has its ``score`` and its ``way``: the numbers, in ``links``, of the steps of one
    shortest way to it from a hit. So ``nodes`` can also hold what lies between.
    ``unlinked`` are the hits the graph does not know.

    One file indexed in two corpora is one thing here, under the id that was found, else
    the first by name; the records one corpus keeps in one file stay apart. A target
    nothing answers to is walked through and never given, and so is a package no corpus
    holds; a name several things answer to is not walked at all.

    ``types`` keeps only those link types. ``find(query, k=)`` is the search, so
    ``functools.partial(ir.find.find, scope="research", verb="related")`` narrows the
    start, and only the start: the links are followed into every corpus of ``graph``
    (default: every built one).
    ``audience`` (``"relay"``, ``"public"``) says who will see the result: it is given to
    ``find``, and only the links of the corpora open to them are followed. It cannot go with
    a ``graph`` of one's own, which may hold more: make that with
    ``link_graph(audience=...)``, and give ``find`` the audience. An audience given to
    ``find`` alone (``partial(find, audience=...)``) narrows the start and not the links:
    the result can then hold what is closed to them.
    ``rank(pairs, starts)`` gives the scores (``{id: score}``) from the list of links and
    ``{id: weight}`` of the hits; what it scores that no link leads to is left out, and
    counted in ``note``. For a walk that goes further,
    ``functools.partial(walk_scores, restart=0.2)``.
    """
    if audience is not None:
        if graph is not None:
            raise ValueError("give an audience or a graph, not both")
        graph = link_graph(
            audience=audience
        )  # first: an unknown audience searches nothing
        find = partial(find, audience=audience)
    result = find(query, k=seeds)
    graph = link_graph() if graph is None else graph
    starts, unlinked = _starts(result.hits, graph)
    one_id = _one_id_each(graph, first=starts)
    found: dict[str, float] = {}
    for id_, weight in starts.items():
        found[one_id[id_]] = found.get(one_id[id_], 0) + weight
    note = result.error or result.note
    links = [
        _between(link, one_id[link.src], one_id[link.dst])
        for link in graph.links
        if not any(graph.nodes[id_]["ambiguous"] for id_ in (link.src, link.dst))
    ]
    if types is not None:
        types, present = set(split_names(types)), {link.type for link in links}
        links = [link for link in links if link.type in types]
        if absent := sorted(types - present):
            absent = f"no link is of type {', '.join(absent)} (there are: {', '.join(sorted(present))})"
            note = " | ".join(filter(None, [note, absent]))
    scores = rank([(x.src, x.dst) for x in links], found) if found else {}
    around = _around(links)
    distance = _distances(around, found)
    ranked = sorted(
        (id_ for id_ in scores if distance.get(id_) and _can_be_read(graph.nodes[id_])),
        key=lambda id_: (-float(f"{scores[id_]:.{_DIGITS}g}"), id_),
    )
    if apart := len(scores.keys() - distance.keys()):
        apart = f"{apart} scored, but no link leads there from a hit: left out"
        note = " | ".join(filter(None, [note, apart]))
    chosen = ranked[: max(0, k)]
    ways = {id_: _way(id_, around, distance) for id_ in chosen}
    steps = list(dict.fromkeys(link for way in ways.values() for link in way))
    place = {link: n for n, link in enumerate(steps)}
    between = (id_ for link in steps for id_ in (link.src, link.dst))
    nodes = {
        id_: dict(graph.nodes[id_])
        for id_ in dict.fromkeys([*found, *chosen, *between])
    }
    for id_ in chosen:
        way = [place[link] for link in ways[id_]]
        nodes[id_].update(score=scores[id_], way=way)
    return {
        "query": query,
        "query_id": result.query_id,
        "outcome": result.outcome,
        "found": list(found),
        "related": chosen,
        "nodes": list(nodes.values()),
        "links": [link_record(link) for link in steps],
        "unlinked": unlinked,
        "omitted": len(ranked) - len(chosen),
        "unread": dict(graph.unread),
        "note": note,
    }


def _can_be_read(node: Mapping[str, Any]) -> bool:
    """Whether there is something to open: not a missing target, nor a mere package name."""
    is_name_only = node["kind"] == "package" and not node["indexed"]
    return not (node["dangling"] or is_name_only)


def _starts(
    hits: Sequence[Any], graph: LinkGraph
) -> tuple[dict[str, float], list[str]]:
    """``{node id: weight}`` of the hits (the first weighs most), and the ids no node has.

    One hit can be several nodes: a package and its repository, which share its weight.
    """
    starts: dict[str, float] = {}
    unlinked = []
    for place, hit in enumerate(hits, 1):
        # a hit that was not merged, or comes from a search of one's own, has no parts
        parts = getattr(hit, "parts", ()) or ((hit.source, hit.id),)
        ids = (f"{source}:{id_}" for source, id_ in parts)
        nodes = [id_ for id_ in ids if id_ in graph.nodes]
        for node in nodes:
            starts.setdefault(node, 1 / place / len(nodes))
        if not nodes:
            unlinked.append(hit.id)
    return starts, unlinked


def _one_id_each(graph: LinkGraph, *, first: Iterable[str]) -> dict[str, str]:
    """``{node id: the id its thing goes by}``: one of ``first`` if it has one, else the first by name.

    Two indexed nodes are one thing when they are one file in two corpora. When a corpus
    has several nodes on a file (its records, or its sections), which of them another
    corpus means is not known, and every node of that file stays itself. (Two corpora that
    each hold one record, and not the same one, of a file they share cannot be told apart.)
    """
    by_file: dict[str, list[str]] = defaultdict(list)
    for id_ in dict.fromkeys([*first, *sorted(graph.nodes)]):
        node = graph.nodes[id_]
        if node["indexed"] and not node["ambiguous"] and (file := _file_of(node)):
            by_file[file].append(id_)
    one_id = {id_: id_ for id_ in graph.nodes}
    for ids in by_file.values():
        if len({graph.nodes[id_]["corpus"] for id_ in ids}) == len(ids):
            one_id.update(dict.fromkeys(ids, ids[0]))
    return one_id


def _file_of(node: Mapping[str, Any]) -> str:
    """What a node is of: the issue it is, or its real file, ``""`` when its path does not say which (none, or a relative one).

    A package's is the README of its folder, even one that is a link: two packages can
    share a README and are still two.
    """
    if node.get("issue"):
        return f"github:{node['issue']}"
    path = node["path"] or ""
    path = real_path(path) if os.path.isabs(path) else ""
    is_package = path and node["kind"] == "package"
    return os.path.join(path, "README.md") if is_package else path


def _between(link: Link, src: str, dst: str) -> Link:
    """``link`` from ``src`` to ``dst``."""
    same = (src, dst) == (link.src, link.dst)
    return link if same else replace(link, src=src, dst=dst)


#: ``{id: the links of it, each with the id at its other end}``.
_Around = Mapping[str, Sequence[tuple[Link, str]]]


def _around(links: Iterable[Link]) -> _Around:
    around: dict[str, list[tuple[Link, str]]] = defaultdict(list)
    for link in links:
        around[link.src].append((link, link.dst))
        around[link.dst].append((link, link.src))
    return dict(around)


def _distances(around: _Around, starts: Iterable[str]) -> dict[str, int]:
    """``{id: the fewest links to it from a start}``, for what can be reached."""
    distance = dict.fromkeys(starts, 0)
    frontier = list(distance)
    while frontier:
        reached = []
        for here in frontier:
            for _, other in around.get(here, ()):
                if other not in distance:
                    distance[other] = distance[here] + 1
                    reached.append(other)
        frontier = reached
    return distance


def _way(goal: str, around: _Around, distance: Mapping[str, int]) -> list[Link]:
    """The links of one shortest way to ``goal`` from a start, the start's first.

    Of two last steps from equally near, the more telling (:func:`link_rank`).
    """
    here, way = goal, []
    while left := distance[here]:
        nearer = (step for step in around[here] if distance[step[1]] == left - 1)
        link, here = min(nearer, key=lambda step: link_rank(step[0]))
        way.append(link)
    return way[::-1]


def describe_related(document: Mapping[str, Any]) -> str:
    """A :func:`related` document as text: each related thing, and the links that lead to it."""
    nodes = {n["id"]: n for n in document["nodes"]}

    def step(link: Mapping[str, Any]) -> str:
        source, target = nodes[link["source"]], nodes[link["target"]]
        notes = [*notes_on(source), *notes_on(target)]
        notes += [link["how"]] if link["how"] != HOW[0] else []
        said = f"  ({', '.join(notes)})" if notes else ""
        where = f"  {link['source_file']}" if link["source_file"] else ""
        where += f":{link['source_line']}" if where and link["source_line"] else ""
        return f"{source['title']} {link['type']} -> {target['title']}{said}{where}"

    lines = ["found:", *(f"  {nodes[i]['title']}  ({i})" for i in document["found"])]
    if document["unlinked"]:
        lines.append(f"  not in the link graph: {', '.join(document['unlinked'])}")
    if not document["found"] and not document["unlinked"]:
        lines.append("  (nothing)")
    lines.append("related:")
    for n, id_ in enumerate(document["related"], 1):
        lines.append(f"{n:>3}. {nodes[id_]['title']}  ({id_})")
        lines += [f"       {step(document['links'][i])}" for i in nodes[id_]["way"]]
    if document["omitted"]:
        lines.append(f"  ... and {document['omitted']} more (raise -k)")
    elif not document["related"]:
        lines.append("  (no links lead anywhere from there)")
    for name, error in document["unread"].items():
        lines.append(f"  corpus {name} could not be read: {error}")
    if document["note"]:
        lines.append(f"note: {document['note']}")
    return "\n".join(lines)
