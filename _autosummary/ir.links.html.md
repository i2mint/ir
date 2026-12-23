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

- a [`LinkExtractor`](#ir.links.LinkExtractor) turns one [`LinkDocument`](#ir.links.LinkDocument) into [`Link`](#ir.links.Link) records that
  keep the file and the line they were read from;
- [`link_graph()`](#ir.links.link_graph) runs the extractors over the built corpora and matches what they name
  with what is indexed. A target nothing answers to stays in the graph, marked
  `dangling`, and so does a name several things answer to, marked `ambiguous`: a
  broken link is worth seeing;
- [`ego()`](#ir.links.ego) cuts out one node with its neighbours, as a nodes-and-links document any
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

| [`HOW`](#ir.links.HOW)           | Values of `Link.how`, most to least certain.                                                               |
|----------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| [`DFLT_LIMIT`](#ir.links.DFLT_LIMIT)    | Neighbours an [`ego()`](#ir.links.ego) document holds unless told otherwise. |
| [`LinkExtractor`](#ir.links.LinkExtractor) | `(document) -> links`.                                                                                     |

### Functions

| [`decision_links`](#ir.links.decision_links)(doc)                              | `Supersedes` / `Amends` lines, in either direction, with whatever they name.                                                                                          |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`describe`](#ir.links.describe)(around)                                 | An [`ego()`](#ir.links.ego) document as text: one line per link, with where it was read.                                                |
| [`documents`](#ir.links.documents)(corpora, \*[, exclude, read_files])    | `(document, node)` for each artifact of `corpora` (`{name: corpus}`).                                                                                                 |
| [`ego`](#ir.links.ego)(node_id, \*[, depth, types, limit, graph])   | [`LinkGraph.ego()`](#ir.links.LinkGraph.ego) in `graph` (default: [`link_graph()`](#ir.links.link_graph) of every corpus). |
| [`exclusion`](#ir.links.exclusion)(patterns)                              | `(path) -> whether it is under one of the exclude ``patterns`.                                                                                                        |
| [`field_links`](#ir.links.field_links)(doc)                                 | What the index records as a field: a package's `deps`, a skill's `parent`.                                                                                            |
| [`github_links`](#ir.links.github_links)(doc)                                | Issues, pull requests and discussions: their URL, `owner/repo#12`, or `#12`.                                                                                          |
| [`issue_links`](#ir.links.issue_links)(doc)                                 | What GitHub records between issues ([`ir.issues`](ir.issues.html.md#module-ir.issues)): what blocks one, its parent.                        |
| [`link_graph`](#ir.links.link_graph)([corpora, refresh, open_corpus, ...]) | The links of the built `corpora` (default: every registered one).                                                                                                     |
| [`link_rank`](#ir.links.link_rank)(link)                                  | What orders links, the most telling first: typed before `mentions`, then the more certain.                                                                            |
| [`link_record`](#ir.links.link_record)(link)                                | `link` as an entry of a nodes-and-links document.                                                                                                                     |
| [`links_of`](#ir.links.links_of)(doc, \*[, extractors])                  | The links of one document: each target once per type, at its first line.                                                                                              |
| [`make_graph`](#ir.links.make_graph)(docs, \*[, extractors, exclude, ...]) | The [`LinkGraph`](#ir.links.LinkGraph) of `docs` (`(document, node)` pairs).                                                                  |
| [`markdown_links`](#ir.links.markdown_links)(doc)                              | `[text](other.md)` and `[text]: other.md`, for targets that are local files.                                                                                          |
| [`notes_on`](#ir.links.notes_on)(node)                                   | What a reader has to know of a node that is not simply an indexed thing.                                                                                              |
| [`other_copies`](#ir.links.other_copies)(nodes)                              | The nodes of an issue that another corpus holds too, where its links are.                                                                                             |
| [`real_path`](#ir.links.real_path)(path)                                  | Where the symbolic links of `path` lead; itself when no file can have that name.                                                                                      |
| [`skill_mentions`](#ir.links.skill_mentions)(doc)                              | A skill named as one: "the `x` skill", "skill `x`", `skills/x/SKILL.md`.                                                                                              |
| [`wiki_links`](#ir.links.wiki_links)(doc)                                  | `[[name]]`, `[[name|text]]` and `[[name#section]]`.                                                                                                                   |

### Classes

| [`Link`](#ir.links.Link)(src, dst[, type, source_file, ...])         | One typed link.                                                                                          |
|---------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------|
| [`LinkDocument`](#ir.links.LinkDocument)(id, text[, path, place, repo, ...]) | What an extractor reads: one artifact's text, and where it comes from.                                   |
| [`LinkGraph`](#ir.links.LinkGraph)(nodes, links[, unread])                | Nodes (`{id: node}`) and the [`Link`](#ir.links.Link) records between them. |

### ir.links.DFLT_LIMIT *= 50*

Neighbours an [`ego()`](#ir.links.ego) document holds unless told otherwise.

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

A [`Link`](#ir.links.Link) from this document, with its provenance.

* **Return type:**
  [`Link`](#ir.links.Link)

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

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`LinkDocument`](#ir.links.LinkDocument)], [`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`Link`](#ir.links.Link)]]

### *class* ir.links.LinkGraph(nodes, links, unread=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Nodes (`{id: node}`) and the [`Link`](#ir.links.Link) records between them.

It has the methods of a [`GraphStore`](ir.graph.html.md#ir.graph.GraphStore). `unread` maps each corpus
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
  [`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`Link`](#ir.links.Link)]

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
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

### ir.links.describe(around)

An [`ego()`](#ir.links.ego) document as text: one line per link, with where it was read.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.links.documents(corpora, `*`, exclude=(), read_files=True)

`(document, node)` for each artifact of `corpora` (`{name: corpus}`).

The text is the file’s, so that a link has a line; the indexed text when there is no
readable file, or when the corpus was built with a redaction that cannot be repeated
here. A file’s text is as it is on disk; what [`make_graph()`](#ir.links.make_graph) keeps of it is
redacted. Artifacts under an `exclude` pattern are left out.

`read_files=False` gives the indexed text of them all, and looks nothing up on the
disk: a file can hold more than was indexed, or be a link to another corpus’s.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`LinkDocument`](#ir.links.LinkDocument), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]]

### ir.links.ego(node_id, `*`, depth=1, types=None, limit=50, graph=None)

[`LinkGraph.ego()`](#ir.links.LinkGraph.ego) in `graph` (default: [`link_graph()`](#ir.links.link_graph) of every corpus).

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
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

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
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

### ir.links.issue_links(doc)

What GitHub records between issues ([`ir.issues`](ir.issues.html.md#module-ir.issues)): what blocks one, its parent.

Each is read from either end, so one issue of the two is enough. No line of a file
says it, so these links have no `source_file`.

```pycon
>>> d = LinkDocument("i:acme/app#1", "", fields={
...     "github_issue": "acme/app#1", "blocked_by": ["acme/tool#7"], "sub_issues": ["acme/app#2"]})
>>> [(x.src, x.type, x.dst) for x in issue_links(d)]
[('i:acme/app#1', 'blocked_by', 'github:acme/tool#7'), ('github:acme/app#2', 'part_of', 'i:acme/app#1')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

### ir.links.link_graph(corpora=None, \*, refresh=False, open_corpus=<function open_built_corpus>, audience=None)

The links of the built `corpora` (default: every registered one).

Kept in the cache folder, and read again from the sources when a build changed a
corpus or the exclude file was edited since, or with `refresh=True`. A corpus that
cannot be opened is left out and named in `unread`. `LookupError` when one of
`corpora` is not built.

`audience` (`"relay"`, `"public"`) says who will see it: only the corpora open to
them are read, and naming another in `corpora` is refused
([`ir.visibility.NotOpen`](ir.visibility.html.md#ir.visibility.NotOpen)). Only what was indexed is then read, not the files, so
a link has no line, and a bare `#12` no repository (but in an issue, which knows its own). A link to a file that is in none of
the corpora is left out, whether the file is there or not.

* **Return type:**
  [`LinkGraph`](#ir.links.LinkGraph)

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
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Link`](#ir.links.Link)]

### ir.links.make_graph(docs, \*, extractors=(<function field_links>, <function issue_links>, <function decision_links>, <function markdown_links>, <function wiki_links>, <function github_links>, <function skill_mentions>), exclude=(), follow=True)

The [`LinkGraph`](#ir.links.LinkGraph) of `docs` (`(document, node)` pairs).

Links to files under an `exclude` pattern are left out, and secrets redacted from
what the graph keeps of a text: the names of its targets and their labels. With
`follow=False` a target is matched by its path as written, not by where symbolic
links lead.

* **Return type:**
  [`LinkGraph`](#ir.links.LinkGraph)

### ir.links.markdown_links(doc)

`[text](other.md)` and `[text]: other.md`, for targets that are local files.

```pycon
>>> d = LinkDocument("r:a", "see [the plan](../plan.md#why)", path="/d/x/a.md")
>>> [(link.dst, link.source_line, link.label) for link in markdown_links(d)]
[('file:/d/plan.md', 1, 'the plan')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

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
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]

### ir.links.wiki_links(doc)

`[[name]]`, `[[name|text]]` and `[[name#section]]`.

```pycon
>>> d = LinkDocument("r:a", "as in [[storage-choice|that note]], not `[[form]]`")
>>> [(link.dst, link.label) for link in wiki_links(d)]
[('wiki:storage-choice', 'that note')]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Link`](#ir.links.Link)]
