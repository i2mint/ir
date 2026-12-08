"""Exclusion at find time, and one report under two names."""

from pathlib import Path

from ir.find import FindHit, drop_excluded
from ir.sources import _symlinks_last


def _hit(path):
    fields = FindHit.__dataclass_fields__
    values = {name: None for name in fields}
    values["local_path"] = str(path)
    return FindHit(**values)


def test_a_folder_pattern_hides_a_hit_from_a_stale_index(tmp_path, monkeypatch):
    monkeypatch.setattr("ir.sources._projects_root", lambda: tmp_path)
    report = tmp_path / "t" / "pkg" / "docs" / "a.md"
    report.parent.mkdir(parents=True)
    report.write_text("x")
    for pattern in ("t/pkg", str(tmp_path / "t" / "pkg")):
        kept, dropped = drop_excluded([_hit(report)], [pattern])
        assert (kept, dropped) == ([], 1), pattern
    assert drop_excluded([_hit(report)], ["t/other"])[1] == 0


def test_the_real_file_comes_before_a_link_to_it(tmp_path: Path):
    real = tmp_path / "z.md"
    real.write_text("x")
    link = tmp_path / "a.md"
    link.symlink_to(real)
    assert [p for p, _ in _symlinks_last([(link, None), (real, None)])] == [real, link]
