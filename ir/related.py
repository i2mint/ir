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
passes little on to each.

Nothing here changes what ``ir find`` returns.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from .find import find as _find
from .links import HOW, MENTIONS, Link, LinkGraph, link_graph, link_record
from .scopes import split_names

#: How many related things are given, and from how many hits the walk starts.
DFLT_K = 10
DFLT_SEEDS = 5

#: The chance, at each step, that the walk starts over at a hit. Half keeps it near them:
#: a thing three links away gets an eighth of the walks, before they are shared out.
DFLT_RESTART = 0.5

#: The walk is over when a step moves less than this much of it.
_TOLERANCE = 1e-9
_MAX_STEPS = 200


def walk_scores(
    pairs: Iterable[tuple[str, str]],
    starts: Mapping[str, float],
    *,
    restart: float = DFLT_RESTART,
) -> dict[str, float]:
    """The personalised PageRank of every node reached from ``starts`` (``{node: weight}``).

    ``pairs`` are links, followed in both directions, each pair once however often it is
    given. The scores sum to 1.

    >>> scores = walk_scores([("a", "b"), ("b", "c"), ("x", "y")], {"a": 1.0})
    >>> sorted(scores, key=scores.get, reverse=True)
    ['a', 'b', 'c']
    """
    if not 0 < restart <= 1:
        raise ValueError(f"restart is a chance above 0 and up to 1, not {restart}")
    if not starts:
        return {}
    ends = {tuple(sorted(pair)) for pair in pairs if pair[0] != pair[1]}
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
    for _ in range(_MAX_STEPS):
        shared = scores[source] / n_links[source]
        moved = np.bincount(target, weights=shared, minlength=len(names))
        stuck = scores[n_links == 0].sum()  # a hit with no link: the walk starts over
        after = restart * home + (1 - restart) * (moved + stuck * home)
        change = np.abs(after - scores).sum()
        scores = after
        if change < _TOLERANCE:
            break
    return {name: float(scores[i]) for name, i in number.items() if scores[i] > 0}


def related(
    query: str,
    *,
    k: int = DFLT_K,
    seeds: int = DFLT_SEEDS,
    types: str | Iterable[str] | None = None,
    restart: float = DFLT_RESTART,
    graph: LinkGraph | None = None,
    find: Callable[..., Any] = _find,
) -> dict:
    """The ``k`` things most linked to the first ``seeds`` hits of ``query``, and how.

    Returns a nodes-and-links document, as :func:`ir.links.ego` does, with ``found`` (the
    ids of the hits the walk started from) and ``related`` (ids, best first). ``links``
    holds for each related thing a shortest way to it from a hit, so ``nodes`` can also
    hold what lies between. A related node has its ``score``. ``unlinked`` are the hits
    the graph does not know.

    ``types`` keeps only those link types. ``find(query, k=)`` is the search, so
    ``functools.partial(ir.find.find, scope="research")`` narrows the start; ``graph``
    defaults to the links of every built corpus. A name nothing answers to is walked
    through but never given; one that several things answer to is neither.
    """
    result = find(query, k=seeds)
    graph = link_graph() if graph is None else graph
    kept_types = set(split_names(types)) if types is not None else None
    links = [
        link
        for link in graph.links
        if (not kept_types or link.type in kept_types)
        and not any(graph.nodes[id_]["ambiguous"] for id_ in (link.src, link.dst))
    ]
    starts, unlinked = _starts(result.hits, graph)
    scores = walk_scores(((x.src, x.dst) for x in links), starts, restart=restart)
    ranked = sorted(
        (i for i in scores if i not in starts and not graph.nodes[i]["dangling"]),
        key=lambda id_: (-scores[id_], id_),
    )
    chosen = ranked[: max(0, k)]
    ways = _ways(links, starts, chosen)
    steps = list(dict.fromkeys(link for way in ways.values() for link in way))
    between = [id_ for link in steps for id_ in (link.src, link.dst)]
    nodes = dict.fromkeys([*starts, *chosen, *between])
    return {
        "query": query,
        "query_id": result.query_id,
        "outcome": result.outcome,
        "found": list(starts),
        "related": chosen,
        "nodes": [
            {**graph.nodes[id_], **({"score": scores[id_]} if id_ in chosen else {})}
            for id_ in nodes
        ],
        "links": [link_record(link) for link in steps],
        "unlinked": unlinked,
        "omitted": len(ranked) - len(chosen),
        "unread": dict(graph.unread),
        "note": result.error or result.note,
    }


