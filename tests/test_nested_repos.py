"""A ``files`` corpus can leave out the git repositories nested in its folder."""

import os

import pytest

import ir
from ir import cli, registry
from ir.store import CorpusStore


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for var in ("IR_CONFIG_DIR", "IR_DATA_DIR", "IR_CACHE_DIR"):
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    root = tmp_path / "notes"
    for name in ("top", "plain/tea", "viewer/readme", "viewer/lib/parser/readme"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / f"{name}.md").write_text(f"all about {name}", encoding="utf-8")
    (root / ".git").mkdir()  # the folder itself may be a repository
    (root / "viewer" / ".git").mkdir()
    (root / "viewer" / "lib" / "parser" / ".git").mkdir()
    return root


EVERYTHING = {
    "top.md",
    "plain/tea.md",
    "viewer/readme.md",
    "viewer/lib/parser/readme.md",
}
PLAIN = {"top.md", "plain/tea.md"}


def _artifacts() -> set:
    ledger = CorpusStore.local("notes").ledger_items()
    return {entry["artifact_id"].replace(os.sep, "/") for _key, entry in ledger}


@pytest.mark.parametrize("params", [{}, {"metadata_keys": "tags"}])
def test_nested_repositories_are_left_out_only_when_asked(folder, params):
    cli.register("notes", "files", root=str(folder), embedder="light", **params)
    assert "exclude_nested_repos" not in registry.get("notes")["params"]
    for out in (cli.build("notes"), cli.maintain(all=True)):
        assert "left out" not in out
    assert _artifacts() == EVERYTHING

    cli.register(
        "notes",
        "files",
        root=str(folder),
        embedder="light",
        exclude_nested_repos=True,
        **params,
    )
    for out in (cli.build("notes"), cli.maintain(all=True)):
        assert "1 nested git repository left out" in out and "skipped" not in out
    assert _artifacts() == PLAIN


def test_a_worktree_counts_too_and_the_folders_are_named(folder):
    (folder / "plain" / "branch").mkdir()
    (folder / "plain" / "branch" / "x.md").write_text("x", encoding="utf-8")
    (folder / "plain" / "branch" / ".git").write_text("gitdir: elsewhere")
    source = ir.CorpusSource.from_files(folder, name="n", exclude_nested_repos=True)
    for _ in range(2):  # of the last build, not of both
        corpus = ir.build(source, store=CorpusStore.memory(), embedder="light")
        assert sorted(corpus.left_out) == [os.path.join("plain", "branch"), "viewer"]
    assert len(corpus) == 2


def test_the_option_is_for_files():
    with pytest.raises(ValueError, match="files"):
        cli.register("x", "reports", exclude_nested_repos=True)
