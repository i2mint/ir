# ir.related

What is related to what a search finds: the search picks the start, the links go on (issue #241).

A search returns what matches the words. What it should have led to (the decision that
replaced this one, the issue two notes discuss, the package both build on) often shares no
word with the query, but it is linked. [`related()`](#ir.related.related) starts from the first hits of
[`ir.find.find()`](ir.find.html.md#ir.find.find) and ranks what the links of [`ir.links`](ir.links.html.md#module-ir.links) reach from there:

```default
from ir.related import related

related("where do we keep uploads")["related"]
```

The ranking is a personalised PageRank ([`walk_scores()`](#ir.related.walk_scores)): the chance of standing on a
thing during a walk that follows links at random, in either direction, and often starts
over at a hit. Something close to several hits comes first; a thing with a hundred links
passes little on to each. ([`ir.traverse`](ir.html.md#ir.traverse) spends a budget on a walk through one
corpus and scores what it meets against the query; here only the links count.)

Nothing here changes what `ir find` returns. Without an `audience` the links go to every
built corpus, whatever its label ([`ir.visibility`](ir.visibility.html.md#module-ir.visibility)): the result is for the owner of the
machine.

### Module Attributes

| [`DFLT_K`](#ir.related.DFLT_K)       | How many related things are given, and from how many hits the walk starts.   |
|---------------------------------------------------------------|------------------------------------------------------------------------------|
| [`DFLT_RESTART`](#ir.related.DFLT_RESTART) | The chance, at each step, that the walk starts over at a hit.                |

### Functions

| [`describe_related`](#ir.related.describe_related)(document)                        | A [`related()`](#ir.related.related) document as text: each related thing, and the links that lead to it.   |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| [`related`](#ir.related.related)(query, \*[, k, seeds, types, graph, ...]) | The `k` things most linked to the first `seeds` hits of `query`, and how.                                                           |
| [`walk_scores`](#ir.related.walk_scores)(pairs, starts, \*[, restart])         | The personalised PageRank of every node reached from `starts` (`{node: weight}`).                                                   |

### ir.related.DFLT_K *= 10*

How many related things are given, and from how many hits the walk starts.

### ir.related.DFLT_RESTART *= 0.5*

The chance, at each step, that the walk starts over at a hit. Half keeps it near them:
a thing three links away gets an eighth of the walks, before they are shared out.

### ir.related.describe_related(document)

A [`related()`](#ir.related.related) document as text: each related thing, and the links that lead to it.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.related.related(query, \*, k=10, seeds=5, types=None, graph=None, find=functools.partial(<function find>, verb='related'), rank=<function walk_scores>, audience=None)

The `k` things most linked to the first `seeds` hits of `query`, and how.

Returns a nodes-and-links document, as [`ir.links.ego()`](ir.links.html.md#ir.links.ego) does, with `found` (the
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
