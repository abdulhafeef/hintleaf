"""In-memory results shared by the scanner and its callers."""

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FileInfo:
    path: Path
    size: int
    mtime_ns: int
    ctime_ns: int
    identity: tuple[int, int] | None

    @classmethod
    def from_stat(cls, path: Path, info: os.stat_result) -> "FileInfo":
        identity = (info.st_dev, info.st_ino) if info.st_ino else None
        return cls(path, info.st_size, info.st_mtime_ns, info.st_ctime_ns, identity)

    def matches(self, info: os.stat_result) -> bool:
        """Compare a live stat without allocating another path snapshot."""
        key = (info.st_dev, info.st_ino) if info.st_ino else None
        return (
            self.identity == key
            and self.size == info.st_size
            and self.mtime_ns == info.st_mtime_ns
            and self.ctime_ns == info.st_ctime_ns
        )

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def extension(self) -> str:
        return self.path.suffix

    @property
    def parent(self) -> Path:
        return self.path.parent


@dataclass(frozen=True, slots=True)
class ScanError:
    path: Path
    operation: str
    message: str


@dataclass(slots=True)
class ScanResult:
    files: list[FileInfo] = field(default_factory=list)
    errors: list[ScanError] = field(default_factory=list)
    directories: int = 0
    repeated_directories: int = 0
    skipped_directories: int = 0
    skipped_files: int = 0
    skipped_links: int = 0
    cancelled: bool = False

    @property
    def discovered(self) -> int:
        return len(self.files) + self.skipped_files