def _starts(
    hits: Sequence[Any], graph: LinkGraph
) -> tuple[dict[str, float], list[str]]:
    """``{node id: weight}`` of the hits (the first weighs most), and the ids no node has.

    One hit can be several nodes: a package and its repository, which share its weight.
    """
    starts: dict[str, float] = {}
    unlinked = []
    for rank, hit in enumerate(hits, 1):
        sources, ids = hit.sources or (hit.source,), hit.ids or (hit.id,)
        nodes = [n for s in sources for i in ids if (n := f"{s}:{i}") in graph.nodes]
        for node in nodes:
            starts.setdefault(node, 1 / rank / len(nodes))
        if not nodes:
            unlinked.append(hit.id)
    return starts, unlinked


def _ways(
    links: Iterable[Link], starts: Iterable[str], goals: Iterable[str]
) -> dict[str, list[Link]]:
    """``{goal: the links of one shortest way to it from a start}``.

    Of two ways as short, the one by typed links rather than ``mentions``.
    """

    def rank(link: Link) -> tuple:
        how = HOW.index(link.how) if link.how in HOW else len(HOW)
        return (link.type == MENTIONS, how)

    around: dict[str, list[Link]] = {}
    for link in sorted(links, key=rank):
        around.setdefault(link.src, []).append(link)
        around.setdefault(link.dst, []).append(link)
    came_by: dict[str, tuple[str, Link] | None] = dict.fromkeys(starts)
    frontier = list(came_by)
    while frontier:
        reached = []
        for id_ in frontier:
            for link in around.get(id_, ()):
                other = link.dst if link.src == id_ else link.src
                if other not in came_by:
                    came_by[other] = (id_, link)
                    reached.append(other)
        frontier = reached
    ways = {}
    for goal in goals:
        here, way = goal, []
        while step := came_by[here]:
            here, link = step
            way.append(link)
        ways[goal] = way[::-1]
    return ways


def describe_related(document: Mapping[str, Any]) -> str:
    """A :func:`related` document as text: each related thing, and the links that lead to it."""
    title = {n["id"]: n["title"] for n in document["nodes"]}
    lines = ["found:", *(f"  {title[i]}  ({i})" for i in document["found"])]
    if document["unlinked"]:
        lines.append(f"  not in the link graph: {', '.join(document['unlinked'])}")
    if not document["found"] and not document["unlinked"]:
        lines.append("  (nothing)")
    lines.append("related:")
    links = [
        Link(x["source"], x["target"], x["type"], x["source_file"], x["source_line"])
        for x in document["links"]
    ]
    ways = _ways(links, document["found"], document["related"])
    for n, (id_, way) in enumerate(ways.items(), 1):
        lines.append(f"{n:>3}. {title[id_]}  ({id_})")
        for link in way:
            where = f"  {link.source_file}" if link.source_file else ""
            where += f":{link.source_line}" if where and link.source_line else ""
            lines.append(
                f"       {title[link.src]} {link.type} -> {title[link.dst]}{where}"
            )
    if not ways:
        lines.append("  (no links lead anywhere from there)")
    if document["omitted"]:
        lines.append(f"  ... and {document['omitted']} more (raise -k)")
    for name, error in document["unread"].items():
        lines.append(f"  corpus {name} could not be read: {error}")
    if document["note"]:
        lines.append(f"note: {document['note']}")
    return "\n".join(lines)
