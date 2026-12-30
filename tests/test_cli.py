from __future__ import annotations

import errno
import hashlib
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from photo_dupes import format_size
from photo_dupes import core as core_module
from photo_dupes.cli import main

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"


def write_photo(path: Path, content: bytes, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def run_module(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(SRC_DIR), env.get("PYTHONPATH", "")) if part
    )
    return subprocess.run(
        [sys.executable, "-m", "photo_dupes", *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=ROOT,
        env=env,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def test_module_entrypoint_lists_duplicates_without_changes(tmp_path):
    root = tmp_path / "photos"
    same = b"same-bytes"
    later = write_photo(root / "a" / "IMG_1.jpg", same, mtime=2000)
    earlier = write_photo(root / "b" / "IMG_1.jpg", same, mtime=1000)
    write_photo(root / "b" / "unique.png", b"unique", mtime=1500)
    before = snapshot_tree(root)

    result = run_module(str(root))

    assert result.returncode == 0
    assert result.stderr == ""
    assert "重复照片扫描结果（只读，不会删除、移动或修改任何文件）" in result.stdout
    assert "扫描照片：3 个" in result.stdout
    assert "发现 1 组重复照片：涉及 2 个文件，其中 1 个是多余副本，多余副本合计 10 B" in result.stdout
    assert "第 1 组：2 份相同文件，每份 10 B" in result.stdout
    assert f"[建议保留] {earlier}" in result.stdout
    assert f"[重复副本] {later}" in result.stdout
    assert "提示：本工具只读扫描，只列出重复组，不会删除、移动或修改任何文件。" in result.stdout
    assert snapshot_tree(root) == before


def test_default_report_details(tmp_path, capsys):
    root = tmp_path / "photos"
    same = b"same-photo-bytes"
    later = write_photo(root / "phone" / "IMG_1.jpg", same, mtime=3000)
    keep = write_photo(root / "computer" / "old" / "IMG_1_copy.jpg", same, mtime=1000)
    middle = write_photo(root / "tablet" / "IMG_1 (1).JPG", same, mtime=2000)
    write_photo(root / "tablet" / "other.jpg", b"diff-photo-bytes", mtime=1500)
    write_photo(root / "tablet" / "unique.png", b"unique", mtime=1500)
    before = snapshot_tree(root)

    exit_code = main([str(root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    out = captured.out
    digest = hashlib.sha256(same).hexdigest()
    total_bytes = len(same) * 3 + len(b"diff-photo-bytes") + len(b"unique")
    keep_time = datetime.fromtimestamp(1000).strftime("%Y-%m-%d %H:%M:%S")
    middle_time = datetime.fromtimestamp(2000).strftime("%Y-%m-%d %H:%M:%S")
    later_time = datetime.fromtimestamp(3000).strftime("%Y-%m-%d %H:%M:%S")

    assert "扫描文件夹：\n  " + str(root.resolve()) in out
    assert f"扫描照片：5 个（共 {format_size(total_bytes)}）" in out
    assert "发现 1 组重复照片：涉及 3 个文件，其中 2 个是多余副本，多余副本合计 32 B" in out
    assert "第 1 组：3 份相同文件，每份 16 B" in out
    assert f"  SHA-256：{digest[:16]}…" in out
    assert f"  [建议保留] {keep}（修改时间 {keep_time}）" in out
    assert f"  [重复副本] {middle}（修改时间 {middle_time}）" in out
    assert f"  [重复副本] {later}（修改时间 {later_time}）" in out
    assert out.count("[建议保留]") == 1
    assert out.count("[重复副本]") == 2
    assert snapshot_tree(root) == before


def test_no_duplicates_and_empty_folder(tmp_path, capsys):
    root = tmp_path / "photos"
    write_photo(root / "a.jpg", b"one")
    write_photo(root / "b.png", b"two-two")

    assert main([str(root)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "扫描照片：2 个" in captured.out
    assert "没有发现重复照片。" in captured.out
    assert "[建议保留]" not in captured.out

    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "扫描照片：0 个（共 0 B）" in captured.out
    assert "没有发现重复照片。" in captured.out


def test_multiple_folders_and_repeated_root(tmp_path, capsys):
    first_root = tmp_path / "phone"
    second_root = tmp_path / "computer"
    write_photo(first_root / "a.jpg", b"same")
    write_photo(second_root / "b.jpg", b"same")

    exit_code = main([str(first_root), str(second_root), str(first_root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "扫描照片：2 个" in captured.out
    assert "发现 1 组重复照片：涉及 2 个文件，其中 1 个是多余副本，多余副本合计 4 B" in captured.out


def test_hash_warning_is_printed_to_stderr(tmp_path, monkeypatch, capsys):
    root = tmp_path / "photos"
    first = write_photo(root / "a.jpg", b"AAAA")
    write_photo(root / "b.jpg", b"AAAA")
    real_sha256 = core_module.sha256_file

    def fake_sha256(path: Path) -> str:
        if path == first:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_sha256(path)

    monkeypatch.setattr(core_module, "sha256_file", fake_sha256)

    exit_code = main([str(root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "扫描提醒：有 1 项无法读取，已跳过：" in captured.err
    assert f"{first}：Permission denied" in captured.err
    assert "无法读取的项目：1 项（已跳过，见 stderr 提醒）" in captured.out
    assert "扫描照片：2 个" in captured.out
    assert "没有发现重复照片。" in captured.out


def test_missing_folder(tmp_path, capsys):
    exit_code = main([str(tmp_path / "missing")])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "文件夹不存在" in captured.err


def test_path_is_not_folder(tmp_path, capsys):
    file_path = write_photo(tmp_path / "photo.jpg", b"x")

    exit_code = main([str(file_path)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "路径不是文件夹" in captured.err


def test_no_folders_argument(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main([])

    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert "usage: photo-dupes" in captured.err


def test_help(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    captured = capsys.readouterr()
    assert exc_info.value.code == 0
    assert "usage: photo-dupes" in captured.out
    assert "FOLDER" in captured.out
    assert "不会删除" in captured.out
