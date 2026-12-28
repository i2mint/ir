"""A ``reports`` corpus whose projects folder is not there keeps what is indexed."""

import contextlib
import os
from pathlib import Path

import pytest

import ir
from ir import registry
from ir.store import CorpusStore


@pytest.fixture
def projects(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    root = tmp_path / "proj"
    docs = root / "t" / "pkg" / "docs"
    docs.mkdir(parents=True)
    (docs / "kites.md").write_text("how to fly a kite")
    (root / "_own" / ".git").mkdir(parents=True)
    (root / "_own" / "docs").mkdir()
    (root / "_own" / "docs" / "plan.md").write_text("a plan of the year")
    monkeypatch.setattr("ir.sources._projects_root", lambda: root)
    return root


ALL = {"t/pkg/docs/kites.md", "_own/docs/plan.md"}


def _indexed(name="papers"):
    return {entry["artifact_id"] for _, entry in CorpusStore.local(name).ledger_items()}


def test_a_scheduled_run_without_the_projects_folder_removes_nothing(projects):
    registry.register("papers", "reports", embedder="light")
    assert ir.maintain(all=True)[0].ran and _indexed() == ALL

    away = projects.rename(projects.with_name("away"))
    [run] = ir.maintain(all=True)
    assert not run.ran and repr(str(projects)) in run.error
    assert _indexed() == ALL
    assert ir.search("papers", "kite", mode="lexical")

    away.rename(projects)
    ir.build_corpus("papers")
    assert _indexed() == ALL


def test_a_first_build_without_the_projects_folder_fails_and_leaves_no_index(projects):
    projects.rename(projects.with_name("away"))
    registry.register("papers", "reports", embedder="light")
    with pytest.raises(FileNotFoundError, match="projects folder"):
        ir.build_corpus("papers")
    assert not registry.is_built("papers")


@pytest.mark.parametrize(
    "how", [{}, {"pattern": "sub/*.md"}, {"pattern": "sub/*.md", "recursive": False}]
)
@pytest.mark.parametrize("which", ["projects", "extra"])
def test_a_root_that_goes_away_during_the_walk_fails_too(
    projects, tmp_path, monkeypatch, which, how
):
    extra = tmp_path / "extra"
    extra.mkdir()
    leaving = {"projects": projects, "extra": extra}[which]

    def leaves_first(walk):
        def walk_after(self, pattern, **kw):
            if self == leaving and self.exists():
                self.rename(self.with_name("gone"))
            return walk(self, pattern, **kw)

        return walk_after

    for walk in ("glob", "rglob"):
        monkeypatch.setattr(Path, walk, leaves_first(getattr(Path, walk)))
    with pytest.raises(FileNotFoundError, match="cannot be listed"):
        ir.CorpusSource.from_md_reports(extra_roots=[{"path": str(extra), **how}])


def test_without_the_projects_folder_nothing_is_walked(projects, monkeypatch):
    """It could be back before the walk ends."""

    def walk(root, **kw):
        raise AssertionError("walked")

    monkeypatch.setattr("ir.sources._iter_md_reports", walk)
    projects.rename(projects.with_name("away"))
    with pytest.raises(FileNotFoundError, match="projects folder"):
        ir.CorpusSource.from_md_reports()


def test_the_projects_folder_must_be_a_folder(projects, tmp_path):
    a_file = tmp_path / "file"
    a_file.write_text("x")
    with pytest.raises(NotADirectoryError):
        ir.CorpusSource.from_md_reports(projects_root=a_file)
    # an extra root does not stand in for it
    with pytest.raises(FileNotFoundError):
        ir.CorpusSource.from_md_reports(
            projects_root=tmp_path / "gone", extra_roots=[projects]
        )


def _refuse(*_args, **_kw):
    raise PermissionError(13, "Permission denied")


@contextlib.contextmanager
def _fails_when_read(_folder):
    yield map(_refuse, [0])


@pytest.mark.parametrize(
    "call, fake",
    [("scandir", _refuse), ("scandir", _fails_when_read), ("stat", _refuse)],
)
def test_a_folder_that_cannot_be_opened_read_or_entered_is_refused(
    tmp_path, monkeypatch, call, fake
):
    from ir import sources

    if call == "stat" and os.name == "nt":
        pytest.skip("there, being listed and being entered are one right")
    with monkeypatch.context() as patched:
        patched.setattr(sources.os, call, fake)
        with pytest.raises(PermissionError, match="the notes .* cannot be listed"):
            sources._check_can_be_listed(tmp_path, "the notes")


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root lists every folder"
)
@pytest.mark.parametrize("mode", [0, 0o444])
@pytest.mark.parametrize("which", ["projects", "extra"])
def test_a_build_without_the_right_to_list_a_root_fails(
    projects, tmp_path, mode, which
):
    extra = tmp_path / "extra"
    extra.mkdir()
    closed = {"projects": projects, "extra": extra}[which]
    closed.chmod(mode)
    try:
        with pytest.raises(PermissionError):
            ir.CorpusSource.from_md_reports(extra_roots=[extra])
    finally:
        closed.chmod(0o755)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root lists every folder"
)
@pytest.mark.parametrize("mode", [0o000, 0o311, 0o444])
@pytest.mark.parametrize("pattern", ["*.md", "**/*.md", "*/*.md", "open/*.md"])
@pytest.mark.parametrize("recursive", [True, False])
def test_an_extra_root_that_cannot_be_read_is_refused_whatever_the_pattern(
    projects, tmp_path, mode, pattern, recursive
):
    from ir.sources import iter_extra_report_files

    extra = tmp_path / "extra"
    (extra / "open").mkdir(parents=True)
    (extra / "open" / "sails.md").write_text("sails")
    root = {"path": str(extra), "pattern": pattern, "recursive": recursive}
    extra.chmod(mode)
    try:
        with pytest.raises(PermissionError, match="extra report root"):
            ir.CorpusSource.from_md_reports(extra_roots=[root])
        list(iter_extra_report_files([root], missing_ok=True))  # (coverage goes on)
        inner = {"path": str(extra / "open"), "recursive": recursive}
        if mode == 0o311:
            source = ir.CorpusSource.from_md_reports(extra_roots=[inner])
            assert any(name.endswith("sails.md") for name in source.scope)
    finally:
        extra.chmod(0o755)


def test_an_empty_projects_folder_is_a_corpus_without_reports(tmp_path):
    assert not ir.CorpusSource.from_md_reports(projects_root=tmp_path).scope
