from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path

import pytest

from photo_dupes import (
    find_duplicates,
    format_size,
    is_photo_file,
    scan_photos,
    sha256_file,
)
from photo_dupes import core as core_module


def write_photo(path: Path, content: bytes, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("IMG_0001.JPG", True),
        ("photo.jpeg", True),
        ("x.heic", True),
        ("x.PNG", True),
        ("x.webp", True),
        ("x.dng", True),
        ("x.tiff", True),
        ("notes.txt", False),
        ("archive.jpg.zip", False),
        ("README", False),
        ("photo", False),
    ],
)
def test_is_photo_file(filename, expected):
    assert is_photo_file(filename) is expected


def test_scan_photos_recurses_filters_and_dedupes_overlapping_roots(tmp_path):
    root = tmp_path / "photos"
    first = write_photo(root / "a" / "1.jpg", b"one")
    second = write_photo(root / "b" / "2.PNG", b"two-two")
    third = write_photo(root / "b" / "deep" / "3.heic", b"three")
    write_photo(root / "notes.txt", b"not a photo")
    write_photo(root / ".hidden.jpg", b"hidden")
    write_photo(root / ".hidden_dir" / "inside.jpg", b"hidden")
    write_photo(root / "empty.jpg", b"")

    result = scan_photos([root, root, root / "a"])

    assert result.errors == ()
    assert result.roots == (root.resolve(), (root / "a").resolve())
    assert {photo.path for photo in result.photos} == {first, second, third}
    assert len(result.photos) == 3

    by_path = {photo.path: photo for photo in result.photos}
    assert by_path[first].size == 3
    assert by_path[second].size == 7
    assert by_path[third].size == 5


def test_scan_photos_skips_symlinks(tmp_path):
    root = tmp_path / "photos"
    real_photo = write_photo(root / "real.jpg", b"real")
    nested_photo = write_photo(root / "real_dir" / "nested.png", b"nested")
    try:
        (root / "link.jpg").symlink_to(real_photo)
        (root / "link_dir").symlink_to(root / "real_dir", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("当前系统不支持创建符号链接")

    result = scan_photos([root])

    assert result.errors == ()
    assert {photo.path for photo in result.photos} == {real_photo, nested_photo}


def test_find_duplicates_groups_exact_matches_only(tmp_path):
    phone = tmp_path / "phone"
    computer = tmp_path / "computer"
    same = b"same-photo-bytes"
    keep = write_photo(phone / "copy" / "IMG_1_copy.jpg", same, mtime=1000)
    later_first = write_photo(phone / "IMG_1.jpg", same, mtime=2000)
    later_second = write_photo(computer / "IMG_1 (1).JPG", same, mtime=3000)
    write_photo(computer / "other.jpg", b"diff-photo-bytes", mtime=1500)
    write_photo(computer / "unique.png", b"unique", mtime=1500)
    write_photo(computer / "notes.txt", same, mtime=500)
    write_photo(phone / "empty1.jpg", b"")
    write_photo(computer / "empty2.jpg", b"")

    report = find_duplicates([phone, computer])

    assert report.scanned_count == 5
    assert report.scanned_bytes == len(same) * 3 + len(b"diff-photo-bytes") + len(b"unique")
    assert report.errors == ()
    assert len(report.groups) == 1

    group = report.groups[0]
    assert group.sha256 == hashlib.sha256(same).hexdigest()
    assert group.size == len(same)
    assert group.keep.path == keep
    assert [photo.path for photo in group.duplicates] == [later_first, later_second]
    assert report.duplicate_file_count == 3
    assert report.extra_copy_count == 2
    assert report.reclaimable_bytes == len(same) * 2


def test_groups_are_sorted_by_redundant_bytes(tmp_path):
    root = tmp_path / "photos"
    for index in range(3):
        write_photo(root / f"small_{index}.jpg", b"a" * 10)
    for index in range(2):
        write_photo(root / f"large_{index}.jpg", b"b" * 100)
    for index in range(4):
        write_photo(root / f"medium_{index}.jpg", b"c" * 30)

    report = find_duplicates([root])

    assert [group.reclaimable_bytes for group in report.groups] == [100, 90, 20]
    assert [group.size for group in report.groups] == [100, 30, 10]


def test_keep_tie_break_by_path_when_mtime_is_equal(tmp_path):
    root = tmp_path / "photos"
    first = write_photo(root / "a" / "photo.jpg", b"same", mtime=5000)
    second = write_photo(root / "b" / "photo.jpg", b"same", mtime=5000)

    report = find_duplicates([root])

    assert len(report.groups) == 1
    group = report.groups[0]
    assert group.keep.path == first
    assert [photo.path for photo in group.duplicates] == [second]


def test_sha256_file_known_vector(tmp_path):
    path = tmp_path / "hello.jpg"
    path.write_bytes(b"hello")

    assert sha256_file(path) == (
        "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )


def test_no_duplicates_and_empty_folder(tmp_path):
    root = tmp_path / "photos"
    write_photo(root / "a.jpg", b"one")
    write_photo(root / "b.png", b"two-two")

    report = find_duplicates([root])

    assert report.scanned_count == 2
    assert report.groups == ()
    assert report.duplicate_file_count == 0
    assert report.extra_copy_count == 0
    assert report.reclaimable_bytes == 0
    assert report.errors == ()

    empty = tmp_path / "empty"
    empty.mkdir()
    empty_report = find_duplicates([empty])
    assert empty_report.scanned_count == 0
    assert empty_report.scanned_bytes == 0
    assert empty_report.groups == ()
    assert empty_report.errors == ()


def test_missing_and_non_directory_roots(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_duplicates([tmp_path / "missing"])

    file_path = write_photo(tmp_path / "photo.jpg", b"x")
    with pytest.raises(NotADirectoryError):
        find_duplicates([file_path])


@pytest.mark.parametrize(
    ("num_bytes", "expected"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024**2, "1.0 MB"),
        (1024**3, "1.0 GB"),
        (1024**4, "1.0 TB"),
    ],
)
def test_format_size(num_bytes, expected):
    assert format_size(num_bytes) == expected


def test_scan_is_read_only(tmp_path):
    root = tmp_path / "photos"
    write_photo(root / "a.jpg", b"same", mtime=1000)
    write_photo(root / "nested" / "b.jpg", b"same", mtime=2000)
    write_photo(root / "c.jpg", b"unique", mtime=3000)

    def snapshot() -> dict[str, tuple[bytes, int]]:
        return {
            str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }

    before = snapshot()
    report = find_duplicates([root])
    after = snapshot()

    assert len(report.groups) == 1
    assert before == after
    assert sorted(path.name for path in root.iterdir()) == ["a.jpg", "c.jpg", "nested"]


def test_hash_errors_are_reported_and_skipped(tmp_path, monkeypatch):
    root = tmp_path / "photos"
    first = write_photo(root / "a.jpg", b"AAAA")
    write_photo(root / "b.jpg", b"AAAA")
    real_sha256 = core_module.sha256_file

    def fake_sha256(path: Path) -> str:
        if path == first:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_sha256(path)

    monkeypatch.setattr(core_module, "sha256_file", fake_sha256)

    report = find_duplicates([root])

    assert report.groups == ()
    assert report.scanned_count == 2
    assert len(report.errors) == 1
    assert report.errors[0].path == first
    assert "Permission denied" in report.errors[0].reason
