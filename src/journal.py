"""
Journal module - Write-Ahead Logging (WAL) for crash consistency.
Ensures backup operations are atomic and store remains consistent after crash.
"""

import os
import time
from enum import Enum
from pathlib import Path
from typing import List, Optional, Tuple, Union

from .utils import append_line, generate_snapshot_id


class JournalOperation(Enum):
    """Types of journal operations."""
    BEGIN = "BEGIN"
    CHUNK = "CHUNK"
    MANIFEST = "MANIFEST"
    SNAPSHOT = "SNAPSHOT"
    ROOT = "ROOT"
    COMMIT = "COMMIT"
    ABORT = "ABORT"


class JournalEntry:
    """Represents a single journal entry."""
    
    def __init__(self, operation: JournalOperation, data: str, txn_id: str, timestamp: int):
        self.operation = operation
        self.data = data
        self.txn_id = txn_id
        self.timestamp = timestamp
    
    def to_line(self) -> str:
        """Serialize entry to log line."""
        return f"{self.timestamp}|{self.txn_id}|{self.operation.value}|{self.data}"
    
    @classmethod
    def from_line(cls, line: str) -> 'JournalEntry':
        """Parse entry from log line."""
        parts = line.strip().split('|', 3)
        if len(parts) < 4:
            raise ValueError(f"Invalid journal entry: {line}")
        
        timestamp = int(parts[0])
        txn_id = parts[1]
        operation = JournalOperation(parts[2])
        data = parts[3] if len(parts) > 3 else ""
        
        return cls(operation, data, txn_id, timestamp)


