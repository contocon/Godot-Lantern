"""Local, non-following path policy shared by scans, imports and generated files."""

from __future__ import annotations

import ntpath
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path


class UnsafePath(ValueError):
    """The path crosses a boundary, contains a link or changed identity."""


class InputLimitError(ValueError):
    """Stop the entire operation before committing a partial result."""


_RESERVED = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]) *(?:\.|$)", re.IGNORECASE
)
_INVALID = re.compile(r'[:<>|?*"\x00-\x1f]')


def valid_part(name: str) -> bool:
    """Avoid alternate data streams, devices and Win32-normalized aliases."""
    return bool(name) and not (
        name.endswith((".", " ")) or _INVALID.search(name) or _RESERVED.match(name)
    )


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _absolute(value):
    text = os.fsdecode(value)
    # Only the drive-qualified extended spelling used by the long-path scanner.
    if os.name == "nt" and re.match(r"^\\\\\?\\[a-zA-Z]:\\", text):
        text = text[4:]
    path = text.replace("\\", "/")
    drive, tail = ntpath.splitdrive(path)
    if (
        not text
        or path.startswith("//")
        or (
            drive
            and (
                os.name != "nt"
                or not re.fullmatch("[A-Za-z]:", drive)
                or not tail.startswith("/")
            )
        )
        or (os.name == "nt" and not drive and path.startswith("/"))
        or (os.name != "nt" and "\\" in text)
        or any(
            part not in {"", "."} and not valid_part(part) for part in tail.split("/")
        )
    ):
        raise UnsafePath("请选择普通本地路径 / Invalid or non-local path")
    result = Path(text).absolute()
    if os.name == "nt" and not re.fullmatch("[A-Za-z]:", result.drive):
        raise UnsafePath("请选择本地驱动器 / Local drive required")
    return result


def local_path(path, *, root=None, missing=False):
    """Validate before resolving, including the entire ancestor chain.

    With missing=True, only a not-yet-created suffix is allowed. Recheck after
    creating a directory or before a later I/O operation.
    """
    candidate = _absolute(path)
    if root is not None and not candidate.is_relative_to(_absolute(root)):
        raise UnsafePath("路径越界 / Path outside the selected directory")
    if os.name == "nt":
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(candidate.anchor) == 4:
            raise UnsafePath("请使用本地文件 / Network drives are not supported")
        if len(str(candidate)) >= 248 or os.fsdecode(path).startswith("\\\\?\\"):
            candidate = Path("\\\\?\\" + str(candidate))
    current = Path(candidate.anchor)
    for name in candidate.parts[1:]:
        current /= name
        if os.name == "nt":
            # lstat can follow reparse tags other than name surrogates on Windows.
            # Query directory attributes before visiting the next component.
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(current))
            if attrs not in (-1, 0xFFFFFFFF):
                if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise UnsafePath("请避开重解析点 / Linked or redirected path")
                if attrs & stat.FILE_ATTRIBUTE_DIRECTORY:
                    continue
        try:
            info = current.lstat()
        except FileNotFoundError:
            if missing:
                break
            raise
        if linked(info) or not (
            stat.S_ISDIR(info.st_mode)
            or (stat.S_ISREG(info.st_mode) and info.st_nlink <= 1)
        ):
            raise UnsafePath("请避开链接、重解析点和设备文件 / Linked or special path")
    return candidate


@contextmanager
def checked_input(path, *, limit=None):
    """Check the opened file's identity before reading any bytes and at EOF."""
    path = local_path(path)
    info = path.lstat()
    if linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
        raise UnsafePath("请选择普通文件 / Regular file required")
    if limit is not None and info.st_size > limit:
        raise InputLimitError(f"文件过大 / Input exceeds {limit} bytes")

    def check(actual):
        if (
            linked(actual)
            or not os.path.samestat(info, actual)
            or info.st_size != actual.st_size
            or info.st_mtime_ns != actual.st_mtime_ns
        ):
            raise UnsafePath("读取期间文件变化 / Changed during scan or import")

    with path.open("rb") as stream:
        check(os.fstat(stream.fileno()))
        yield stream
        check(os.fstat(stream.fileno()))
        check(local_path(path).lstat())


def rows(path, cancelled, *, size, count, width):
    """Bound bytes, rows and individual lines, including files growing mid-read."""
    if cancelled():
        raise InterruptedError()
    with checked_input(path, limit=size) as stream:
        seen = total = 0
        while line := stream.readline(width + 1):
            if cancelled():
                raise InterruptedError()
            total += len(line)
            seen += 1
            if total > size or seen > count or len(line) > width:
                raise InputLimitError(
                    f"输入超限 / Limits: {size} bytes, {count} rows, {width} bytes/row"
                )
            yield line
    if cancelled():
        raise InterruptedError()
