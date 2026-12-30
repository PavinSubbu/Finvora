"""Private local filesystem storage for scanned receipt files.

Files are stored outside static/ with random UUID names and restrictive
permissions (0700 dirs, 0600 files). All path resolution verifies containment
within the configured storage root to prevent directory traversal.
"""

import os
import re
import uuid
from typing import Optional

from app.receipts.config import ReceiptConfig

_STORED_NAME_RE = re.compile(r"^[a-f0-9]{32}\.[a-z0-9]{2,5}$")


def _ensure_private_dir(path: str) -> None:
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _resolve_user_path(config: ReceiptConfig, user_id: int, stored_filename: str) -> Optional[str]:
    if not stored_filename or not _STORED_NAME_RE.fullmatch(stored_filename):
        return None
    root = os.path.realpath(config.storage_dir)
    user_dir = os.path.realpath(os.path.join(root, f"user_{int(user_id)}"))
    if not user_dir.startswith(root + os.sep):
        return None
    candidate = os.path.realpath(os.path.join(user_dir, stored_filename))
    if not candidate.startswith(user_dir + os.sep):
        return None
    return candidate


def save_receipt_file(
    config: ReceiptConfig, user_id: int, extension: str, data: bytes
) -> str:
    """Persist bytes privately under user_<id>/<uuid><ext> and return filename."""
    ext = (extension or "").lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".pdf"}:
        ext = ".bin"
    stored_name = f"{uuid.uuid4().hex}{ext}"
    root = os.path.abspath(config.storage_dir)
    _ensure_private_dir(root)
    user_dir = os.path.join(root, f"user_{int(user_id)}")
    _ensure_private_dir(user_dir)
    target = os.path.join(user_dir, stored_name)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(target, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except Exception:
        try:
            os.unlink(target)
        except OSError:
            pass
        raise
    return stored_name


def read_receipt_file(
    config: ReceiptConfig, user_id: int, stored_filename: Optional[str]
) -> Optional[bytes]:
    path = _resolve_user_path(config, user_id, stored_filename or "")
    if not path or not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        return handle.read()


def delete_receipt_file(
    config: ReceiptConfig, user_id: int, stored_filename: Optional[str]
) -> bool:
    path = _resolve_user_path(config, user_id, stored_filename or "")
    if not path or not os.path.isfile(path):
        return False
    try:
        os.unlink(path)
        return True
    except OSError:
        return False
