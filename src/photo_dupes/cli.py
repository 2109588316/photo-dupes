"""photo-dupes 命令行入口。"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import datetime

from .core import (
    DuplicateReport,
    ScanError,
    find_duplicates,
    format_size,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="photo-dupes",
        description=(
            "只读扫描照片文件夹，按文件大小和 SHA-256 找出内容完全相同的照片并分组列出。"
            "本工具不会删除、移动或修改任何文件。"
        ),
    )
    parser.add_argument(
        "folders",
        nargs="+",
        metavar="FOLDER",
        help="要扫描的文件夹，可以传多个；会递归扫描子文件夹",
    )
    return parser


def _format_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def format_errors(errors: Sequence[ScanError]) -> str:
    """把无法读取的项目整理成提醒文本。"""
    lines = [f"扫描提醒：有 {len(errors)} 项无法读取，已跳过："]
    for error in errors:
        lines.append(f"  {error.path}：{error.reason}")
    return "\n".join(lines)


def format_report(report: DuplicateReport) -> str:
    """把重复照片扫描结果格式化为终端文本。"""
    lines = [
        "重复照片扫描结果（只读，不会删除、移动或修改任何文件）",
        "扫描文件夹：",
    ]
    for root in report.roots:
        lines.append(f"  {root}")

    lines.append(
        f"扫描照片：{report.scanned_count} 个（共 {format_size(report.scanned_bytes)}）"
    )
    if report.errors:
        lines.append(
            f"无法读取的项目：{len(report.errors)} 项（已跳过，见 stderr 提醒）"
        )
    lines.append("")

    if not report.groups:
        lines.append("没有发现重复照片。")
    else:
        lines.append(
            f"发现 {len(report.groups)} 组重复照片：涉及 {report.duplicate_file_count} 个文件，"
            f"其中 {report.extra_copy_count} 个是多余副本，"
            f"多余副本合计 {format_size(report.reclaimable_bytes)}"
        )
        for index, group in enumerate(report.groups, start=1):
            lines.append("")
            lines.append(
                f"第 {index} 组：{len(group.files)} 份相同文件，每份 {format_size(group.size)}"
            )
            lines.append(f"  SHA-256：{group.sha256[:16]}…")
            for file_index, photo in enumerate(group.files):
                label = "建议保留" if file_index == 0 else "重复副本"
                lines.append(
                    f"  [{label}] {photo.path}（修改时间 {_format_time(photo.mtime)}）"
                )

    lines.append("")
    lines.append("提示：本工具只读扫描，只列出重复组，不会删除、移动或修改任何文件。")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = find_duplicates(args.folders)
    except FileNotFoundError as exc:
        print(f"错误：文件夹不存在：{exc.filename or ''}", file=sys.stderr)
        return 1
    except NotADirectoryError as exc:
        print(f"错误：路径不是文件夹：{exc.filename or ''}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"错误：没有权限读取文件夹：{exc.filename or ''}", file=sys.stderr)
        return 1
    except OSError as exc:
        reason = exc.strerror or str(exc)
        print(f"错误：无法扫描文件夹：{reason}", file=sys.stderr)
        return 1

    if report.errors:
        print(format_errors(report.errors), file=sys.stderr)
    print(format_report(report))
    return 0
