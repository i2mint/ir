"""A folder of PDF and Office documents as a mapping of ``relative path -> text``.

:class:`DocumentTexts` is what :meth:`ir.CorpusSource.from_documents` indexes, the way
``from_files`` indexes a folder of text files. Three things set it apart from a plain
file mapping:

- **Extraction is a seam.** ``extract(path) -> text`` defaults to :func:`default_extract`
  (``contaix.bytes_to_markdown``, imported on first use, so ``import ir`` stays light);
  pass your own to use another converter. No LLM is involved.
- **Extracted text is cached outside the indexed folder** (under ``ir``'s cache
  directory by default), keyed by path, size and modification time, so a rebuild
  re-extracts only the files that changed.
- **A file that cannot be read does not fail the build.** A scanned PDF with no text, a
  password-protected file or a corrupt one is skipped and listed in
  :attr:`DocumentTexts.failures` with the reason.

``exclude`` is applied to folders and files by their path relative to the root, before
anything inside is opened, so an excluded folder is never read.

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
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from .config import cache_dir, safe_name

DFLT_EXTENSIONS = (".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".odt", ".rtf", ".epub")

#: Bump when the cached text's shape changes, so old entries are not reused.
CACHE_VERSION = "1"


def default_extract(path: Path) -> str:
    """The text of the document at ``path``, as markdown (``contaix.bytes_to_markdown``).

    Raises ``ImportError`` with the install hint when ``contaix`` is missing.
    """
    try:
        from contaix import bytes_to_markdown
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError(
            "extracting PDF and Office documents needs `contaix`: "
            "pip install ir[documents]  (or pass extract=)"
        ) from error
    return bytes_to_markdown(path.read_bytes(), key=path.name)


class DocumentTexts(Mapping):
    """``{relative path: extracted text}`` over a folder tree; text is extracted lazily.

    Args:
        root: the folder to read.
        extensions: file suffixes to take (case-insensitive).
        exclude: ``relative_path -> bool``; true for a folder or file to skip. A folder
            is tested before it is entered.
        extract: ``Path -> str``; see :func:`default_extract`.
        cache: ``True`` for the default cache folder, a path for another one, ``False``
            for none.
        on_progress: ``(done, total, relative_path)`` called after each file.

    ``failures`` maps the relative path of each file that could not be extracted (or
    that held no text) to the reason; it fills as the mapping is read.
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
        if cache is True:
            digest = hashlib.sha256(str(self.root).encode()).hexdigest()[:12]
            self.cache_dir: Path | None = (
                cache_dir() / "documents" / f"{safe_name(self.root.name)}-{digest}"
            )
        else:
            self.cache_dir = Path(cache).expanduser() if cache else None

    # ----- the folder walk ------------------------------------------------ #

    def _paths(self) -> list[str]:
        """Relative paths of the documents to read, sorted, ``exclude`` applied first."""
        found = []
        for base, dirs, files in os.walk(self.root):
            rel_base = Path(base).relative_to(self.root).as_posix()
            rel_base = "" if rel_base == "." else rel_base

            def join(name, rel_base=rel_base):
                return f"{rel_base}/{name}" if rel_base else name

            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and not (self.exclude and self.exclude(join(d)))
            )
            for name in sorted(files):
                rel = join(name)
                if name.lower().endswith(self.extensions) and not name.startswith("."):
                    if not (self.exclude and self.exclude(rel)):
                        found.append(rel)
        return found

    def _listed(self, rel: str) -> bool:
        """Whether ``rel`` is a document the walk would list (without walking)."""
        parts = Path(rel).parts
        if not parts or Path(rel).is_absolute() or ".." in parts:
            return False
        if any(p.startswith(".") for p in parts) or not rel.lower().endswith(
            self.extensions
        ):
            return False
        if self.exclude:
            prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
            if any(self.exclude(pre) for pre in prefixes):
                return False
        return (self.root / rel).is_file()

    # ----- the cache ------------------------------------------------------ #

    def _cache_file(self, rel: str, stat: os.stat_result) -> Path | None:
        if self.cache_dir is None:
            return None
        key = f"{CACHE_VERSION}\0{rel}\0{stat.st_size}\0{stat.st_mtime_ns}"
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def _text_of(self, rel: str) -> str | None:
        """The text of ``rel`` (cached or extracted); ``None`` and a failure on error."""
        path = self.root / rel
        try:
            stat = path.stat()
            cached = self._cache_file(rel, stat)
            if cached is not None and cached.is_file():
                return json.loads(cached.read_text(encoding="utf-8"))["text"]
            text = self.extract(path)
            self.extracted += 1
            if not text or not text.strip():
                self.failures[rel] = "no text (a scanned or empty document)"
                return None
            if cached is not None:
                cached.parent.mkdir(parents=True, exist_ok=True)
                tmp = cached.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps({"path": rel, "text": text}), encoding="utf-8"
                )
                os.replace(
                    tmp, cached
                )  # a killed run never leaves a half-written entry
            return text
        except Exception as error:  # one bad file must not fail the build
            self.failures[rel] = f"{type(error).__name__}: {error}"[:300]
            return None

    # ----- the Mapping ---------------------------------------------------- #

    def __iter__(self) -> Iterator[str]:
        return iter(self._paths())

    def __len__(self) -> int:
        return len(self._paths())

    def __getitem__(self, rel: str) -> str:
        if not self._listed(rel):
            raise KeyError(rel)
        text = self._text_of(rel)
        if text is None:
            raise KeyError(f"{rel}: {self.failures.get(rel, 'unreadable')}")
        return text

    def items(self) -> Iterator[tuple[str, str]]:
        """``(relative path, text)`` for every readable document, with progress."""
        paths = self._paths()
        for done, rel in enumerate(paths, 1):
            text = self._text_of(rel)
            if self.on_progress:
                self.on_progress(done, len(paths), rel)
            if text is not None:
                yield rel, text
