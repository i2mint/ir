"""A folder of text files as a corpus reads it: a file that cannot be read is skipped and named.

:class:`ReadableTexts` stands between a mapping of files (:class:`TextFolder`) and a build.
A pass over its ``items()`` gives every file that can be read and notes the others in
``failures``: bytes that are not UTF-8, no permission, a file gone since the folder was
listed, a sub-folder that cannot be listed. When most files cannot be read the cause is not
a file, so the pass ends in an error, and the build removes nothing from the index.

A scope tells a build what it could not read by these attributes, all optional
(:class:`ir.documents.DocumentTexts` has some too):

- ``failures``: ``{name: reason}``, what is reported as skipped (a folder's name ends with
  the separator of the system);
- ``held``: ids of artifacts whose earlier records are to stay;
- ``held_paths``: the same by the ``path`` stored with them, as a container to ask with
  ``in``. A file is known by it also when its id is a field written in it, and the same name
  under another root is another file;
- ``root``: the folder that the ids are relative to, unless they are written in the files;
- ``unlisted_root``: why the whole folder could not be listed (it is not there, say), or
  ``None``. A build then fails if the index holds anything, and is an empty one if not.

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

import os
import stat
from collections.abc import Callable, Container, Iterator, Mapping
from pathlib import Path

#: A pass that could not read more than this share of the files is a failed one.
MAX_UNREAD_SHARE = 0.5

#: Skipped files that a report names; the others are counted.
MAX_NAMED = 10

#: Characters kept of the reason a file could not be read.
_MAX_REASON = 300


class TextFolder(Mapping):
    """``{path relative to root: text}`` of the files under ``root`` that ``keep`` accepts.

    Files and folders whose name starts with a dot are left out; links are followed.
    ``unlisted`` is ``{relative path: reason}`` of the folders that the last listing could
    not list, ``""`` being ``root`` itself.
    """

    def __init__(self, root: str | Path, *, keep: Callable[[str], bool]):
        import dol

        self.root = Path(root)
        self.keep = keep
        self.unlisted: dict[str, str] = {}
        self._texts = dol.TextFiles(str(root))

    def __iter__(self) -> Iterator[str]:
        self.unlisted = {}
        for base, folders, names in os.walk(
            self.root, onerror=self._note_unlisted, followlinks=True
        ):
            folders[:] = [name for name in folders if not name.startswith(".")]
            folder = self._name_of(base)
            for name in names:
                key = os.path.join(folder, name)
                if (
                    not name.startswith(".")
                    and self.keep(key)
                    and _may_be_a_file(os.path.join(base, name))
                ):
                    yield key

    def _name_of(self, folder: str) -> str:
        """``folder`` relative to the root; ``""`` for the root."""
        name = os.path.relpath(folder, self.root)
        return "" if name == os.curdir else name

    def _note_unlisted(self, error: OSError) -> None:
        folder = self._name_of(error.filename)
        gone = not folder and isinstance(error, FileNotFoundError)
        self.unlisted[folder] = "no such folder" if gone else _reason(error)

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.keep(name) and name in self._texts

    def __getitem__(self, name: str) -> str:
        if not self.keep(name):
            raise KeyError(name)
        return self._texts[name]


def _may_be_a_file(path: str) -> bool:
    """Whether ``path`` is a file, or something that reading it will have to tell."""
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except PermissionError:
        return True
    except (OSError, ValueError):  # a link that leads nowhere, or gone by now
        return False


class _HeldPaths(Container):
    """The paths of the ``files`` under ``root``, and of what ``keep`` accepts in ``folders``."""

    def __init__(self, root: Path, *, files, folders, keep: Callable[[str], bool]):
        self.root, self.keep = root, keep
        self.files, self.folders = frozenset(files), frozenset(folders)

    def __contains__(self, path: object) -> bool:
        try:
            name = Path(path).relative_to(self.root)
        except (TypeError, ValueError):  # no path, or one of another folder
            return False
        return str(name) in self.files or (
            any(str(folder) in self.folders for folder in name.parents)
            and self.keep(str(name))
        )


class ReadableTexts(Mapping):
    """``files``, but ``items()`` leaves out what cannot be read and notes it in ``failures``.

    ``files`` are named relative to ``root``; a :class:`TextFolder` also tells which
    folders it could not list. ``failures`` is of the last pass. Asking for one file by
    name still raises its error.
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
        self._unread: dict[str, str] = {}
        self._unlisted: dict[str, str] = {}

    @property
    def held_paths(self) -> Container[str]:
        """What the last pass could not read: the earlier index records of it stay."""
        return _HeldPaths(
            self.root,
            files=self._unread,
            folders=self._unlisted,
            keep=getattr(self.files, "keep", lambda _name: True),
        )

    @property
    def unlisted_root(self) -> str | None:
        """Why the last pass could not list ``root`` at all, if it could not."""
        reason = self._unlisted.get("")
        return reason and f"{self.root}: {reason}"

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
        self.failures = self._unread = unread = {}
        self._unlisted = {}
        n_files = 0
        for name in self.files:
            n_files += 1
            try:
                text = self.files[name]
            except (KeyError, OSError, ValueError) as error:
                unread[name] = _reason(error)
                continue
            yield name, text
        self._unlisted = dict(getattr(self.files, "unlisted", {}))
        self.failures = unread | {
            os.path.join(folder or str(self.root), ""): reason
            for folder, reason in self._unlisted.items()
        }
        if len(unread) > self.max_unread_share * n_files:
            raise RuntimeError(
                f"{len(unread)} of {n_files} files cannot be read, so nothing is "
                f"removed from the index:\n{_listed(unread, MAX_NAMED)}"
            )


class FrontMatterTexts(dict):
    """The records made of the files of ``texts``, and which of these could not be read."""

    def __init__(self, records: Mapping[str, dict], *, texts: ReadableTexts):
        super().__init__(records)
        self.failures = dict(texts.failures)
        self.held_paths = texts.held_paths
        self.root = texts.root
        self.unlisted_root = texts.unlisted_root


def _reason(error: Exception) -> str:
    """What went wrong, on one line. ``dol`` raises every error of a file as a ``KeyError``."""
    if isinstance(error, KeyError) and error.__context__ is not None:
        error = error.__context__
    return " ".join(f"{type(error).__name__}: {error}".split())[:_MAX_REASON]


def describe_skipped(failures: Mapping[str, str], *, max_named: int = MAX_NAMED) -> str:
    """How many files and folders were skipped, and the first ``max_named`` with their reasons.

    >>> print(describe_skipped({"a.md": "OSError: x", "b.md": "OSError: y"}, max_named=1))
    2 files skipped (they cannot be read):
      a.md: OSError: x
      and 1 more
    """
    n_folders = sum(name.endswith(os.sep) for name in failures)
    counts = {"file": len(failures) - n_folders, "folder": n_folders}
    what = " and ".join(f"{n} {k}{'s' * (n != 1)}" for k, n in counts.items() if n)
    they = "it" if len(failures) == 1 else "they"
    return f"{what} skipped ({they} cannot be read):\n{_listed(failures, max_named)}"


def _listed(failures: Mapping[str, str], max_named: int) -> str:
    """One line for each of the first ``max_named``, and how many more there are."""
    lines = [f"  {name}: {failures[name]}" for name in sorted(failures)[:max_named]]
    if len(failures) > len(lines):
        lines.append(f"  and {len(failures) - len(lines)} more")
    return "\n".join(lines)
