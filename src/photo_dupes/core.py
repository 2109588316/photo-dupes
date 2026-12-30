"""只读重复照片扫描的核心逻辑。"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PHOTO_EXTENSIONS = frozenset(
    {
        ".jpg", ".jpeg", ".jfif", ".png", ".gif", ".webp", ".bmp",
        ".tif", ".tiff", ".heic", ".heif", ".avif",
        ".dng", ".cr2", ".nef", ".arw", ".raf", ".orf", ".rw2",
    }
)
HASH_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class PhotoFile:
    path: Path
    size: int
    mtime: float


@dataclass(frozen=True)
class ScanError:
    path: Path
    reason: str


@dataclass(frozen=True)
class ScanResult:
    roots: tuple[Path, ...]
    photos: tuple[PhotoFile, ...]
    errors: tuple[ScanError, ...]


@dataclass(frozen=True)
class DuplicateGroup:
    sha256: str
    size: int
    files: tuple[PhotoFile, ...]

    @property
    def keep(self) -> PhotoFile:
        """建议保留的副本：修改时间最早的一份。"""
        return self.files[0]

    @property
    def duplicates(self) -> tuple[PhotoFile, ...]:
        return self.files[1:]

    @property
    def reclaimable_bytes(self) -> int:
        return self.size * (len(self.files) - 1)


@dataclass(frozen=True)
class DuplicateReport:
    roots: tuple[Path, ...]
    scanned_count: int
    scanned_bytes: int
    groups: tuple[DuplicateGroup, ...]
    errors: tuple[ScanError, ...]

    @property
    def duplicate_file_count(self) -> int:
        return sum(len(group.files) for group in self.groups)

    @property
    def extra_copy_count(self) -> int:
        return sum(len(group.duplicates) for group in self.groups)

    @property
    def reclaimable_bytes(self) -> int:
        return sum(group.reclaimable_bytes for group in self.groups)


def is_photo_file(filename: str) -> bool:
    """按扩展名（不区分大小写）判断是否为支持的照片文件。"""
    return Path(filename).suffix.lower() in PHOTO_EXTENSIONS


def format_size(num_bytes: int) -> str:
    """把字节数格式化为便于阅读的单位。"""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}"
    return f"{num_bytes} B"


def sha256_file(path: Path) -> str:
    """分块计算文件完整内容的 SHA-256。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_roots(folders: Sequence[str | Path]) -> tuple[Path, ...]:
    roots: list[Path] = []
    seen: set[Path] = set()

    for folder in folders:
        root = Path(folder).expanduser()
        if not root.exists():
            raise FileNotFoundError(errno.ENOENT, "文件夹不存在", str(root))
        if not root.is_dir():
            raise NotADirectoryError(errno.ENOTDIR, "路径不是文件夹", str(root))
        resolved = root.resolve()
        if resolved not in seen:
            seen.add(resolved)
            roots.append(resolved)

    return tuple(roots)


def scan_photos(folders: Sequence[str | Path]) -> ScanResult:
    """只读递归扫描照片文件；跳过隐藏项、符号链接和 0 字节文件。"""
    roots = _normalize_roots(folders)
    photos: list[PhotoFile] = []
    errors: list[ScanError] = []
    seen_paths: set[str] = set()

    for root in roots:
        def on_walk_error(error: OSError, current_root: Path = root) -> None:
            error_path = Path(error.filename) if error.filename else current_root
            errors.append(
                ScanError(path=error_path, reason=error.strerror or str(error))
            )

        for dirpath, dirnames, filenames in os.walk(
            root,
            topdown=True,
            onerror=on_walk_error,
            followlinks=False,
        ):
            current_dir = Path(dirpath)

            kept_dirs: list[str] = []
            for dirname in sorted(dirnames):
                if dirname.startswith("."):
                    continue
                candidate_dir = current_dir / dirname
                if candidate_dir.is_symlink():
                    continue
                kept_dirs.append(dirname)
            dirnames[:] = kept_dirs

            for filename in sorted(filenames):
                if filename.startswith(".") or not is_photo_file(filename):
                    continue

                path = current_dir / filename
                if path.is_symlink():
                    continue

                key = str(path)
                if key in seen_paths:
                    continue

                try:
                    file_stat = path.stat(follow_symlinks=False)
                except OSError as exc:
                    errors.append(
                        ScanError(path=path, reason=exc.strerror or str(exc))
                    )
                    continue

                if not stat.S_ISREG(file_stat.st_mode):
                    continue
                if file_stat.st_size == 0:
                    continue

                seen_paths.add(key)
                photos.append(
                    PhotoFile(
                        path=path,
                        size=file_stat.st_size,
                        mtime=file_stat.st_mtime,
                    )
                )

    return ScanResult(roots=roots, photos=tuple(photos), errors=tuple(errors))


def find_duplicates(folders: Sequence[str | Path]) -> DuplicateReport:
    """扫描并找出内容完全相同的照片组，全程只读。"""
    scan = scan_photos(folders)
    errors = list(scan.errors)

    by_size: dict[int, list[PhotoFile]] = defaultdict(list)
    for photo in scan.photos:
        by_size[photo.size].append(photo)

    groups: list[DuplicateGroup] = []

    for size, candidates in by_size.items():
        if len(candidates) < 2:
            continue

        by_digest: dict[str, list[PhotoFile]] = defaultdict(list)
        for photo in candidates:
            try:
                digest = sha256_file(photo.path)
            except OSError as exc:
                errors.append(
                    ScanError(path=photo.path, reason=exc.strerror or str(exc))
                )
                continue
            by_digest[digest].append(photo)

        for digest, matched in by_digest.items():
            if len(matched) < 2:
                continue
            ordered_files = tuple(
                sorted(matched, key=lambda item: (item.mtime, str(item.path)))
            )
            groups.append(
                DuplicateGroup(sha256=digest, size=size, files=ordered_files)
            )

    groups.sort(key=lambda group: (-group.reclaimable_bytes, -group.size, group.sha256))

    return DuplicateReport(
        roots=scan.roots,
        scanned_count=len(scan.photos),
        scanned_bytes=sum(photo.size for photo in scan.photos),
        groups=tuple(groups),
        errors=tuple(errors),
    )
