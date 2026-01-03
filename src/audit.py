"""
Audit Log module - Append-only audit log with hash chain.
Records all command executions with tamper detection.
"""

import os
import time
from pathlib import Path
from typing import List, Optional, Tuple, Union

from .utils import get_os_user, sha256_string, get_timestamp_ms


# Status values for audit log
STATUS_OK = "OK"
STATUS_DENY = "DENY"
STATUS_FAIL = "FAIL"

# Initial prev_hash for first entry
INITIAL_PREV_HASH = "0" * 64


class AuditEntry:
    """Represents a single audit log entry."""
    
    def __init__(
        self,
        entry_hash: str,
        prev_hash: str,
        timestamp: int,
        user: str,
        command: str,
        args_hash: str,
        status: str
    ):
        self.entry_hash = entry_hash
        self.prev_hash = prev_hash
        self.timestamp = timestamp
        self.user = user
        self.command = command
        self.args_hash = args_hash
        self.status = status
    
    def to_line(self) -> str:
        """Convert entry to log line format."""
        return f"{self.entry_hash} {self.prev_hash} {self.timestamp} {self.user} {self.command} {self.args_hash} {self.status}"
    
    @classmethod
    def from_line(cls, line: str) -> 'AuditEntry':
        """Parse entry from log line."""
        parts = line.strip().split(' ')
        if len(parts) != 7:
            raise ValueError(f"Invalid audit entry format: {line}")
        
        return cls(
            entry_hash=parts[0],
            prev_hash=parts[1],
            timestamp=int(parts[2]),
            user=parts[3],
            command=parts[4],
            args_hash=parts[5],
            status=parts[6]
        )
    
    def compute_hash(self) -> str:
        """
        Compute the hash for this entry.
        Hash is computed from: prev_hash + timestamp + user + command + args_hash + status
        """
        data = f"{self.prev_hash}{self.timestamp}{self.user}{self.command}{self.args_hash}{self.status}"
        return sha256_string(data)
    
    def verify_hash(self) -> bool:
        """Verify that entry_hash matches computed hash."""
        return self.entry_hash == self.compute_hash()


class AuditLog:
    """
    Append-only audit log with hash chain.
    Records all command executions for accountability.
    """
    
    def __init__(self, log_path: Union[str, Path]):
        """
        Initialize audit log.
        
        Args:
            log_path: Path to audit.log file
        """
        self.log_path = Path(log_path)
        self._last_hash: Optional[str] = None
    
    def _get_last_hash(self) -> str:
        """Get the hash of the last entry, or initial hash if empty."""
        if self._last_hash:
            return self._last_hash
        
        entries = self.read_all()
        if entries:
            self._last_hash = entries[-1].entry_hash
            return self._last_hash
        
        return INITIAL_PREV_HASH
    
    def log_entry(
        self,
        user: str,
        command: str,
        args: str,
        status: str
    ) -> AuditEntry:
        """
        Log a command execution.
        
        Args:
            user: OS username who executed command
            command: Command name
            args: Command arguments (will be hashed)
            status: OK, DENY, or FAIL
            
        Returns:
            Created AuditEntry
        """
        if status not in (STATUS_OK, STATUS_DENY, STATUS_FAIL):
            raise ValueError(f"Invalid status: {status}. Must be OK, DENY, or FAIL")
        
        # Compute args hash
        args_hash = sha256_string(args)
        
        # Get timestamp
        timestamp = get_timestamp_ms()
        
        # Get previous hash
        prev_hash = self._get_last_hash()
        
        # Create entry with placeholder hash
        entry = AuditEntry(
            entry_hash="",  # Will be computed
            prev_hash=prev_hash,
            timestamp=timestamp,
            user=user,
            command=command,
            args_hash=args_hash,
            status=status
        )
        
        # Compute entry hash
        entry.entry_hash = entry.compute_hash()
        
        # Append to log file
        self._append_entry(entry)
        
        # Update cached last hash
        self._last_hash = entry.entry_hash
        
        return entry
    
    def _append_entry(self, entry: AuditEntry) -> None:
        """Append an entry to the log file."""
        # Ensure parent directory exists
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(self.log_path, 'a', encoding='utf-8') as f:
            f.write(entry.to_line() + '\n')
            f.flush()
            os.fsync(f.fileno())
    
    def read_all(self) -> List[AuditEntry]:
        """
        Read all entries from the log.
        
        Returns:
            List of AuditEntry objects in order
        """
        entries = []
        
        if not self.log_path.exists():
            return entries
        
        with open(self.log_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(AuditEntry.from_line(line))
                    except ValueError:
                        # Skip malformed entries during read
                        # (will be caught during verify)
                        pass
        
        return entries
    
    def verify(self) -> Tuple[bool, List[str]]:
        """
        Verify integrity of the entire audit log.
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        entries = []
        
        if not self.log_path.exists():
            return True, []  # Empty log is valid
        
        line_number = 0
        with open(self.log_path, 'r', encoding='utf-8') as f:
            for line in f:
                line_number += 1
                line = line.strip()
                if not line:
                    continue
                
                try:
                    entry = AuditEntry.from_line(line)
                    entries.append((line_number, entry))
                except ValueError as e:
                    errors.append(f"Line {line_number}: Malformed entry - {e}")
        
        # Verify hash chain
        expected_prev = INITIAL_PREV_HASH
        
        for line_num, entry in entries:
            # Check prev_hash links to previous entry
            if entry.prev_hash != expected_prev:
                errors.append(
                    f"Line {line_num}: Chain broken - expected prev_hash={expected_prev[:16]}..., "
                    f"got {entry.prev_hash[:16]}..."
                )
            
            # Check entry_hash is correct
            computed = entry.compute_hash()
            if entry.entry_hash != computed:
                errors.append(
                    f"Line {line_num}: Hash mismatch - expected {computed[:16]}..., "
                    f"got {entry.entry_hash[:16]}..."
                )
            
            # Update expected prev for next entry
            expected_prev = entry.entry_hash
        
        return len(errors) == 0, errors
    
    def get_head_hash(self) -> Optional[str]:
        """Get the hash of the most recent entry."""
        entries = self.read_all()
        if entries:
            return entries[-1].entry_hash
        return None
    
    def get_entry_count(self) -> int:
        """Get total number of entries in the log."""
        return len(self.read_all())


class AuditLogger:
    """
    Helper class for easy audit logging in CLI commands.
    """
    
    def __init__(self, store_path: Union[str, Path]):
        """
        Initialize audit logger for a store.
        
        Args:
            store_path: Path to backup store
        """
        store_path = Path(store_path)
        self.audit_log = AuditLog(store_path / "audit.log")
    
    def log_success(self, user: str, command: str, args: str = "") -> None:
        """Log successful command execution."""
        self.audit_log.log_entry(user, command, args, STATUS_OK)
    
    def log_denied(self, user: str, command: str, args: str = "") -> None:
        """Log denied command (policy rejection)."""
        self.audit_log.log_entry(user, command, args, STATUS_DENY)
    
    def log_failed(self, user: str, command: str, args: str = "") -> None:
        """Log failed command (execution error)."""
        self.audit_log.log_entry(user, command, args, STATUS_FAIL)
    
    def verify(self) -> Tuple[bool, List[str]]:
        """Verify audit log integrity."""
        return self.audit_log.verify()


def compute_args_hash(args: List[str]) -> str:
    """
    Compute hash of command arguments.
    Joins arguments with single space as per spec.
    
    Args:
        args: List of argument strings
        
    Returns:
        SHA-256 hash string
    """
    args_str = ' '.join(args)
    return sha256_string(args_str)