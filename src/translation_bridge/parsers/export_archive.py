"""Bounds and path checks for migration ZIP inputs."""

from pathlib import PurePosixPath
from zipfile import ZipFile

MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_MEMBERS = 4000


def checked_members(archive: ZipFile, source: str) -> set[str]:
    entries = archive.infolist()
    if len(entries) > MAX_MEMBERS or sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED_BYTES:
        raise ValueError(f"{source} ZIP exceeds the supported size")
    names = set()
    for entry in entries:
        name = entry.filename
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or name in names:
            raise ValueError(f"Invalid or duplicate {source} ZIP member: {name}")
        names.add(name)
    return names
