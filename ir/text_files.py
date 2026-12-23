"""A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.

:class:`ReadableTexts` stands between a mapping of files (``dol.TextFiles``) and a build. A
pass over its ``items()`` gives every file that can be read and notes the others in
``failures``: bytes that are not UTF-8, no permission, a file gone since the folder was
listed. When most files cannot be read the cause is not a file, so the pass ends in an
error, and the build removes nothing from the index.

A scope tells a build what it could not read by these attributes, all optional
(:class:`ir.documents.DocumentTexts` has them too):

- ``failures``: ``{name: reason}``, what is reported as skipped;
- ``held``: ids of artifacts whose earlier records are to stay;
- ``held_paths``: the same by the ``path`` stored with them. A file is known by it also when
  its id is a field written in it, and the same name under another root is another file.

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
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

#: A pass that could not read more than this share of the files is a failed one.
MAX_UNREAD_SHARE = 0.5

#: Skipped files that a report names; the others are counted.
MAX_NAMED = 10

#: Characters kept of the reason a file could not be read.
_MAX_REASON = 300


class ReadableTexts(Mapping):
    """``files``, but ``items()`` leaves out what cannot be read and notes it in ``failures``.

    ``files`` are named relative to ``root``. ``failures`` is of the last pass. Asking for
    one file by name still raises its error.
    """

    def __init__(
        self,
        files: Mapping[str, str],
        *,
        root: str | Path,
        max_unread_share: float = MAX_UNREAD_SHARE,
    ):
        self.files = files
        self.root = Path(root)
        self.max_unread_share = max_unread_share
        self.failures: dict[str, str] = {}

    @property
    def held_paths(self) -> frozenset[str]:
        """Files that the last pass could not read: their earlier index records stay."""
        return frozenset(str(self.root / name) for name in self.failures)

    def __iter__(self) -> Iterator[str]:
        return iter(self.files)

    def __len__(self) -> int:
        return len(self.files)

    def __contains__(self, name: object) -> bool:
        return name in self.files

    def __getitem__(self, name: str) -> str:
        return self.files[name]

    def items(self) -> Iterator[tuple[str, str]]:
        """``(name, text)`` of each file that can be read.

        Raises ``RuntimeError`` after the last one when most could not be.
        """
        self.failures = {}
        n_files = 0
        for name in self.files:
            n_files += 1
            try:
                text = self.files[name]
            except (KeyError, OSError, ValueError) as error:
                self.failures[name] = _reason(error)
                continue
            yield name, text
        if len(self.failures) > self.max_unread_share * n_files:
            raise RuntimeError(
                f"{len(self.failures)} of {n_files} files cannot be read, so nothing is "
                f"removed from the index:\n{_listed(self.failures, MAX_NAMED)}"
            )


class FrontMatterTexts(dict):
    """The records made of the files of ``texts``, and which of these could not be read."""

    def __init__(self, records: Mapping[str, dict], *, texts: ReadableTexts):
        super().__init__(records)
        self.failures = dict(texts.failures)
        self.held_paths = texts.held_paths


def _reason(error: Exception) -> str:
    """What went wrong, on one line. ``dol`` raises every error of a file as a ``KeyError``."""
    if isinstance(error, KeyError) and error.__context__ is not None:
        error = error.__context__
    return " ".join(f"{type(error).__name__}: {error}".split())[:_MAX_REASON]


def describe_skipped(failures: Mapping[str, str], *, max_named: int = MAX_NAMED) -> str:
    """How many files were skipped, and the first ``max_named`` with their reasons.

    >>> print(describe_skipped({"a.md": "OSError: x", "b.md": "OSError: y"}, max_named=1))
    2 files skipped (they cannot be read):
      a.md: OSError: x
      and 1 more
    """
    n = len(failures)
    which = "file skipped (it" if n == 1 else "files skipped (they"
    return f"{n} {which} cannot be read):\n{_listed(failures, max_named)}"


def _listed(failures: Mapping[str, str], max_named: int) -> str:
    """One line for each of the first ``max_named``, and how many more there are."""
    lines = [f"  {name}: {failures[name]}" for name in sorted(failures)[:max_named]]
    if len(failures) > len(lines):
        lines.append(f"  and {len(failures) - len(lines)} more")
    # A file name need not be valid text, and must not stop the report.
    return "\n".join(lines).encode("utf-8", "backslashreplace").decode("utf-8")
