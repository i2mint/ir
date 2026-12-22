# ir.visibility

Who may see a corpus, and which corpora an audience may search (issue #215).

Three audiences, each seeing less than the one before it:

- `owner`: the person whose machine this is, and tools that answer only to them;
- `relay`: an assistant that may pass on to other people what it finds;
- `public`: anyone.

A corpus is labelled with the widest audience it is for: `public` is open to all three,
`owner` to its owner alone. The label is set on the corpus (`ir visibility NAME relay`,
or `ir.registry.register(..., visibility=)`) or on a scope that names it (`visibility`
in `scopes.toml`). Where several apply the strictest holds. What nobody labelled is the owner’s, and so are a
corpus missing from the registry and a label that cannot be read.

A label speaks of what is in the index. A corpus with a label of its own that is then
defined otherwise goes back to its owner: build it again before labelling it, since until
then the index holds what the old definition read.

Who is asking is for the caller to say: `ir.find.find(query, audience="relay")` leaves
out every corpus not open to that audience, before opening it. Without `audience`
nothing is left out, whatever the labels. A label is per corpus: it does not tell the
private items of a mixed corpus from the others, and only `find` reads it.

### Module Attributes

| [`AUDIENCES`](#ir.visibility.AUDIENCES)       | The audiences, from the one that sees most to the one that sees least.   |
|------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`DFLT_VISIBILITY`](#ir.visibility.DFLT_VISIBILITY) | What a corpus nobody labelled is.                                        |

### Functions

| [`is_open_to`](#ir.visibility.is_open_to)(visibility, audience)                | Whether a corpus labelled `visibility` may be shown to `audience`.                                                   |
|--------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| [`validate_audience`](#ir.visibility.validate_audience)(value, \*[, what])            | `value` if it is one of [`AUDIENCES`](#ir.visibility.AUDIENCES), else a `ValueError` naming them. |
| [`visibility_of`](#ir.visibility.visibility_of)(corpus, \*[, scopes, registered]) | The label of `corpus`: the strictest of its own and of the scopes naming it.                                         |

### ir.visibility.AUDIENCES *= ('owner', 'relay', 'public')*

The audiences, from the one that sees most to the one that sees least.

### ir.visibility.DFLT_VISIBILITY *= 'owner'*

What a corpus nobody labelled is.

### ir.visibility.is_open_to(visibility, audience)

Whether a corpus labelled `visibility` may be shown to `audience`.

A label this version does not know is read as the owner’s.

```pycon
>>> [is_open_to("relay", audience) for audience in AUDIENCES]
[True, True, False]
>>> is_open_to("everybody?", "relay")
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ir.visibility.validate_audience(value, `*`, what='audience')

`value` if it is one of [`AUDIENCES`](#ir.visibility.AUDIENCES), else a `ValueError` naming them.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.visibility.visibility_of(corpus, `*`, scopes=None, registered=None)

The label of `corpus`: the strictest of its own and of the scopes naming it.

`scopes` (default: the configured ones) and `registered` (default: the registry)
are what is read. Two names that are kept in one folder are one corpus here,
which needs a label under each.

```pycon
>>> from ir.scopes import Scope
>>> scopes = [Scope("s", ("notes", "blog", "gone"), visibility="public")]
>>> entries = {"notes": {"visibility": "relay"}, "blog": {}}
>>> [visibility_of(c, scopes=scopes, registered=entries) for c in ("notes", "blog", "gone")]
['relay', 'public', 'owner']
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
