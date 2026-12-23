# ir.front_matter

The fields at the head of a Markdown file, read without a YAML parser.

Notes, agents and catalogue cards often begin with a block of fields between two
`---` lines. [`split_front_matter()`](#ir.front_matter.split_front_matter) reads it into a dict, and [`lift()`](#ir.front_matter.lift) picks
the fields a corpus keeps, renamed or put into a pattern:

```pycon
>>> fields, body = split_front_matter('''---
... name: acme/rope
... about: Ropes: strong ones.
... tags: [knots, "sails, big"]
... stars: 12
... ---
... # Rope
... ''')
>>> fields
{'name': 'acme/rope', 'about': 'Ropes: strong ones.', 'tags': ['knots', 'sails, big'], 'stars': 12}
>>> body
'# Rope\n'
>>> lift(fields, ["tags", "description=about", "url=https://example.org/{name}", "gone"])
{'tags': ['knots', 'sails, big'], 'description': 'Ropes: strong ones.', 'url': 'https://example.org/acme/rope'}
```

It reads the flat part of YAML that people write by hand, and more kindly than YAML
does: a value may hold `: `` or start with a backtick. Whole numbers are numbers; a
decimal stays text, since ``1.10` is as often a version. A nested mapping is not read.

### Functions

| [`lift`](#ir.front_matter.lift)(fields, keys)       | The `keys` of `fields`, each `name`, `name=other` or `name=pattern {other}`.        |
|---------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`lifted_names`](#ir.front_matter.lifted_names)(keys)       | The names [`lift()`](#ir.front_matter.lift) gives its fields. |
| [`split_front_matter`](#ir.front_matter.split_front_matter)(text) | `(fields, body)` of a Markdown text (`({}, text)` when it has no front matter).     |
| [`unquote`](#ir.front_matter.unquote)(value)           | `value` without one matched pair of YAML quotes (`''` inside single quotes is `'`). |
| [`written_text`](#ir.front_matter.written_text)(text, key)  | The text of one field as it is written, never a list or a number (`""` if none).    |

### ir.front_matter.lift(fields, keys)

The `keys` of `fields`, each `name`, `name=other` or `name=pattern {other}`.

A key whose field is missing or empty is left out, also when a pattern names it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ir.front_matter.lifted_names(keys)

The names [`lift()`](#ir.front_matter.lift) gives its fields.

```pycon
>>> lifted_names(["tags", "description=about"])
['tags', 'description']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.front_matter.split_front_matter(text)

`(fields, body)` of a Markdown text (`({}, text)` when it has no front matter).

`text` must start at the top of the file: a `---` rule further down is not front
matter, and neither is a block that is never closed.

```pycon
>>> split_front_matter("---\ntags:\n- a\n- b\nnote: >-\n  two\n  lines\n---\nbody")
({'tags': ['a', 'b'], 'note': 'two lines'}, 'body')
>>> split_front_matter("no fields here")
({}, 'no fields here')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ir.front_matter.unquote(value)

`value` without one matched pair of YAML quotes (`''` inside single quotes is `'`).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.front_matter.written_text(text, key)

The text of one field as it is written, never a list or a number (`""` if none).

Unlike [`split_front_matter()`](#ir.front_matter.split_front_matter) it reads the head of a file that was cut off before
the end of its front matter.

```pycon
>>> written_text("---\nnote: >-\n  two\n  lines\nother: 1", "note")
'two lines'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
