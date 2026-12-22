# ir.links_page

One web page to look around the links between indexed things (issue #241).

[`page()`](#ir.links_page.page) returns the page as text, a pure function of the graph: whoever has a server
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

| [`DFLT_DEPTH`](#ir.links_page.DFLT_DEPTH)   | How far from `focus`, and how many items, its page goes.   |
|---------------------------------------------------------------|------------------------------------------------------------|

### Functions

| [`page`](#ir.links_page.page)(\*[, focus, graph, depth, limit])      | A self-contained HTML page of `graph` (default: [`link_graph()`](ir.links.html.md#ir.links.link_graph)).   |
|----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`page_data`](#ir.links_page.page_data)(graph, \*[, focus, depth, limit]) | What the page reads: `{"focus", "nodes", "links", "files", "unread"}`, compact.                                                       |

### ir.links_page.DFLT_DEPTH *= 2*

How far from `focus`, and how many items, its page goes.

### ir.links_page.page(`*`, focus=None, graph=None, depth=2, limit=500)

A self-contained HTML page of `graph` (default: [`link_graph()`](ir.links.html.md#ir.links.link_graph)).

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
