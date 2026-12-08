"""The reports corpus can include folders outside the repos' doc trees."""

import pytest

import ir
from ir import cli, registry
from ir.coverage import reports_coverage


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for var in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"IR_{var}_DIR", str(tmp_path / var.lower()))
    projects = tmp_path / "proj"
    shared = tmp_path / "shared"
    for path, text in {
        projects / "t" / "pkg" / "docs" / "inside.md": "inside the doc tree",
        shared / "notes" / "survey.md": "a survey of dashboards",
        shared / "README.md": "metadata",
        shared / ".hidden" / "x.md": "hidden",
        shared / "data.txt": "a text report",
    }.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return projects, shared


def _ids(projects, **kwargs):
    return set(ir.CorpusSource.from_md_reports(projects_root=projects, **kwargs).scope)


def test_extra_roots_add_files_under_the_same_rules(tree):
    projects, shared = tree
    survey = (shared / "notes" / "survey.md").as_posix()
    assert _ids(projects) == {"t/pkg/docs/inside.md"}
    source = ir.CorpusSource.from_md_reports(
        projects_root=projects, extra_roots=[str(shared)]
    )
    assert set(source.scope) == {"t/pkg/docs/inside.md", survey}
    assert source.metadata_of(survey, source.scope[survey])["project"] == "shared"


def test_pattern_overlap_missing_root_and_exclude_file(tree, tmp_path):
    projects, shared = tree
    text = {"path": str(shared), "pattern": "*.txt"}
    assert (shared / "data.txt").as_posix() in _ids(projects, extra_roots=[text])
    # an extra root over the projects folder does not duplicate the doc tree
    assert _ids(projects, extra_roots=[projects]) == {"t/pkg/docs/inside.md"}
    for gone in (str(tmp_path / "nowhere"), "relative/root", "$NOT_SET/x"):
        with pytest.raises(FileNotFoundError):
            _ids(projects, extra_roots=[gone])
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text("*/notes/*\n")
    assert _ids(projects, extra_roots=[shared]) == {"t/pkg/docs/inside.md"}


def test_coverage_and_registry_see_the_registered_roots(tree):
    projects, shared = tree
    cli.register("myreports", "reports", extra_roots=str(shared))
    assert registry.get("myreports")["params"]["extra_roots"] == [str(shared)]
    report = reports_coverage("myreports", projects_root=projects, indexed_ids=[])
    assert (shared / "notes" / "survey.md").as_posix() in report.missing
    with pytest.raises(ValueError, match="reports"):
        cli.register("f", "files", root=str(shared), extra_roots=str(shared))


def test_excluded_folders_and_escaping_symlinks_stay_out(tree, tmp_path):
    projects, shared = tree
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text((shared / "notes").as_posix() + "\n")
    outside = tmp_path / "private.md"
    outside.write_text("not under any root")
    try:
        (shared / "link.md").symlink_to(outside)
    except OSError:
        pytest.skip("no symlinks here")
    assert _ids(projects, extra_roots=[shared]) == {"t/pkg/docs/inside.md"}


def test_an_excluded_repo_is_left_out_of_the_doc_trees_too(tree, tmp_path):
    projects, _shared = tree
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "exclude").write_text("t/pkg\n")
    assert _ids(projects) == set()
    report = reports_coverage("none", projects_root=projects, indexed_ids=[])
    assert report.missing == []
    assert report.excluded == {"excluded_by_pattern": 1}
