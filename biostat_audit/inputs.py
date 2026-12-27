"""Bounded local inputs, shared by the CLI and the advisory Action."""
import hashlib
import os
from pathlib import Path
import re
import stat

from .patch import LIMIT


def read_local(path, limit=LIMIT, *, follow_links=True):
    """Read at most one byte beyond the limit. Pipes belong on stdin."""
    path = Path(path)
    info = path.stat() if follow_links else path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise OSError("Expected a regular file")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not follow_links:
        flags |= getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info, opened):
            raise OSError("Expected a regular file")
        return stream.read(limit + 1)


def check_patch(raw, expected):
    """An optional digest binds the exact patch bytes, including line endings."""
    if expected is not None and (not re.fullmatch(r"[a-fA-F0-9]{64}", expected)
                                 or hashlib.sha256(raw).hexdigest() != expected.lower()):
        raise ValueError("Patch digest mismatch")
