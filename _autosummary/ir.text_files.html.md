# ir.text_files

A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.

[`ReadableTexts`](#ir.text_files.ReadableTexts) stands between a mapping of files ([`TextFolder`](#ir.text_files.TextFolder)) and a build.
A pass over its `items()` gives every file that can be read and notes the others in
`failures`: bytes that are not UTF-8, no permission, a file gone since the folder was
listed, a sub-folder that cannot be listed. When most files cannot be read the cause is not
a file, so the pass ends in an error, and the build removes nothing from the index.

A scope tells a build what it could not read by these attributes, all optional
([`ir.documents.DocumentTexts`](ir.documents.html.md#ir.documents.DocumentTexts) has some too):

- `failures`: `{name: reason}`, what is reported as skipped (a folder’s name ends with
  the separator of the system);
- `held`: ids of artifacts whose earlier records are to stay;
- `held_paths`: the same by the `path` stored with them, as a container to ask with
  `in`. A file is known by it also when its id is a field written in it, and the same name
  under another root is another file. With it, `held` is only for records without a path;
- `lost_links`: `{name: reason}`, links that cannot be followed. `held_paths` has
  them, and they are reported only when the index holds something of them;
- `left_out`: folders that the corpus is told not to take, which a run counts;
- `root`: the folder that the ids are relative to, unless they are written in the files;
- `unlisted_root`: why the whole folder could not be listed (it is not there, say), or
  `None`. A `full` build then fails if the index holds anything, and is an empty one
  if not.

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

| [`describe_incomplete`](#ir.text_files.describe_incomplete)(artifacts, \*[, max_named])   | How many artifacts lack a synopsis that was asked for, and why for the first ones.     |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`describe_left_out`](#ir.text_files.describe_left_out)(folders)                        | How many nested git repositories a build left out.                                     |
| [`describe_skipped`](#ir.text_files.describe_skipped)(failures, \*[, max_named])       | How many files and folders were skipped, and the first `max_named` with their reasons. |

### Classes

| [`ReadableTexts`](#ir.text_files.ReadableTexts)(files, \*, root[, max_unread_share])   | `files`, but `items()` leaves out what cannot be read and notes it in `failures`.   |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`TextFolder`](#ir.text_files.TextFolder)(root, \*, keep[, exclude_nested_repos])   | `{path relative to root: text}` of the files under `root` that `keep` accepts.      |
| [`TextRecords`](#ir.text_files.TextRecords)(records, \*, texts)                      | The records made of the files of `texts`, and which of these could not be read.     |

### ir.text_files.MAX_NAMED *= 10*

Skipped files that a report names; the others are counted.

### ir.text_files.MAX_UNREAD_SHARE *= 0.5*

A pass that could not read more than this share of the files is a failed one.

### *class* ir.text_files.ReadableTexts(files, `*`, root, max_unread_share=0.5)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`files`, but `items()` leaves out what cannot be read and notes it in `failures`.

`files` are named relative to `root`; a [`TextFolder`](#ir.text_files.TextFolder) also tells which
folders it could not list. `failures` is of the last pass. Asking for one file by
name still raises its error.

#### *property* held_paths *: [Container](https://docs.python.org/3/library/collections.abc.html#collections.abc.Container)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

the earlier index records of it stay.

* **Type:**
  What the last pass could not read

#### items()

`(name, text)` of each file that can be read.

Raises `RuntimeError` after the last one when most could not be.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

#### *property* unlisted_root *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)*

Why the last pass could not list `root` at all, if it could not.

### *class* ir.text_files.TextFolder(root, `*`, keep, exclude_nested_repos=False)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`{path relative to root: text}` of the files under `root` that `keep` accepts.

Files and folders whose name starts with a dot are left out; links are followed. Of the
last listing, by relative path and with the reason: `unlisted`, the folders it could
not list (`""` is `root` itself), and `lost_links`, those it could not follow.

With `exclude_nested_repos`, a folder under `root` that holds a `.git` (a folder,
or the file of a worktree) is left out whole; `left_out` names those of the last
listing.

### *class* ir.text_files.TextRecords(records, `*`, texts)

Bases: [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

The records made of the files of `texts`, and which of these could not be read.

### ir.text_files.describe_incomplete(artifacts, `*`, max_named=10)

How many artifacts lack a synopsis that was asked for, and why for the first ones.

```pycon
>>> print(describe_incomplete({"a.md": "TimeoutError: no answer"}))
1 synopsis not written (a later build tries again):
  a.md: TimeoutError: no answer
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.text_files.describe_left_out(folders)

How many nested git repositories a build left out.

```pycon
>>> describe_left_out(["tools/viewer", "old"])
'2 nested git repositories left out'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ir.text_files.describe_skipped(failures, `*`, max_named=10)

How many files and folders were skipped, and the first `max_named` with their reasons.

```pycon
>>> print(describe_skipped({"a.md": "OSError: x", "b.md": "OSError: y"}, max_named=1))
2 files skipped (they cannot be read):
  a.md: OSError: x
  and 1 more
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
