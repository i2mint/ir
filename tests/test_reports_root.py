"""A ``reports`` corpus whose projects folder is not there keeps what is indexed."""

import os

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
    assert not run.ran and str(projects) in run.error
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


def test_a_projects_folder_that_goes_away_during_the_walk_fails_too(
    projects, monkeypatch
):
    from ir import sources

    def walk(root, **kw):
        root.rename(root.with_name("away"))
        return iter(())

    monkeypatch.setattr(sources, "_iter_md_reports", walk)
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


def _fails(real, folder):
    """``real``, but it refuses ``folder``, as a system does to who may not enter it."""

    def refuses(path, *args, **kw):
        if os.path.normpath(path) == str(folder):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kw)

    return refuses


@pytest.mark.parametrize("call", ["scandir", "stat"])
def test_a_folder_that_cannot_be_listed_or_entered_fails_too(
    projects, tmp_path, monkeypatch, call
):
    from ir import sources

    extra = tmp_path / "extra"
    extra.mkdir()
    for folder, what in ((projects, "projects folder"), (extra, "extra report root")):
        with monkeypatch.context() as patched:
            patched.setattr(sources.os, call, _fails(getattr(os, call), folder))
            with pytest.raises(PermissionError, match=what):
                sources._check_can_be_listed(folder, f"the {what}")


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


def test_an_empty_projects_folder_is_a_corpus_without_reports(tmp_path):
    assert not ir.CorpusSource.from_md_reports(projects_root=tmp_path).scope
