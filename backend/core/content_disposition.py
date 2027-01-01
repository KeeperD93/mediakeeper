"""The header that names a downloaded file, whatever alphabet its name is written in."""
import os
from urllib.parse import quote


def content_disposition(filename: str, *, fallback_stem: str = "download") -> str:
    """The ``Content-Disposition`` header (RFC 6266) saving an answer as ``filename``.

    A header only holds Latin letters: the whole name goes percent-encoded in ``filename*``, and
    ``filename`` keeps what ASCII can write for the clients that do not read it. The caller has
    removed the quotes and control characters.
    """
    stem, ext = os.path.splitext(filename)
    ascii_stem = stem.encode("ascii", "ignore").decode("ascii").strip() or fallback_stem
    return (
        f'attachment; filename="{ascii_stem}{ext}"; '
        f"filename*=UTF-8''{quote(filename)}"
    )