class Journal:
    """
    Write-Ahead Log (WAL) for backup operations.
    Ensures atomicity and crash recovery.
    """
    
    def __init__(self, journal_path: Union[str, Path]):
        """
        Initialize journal.
        
        Args:
            journal_path: Path to journal file
        """
        self.journal_path = Path(journal_path)
        self._current_txn_id: Optional[str] = None
    
    def _write_entry(self, operation: JournalOperation, data: str = "") -> None:
        """Write a journal entry."""
        if not self._current_txn_id and operation != JournalOperation.BEGIN:
            raise RuntimeError("No active transaction")
        
        txn_id = self._current_txn_id or ""
        timestamp = int(time.time() * 1000)
        entry = JournalEntry(operation, data, txn_id, timestamp)
        append_line(self.journal_path, entry.to_line())
    
    def begin_transaction(self) -> str:
        """
        Begin a new transaction.
        
        Returns:
            Transaction ID
        """
        self._current_txn_id = f"txn-{int(time.time() * 1000)}"
        self._write_entry(JournalOperation.BEGIN, "")
        return self._current_txn_id
    
    def log_chunk(self, chunk_hash: str) -> None:
        """Log a chunk write operation."""
        self._write_entry(JournalOperation.CHUNK, chunk_hash)
    
    def log_manifest(self, manifest_hash: str) -> None:
        """Log manifest creation."""
        self._write_entry(JournalOperation.MANIFEST, manifest_hash)
    
    def log_snapshot(self, snapshot_id: str) -> None:
        """Log snapshot creation."""
        self._write_entry(JournalOperation.SNAPSHOT, snapshot_id)
    
    def log_root(self, merkle_root: str) -> None:
        """Log Merkle root to roots log."""
        self._write_entry(JournalOperation.ROOT, merkle_root)
    
    def commit_transaction(self) -> None:
        """Commit current transaction."""
        self._write_entry(JournalOperation.COMMIT, "")
        self._current_txn_id = None
    
    def abort_transaction(self) -> None:
        """Abort current transaction."""
        if self._current_txn_id:
            self._write_entry(JournalOperation.ABORT, "")
            self._current_txn_id = None
    
    @property
    def current_transaction(self) -> Optional[str]:
        """Get current transaction ID."""
        return self._current_txn_id
    
    def read_all_entries(self) -> List[JournalEntry]:
        """
        Read all journal entries.
        
        Returns:
            List of journal entries in order
        """
        entries = []
        if self.journal_path.exists():
            with open(self.journal_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            entries.append(JournalEntry.from_line(line))
                        except ValueError:
                            # Skip malformed entries
                            pass
        return entries
    
    def get_uncommitted_transactions(self) -> List[Tuple[str, List[JournalEntry]]]:
        """
        Find transactions that were not committed.
        
        Returns:
            List of (txn_id, entries) for uncommitted transactions
        """
        entries = self.read_all_entries()
        
        # Group entries by transaction
        transactions = {}
        for entry in entries:
            if entry.txn_id not in transactions:
                transactions[entry.txn_id] = []
            transactions[entry.txn_id].append(entry)
        
        # Find uncommitted transactions
        uncommitted = []
        for txn_id, txn_entries in transactions.items():
            if not txn_id:
                continue
            
            has_commit = any(e.operation == JournalOperation.COMMIT for e in txn_entries)
            has_abort = any(e.operation == JournalOperation.ABORT for e in txn_entries)
            
            if not has_commit and not has_abort:
                uncommitted.append((txn_id, txn_entries))
        
        return uncommitted
    
    def get_chunks_to_cleanup(self, txn_entries: List[JournalEntry]) -> List[str]:
        """
        Get chunk hashes that need to be cleaned up for a failed transaction.
        
        Args:
            txn_entries: Journal entries for the transaction
            
        Returns:
            List of chunk hashes to delete
        """
        chunks = []
        for entry in txn_entries:
            if entry.operation == JournalOperation.CHUNK:
                chunks.append(entry.data)
        return chunks
    
    def get_snapshot_to_cleanup(self, txn_entries: List[JournalEntry]) -> Optional[str]:
        """
        Get snapshot ID that needs to be cleaned up for a failed transaction.
        
        Args:
            txn_entries: Journal entries for the transaction
            
        Returns:
            Snapshot ID to delete, or None
        """
        for entry in txn_entries:
            if entry.operation == JournalOperation.SNAPSHOT:
                return entry.data
        return None
    
    def clear(self) -> None:
        """Clear the journal file."""
        if self.journal_path.exists():
            with open(self.journal_path, 'w', encoding='utf-8') as f:
                f.truncate(0)


class CrashRecovery:
    """
    Handles crash recovery by analyzing journal and cleaning up incomplete operations.
    """
    
    def __init__(self, journal: Journal, store):
        """
        Initialize crash recovery.
        
        Args:
            journal: Journal instance
            store: BackupStore instance for cleanup operations
        """
        self.journal = journal
        self.store = store
    
    def recover(self) -> List[str]:
        """
        Perform crash recovery.
        
        Returns:
            List of actions taken during recovery
        """
        actions = []
        
        # Find uncommitted transactions
        uncommitted = self.journal.get_uncommitted_transactions()
        
        for txn_id, entries in uncommitted:
            actions.append(f"Rolling back transaction: {txn_id}")
            
            # Clean up chunks
            chunks = self.journal.get_chunks_to_cleanup(entries)
            for chunk_hash in chunks:
                if self.store.chunk_exists(chunk_hash):
                    # Note: In a real system, we'd need reference counting
                    # to know if a chunk is used by other snapshots
                    pass  # Don't delete chunks as they might be shared
            
            # Clean up snapshot metadata
            snapshot_id = self.journal.get_snapshot_to_cleanup(entries)
            if snapshot_id:
                snapshot_path = self.store.snapshots_path / f"{snapshot_id}.json"
                if snapshot_path.exists():
                    snapshot_path.unlink()
                    actions.append(f"Removed incomplete snapshot: {snapshot_id}")
        
        # Clear journal after recovery
        if uncommitted:
            self.journal.clear()
            actions.append("Journal cleared")
        
        return actions
    
    def needs_recovery(self) -> bool:
        """Check if recovery is needed."""
        return len(self.journal.get_uncommitted_transactions()) > 0