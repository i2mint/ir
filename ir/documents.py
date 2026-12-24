"""A folder of PDF and Office documents as a mapping of ``relative path -> text``.

:class:`DocumentTexts` is what :meth:`ir.CorpusSource.from_documents` indexes, the way
``from_files`` indexes a folder of text files. Three things set it apart from a plain
file mapping:

- **Extraction is a seam.** ``extract(path) -> text`` defaults to :func:`default_extract`
  (the in-process converters of ``contaix``/``dn``, PDF without OCR, imported on first use, so ``import ir`` stays light);
  pass your own to use another converter. No LLM is involved.
- **Extracted text is cached outside the indexed folder** (under ``ir``'s cache
  directory by default), keyed by path, size and modification time, so a rebuild
  re-extracts only the files that changed. A full pass drops the entries of files that
  are gone or were changed since.
- **A file that cannot be read does not fail the build, nor drop what was indexed.** A
  scanned PDF with no text, a password-protected file or a corrupt one is skipped and
  listed in :attr:`DocumentTexts.failures` with the reason; its earlier index records
  stay (:attr:`DocumentTexts.held_paths`) until the file is gone from the folder. A missing
  converter (``ImportError``), or every file failing, stops the build instead.

``exclude`` is applied to folders (their relative path with a trailing ``/``) and to
files (their relative path), before anything inside is opened, so an excluded folder is
never read. A predicate meant for files only should return ``False`` for a path ending
in ``/``. Symbolic links are not followed.

>>> import tempfile, pathlib
>>> root = pathlib.Path(tempfile.mkdtemp())
>>> (root / "a.pdf").write_bytes(b"x")
1
>>> docs = DocumentTexts(root, extract=lambda p: "hello " + p.name, cache=False)
>>> dict(docs)
{'a.pdf': 'hello a.pdf'}
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import warnings
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from .config import cache_dir, safe_name

#: What the in-process converters read. E-books, ODT and RTF go through ``pandoc`` or
#: ``calibre`` with no time limit: ask for them with ``extensions=`` and an ``extract=``.
DFLT_EXTENSIONS = (".pdf", ".docx", ".pptx", ".xlsx")

#: Bump when the cached text's shape changes, so old entries are not reused.
CACHE_VERSION = "1"


class DocumentExtractionError(RuntimeError):
    """Every document in the folder failed, so the cause is shared (a missing converter,
    an unreadable folder): the build stops rather than index nothing."""


def _in_process_converters() -> dict:
    """``{suffix: bytes -> str}`` for the converters that run in this process, PDF OCR off.

    Over a whole folder, OCR on every scanned page (and ``pandoc``/``calibre`` with no time
    limit) is not something to do unasked.
    """
    try:
        import functools

        from dn import src
    except ImportError as error:
        raise ImportError(
            "extracting PDF and Office documents needs `contaix`: "
            "pip install ir[documents]  (or pass extract=)"
        ) from error
    converters = {k: v for k, v in src.dflt_converters.items() if k in _SUFFIXES}
    if "pdf" in converters and hasattr(src, "pdf_to_markdown"):
        converters["pdf"] = functools.partial(src.pdf_to_markdown, ocr=False)
    return converters


_SUFFIXES = frozenset({"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx"})


def default_extract(path: Path) -> str:
    """The text of the document at ``path``, as markdown, by an in-process converter.

    ``dn`` (``contaix``'s converters) for PDF (no OCR), Word, Excel and PowerPoint; a converter that
    fails raises (its bytes are never read as text). Another suffix raises ``ValueError``:
    pass your own ``extract=``. Raises ``ImportError`` with the install hint when
    ``contaix`` is missing.
    """
    converters = _in_process_converters()
    converter = converters.get(path.suffix.lower().lstrip("."))
    if converter is None:
        suffix = path.suffix.lower().lstrip(".")
        if suffix in _SUFFIXES:  # dn dropped it: its library is not installed
            raise ImportError(
                f"no converter for {path.suffix!r} files: their library is missing; "
                "pip install ir[documents]  (or pass extract=)"
            )
        raise ValueError(f"no in-process converter for {path.suffix!r}: pass extract=")
    return converter(path.read_bytes())


class DocumentTexts(Mapping):
    """``{relative path: extracted text}`` over a folder tree; text is extracted lazily.

    Args:
        root: the folder to read.
        extensions: file suffixes to take (case-insensitive).
        exclude: ``relative_path -> bool``; true for a folder (path with a trailing
            ``/``) or a file to skip. A folder is tested before it is entered.
        extract: ``Path -> str``; see :func:`default_extract`.
        cache: ``True`` for the default cache folder, a path for another one, ``False``
            for none.
        on_progress: ``(done, total, relative_path)`` called after each file; an error
            it raises is reported as a warning and does not stop the build.

    ``failures`` maps the relative path of each file that could not be extracted (or
    that held no text) to the reason; it is reset by each pass over the folder.
    ``held`` is the same set of paths and ``held_paths`` that of the full ones, for the
    build to keep their earlier records (:mod:`ir.text_files`).
    """

    def __init__(
        self,
        root: str | Path,
        *,
        extensions: tuple[str, ...] = DFLT_EXTENSIONS,
        exclude: Callable[[str], bool] | None = None,
        extract: Callable[[Path], str] = default_extract,
        cache: bool | str | Path = True,
        on_progress: Callable[[int, int, str], None] | None = None,
    ):
        self.root = Path(root).expanduser().absolute()
        self.extensions = tuple(e.lower() for e in extensions)
        self.exclude = exclude
        self.extract = extract
        self.on_progress = on_progress
        self.failures: dict[str, str] = {}
        self.extracted = 0  # files the extractor ran on (not served from the cache)
        self._own_cache = cache is True  # a cache folder no other root shares
        self._used: set[str] = set()  # names of the cache entries this pass used
        if cache is True:
            digest = hashlib.sha256(os.fsencode(self.root)).hexdigest()[:12]
            self.cache_dir: Path | None = (
                cache_dir() / "documents" / f"{safe_name(self.root.name)}-{digest}"
            )
        else:
            self.cache_dir = Path(cache).expanduser() if cache else None

    @property
    def held(self) -> frozenset[str]:
        """Paths that failed this pass: their earlier index records are kept."""
        return frozenset(self.failures)

    @property
    def held_paths(self) -> frozenset[str]:
        """The same as full paths, which tell a file from one of that name elsewhere."""
        return frozenset(str(self.root / rel) for rel in self.failures)

    # ----- the folder walk ------------------------------------------------ #

    def _excluded(self, rel: str) -> bool:
        return bool(self.exclude and self.exclude(rel))

    def _paths(self) -> list[str]:
        """Relative paths of the documents to read, sorted, ``exclude`` applied first."""
        if not self.root.is_dir():
            raise DocumentExtractionError(
                f"{self.root} is not a folder this process can read"
            )

        def unreadable(error: OSError):
            raise DocumentExtractionError(
                f"cannot read {error.filename}: {error}"
            ) from error

        found = []
        # Symlinked folders are not entered. A folder that cannot be listed stops the
        # build: skipping it would drop its documents from the index.
        for base, dirs, files in os.walk(self.root, onerror=unreadable):
            rel_base = Path(base).relative_to(self.root).as_posix()
            prefix = "" if rel_base == "." else rel_base + "/"
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".") and not self._excluded(f"{prefix}{d}/")
            )
            for name in sorted(files):
                rel = prefix + name
                if (
                    name.lower().endswith(self.extensions)
                    and not name.startswith(".")
                    and not os.path.islink(os.path.join(base, name))
                    and not self._excluded(rel)
                ):
                    found.append(rel)
        return found

    def _listed(self, rel: str) -> bool:
        """Whether ``rel`` is a document the walk would list (without walking)."""
        parts = Path(rel).parts
        if (
            not parts
            or Path(rel).is_absolute()
            or ".." in parts
            or "." in parts
            or rel != "/".join(parts)  # one spelling per file: no ``a//b`` or ``a\\b``
        ):
            return False
        if any(p.startswith(".") for p in parts) or not rel.lower().endswith(
            self.extensions
        ):
            return False
        if self._excluded(rel) or any(
            self._excluded("/".join(parts[:i]) + "/") for i in range(1, len(parts))
        ):
            return False
        path = self.root / rel
        return path.is_file() and not any(
            (self.root.joinpath(*parts[: i + 1])).is_symlink()
            for i in range(len(parts))
        )

    # ----- the cache ------------------------------------------------------ #

    def _cache_file(self, rel: str, stat: os.stat_result) -> Path | None:
        if self.cache_dir is None:
            return None
        key = os.fsencode(
            f"{CACHE_VERSION}\0{self.root}\0{rel}\0{stat.st_size}\0{stat.st_mtime_ns}"
        )
        return self.cache_dir / f"{hashlib.sha256(key).hexdigest()}.json"

    def _read_cache(self, cached: Path) -> dict | None:
        """The entry at ``cached``, or ``None`` (a miss) when absent or unreadable."""
        try:
            entry = json.loads(cached.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return entry if isinstance(entry, dict) and "text" in entry else None

    def _write_cache(self, cached: Path, rel: str, text: str | None) -> None:
        """Atomically, under a name no concurrent build shares."""
        cached.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=cached.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"root": str(self.root), "path": rel, "text": text}, f)
        os.replace(tmp, cached)  # a killed run never leaves a half-written entry

    def _prune_cache(self, current: set[str]) -> None:
        """Drop the entries of this folder's files that are gone or changed since.

        ``current`` names the entries the pass used, which are not read again. An entry
        of an excluded file that is still there stays (another corpus may read it), and
        so does one of another folder sharing the cache.
        """
        if self.cache_dir is None or not self.cache_dir.is_dir():
            return
        for cached in self.cache_dir.glob("*.json"):
            if cached.name in current:
                continue
            entry = self._read_cache(cached) or {}
            rel = entry.get("path")
            # An entry written before the root was recorded: the default cache folder
            # holds one root, another one cannot be told.
            root = entry.get("root", str(self.root) if self._own_cache else None)
            if not rel or root != str(self.root):
                continue
            try:
                latest = self._cache_file(rel, (self.root / rel).stat())
            except (FileNotFoundError, NotADirectoryError):
                if rel in self.failures:  # listed, then gone: a volume unmounted?
                    continue
                latest = None
            except OSError:  # cannot tell
                continue
            if latest is None or latest.name != cached.name:
                try:
                    cached.unlink()
                except OSError:  # gone already, or open elsewhere on Windows
                    pass

    def _text_of(self, rel: str) -> str | None:
        """The text of ``rel`` (cached or extracted); ``None`` and a failure on error.

        A missing converter (``ImportError``) is not a file's failure and propagates. A
        document with no text is remembered, so a scanned PDF is not read again; an
        error is not (it may be transient).
        """
        path = self.root / rel
        try:
            stat = path.stat()
            cached = self._cache_file(rel, stat)
            if cached is not None:
                self._used.add(cached.name)
            entry = (
                self._read_cache(cached)
                if cached is not None and cached.is_file()
                else None
            )
            if entry is not None:
                text = entry["text"]
            else:
                text = self.extract(path)
                self.extracted += 1
                if cached is not None:
                    self._write_cache(
                        cached, rel, text if text and text.strip() else None
                    )
            if not text or not text.strip():
                self.failures[rel] = "no text (a scanned or empty document)"
                return None
            return text
        except ImportError:
            raise
        except Exception as error:  # one bad file must not fail the build
            self.failures[rel] = f"{type(error).__name__}: {error}"[:300]
            return None

    # ----- the Mapping ---------------------------------------------------- #

    def __iter__(self) -> Iterator[str]:
        return iter(self._paths())

    def __len__(self) -> int:
        return len(self._paths())

    def __contains__(self, rel: object) -> bool:
        return isinstance(rel, str) and self._listed(rel)

    def __getitem__(self, rel: str) -> str:
        if not self._listed(rel):
            raise KeyError(rel)
        text = self._text_of(rel)
        if text is None:
            raise KeyError(f"{rel}: {self.failures.get(rel, 'unreadable')}")
        return text

    def items(self) -> Iterator[tuple[str, str]]:
        """``(relative path, text)`` for every readable document, with progress.

        Raises :class:`DocumentExtractionError` after the last file when there were
        documents and none could be read: a build must not prune an index over that.
        """
        self.failures = {}
        self._used = set()
        paths = self._paths()
        yielded = 0
        for done, rel in enumerate(paths, 1):
            text = self._text_of(rel)
            if self.on_progress:
                try:
                    self.on_progress(done, len(paths), rel)
                except Exception as error:
                    warnings.warn(
                        f"on_progress raised {error!r}; ignored", stacklevel=2
                    )
            if text is not None:
                yielded += 1
                yield rel, text
        if paths:  # an empty folder may be a volume that is not mounted
            self._prune_cache(self._used)
        if paths and not yielded:
            reasons = sorted({r.split(":")[0] for r in self.failures.values()})[:3]
            raise DocumentExtractionError(
                f"none of the {len(paths)} documents under {self.root} could be read "
                f"({'; '.join(reasons)}): see DocumentTexts.failures"
            )
