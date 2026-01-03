"""
Snapshot module - Manages snapshot creation, storage, and retrieval.
Snapshots represent the state of a directory at a point in time.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .backup_store import BackupStore
from .chunker import Chunker
from .journal import Journal
from .manifest import Manifest, ManifestBuilder
from .merkle import compute_merkle_root
from .rollback_protection import RollbackProtection, create_prev_root_for_new_snapshot
from .utils import (
    ensure_directory,
    generate_snapshot_id,
    get_relative_path,
    get_timestamp_ms,
    safe_write_file,
    IntegrityError,
    RollbackDetectedError,
)


class Snapshot:
    """Represents a snapshot of a directory."""
    
    def __init__(
        self,
        snapshot_id: str,
        label: str,
        created_at: int,
        merkle_root: str,
        prev_root: str,
        manifest: Manifest,
    ):
        self.id = snapshot_id
        self.label = label
        self.created_at = created_at
        self.merkle_root = merkle_root
        self.prev_root = prev_root
        self.manifest = manifest
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert snapshot to dictionary for serialization."""
        return {
            "id": self.id,
            "label": self.label,
            "created_at": self.created_at,
            "merkle_root": self.merkle_root,
            "prev_root": self.prev_root,
            "manifest_hash": self.manifest.get_hash(),
            "manifest": self.manifest.to_dict()
        }
    
    def to_json(self) -> str:
        """Serialize snapshot to JSON."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Snapshot':
        """Create snapshot from dictionary."""
        manifest = Manifest.from_dict(data["manifest"])
        return cls(
            snapshot_id=data["id"],
            label=data.get("label", ""),
            created_at=data["created_at"],
            merkle_root=data["merkle_root"],
            prev_root=data.get("prev_root", ""),
            manifest=manifest
        )
    
    @classmethod
    def from_json(cls, json_string: str) -> 'Snapshot':
        """Create snapshot from JSON string."""
        return cls.from_dict(json.loads(json_string))


class SnapshotManager:
    """
    Manages snapshot operations including creation, listing, and retrieval.
    """
    
    def __init__(self, store: BackupStore):
        """
        Initialize snapshot manager.
        
        Args:
            store: BackupStore instance
        """
        self.store = store
        self.chunker = Chunker()
        self.journal = Journal(store.journal_path)
        self.rollback_protection = RollbackProtection(store.roots_log_path)
    
    def _recover_if_needed(self) -> List[str]:
        """Perform crash recovery if needed."""
        from .journal import CrashRecovery
        recovery = CrashRecovery(self.journal, self.store)
        if recovery.needs_recovery():
            return recovery.recover()
        return []
    
    def create_snapshot(self, source_path: Union[str, Path], label: str) -> Snapshot:
        """
        Create a new snapshot of a directory.
        
        Args:
            source_path: Path to directory to snapshot
            label: User-provided label for the snapshot
            
        Returns:
            Created Snapshot object
        """
        source_path = Path(source_path).resolve()
        
        if not source_path.is_dir():
            raise NotADirectoryError(f"Source is not a directory: {source_path}")
        
        # Recover from any previous crashes
        self._recover_if_needed()
        
        # Start transaction
        txn_id = self.journal.begin_transaction()
        
        try:
            # Build manifest and store chunks
            builder = ManifestBuilder(source_path)
            manifest = Manifest()
            
            # Process each file
            for root, dirs, files in os.walk(source_path):
                root_path = Path(root)
                
                # Add directories to manifest
                for dir_name in dirs:
                    dir_path = root_path / dir_name
                    relative = get_relative_path(dir_path, source_path)
                    manifest.add_directory(relative)
                
                # Process files
                for file_name in files:
                    file_path = root_path / file_name
                    relative = get_relative_path(file_path, source_path)
                    size = file_path.stat().st_size
                    
                    # Chunk file and store chunks
                    chunk_hashes = []
                    for chunk_data, chunk_hash in self.chunker.chunk_file(file_path):
                        # Store chunk (dedup automatically)
                        saved = self.store.save_chunk(chunk_hash, chunk_data)
                        if saved:
                            self.journal.log_chunk(chunk_hash)
                        chunk_hashes.append(chunk_hash)
                    
                    manifest.add_file(relative, chunk_hashes, size)
            
            # Canonicalize manifest
            manifest.canonicalize()
            
            # Log manifest
            self.journal.log_manifest(manifest.get_hash())
            
            # Compute Merkle root
            merkle_root = compute_merkle_root(manifest)
            
            # Get prev_root for chain
            prev_root = create_prev_root_for_new_snapshot(self.store.roots_log_path)
            
            # Create snapshot
            snapshot_id = generate_snapshot_id()
            snapshot = Snapshot(
                snapshot_id=snapshot_id,
                label=label,
                created_at=get_timestamp_ms(),
                merkle_root=merkle_root,
                prev_root=prev_root,
                manifest=manifest
            )
            
            # Save snapshot metadata
            self.journal.log_snapshot(snapshot_id)
            snapshot_path = self.store.snapshots_path / f"{snapshot_id}.json"
            safe_write_file(snapshot_path, snapshot.to_json())
            
            # Append root to roots log
            self.rollback_protection.append_root(merkle_root, snapshot.created_at)
            self.journal.log_root(merkle_root)
            
            # Commit transaction
            self.journal.commit_transaction()
            
            return snapshot
            
        except Exception as e:
            # Abort transaction on error
            self.journal.abort_transaction()
            raise
    
    def list_snapshots(self) -> List[Dict[str, Any]]:
        """
        List all snapshots in the store.
        
        Returns:
            List of snapshot summary dictionaries
        """
        # Recover from any previous crashes
        self._recover_if_needed()
        
        snapshots = []
        
        if self.store.snapshots_path.exists():
            for snapshot_file in self.store.snapshots_path.glob("*.json"):
                try:
                    with open(snapshot_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    snapshots.append({
                        "id": data["id"],
                        "label": data.get("label", ""),
                        "created_at": data["created_at"],
                        "merkle_root": data["merkle_root"],
                        "file_count": len(data.get("manifest", {}).get("files", []))
                    })
                except (json.JSONDecodeError, KeyError):
                    # Skip corrupted snapshot files
                    pass
        
        # Sort by creation time
        snapshots.sort(key=lambda s: s["created_at"])
        
        return snapshots
    
    def get_snapshot(self, snapshot_id: str) -> Snapshot:
        """
        Get a snapshot by ID.
        
        Args:
            snapshot_id: Snapshot ID
            
        Returns:
            Snapshot object
            
        Raises:
            FileNotFoundError: If snapshot doesn't exist
        """
        snapshot_path = self.store.snapshots_path / f"{snapshot_id}.json"
        
        if not snapshot_path.exists():
            raise FileNotFoundError(f"Snapshot not found: {snapshot_id}")
        
        with open(snapshot_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return Snapshot.from_dict(data)
    
    def verify_snapshot(self, snapshot_id: str) -> List[str]:
        """
        Verify a snapshot's integrity.
        
        Args:
            snapshot_id: Snapshot ID to verify
            
        Returns:
            List of error messages (empty if valid)
        """
        errors = []
        
        try:
            snapshot = self.get_snapshot(snapshot_id)
        except FileNotFoundError as e:
            return [str(e)]
        
        # Check for rollback
        if self.rollback_protection.detect_rollback(snapshot.to_dict()):
            errors.append(f"ROLLBACK DETECTED: Snapshot {snapshot_id} may have been tampered")
        
        # Verify Merkle root
        computed_root = compute_merkle_root(snapshot.manifest)
        if computed_root != snapshot.merkle_root:
            errors.append(
                f"Merkle root mismatch: expected {snapshot.merkle_root}, got {computed_root}"
            )
        
        # Verify all chunks exist and have correct hashes
        for file_entry in snapshot.manifest.get_file_entries():
            file_path = file_entry["path"]
            for i, chunk_hash in enumerate(file_entry["chunks"]):
                try:
                    # This will verify hash automatically
                    self.store.load_chunk(chunk_hash, verify=True)
                except FileNotFoundError:
                    errors.append(f"Missing chunk {i} for {file_path}: {chunk_hash}")
                except IntegrityError as e:
                    errors.append(f"Corrupted chunk {i} for {file_path}: {e}")
        
        return errors
    
    def restore_snapshot(
        self,
        snapshot_id: str,
        target_path: Union[str, Path],
        verify_first: bool = True
    ) -> None:
        """
        Restore a snapshot to a target directory.
        
        Args:
            snapshot_id: Snapshot ID to restore
            target_path: Directory to restore to
            verify_first: Whether to verify before restoring
            
        Raises:
            IntegrityError: If verification fails
        """
        target_path = Path(target_path).resolve()
        
        # Optionally verify first
        if verify_first:
            errors = self.verify_snapshot(snapshot_id)
            if errors:
                raise IntegrityError(
                    f"Cannot restore corrupted snapshot:\n" + "\n".join(errors)
                )
        
        snapshot = self.get_snapshot(snapshot_id)
        
        # Create target directory
        ensure_directory(target_path)
        
        # Create directories
        for directory in snapshot.manifest.get_directories():
            dir_path = target_path / directory
            ensure_directory(dir_path)
        
        # Restore files
        for file_entry in snapshot.manifest.get_file_entries():
            file_path = target_path / file_entry["path"]
            
            # Ensure parent directory exists
            ensure_directory(file_path.parent)
            
            # Write file from chunks
            with open(file_path, 'wb') as f:
                for chunk_hash in file_entry["chunks"]:
                    chunk_data = self.store.load_chunk(chunk_hash, verify=True)
                    f.write(chunk_data)


def create_snapshot(
    store_path: Union[str, Path],
    source_path: Union[str, Path],
    label: str
) -> Snapshot:
    """
    Convenience function to create a snapshot.
    
    Args:
        store_path: Path to backup store
        source_path: Path to directory to snapshot
        label: Snapshot label
        
    Returns:
        Created Snapshot
    """
    store = BackupStore(store_path)
    manager = SnapshotManager(store)
    return manager.create_snapshot(source_path, label)