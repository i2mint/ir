"""Deleting from an ir store deletes; it never goes through dol's trash (ir#205)."""

from unittest import mock

from ir.store import _AtomicFiles


def test_delete_removes_the_file_without_calling_trash(tmp_path):
    files = _AtomicFiles(tmp_path)
    files["a/b.bin"] = b"x"
    with mock.patch("dol.trash.default_delete_func") as trash:
        del files["a/b.bin"]
    trash.assert_not_called()
    assert not (tmp_path / "a" / "b.bin").exists()
    assert "a/b.bin" not in set(files)
