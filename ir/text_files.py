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
  under another root is another file. With it, ``held`` is only for records without a path;
- ``lost_links``: ``{name: reason}``, links that cannot be followed. ``held_paths`` has
  them, and they are reported only when the index holds something of them;
- ``left_out``: folders that the corpus is told not to take, which a run counts;
- ``root``: the folder that the ids are relative to, unless they are written in the files;
- ``unlisted_root``: why the whole folder could not be listed (it is not there, say), or
  ``None``. A ``full`` build then fails if the index holds anything, and is an empty one
  if not.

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
from collections.abc import Callable, Collection, Container, Iterator, Mapping
from pathlib import Path

#: A pass that could not read more than this share of the files is a failed one.
MAX_UNREAD_SHARE = 0.5

#: Skipped files that a report names; the others are counted.
MAX_NAMED = 10

#: Characters kept of the reason a file could not be read.
_MAX_REASON = 300


class TextFolder(Mapping):
    """``{path relative to root: text}`` of the files under ``root`` that ``keep`` accepts.

    Files and folders whose name starts with a dot are left out; links are followed. Of the
    last listing, by relative path and with the reason: ``unlisted``, the folders it could
    not list (``""`` is ``root`` itself), and ``lost_links``, those it could not follow.

    With ``exclude_nested_repos``, a folder under ``root`` that holds a ``.git`` (a folder,
    or the file of a worktree) is left out whole; ``left_out`` names those of the last
    listing.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        keep: Callable[[str], bool],
        exclude_nested_repos: bool = False,
    ):
        import dol

        self.root = Path(root)
        self.keep = keep
        self.exclude_nested_repos = exclude_nested_repos
        self.left_out: list[str] = []
        self.unlisted: dict[str, str] = {}
        self.lost_links: dict[str, str] = {}
        self._texts = dol.TextFiles(str(root))

    def __iter__(self) -> Iterator[str]:
        self.unlisted, self.lost_links, self.left_out = {}, {}, []
        yield from self._files_of("")

    def _files_of(self, folder: str) -> Iterator[str]:
        """The files in ``folder`` (relative to the root) and in the folders under it."""
        try:
            with os.scandir(self.root / folder) as found:
                entries = list(found)
        except OSError as error:
            gone = not folder and isinstance(error, FileNotFoundError)
            self.unlisted[folder] = "no such folder" if gone else _reason(error)
            return
        if folder and self.exclude_nested_repos:
            if any(entry.name == ".git" for entry in entries):
                self.left_out.append(folder)
                return
        for entry in entries:
            if entry.name.startswith("."):
                continue
            name = os.path.join(folder, entry.name)
            try:
                is_folder, is_file = entry.is_dir(), entry.is_file()
                if not is_folder and not is_file and _is_link(entry):
                    os.stat(entry.path)
            except OSError as error:
                if _is_link(entry):
                    self.lost_links[name] = (
                        "a link that leads nowhere"
                        if isinstance(error, FileNotFoundError)
                        else _reason(error)
                    )
                    continue
                if not self.keep(name):  # a folder, maybe
                    self.unlisted[name] = _reason(error)
                is_folder, is_file = False, True  # reading it will tell
            if is_folder:
                yield from self._files_of(name)
            elif is_file and self.keep(name):
                yield name

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.keep(name) and name in self._texts

    def __getitem__(self, name: str) -> str:
        if not self.keep(name):
            raise KeyError(name)
        return self._texts[name]


def _is_link(entry: os.DirEntry) -> bool:
    try:
        return entry.is_symlink()
    except OSError:  # a file system that does not say it with the name
        return False


class _HeldPaths(Container):
    """The ``files`` (full paths), and what ``keep`` accepts of ``root`` at or under ``places``."""

    def __init__(self, files, *, root: Path, places, keep: Callable[[str], bool]):
        self.files, self.places = frozenset(files), frozenset(places)
        self.root, self.keep = root, keep

    def __contains__(self, path: object) -> bool:
        if path in self.files:
            return True
        try:
            name = Path(path).relative_to(self.root)
        except (TypeError, ValueError):  # no path, or one of another folder
            return False
        return any(str(p) in self.places for p in (name, *name.parents)) and bool(
            self.keep(str(name))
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
        self.left_out: tuple[str, ...] = ()
        self.lost_links: dict[str, str] = {}
        self._unread: dict[str, str] = {}
        self._unlisted: dict[str, str] = {}

    @property
    def held_paths(self) -> Container[str]:
        """What the last pass could not read: the earlier index records of it stay."""
        return _HeldPaths(
            (str(self.root / name) for name in self._unread),
            root=self.root,
            # (what could not be read as a file may be a folder)
            places={*self._unlisted, *self.lost_links, *self._unread},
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
        self._unlisted, self.lost_links = {}, {}
        n_files = 0
        for name in self.files:
            n_files += 1
            try:
                name.encode()  # an id that cannot be stored (a name of other bytes)
                text = self.files[name]
            except (KeyError, OSError, ValueError) as error:
                unread[name] = _reason(error)
                continue
            yield name, text
        self._unlisted = dict(getattr(self.files, "unlisted", {}))
        self.lost_links = dict(getattr(self.files, "lost_links", {}))
        self.left_out = tuple(getattr(self.files, "left_out", ()))
        self.failures = unread | {
            os.path.join(folder or str(self.root), ""): reason
            for folder, reason in self._unlisted.items()
        }
        if len(unread) > self.max_unread_share * n_files:
            raise RuntimeError(
                f"{len(unread)} of {n_files} files cannot be read, so nothing is "
                f"removed from the index:\n{_listed(unread, MAX_NAMED)}"
            )


class TextRecords(dict):
    """The records made of the files of ``texts``, and which of these could not be read."""

    def __init__(self, records: Mapping[str, dict], *, texts: ReadableTexts):
        super().__init__(records)
        self.failures = dict(texts.failures)
        self.lost_links = dict(texts.lost_links)
        self.left_out = texts.left_out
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


def describe_incomplete(
    artifacts: Mapping[str, str], *, max_named: int = MAX_NAMED
) -> str:
    """How many artifacts lack a synopsis that was asked for, and why for the first ones.

    >>> print(describe_incomplete({"a.md": "TimeoutError: no answer"}))
    1 synopsis not written (the next build tries again):
      a.md: TimeoutError: no answer
    """
    n = len(artifacts)
    what = f"{n} synops{'is' if n == 1 else 'es'}"
    return (
        f"{what} not written (the next build tries again):\n"
        f"{_listed(artifacts, max_named)}"
    )


def describe_left_out(folders: Collection[str]) -> str:
    """How many nested git repositories a build left out.

    >>> describe_left_out(["tools/viewer", "old"])
    '2 nested git repositories left out'
    """
    n = len(folders)
    return f"{n} nested git {'repository' if n == 1 else 'repositories'} left out"


def _listed(failures: Mapping[str, str], max_named: int) -> str:
    """One line for each of the first ``max_named``, and how many more there are."""
    lines = [f"  {name}: {failures[name]}" for name in sorted(failures)[:max_named]]
    if len(failures) > len(lines):
        lines.append(f"  and {len(failures) - len(lines)} more")
    return "\n".join(lines)
