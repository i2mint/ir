"""Corpus-coverage diagnostic — what's on disk vs. what's actually indexed.

Retrieval can only return what was indexed, and an ingestion gap is *silent*:
a whole folder of reports can be missing from the index with no error (a
non-recursive glob once dropped every doc in a ``research/`` / ``decisions/``
subtree — 29% of the corpus — invisibly). Back-translation evals cannot catch
this: their gold is drawn from what is *already* indexed, so an un-indexed doc
can never lower a metric. Coverage therefore needs its own check.

:func:`reports_coverage` **independently** walks the reports doc-trees on disk
(the raw ``*/*/docs`` and ``*/*/misc/docs`` files, plus pocket repos and root-level
``_name`` companions, before any filtering),
classifies each file with the same inclusion SSOT the ingestion walk uses
(:func:`ir.sources.report_exclude_reason`), and diffs the *should-be-indexed*
set against the built corpus's ledger — surfacing exactly the on-disk-but-absent
reports that a search would silently miss. :func:`packages_coverage` does the same
for the ``packages`` corpus (repo directories on disk vs. repos in the index), so
"the registry has no such package" can be told apart from "the registry is stale".
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from . import registry
from .config import excluded_patterns
from .index import open_corpus
from .sources import (
    DFLT_EXCLUDE_DIRS,
    _is_excluded,
    _is_under_excluded,
    _symlinks_last,
    _projects_root,
    package_repo_dirs,
    iter_extra_report_files,
    iter_report_doc_folders,
    report_exclude_reason,
    report_id,
)


@dataclass(frozen=True)
class CoverageReport:
    """Disk-vs-index coverage for a filesystem-backed corpus."""

    name: str
    on_disk: int
    indexed: int
    excluded: dict[str, int]
    missing: list[str] = field(default_factory=list)
    ledgered_no_records: list[str] = field(default_factory=list)

    @property
    def should_index(self) -> int:
        """On-disk files that pass the inclusion rule (indexed + missing)."""
        return self.indexed + len(self.missing)

    @property
    def coverage_ratio(self) -> float:
        """Fraction of should-index files that are actually indexed (1.0 = full)."""
        denom = self.should_index
        return 1.0 if denom == 0 else self.indexed / denom

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "on_disk": self.on_disk,
            "indexed": self.indexed,
            "should_index": self.should_index,
            "excluded": dict(self.excluded),
            "coverage_ratio": self.coverage_ratio,
            "missing": list(self.missing),
            "ledgered_no_records": list(self.ledgered_no_records),
        }

    def __str__(self) -> str:
        exc = ", ".join(f"{k}={v}" for k, v in sorted(self.excluded.items())) or "none"
        lines = [
            f"coverage[{self.name}]: {self.indexed}/{self.should_index} indexed "
            f"({self.coverage_ratio:.1%}); {self.on_disk} on disk, excluded: {exc}",
        ]
        if self.missing:
            lines.append(f"  {len(self.missing)} on disk but NOT indexed (rebuild?):")
            shown = self.missing[:20]
            lines += [f"    {m}" for m in shown]
            if len(self.missing) > len(shown):
                lines.append(f"    … and {len(self.missing) - len(shown)} more")
        else:
            lines.append("  ✓ every includable report on disk is indexed")
        if self.ledgered_no_records:
            lines.append(
                f"  {len(self.ledgered_no_records)} in the build ledger but with NO "
                "records (unsearchable; `ir build` re-embeds them):"
            )
            shown = self.ledgered_no_records[:20]
            lines += [f"    {m}" for m in shown]
            if len(self.ledgered_no_records) > len(shown):
                lines.append(
                    f"    … and {len(self.ledgered_no_records) - len(shown)} more"
                )
        return "\n".join(lines)


def reports_coverage(
    name: str = "reports",
    *,
    projects_root: str | Path | None = None,
    indexed_ids: Iterable[str] | None = None,
    exclude_dirs: Iterable[str] = DFLT_EXCLUDE_DIRS,
    extra_roots: Iterable | None = None,
) -> CoverageReport:
    """Diff the reports docs tree on disk against the built ``name`` corpus.

    Walks every ``*/*/docs`` and ``*/*/misc/docs`` folder recursively (raw, no
    filtering), classifies each ``*.md`` with the shared inclusion SSOT, and
    reports how many *includable* reports are indexed vs. silently missing. A
    ``coverage_ratio`` below 1.0 means on-disk reports are absent from the index —
    rebuild with ``ir build <name>``.

    ``indexed_ids`` (the built corpus's artifact ids) is read from the registered
    ``name`` corpus by default; pass it explicitly (with ``projects_root``) to
    diff an arbitrary tree against an arbitrary index without opening a corpus.
    ``extra_roots`` (default: those of the registered ``name`` corpus) are walked
    too.
    """
    if extra_roots is None:
        extra_roots = ((registry.get(name) or {}).get("params") or {}).get(
            "extra_roots"
        )
    patterns = excluded_patterns()
    ledgered_no_records: set[str] = set()
    if indexed_ids is None:
        # "Indexed" means searchable: the artifact has records, not merely a
        # ledger entry (a killed reindex leaves entries without records).
        store = open_corpus(name).store
        _ids, metas = store.metas()
        indexed_ids = {m.get("artifact_id") for m in metas} - {None, ""}
        ledgered = {
            e["artifact_id"] for _key, e in store.ledger_items() if e.get("artifact_id")
        }
        ledgered_no_records = ledgered - set(indexed_ids)
    indexed_ids = set(indexed_ids)
    root = Path(projects_root or _projects_root()).expanduser().absolute()
    exclude = frozenset(exclude_dirs)

    on_disk = 0
    indexed = 0
    excluded: dict[str, int] = {}
    missing: list[str] = []
    seen: set[str] = set()
    taken: set[Path] = set()  # real files, as the build skips duplicates
    in_trees = (
        (path, folder)
        for folder in iter_report_doc_folders(root)
        for path in folder.rglob("*.md")
        if path.is_file()
    )
    extras = iter_extra_report_files(extra_roots, missing_ok=True)
    for path, folder in _symlinks_last([*in_trees, *extras]):
        # The ids from_md_reports stores, so the disk↔index diff is exact.
        rel = report_id(path, root)
        if rel in seen:  # a file can't be double-counted across globs
            continue
        seen.add(rel)
        reason = report_exclude_reason(path, folder, exclude_dirs=exclude)
        if reason is None and _is_under_excluded(path, patterns, root=root):
            reason = "excluded_by_pattern"
        if reason is not None:
            on_disk += 1
            excluded[reason] = excluded.get(reason, 0) + 1
            continue
        real = path.resolve()
        if real in taken:
            continue
        taken.add(real)
        on_disk += 1
        if rel in indexed_ids:
            indexed += 1
        else:
            missing.append(rel)
    missing.sort()
    return CoverageReport(
        name=name,
        on_disk=on_disk,
        indexed=indexed,
        excluded=excluded,
        missing=missing,
        ledgered_no_records=sorted(ledgered_no_records),
    )


def packages_coverage(
    name: str = "packages",
    *,
    repo_dirs: Iterable[str | Path] | None = None,
    indexed_paths: Iterable[str] | None = None,
    exclude: Iterable[str] | None = None,
) -> CoverageReport:
    """Diff the repo directories on disk against the built ``name`` packages corpus.

    ``repo_dirs`` defaults to what a build would scan (:func:`ir.sources.package_repo_dirs`:
    the manifest, then every fleet repo), minus the excluded patterns (default: the
    local ``ir`` exclude file). ``indexed_paths`` (each indexed repo's directory) is
    read from the registered corpus by default. A repo listed in ``missing`` is on
    disk but not searchable: a ``discover`` that misses it is then a stale index
    (``ir build <name>``), not a ranking miss.
    """
    if indexed_paths is None:
        _ids, metas = open_corpus(name).store.metas()
        indexed_paths = {(m.get("metadata") or {}).get("path") for m in metas}
    indexed = {str(Path(p).resolve()) for p in indexed_paths if p}
    dirs = package_repo_dirs() if repo_dirs is None else [Path(d) for d in repo_dirs]
    patterns = excluded_patterns() if exclude is None else list(exclude)
    kept = [d for d in dirs if not _is_excluded(d, patterns)]
    missing = sorted(str(d) for d in kept if str(d.resolve()) not in indexed)
    return CoverageReport(
        name=name,
        on_disk=len(dirs),
        indexed=len(kept) - len(missing),
        excluded={"excluded_by_pattern": len(dirs) - len(kept)}
        if len(dirs) != len(kept)
        else {},
        missing=missing,
    )
