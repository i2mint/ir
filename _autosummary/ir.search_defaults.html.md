# ir.search_defaults

Per-corpus search defaults: what `search` / `discover` use when the caller says nothing.

Some defaults are right for one corpus and wrong for another (`fusion="blend"` for a
text-rich corpus, `surface_weights={"deps": 2.0}` for `packages`). A corpus can carry
them, in two homes with one precedence:

> explicit argument  >  registry entry  >  corpus store config  >  global default
- the **store config** (`CorpusStore.set_search_defaults`) travels with the data: use it
  for settings tied to how the corpus was *built* (`surface_weights` for a `deps`
  surface exists only if it was built with `embed_deps=True`);
- the **registry entry** (`register(..., search_defaults=...)`) is per machine: use it
  for a user’s preference.

Nothing ships populated: a corpus with no defaults, an unregistered one and an
in-memory one behave exactly as before. Unknown keys are rejected where they are set,
so a typo fails at registration rather than being silently ignored at search time.

### Module Attributes

| [`SEARCH_DEFAULT_KEYS`](#ir.search_defaults.SEARCH_DEFAULT_KEYS)   | add a key here (the SSOT) when a measured result wants one.   |
|------------------------------------------------------------------------|---------------------------------------------------------------|

### Functions

| [`apply_search_defaults`](#ir.search_defaults.apply_search_defaults)(corpus, given, \*[, mode])   | Fill, in place, each key of `corpus`'s defaults that `given` leaves out.          |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`corpus_search_defaults`](#ir.search_defaults.corpus_search_defaults)(corpus)                     | The defaults of `corpus`: its registry entry over its store config; `{}` if none. |
| [`validate_search_defaults`](#ir.search_defaults.validate_search_defaults)(defaults)                 | The normalized `defaults` dict; raises `ValueError` on an unknown key or value.   |

### ir.search_defaults.SEARCH_DEFAULT_KEYS *= ('fusion', 'surface_weights')*

add a key here
(the SSOT) when a measured result wants one.

* **Type:**
  The `search` keywords a corpus may default. Kept short on purpose

### ir.search_defaults.apply_search_defaults(corpus, given, `*`, mode=None)

Fill, in place, each key of `corpus`’s defaults that `given` leaves out.

“Left out” means absent or `None`; an explicit value (even a falsy one such as
`{}`) always wins. `mode="grep"` takes none of these keywords, so nothing is
filled for it. Returns `given`.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.search_defaults.corpus_search_defaults(corpus)

The defaults of `corpus`: its registry entry over its store config; `{}` if none.

Never raises for a corpus that has neither (an in-memory corpus, an unregistered name,
a store without the accessor).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.search_defaults.validate_search_defaults(defaults)

The normalized `defaults` dict; raises `ValueError` on an unknown key or value.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
