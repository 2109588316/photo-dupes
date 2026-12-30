"""只读重复照片扫描命令行小工具。"""

from .core import (
    PHOTO_EXTENSIONS,
    DuplicateGroup,
    DuplicateReport,
    PhotoFile,
    ScanError,
    ScanResult,
    find_duplicates,
    format_size,
    is_photo_file,
    scan_photos,
    sha256_file,
)

__all__ = [
    "PHOTO_EXTENSIONS",
    "DuplicateGroup",
    "DuplicateReport",
    "PhotoFile",
    "ScanError",
    "ScanResult",
    "find_duplicates",
    "format_size",
    "is_photo_file",
    "scan_photos",
    "sha256_file",
]

__version__ = "0.1.0"
