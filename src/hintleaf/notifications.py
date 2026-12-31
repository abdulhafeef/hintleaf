"""Linux directory invalidations. Use polling unless every watch succeeds."""

import ctypes
import os
import struct
import sys
from pathlib import Path
from threading import Event
from time import monotonic

# linux/inotify.h: MODIFY, ATTRIB, CLOSE_WRITE, MOVED_FROM/TO, CREATE,
# DELETE, DELETE_SELF and MOVE_SELF. Reject links and non-directories.
_CHANGES = 0x002 | 0x004 | 0x008 | 0x040 | 0x080 | 0x100 | 0x200 | 0x400 | 0x800
_ONLYDIR = 0x01000000
_DONT_FOLLOW = 0x02000000
_LOCAL = {b"ext2", b"ext3", b"ext4", b"xfs", b"btrfs", b"tmpfs", b"f2fs"}


def _devices() -> set[int]:
    devices = set()
    with open("/proc/self/mountinfo", "rb") as stream:
        for line in stream:
            mount, _, details = line.partition(b" - ")
            if details and details.split()[0] in _LOCAL:
                major, minor = mount.split()[2].split(b":")
                devices.add(os.makedev(int(major), int(minor)))
    return devices


class Notifications:
    """One descriptor per cycle. Never retain kernel filenames or replay events."""

    def __init__(self, enabled: bool):
        self.fd = -1
        self.folders: dict[int, Path] = {}
        self.roots: tuple[Path, ...] = ()
        if not enabled or not sys.platform.startswith("linux"):
            return
        try:
            import select

            self.devices = _devices()
            libc = ctypes.CDLL(None)
            self.add = libc.inotify_add_watch
            self.add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
            self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if self.fd >= 0:
                self.poll = select.poll()
                self.poll.register(self.fd, select.POLLIN)
        except (AttributeError, OSError, ValueError):
            self.close()

    def subscribe(self, path: Path, device: int) -> None:
        if self.fd < 0:
            return
        if device not in self.devices or len(self.folders) >= 8192:
            self.close()
            return
        wd = self.add(self.fd, os.fsencode(path), _CHANGES | _ONLYDIR | _DONT_FOLLOW)
        if wd < 0 or (wd in self.folders and self.folders[wd] != path):
            self.close()
        else:
            self.folders[wd] = path

    def isolated_write(self) -> Path | None:
        """Only one known basename with pure file-write hints is incremental.

        IN_Q_OVERFLOW, unknown records, renames and large batches require a
        fresh watch set and complete reconciliation. Never replay stale paths.
        """
        data = os.read(self.fd, 65536)
        if len(data) == 65536:
            return None
        offset = 0
        candidate = None
        while offset + 16 <= len(data):
            wd, mask, _, size = struct.unpack_from("=iIII", data, offset)
            offset += 16
            if (
                mask not in (0x002, 0x008)
                or wd not in self.folders
                or offset + size > len(data)
            ):
                return None
            name = os.fsdecode(data[offset : offset + size].split(b"\0", 1)[0])
            offset += size
            if not name or name in (".", "..") or "/" in name:
                return None
            path = self.folders[wd] / name
            if candidate and candidate != path:
                return None
            candidate = path
        return candidate if offset == len(data) else None

    def wait(self, stop: Event, timeout: float) -> bool:
        """Wake on changes, overflow, watch loss or cancellation."""
        until = monotonic() + timeout
        while not stop.is_set() and (left := until - monotonic()) > 0:
            if self.poll.poll(max(1, int(min(left, 0.25) * 1000))):
                return True
        return False

    def close(self) -> None:
        if self.fd >= 0:
            self.folders.clear()
            os.close(self.fd)
            self.fd = -1
