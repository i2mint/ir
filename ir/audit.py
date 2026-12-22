"""What each corpus holds: which folders, and what should not be in it.

A search can put anything indexed in front of an assistant, which may pass it on.
:func:`audit_corpus` lets the owner see the reach of a corpus: artifacts per folder,
artifacts under a folder the exclude file names (indexed before it was listed), and
artifacts whose indexed text holds something shaped like a secret. The build redacts
the known formats with the same patterns, so finding none of those says little: a second,
broader detector (:func:`~ir.secret_scan.suspect_kinds`) lists what a person should look at.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from .config import excluded_patterns
from .find import LOCAL_PATH_KEYS, open_built_corpus
from .secret_scan import (
    LOCATION_KEYS,
    mask_random_strings,
    redact_location,
    secret_kinds,
    REDACTED_MARK,
    suspect_kinds,
)
from .sources import _is_under_excluded, _projects_root

#: Folder levels shown: ``<letter>/<repo>`` under the projects folder.
DFLT_DEPTH = 2

#: Suspects printed per corpus; ``AuditReport.suspects`` holds them all.
MAX_SHOWN_SUSPECTS = 20

#: Label of artifacts that record no local file.
NO_PATH = "(no local path)"


@dataclass(frozen=True)
class AuditReport:
    """One corpus: artifact counts by folder, and the artifacts to look at.

    ``excluded``, ``secrets`` and ``suspects`` name an artifact by a label fit to print:
    its id, with what looks like a secret masked, and a hash when two labels are the
    same. ``ids`` gives the id behind each label. It may hold a secret, so neither
    ``str`` nor ``repr`` shows it; ``dataclasses.asdict`` does.
    """

    name: str
    built: bool = True
    artifacts: int = 0
    folders: dict[str, int] = field(default_factory=dict)
    excluded: list[str] = field(default_factory=list)
    secrets: dict[str, list[str]] = field(default_factory=dict)
    suspects: dict[str, list[str]] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict, repr=False)

    def __str__(self) -> str:
        if not self.built:
            return f"{self.name}: not built here"
        lines = [f"{self.name}: {self.artifacts} artifacts"]
        lines += [f"  {n:>6}  {folder}" for folder, n in self.folders.items()]
        if self.excluded:
            lines.append(
                f"  {len(self.excluded)} under an excluded folder "
                f"(remove with `ir build {self.name}`):"
            )
            lines += [f"    {id_}" for id_ in self.excluded]
        lines.append(
            f"  {len(self.secrets)} with a secret-shaped string (known patterns only)"
        )
        lines += [f"    {i}: {', '.join(k)}" for i, k in self.secrets.items()]
        if self.suspects:
            lines.append(
                f"  {len(self.suspects)} to look at (broad rules, so expect false alarms)"
            )
            shown = list(self.suspects.items())[:MAX_SHOWN_SUSPECTS]
            lines += [f"    {i}: {', '.join(k)}" for i, k in shown]
            if len(self.suspects) > len(shown):
                lines.append(
                    f"    ... and {len(self.suspects) - len(shown)} more "
                    f"(ir.audit.audit_corpus({self.name!r}).suspects holds them all)"
                )
        if any(shown != id_ for shown, id_ in self.ids.items()):
            lines.append(
                f"  some ids above are masked: ir.audit.audit_corpus({self.name!r}).ids "
                f"gives the real ones"
            )
        return "\n".join(lines)


def _folder_of(path: str | None, *, root: Path | None, depth: int) -> str:
    """The first ``depth`` folders of ``path``, under the projects root or home."""
    if not path:
        return NO_PATH
    folder = Path(path) if Path(path).is_dir() else Path(path).parent
    for base, prefix in ((root, ""), (Path.home(), "~/")):
        if base is not None and folder.is_relative_to(base):
            parts = folder.relative_to(base).parts[:depth]
            return prefix + "/".join(parts) if parts else prefix or "."
    return folder.as_posix()


def _label(
    text: str,
    *,
    scan: Callable[[str], list[str]],
    suspect: Callable[[str], list[str]] | None,
) -> str:
    """An id or a folder ready to print: a title or a path can hold a secret itself.

    It is hidden whole when ``scan`` finds something that redacting does not take out.
    """
    redacted = redact_location(text)
    # taking one secret out can break up the next, which then stays: go by the marks
    left = {k for k in secret_kinds(text) if f"[{REDACTED_MARK} {k}]" not in redacted}
    is_left = bool((set(scan(text)) - set(secret_kinds(text))) | left)
    if is_left or _suspects_in_id(text, suspect=suspect):
        return f"(not shown: it may hold a secret; sha1 {_digest(text)})"
    return mask_random_strings(redacted)


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]


def _suspects_in_id(id_: str, *, suspect) -> list[str]:
    """What ``suspect`` finds in an id, where a random string is normal."""
    return [k for k in (suspect(id_) if suspect else []) if k != "random-string"]


def _unique_labels(
    ids: Iterable[str], *, label: Callable[[str], str]
) -> dict[str, str]:
    """``{id: label}``; ids that share a label get a hash each, the same on every run.

    >>> _unique_labels(["a1", "a2", "b1"], label=lambda id_: id_[0])
    {'a1': 'a (sha1 f29bc91bbdab)', 'a2': 'a (sha1 b9f85daa6f83)', 'b1': 'b'}
    """
    labels = {id_: label(id_) for id_ in sorted(ids)}
    shared = Counter(labels.values())
    return {
        id_: f"{shown} (sha1 {_digest(id_)})" if shared[shown] > 1 else shown
        for id_, shown in labels.items()
    }


def _shown(
    found: Mapping[str, set[str]], *, labels: Mapping[str, str]
) -> dict[str, list[str]]:
    """``{label: kinds}`` ready to print."""
    return dict(sorted((labels[id_], sorted(kinds)) for id_, kinds in found.items()))


def audit_corpus(
    name: str,
    *,
    depth: int = DFLT_DEPTH,
    projects_root: str | Path | None = None,
    patterns: Iterable[str] | None = None,
    open_corpus: Callable[[str], Any | None] = open_built_corpus,
    scan: Callable[[str], list[str]] = secret_kinds,
    suspect: Callable[[str], list[str]] | None = suspect_kinds,
) -> AuditReport:
    """Audit the built corpus ``name``. Reads every record; writes nothing.

    ``scan`` names the secrets of known formats; ``suspect`` the broader finds for a
    person to look at (``None`` skips them). ``suspect`` is not given the paths and
    links of a record's metadata, whose slugs and ids look random. In the ids and folders
    of the report (``scan`` is given each of those too), what a rule takes for a secret
    is masked; ``AuditReport.ids`` leads from a masked id back to the real one.
    """
    corpus = open_corpus(name)
    if corpus is None:
        return AuditReport(name, built=False)
    try:
        root = Path(projects_root) if projects_root else _projects_root()
    except RuntimeError:  # no projects folder on this machine
        root = None
    patterns = list(excluded_patterns() if patterns is None else patterns)
    paths: dict[str, str | None] = {}
    secrets: dict[str, set[str]] = {}
    suspects: dict[str, set[str]] = {}
    _ids, metas = corpus.store.metas()
    for meta in metas:
        id_ = meta.get("artifact_id", "")
        extra = meta.get("metadata") or {}
        paths.setdefault(
            id_, next((extra[k] for k in LOCAL_PATH_KEYS if extra.get(k)), None)
        )
        found = scan(f"{id_}\n{meta.get('text', '')}\n{extra}")
        if found:
            secrets.setdefault(id_, set()).update(found)
        if suspect:
            values = [f"{k}: {v}" for k, v in extra.items() if k not in LOCATION_KEYS]
            found = suspect("\n".join([meta.get("text", ""), *values]))
            if found := [*found, *_suspects_in_id(id_, suspect=suspect)]:
                suspects.setdefault(id_, set()).update(found)
    label = partial(_label, scan=scan, suspect=suspect)
    folders = Counter(_folder_of(p, root=root, depth=depth) for p in paths.values())
    shown_folders: Counter = Counter()  # two folders can redact to the same label
    for folder, n in folders.items():
        shown_folders[label(folder)] += n
    excluded = {
        id_
        for id_, path in paths.items()
        if path and _is_under_excluded(Path(path), patterns, root=root)
    }
    labels = _unique_labels({*excluded, *secrets, *suspects}, label=label)
    return AuditReport(
        name,
        artifacts=len(paths),
        folders=dict(sorted(shown_folders.items(), key=lambda kv: (-kv[1], kv[0]))),
        excluded=sorted(labels[id_] for id_ in excluded),
        secrets=_shown(secrets, labels=labels),
        suspects=_shown(suspects, labels=labels),
        ids={shown: id_ for id_, shown in labels.items()},
    )
