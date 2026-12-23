# ir.text_files

A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.

[`ReadableTexts`](#ir.text_files.ReadableTexts) stands between a mapping of files (`dol.TextFiles`) and a build. A
pass over its `items()` gives every file that can be read and notes the others in
`failures`: bytes that are not UTF-8, no permission, a file gone since the folder was
listed. When most files cannot be read the cause is not a file, so the pass ends in an
error, and the build removes nothing from the index.

A scope tells a build what it could not read by these attributes, all optional
([`ir.documents.DocumentTexts`](ir.documents.html.md#ir.documents.DocumentTexts) has them too):

- `failures`: `{name: reason}`, what is reported as skipped;
- `held`: ids of artifacts whose earlier records are to stay;
- `held_paths`: the same by the `path` stored with them. A file is known by it also when
  its id is a field written in it, and the same name under another root is another file.

```pycon
>>> class Files(dict):
...     def __getitem__(self, name):
...         return super().__getitem__(name).decode("utf-8")
>>> files = Files({"a.md": b"one", "b.md": b"two", "c.md": bytes([0xBF])})
>>> texts = ReadableTexts(files, root="notes")
>>> dict(texts.items())
{'a.md': 'one', 'b.md': 'two'}
>>> print(describe_skipped(texts.failures))
1 file skipped (it cannot be read):
  c.md: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xbf in position 0: invalid start byte
```

### Module Attributes

| [`MAX_UNREAD_SHARE`](#ir.text_files.MAX_UNREAD_SHARE)   | A pass that could not read more than this share of the files is a failed one.   |
|---------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`MAX_NAMED`](#ir.text_files.MAX_NAMED)          | Skipped files that a report names; the others are counted.                      |

### Functions

| [`describe_skipped`](#ir.text_files.describe_skipped)(failures, \*[, max_named])   | How many files were skipped, and the first `max_named` with their reasons.   |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|

### Classes

| [`FrontMatterTexts`](#ir.text_files.FrontMatterTexts)(records, \*, texts)               | The records made of the files of `texts`, and which of these could not be read.   |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`ReadableTexts`](#ir.text_files.ReadableTexts)(files, \*, root[, max_unread_share]) | `files`, but `items()` leaves out what cannot be read and notes it in `failures`. |

### *class* ir.text_files.FrontMatterTexts(records, `*`, texts)

Bases: [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

The records made of the files of `texts`, and which of these could not be read.

### ir.text_files.MAX_NAMED *= 10*

Skipped files that a report names; the others are counted.

### ir.text_files.MAX_UNREAD_SHARE *= 0.5*

A pass that could not read more than this share of the files is a failed one.

### *class* ir.text_files.ReadableTexts(files, `*`, root, max_unread_share=0.5)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`files`, but `items()` leaves out what cannot be read and notes it in `failures`.

`files` are named relative to `root`. `failures` is of the last pass. Asking for
one file by name still raises its error.

#### *property* held_paths *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

their earlier index records stay.

* **Type:**
  Files that the last pass could not read

#### items()

`(name, text)` of each file that can be read.

Raises `RuntimeError` after the last one when most could not be.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.text_files.describe_skipped(failures, `*`, max_named=10)

How many files were skipped, and the first `max_named` with their reasons.

```pycon
>>> print(describe_skipped({"a.md": "OSError: x", "b.md": "OSError: y"}, max_named=1))
2 files skipped (they cannot be read):
  a.md: OSError: x
  and 1 more
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
