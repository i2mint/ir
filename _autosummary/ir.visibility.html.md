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

A label speaks of what is in the index. A corpus that is then defined otherwise goes back
to its owner, and cannot be labelled until a full build of its registered definition
(`ir build NAME`) has ended, since until then the index holds what the old one read. The
same goes for an index made by an ir from before this check, and for one that Python code
built from a source of its own. One that only a scope labels is its owner’s meanwhile.
A corpus also closes, until its next full build that succeeds, when a build finds that its
source may no longer be read (a repository that has turned private), and when something in
it was stored without redaction (`build(..., redact=None)`).

Who is asking is for the caller to say, with `audience="relay"` or `"public"`:

- `find`, `related` and `link_graph`, which search what there is, leave out every
  corpus not open to that audience, before opening it;
- `search` and `discover`, which are told their corpora, refuse one that is not
  ([`NotOpen`](#ir.visibility.NotOpen)), in the words they use for one that does not exist.

Only what was indexed is then read, not the files as they are now: one can hold more than
was indexed, or be a link to a file of another corpus. So `mode="grep"` is refused, and
`find` searches a scope that has it in its own default mode. The links are those between things
in open corpora, or to what is not a file (an issue, a package): whether another file is
there is not told.

What the exclude file names (`~/.config/ir/exclude`) is not shown to them either, even
when it was indexed before it was excluded.

Without `audience` nothing is left out, whatever the labels. A label is per corpus: it
does not tell the private items of a mixed corpus from the others. `ir info`, `ir ls`,
`ir audit` and the other commands that look after the corpora are for their owner and
read no label.

### Module Attributes

| [`AUDIENCES`](#ir.visibility.AUDIENCES)       | The audiences, from the one that sees most to the one that sees least.       |
|------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`DFLT_VISIBILITY`](#ir.visibility.DFLT_VISIBILITY) | What a corpus nobody labelled is.                                            |
| [`LIVE_MODES`](#ir.visibility.LIVE_MODES)      | Ranking modes that read the files as they are now, and not what was indexed. |

### Functions

| [`check_mode`](#ir.visibility.check_mode)(audience, mode)                      | `ValueError` when `mode` reads files and `audience` is someone else than the owner.                                                              |
|--------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------|
| [`is_for_others`](#ir.visibility.is_for_others)(audience)                         | Whether `audience` is someone else than the owner; `ValueError` if there is no such.                                                             |
| [`is_open_to`](#ir.visibility.is_open_to)(visibility, audience)                | Whether a corpus labelled `visibility` may be shown to `audience`.                                                                               |
| [`opened_to`](#ir.visibility.opened_to)(audience, corpora, \*[, mode])        | `corpora` as `audience` may search them, or [`NotOpen`](#ir.visibility.NotOpen) if one is not open to it.                   |
| [`shown_to`](#ir.visibility.shown_to)(audience[, doc_filter, patterns])      | `doc_filter` (of [`ir.retrieve.search()`](ir.retrieve.html.md#ir.retrieve.search)), and for others not what is excluded. |
| [`validate_audience`](#ir.visibility.validate_audience)(value, \*[, what])            | `value` if it is one of [`AUDIENCES`](#ir.visibility.AUDIENCES), else a `ValueError` naming them.                             |
| [`visibility_of`](#ir.visibility.visibility_of)(corpus, \*[, scopes, registered]) | The label of `corpus`: the strictest of its own and of the scopes naming it.                                                                     |
| [`withheld_from`](#ir.visibility.withheld_from)(audience, corpora, \*[, scopes])  | Those of `corpora` that `audience` may not see; none for the owner or `None`.                                                                    |

### Exceptions

| [`NotOpen`](#ir.visibility.NotOpen)   | A corpus that was named is not open to the audience, or does not exist.   |
|------------------------------------------------------------|---------------------------------------------------------------------------|

### ir.visibility.AUDIENCES *= ('owner', 'relay', 'public')*

The audiences, from the one that sees most to the one that sees least.

### ir.visibility.DFLT_VISIBILITY *= 'owner'*

What a corpus nobody labelled is.

### ir.visibility.LIVE_MODES *= ('grep',)*

Ranking modes that read the files as they are now, and not what was indexed.

### *exception* ir.visibility.NotOpen

Bases: [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError)

A corpus that was named is not open to the audience, or does not exist.

### ir.visibility.check_mode(audience, mode)

`ValueError` when `mode` reads files and `audience` is someone else than the owner.

```pycon
>>> check_mode("owner", "grep"), check_mode("relay", "lexical")
(None, None)
```

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ir.visibility.is_for_others(audience)

Whether `audience` is someone else than the owner; `ValueError` if there is no such.

```pycon
>>> [is_for_others(audience) for audience in (None, *AUDIENCES)]
[False, False, True, True]
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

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

### ir.visibility.opened_to(audience, corpora, `*`, mode=None)

`corpora` as `audience` may search them, or [`NotOpen`](#ir.visibility.NotOpen) if one is not open to it.

`corpora` is a corpus or several, each by its name or opened. For someone else than
the owner an opened one is given back by its name, to be opened again: it goes by the
label of its name, and it may still hold what was read before that label was given. So
one that was never registered is its owner’s. `mode` is checked too
([`check_mode()`](#ir.visibility.check_mode)).

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### ir.visibility.shown_to(audience, doc_filter=None, `*`, patterns=None)

`doc_filter` (of [`ir.retrieve.search()`](ir.retrieve.html.md#ir.retrieve.search)), and for others not what is excluded.

A file that was indexed and then named in the exclude file is in the index until the
next build. `patterns`: instead of those of the exclude file.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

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
>>> scopes = [Scope("s", ("demo_a", "demo_b", "demo_c"), visibility="public")]
>>> entries = {"demo_a": {"visibility": "relay"}, "demo_b": {}}
>>> [visibility_of(c, scopes=scopes, registered=entries) for c in scopes[0].corpora]
['relay', 'public', 'owner']
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.visibility.withheld_from(audience, corpora, `*`, scopes=())

Those of `corpora` that `audience` may not see; none for the owner or `None`.

`scopes` are read besides the configured ones, whose labels hold in any case.
`ValueError` when the labels cannot be read, in words that quote nothing: the reason
can name a scope or a path.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
