"""One web page to look around the links between indexed things (issue #241).

:func:`page` returns the page as text, a pure function of the graph: whoever has a server
mounts it, whoever has none writes it to a file::

    from pathlib import Path
    from ir.links_page import page

    Path("links.html").write_text(page(focus="owner/repo#12"), encoding="utf-8")

The page fetches nothing: its data, its script and the library that draws it (Cytoscape.js,
MIT, in ``ir/data/links_page``) are all inside. It shows one item by its title, with what
links to it at the left and what it links to at the right, then each link with the file and
the line it was read from, if it was read from a file. A tap on a neighbour moves there,
and Back comes back.

Like ``ir neighbors``, it shows paths and titles of the machine's own files, so it is as
private as they are. ``ir neighbors NAME --page links.html`` writes one.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from importlib.resources import files

from .links import LinkGraph, link_graph, link_rank, notes_on, other_copies

#: How far from ``focus``, and how many items, its page goes.
DFLT_DEPTH = 2
DFLT_ITEMS = 500


def page(
    *,
    focus: str | None = None,
    graph: LinkGraph | None = None,
    depth: int = DFLT_DEPTH,
    limit: int = DFLT_ITEMS,
) -> str:
    """A self-contained HTML page of ``graph`` (default: :func:`~ir.links.link_graph`).

    With ``focus`` (an id, a path, a title or ``owner/repo#12``) it opens on that item and
    holds only what is at most ``depth`` links from it, the ``limit`` nearest; an item with
    more links than the page holds says how many are left out. Without, it holds the whole
    graph and opens on a search box. Raises ``LookupError`` when no item, or more than one,
    answers to ``focus``.

    >>> text = page(graph=LinkGraph({}, []))
    >>> text.startswith("<!doctype html>"), "https://cdn" in text
    (True, False)
    """
    graph = link_graph() if graph is None else graph
    title = "Links"
    if focus is not None:
        focus = graph.resolve(focus)
        title = graph[focus]["title"]
    parts = {
        "title": html.escape(title),
        "data": _as_script(page_data(graph, focus=focus, depth=depth, limit=limit)),
        "css": _asset("page.css"),
        "js": _asset("page.js"),
        "cytoscape": _asset("cytoscape.min.js"),
    }
    # in one pass, so that nothing in a part is taken for the place of another
    text = re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m[1]], _asset("page.html"))
    # a file name that is not text (a lone surrogate) must not keep the page from being saved
    return text.encode("utf-8", "replace").decode("utf-8")


def page_data(
    graph: LinkGraph,
    *,
    focus: str | None = None,
    depth: int = DFLT_DEPTH,
    limit: int = DFLT_ITEMS,
) -> dict:
    """What the page reads: ``{"focus", "nodes", "links", "files", "unread"}``, compact.

    A node is ``[id, title, kind, notes, number of links in the graph]``; a link is
    ``[source, target, type, how, file, line]``, its ends and file by position. ``unread``
    names the corpora that could not be opened.
    """
    degree = {id_: len(graph.links_at(id_)) for id_ in graph.nodes}
    if focus is None:
        copies = other_copies(graph.nodes)
        ids, links = [i for i in graph.nodes if i not in copies], graph.links
    else:
        around = graph.ego(focus, depth=depth, limit=limit)
        focus = around["focus"]
        ids = [node["id"] for node in around["nodes"]]
        held = set(ids)
        links = [x for x in graph.links if x.src in held and x.dst in held]
    at = {id_: i for i, id_ in enumerate(ids)}
    names: dict[str, int] = {}
    rows = []
    for link in sorted(links, key=link_rank):
        file = link.source_file
        place = None if file is None else names.setdefault(file, len(names))
        ends = (at[link.src], at[link.dst])
        rows.append([*ends, link.type, link.how, place, link.source_line])
    return {
        "focus": focus,
        "nodes": [_node_row(graph[id_], degree[id_]) for id_ in ids],
        "links": rows,
        "files": list(names),
        "unread": sorted(graph.unread),
    }


def _node_row(node: Mapping, degree: int) -> list:
    return [
        node["id"],
        node["title"],
        node["kind"],
        ", ".join(notes_on(node)),
        degree,
    ]


def _as_script(data: dict) -> str:
    """``data`` as JSON that no text in it can end, or open, an element of the page with."""
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _asset(name: str) -> str:
    return (files("ir") / "data" / "links_page" / name).read_text(encoding="utf-8")
