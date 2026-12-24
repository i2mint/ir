# ir.documents

A folder of PDF and Office documents as a mapping of `relative path -> text`.

[`DocumentTexts`](#ir.documents.DocumentTexts) is what [`ir.CorpusSource.from_documents()`](ir.html.md#ir.CorpusSource.from_documents) indexes, the way
`from_files` indexes a folder of text files. Three things set it apart from a plain
file mapping:

- **Extraction is a seam.** `extract(path) -> text` defaults to [`default_extract()`](#ir.documents.default_extract)
  (the in-process converters of `contaix`/`dn`, PDF without OCR, imported on first use, so `import ir` stays light);
  pass your own to use another converter. No LLM is involved.
- **Extracted text is cached outside the indexed folder** (under `ir`’s cache
  directory by default), keyed by path, size and modification time, so a rebuild
  re-extracts only the files that changed. A full pass drops the entries of files that
  are gone or were changed since.
- **A file that cannot be read does not fail the build, nor drop what was indexed.** A
  scanned PDF with no text, a password-protected file or a corrupt one is skipped and
  listed in `DocumentTexts.failures` with the reason; its earlier index records
  stay ([`DocumentTexts.held_paths`](#ir.documents.DocumentTexts.held_paths)) until the file is gone from the folder. A missing
  converter (`ImportError`), or every file failing, stops the build instead.

`exclude` is applied to folders (their relative path with a trailing `/`) and to
files (their relative path), before anything inside is opened, so an excluded folder is
never read. A predicate meant for files only should return `False` for a path ending
in `/`. Symbolic links are not followed.

```pycon
>>> import tempfile, pathlib
>>> root = pathlib.Path(tempfile.mkdtemp())
>>> (root / "a.pdf").write_bytes(b"x")
1
>>> docs = DocumentTexts(root, extract=lambda p: "hello " + p.name, cache=False)
>>> dict(docs)
{'a.pdf': 'hello a.pdf'}
```

### Module Attributes

| [`DFLT_EXTENSIONS`](#ir.documents.DFLT_EXTENSIONS)   | What the in-process converters read.                                      |
|--------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`CACHE_VERSION`](#ir.documents.CACHE_VERSION)     | Bump when the cached text's shape changes, so old entries are not reused. |

### Functions

| [`default_extract`](#ir.documents.default_extract)(path)   | The text of the document at `path`, as markdown, by an in-process converter.   |
|--------------------------------------------------------------------------|--------------------------------------------------------------------------------|

### Classes

| [`DocumentTexts`](#ir.documents.DocumentTexts)(root, \*[, extensions, ...])   | `{relative path: extracted text}` over a folder tree; text is extracted lazily.   |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### Exceptions

| [`DocumentExtractionError`](#ir.documents.DocumentExtractionError)   | Every document in the folder failed, so the cause is shared (a missing converter, an unreadable folder): the build stops rather than index nothing.   |
|----------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|

### ir.documents.CACHE_VERSION *= '1'*

Bump when the cached text’s shape changes, so old entries are not reused.

### ir.documents.DFLT_EXTENSIONS *= ('.pdf', '.docx', '.pptx', '.xlsx')*

What the in-process converters read. E-books, ODT and RTF go through `pandoc` or
`calibre` with no time limit: ask for them with `extensions=` and an `extract=`.

### *exception* ir.documents.DocumentExtractionError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Every document in the folder failed, so the cause is shared (a missing converter,
an unreadable folder): the build stops rather than index nothing.

### *class* ir.documents.DocumentTexts(root, \*, extensions=('.pdf', '.docx', '.pptx', '.xlsx'), exclude=None, extract=<function default_extract>, cache=True, on_progress=None)

Bases: [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

`{relative path: extracted text}` over a folder tree; text is extracted lazily.

* **Parameters:**
  * **root** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – the folder to read.
  * **extensions** ([`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]) – file suffixes to take (case-insensitive).
  * **exclude** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `relative_path -> bool`; true for a folder (path with a trailing
    `/`) or a file to skip. A folder is tested before it is entered.
  * **extract** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]) – `Path -> str`; see [`default_extract()`](#ir.documents.default_extract).
  * **cache** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool) | [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – `True` for the default cache folder, a path for another one, `False`
    for none.
  * **on_progress** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`None`](https://docs.python.org/3/builtins/constants.html#None)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – `(done, total, relative_path)` called after each file; an error
    it raises is reported as a warning and does not stop the build.

`failures` maps the relative path of each file that could not be extracted (or
that held no text) to the reason; it is reset by each pass over the folder.
`held` is the same set of paths and `held_paths` that of the full ones, for the
build to keep their earlier records ([`ir.text_files`](ir.text_files.html.md#module-ir.text_files)).

#### *property* held *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

their earlier index records are kept.

* **Type:**
  Paths that failed this pass

#### *property* held_paths *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The same as full paths, which tell a file from one of that name elsewhere.

#### items()

`(relative path, text)` for every readable document, with progress.

Raises [`DocumentExtractionError`](#ir.documents.DocumentExtractionError) after the last file when there were
documents and none could be read: a build must not prune an index over that.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ir.documents.default_extract(path)

The text of the document at `path`, as markdown, by an in-process converter.

`dn` (`contaix`’s converters) for PDF (no OCR), Word, Excel and PowerPoint; a converter that
fails raises (its bytes are never read as text). Another suffix raises `ValueError`:
pass your own `extract=`. Raises `ImportError` with the install hint when
`contaix` is missing.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
