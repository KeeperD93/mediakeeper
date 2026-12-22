"""A rename that refuses a taken name by itself: one call, nothing can land in between."""
import ctypes
import errno
import os
from pathlib import Path

_AT_FDCWD = -100  # linux/fcntl.h: relative paths start from the current folder
_RENAME_NOREPLACE = 1  # linux/fs.h
# A kernel before 3.15, or a file system that does not know the flag (NFS, some FUSE ones).
_NOT_KNOWN_THERE = frozenset({errno.ENOSYS, errno.EINVAL})


def _load_renameat2():
    """``renameat2`` of the C library; ``None`` on Windows, on macOS and before glibc 2.28."""
    try:
        call = ctypes.CDLL(None, use_errno=True).renameat2
    except (AttributeError, OSError, TypeError):
        return None
    call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    call.restype = ctypes.c_int
    return call


_renameat2 = _load_renameat2()


def rename_unless_taken(src: Path, target: Path) -> bool:
    """Rename a file, a link or a folder; ``FileExistsError`` when anything has the name already.

    ``False``, and nothing done, where no single call does both.
    """
    if _renameat2 is None:
        if os.name != "nt":
            return False
        os.rename(src, target)  # on Windows alone, refuses a taken name
        return True
    old, new = os.fsencode(src), os.fsencode(target)
    if b"\0" in old or b"\0" in new:  # C would stop there, on the name of something else
        raise ValueError("embedded null byte")
    if _renameat2(_AT_FDCWD, old, _AT_FDCWD, new, _RENAME_NOREPLACE) == 0:
        return True
    code = ctypes.get_errno()
    if code in _NOT_KNOWN_THERE:
        return False
    raise OSError(code, os.strerror(code), str(src), None, str(target))
