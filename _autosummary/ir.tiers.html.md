# ir.tiers

Ordered tiers in front of the fused ranking of [`ir.find.find()`](ir.find.html.md#ir.find.find).

Someone looking for a thing they know types one or two words, often its identifier or
the start of it, and expects it first. Fused ranks cannot promise that: scores from
different kinds of corpora are not comparable. So results are put in tiers:

1. a query word **is** the id, or the name in `owner/name` (`dol` for
   `i2mint/dol`);
2. a query word starts exactly one result’s id ([`MIN_PREFIX_CHARS`](#ir.tiers.MIN_PREFIX_CHARS) or more
   characters);
3. every query word is a word of the title, or ([`MIN_PREFIX_CHARS`](#ir.tiers.MIN_PREFIX_CHARS) or more
   characters) starts one;
4. everything else, in the fused order it came in.

Inside the first three tiers, open items come before closed ones, then newest first
when every one of them is dated; several items matching equally are all listed. A query longer than
[`MAX_LOOKUP_WORDS`](#ir.tiers.MAX_LOOKUP_WORDS) is a description, not a lookup: only words shaped like an
identifier (`/ - _ . #` or a digit) are matched against ids, so that “how to run the
tests” does not jump to a thing called `run`.

The pass reorders the candidates it is given; [`ir.find.find_by_id()`](ir.find.html.md#ir.find.find_by_id) adds the
thing whose full id was typed when retrieval did not return it. Ids with
inner structure (`session:turn`, `skill@parent`) are matched whole only.

### Module Attributes

| [`MAX_LOOKUP_WORDS`](#ir.tiers.MAX_LOOKUP_WORDS)   | Longest query (in words) treated as a lookup of a known thing.          |
|---------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`MIN_PREFIX_CHARS`](#ir.tiers.MIN_PREFIX_CHARS)   | Shortest query word that can match as the start of an id or title word. |

### Functions

| [`id_forms`](#ir.tiers.id_forms)(id_)                   | An id, and the name of an `owner/name` id.                                              |
|----------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`is_identifier_shaped`](#ir.tiers.is_identifier_shaped)(word)      | Whether `word` looks like an identifier: <br/><br/>```<br/>``<br/>```<br/><br/>/ - \_ . |
| [`lookup_words`](#ir.tiers.lookup_words)(query)             | The words of `query` that may name a thing by its id.                                   |
| [`order_by_tiers`](#ir.tiers.order_by_tiers)(query, hits)     | `hits` in tier order; the last tier keeps the order it came in.                         |
| [`query_words`](#ir.tiers.query_words)(query, \*[, lower]) | The words of `query` without surrounding punctuation, lowercased by default.            |
| [`tier_of`](#ir.tiers.tier_of)(query, hits)            | The tier of each hit (anything with `ids`/`id` and `title`) for `query`.                |

### ir.tiers.MAX_LOOKUP_WORDS *= 2*

Longest query (in words) treated as a lookup of a known thing.

### ir.tiers.MIN_PREFIX_CHARS *= 4*

Shortest query word that can match as the start of an id or title word.

### ir.tiers.id_forms(id_)

An id, and the name of an `owner/name` id.

Deeper paths and URLs get no short form: every `.../docs/roadmap.md` or
`.../issues/12` would answer to the same word.

```pycon
>>> id_forms("i2mint/dol")
('i2mint/dol', 'dol')
>>> id_forms("a/docs/Notes.md")
('a/docs/notes.md',)
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### ir.tiers.is_identifier_shaped(word)

Whether `word` looks like an identifier: `/ - _ . #` or a digit.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.tiers.lookup_words(query)

The words of `query` that may name a thing by its id.

```pycon
>>> lookup_words("py2mcp"), lookup_words("how to run the tests with py2mcp")
(['py2mcp'], ['py2mcp'])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.tiers.order_by_tiers(query, hits)

`hits` in tier order; the last tier keeps the order it came in.

Reads `state` and `time` (ISO 8601 text) from hits that have them.

```pycon
>>> from ir.find import FindHit
>>> hits = [FindHit(i, "packages", i) for i in ("lkj", "dolphin", "dol")]
>>> [h.id for h in order_by_tiers("dol", hits)]
['dol', 'lkj', 'dolphin']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.tiers.query_words(query, `*`, lower=True)

The words of `query` without surrounding punctuation, lowercased by default.

```pycon
>>> query_words("Where is `py2mcp`?"), query_words("`WidgetLib`?", lower=False)
(['where', 'is', 'py2mcp'], ['WidgetLib'])
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.tiers.tier_of(query, hits)

The tier of each hit (anything with `ids`/`id` and `title`) for `query`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]
