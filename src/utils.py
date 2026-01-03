"""
Utils module - Common utility functions for the backup CLI tool.
Provides hashing, file operations, and other shared functionality.
"""

import hashlib
import os
import time
from pathlib import Path
from typing import Optional, Union


# Constants
HASH_ALGORITHM = "sha256"
CHUNK_SIZE = 1024 * 1024  # 1 MiB


def sha256_hash(data: bytes) -> str:
    """Calculate SHA-256 hash of data and return hex string."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(file_path: Union[str, Path]) -> str:
    """Calculate SHA-256 hash of entire file."""
    hasher = hashlib.sha256()
    with open(file_path, 'rb') as f:
        while chunk := f.read(CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def sha256_string(text: str) -> str:
    """Calculate SHA-256 hash of a string."""
    return sha256_hash(text.encode('utf-8'))


def get_timestamp_ms() -> int:
    """Get current timestamp in milliseconds."""
    return int(time.time() * 1000)


def generate_snapshot_id() -> str:
    """Generate a unique snapshot ID based on timestamp."""
    from datetime import datetime
    return f"snap-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


def get_relative_path(file_path: Path, base_path: Path) -> str:
    """Get relative path from base_path to file_path."""
    return str(file_path.relative_to(base_path)).replace('\\', '/')


def ensure_directory(path: Union[str, Path]) -> Path:
    """Ensure directory exists, create if not."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_os_user() -> Optional[str]:
    """
    Get the current OS username.
    Prioritizes SUDO_USER if running via sudo.
    Returns None if cannot determine username.
    
    Note: On Windows, returns just the username (not DOMAIN\\username)
    for simpler policy matching.
    """
    # Check for SUDO_USER first (Linux/macOS)
    sudo_user = os.environ.get('SUDO_USER')
    if sudo_user:
        return sudo_user
    
    # Try to get current username
    try:
        import getpass
        username = getpass.getuser()
        return username
    except Exception:
        return None


def safe_write_file(path: Union[str, Path], content: Union[str, bytes], mode: str = 'w') -> None:
    """
    Safely write content to file using atomic write pattern.
    Writes to temp file first, then renames.
    """
    path = Path(path)
    temp_path = path.with_suffix(path.suffix + '.tmp')
    
    try:
        if isinstance(content, bytes):
            mode = 'wb'
        
        with open(temp_path, mode, encoding='utf-8' if 'b' not in mode else None) as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        
        # Atomic rename (on POSIX systems)
        if os.name == 'nt':
            # Windows doesn't support atomic rename if target exists
            if path.exists():
                path.unlink()
        
        temp_path.rename(path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink()
        raise


def read_file_bytes(path: Union[str, Path]) -> bytes:
    """Read entire file as bytes."""
    with open(path, 'rb') as f:
        return f.read()


def append_line(path: Union[str, Path], line: str) -> None:
    """Append a line to file (for append-only logs)."""
    with open(path, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
        f.flush()
        os.fsync(f.fileno())


def file_exists(path: Union[str, Path]) -> bool:
    """Check if file exists."""
    return Path(path).exists()


def directory_exists(path: Union[str, Path]) -> bool:
    """Check if directory exists."""
    return Path(path).is_dir()


class BackupError(Exception):
    """Base exception for backup operations."""
    pass


class IntegrityError(BackupError):
    """Raised when data integrity check fails."""
    pass


class RollbackDetectedError(BackupError):
    """Raised when rollback attack is detected."""
    pass


class CrashRecoveryError(BackupError):
    """Raised when crash recovery fails."""
    pass


class PolicyDeniedError(BackupError):
    """Raised when policy denies the operation."""
    pass
