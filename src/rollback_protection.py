"""
Rollback Protection module - Prevents rollback attacks on snapshots.
Uses hash chain linking and append-only roots log.
"""

from pathlib import Path
from typing import List, Optional, Tuple, Union

from .utils import append_line, sha256_string, RollbackDetectedError


class RollbackProtection:
    """
    Provides rollback protection using hash chain and append-only roots log.
    Each snapshot contains hash of previous snapshot, forming a chain.
    """
    
    def __init__(self, roots_log_path: Union[str, Path]):
        """
        Initialize rollback protection.
        
        Args:
            roots_log_path: Path to the roots.log file
        """
        self.roots_log_path = Path(roots_log_path)
    
    def get_roots(self) -> List[Tuple[str, int]]:
        """
        Read all roots from the log.
        
        Returns:
            List of (merkle_root, timestamp) tuples in order
        """
        roots = []
        if self.roots_log_path.exists():
            with open(self.roots_log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        parts = line.split(' ', 1)
                        if len(parts) >= 2:
                            roots.append((parts[0], int(parts[1])))
                        elif len(parts) == 1:
                            roots.append((parts[0], 0))
        return roots
    
    def get_latest_root(self) -> Optional[str]:
        """
        Get the most recent Merkle root.
        
        Returns:
            Latest Merkle root, or None if no snapshots exist
        """
        roots = self.get_roots()
        if roots:
            return roots[-1][0]
        return None
    
    def get_previous_root(self, merkle_root: str) -> Optional[str]:
        """
        Get the Merkle root that precedes the given root.
        
        Args:
            merkle_root: The Merkle root to find predecessor for
            
        Returns:
            Previous Merkle root, or None if this is the first
        """
        roots = self.get_roots()
        for i, (root, _) in enumerate(roots):
            if root == merkle_root:
                if i > 0:
                    return roots[i - 1][0]
                return None
        return None
    
    def append_root(self, merkle_root: str, timestamp: int) -> None:
        """
        Append a new Merkle root to the log.
        
        Args:
            merkle_root: New Merkle root to append
            timestamp: Timestamp in milliseconds
        """
        append_line(self.roots_log_path, f"{merkle_root} {timestamp}")
    
    def verify_chain(self, snapshots: List[dict]) -> List[str]:
        """
        Verify the hash chain integrity of snapshots.
        
        Args:
            snapshots: List of snapshot metadata dictionaries
            
        Returns:
            List of error messages (empty if valid)
        """
        errors = []
        
        # Sort snapshots by creation time
        sorted_snapshots = sorted(snapshots, key=lambda s: s.get('created_at', 0))
        
        prev_root = None
        for i, snapshot in enumerate(sorted_snapshots):
            expected_prev = snapshot.get('prev_root')
            merkle_root = snapshot.get('merkle_root')
            snapshot_id = snapshot.get('id', f'snapshot-{i}')
            
            # First snapshot should have no prev_root or empty prev_root
            if i == 0:
                if expected_prev and expected_prev != "":
                    # Check if it's the special "first snapshot" marker
                    if expected_prev != "0" * 64:
                        errors.append(
                            f"First snapshot {snapshot_id} has unexpected prev_root: {expected_prev}"
                        )
            else:
                # Subsequent snapshots should point to previous
                if expected_prev != prev_root:
                    errors.append(
                        f"Snapshot {snapshot_id} has broken chain: "
                        f"expected prev_root={prev_root}, got {expected_prev}"
                    )
            
            prev_root = merkle_root
        
        return errors
    
    def detect_rollback(self, snapshot_metadata: dict) -> bool:
        """
        Check if a snapshot represents a rollback attack.
        
        A rollback is detected when:
        1. Snapshot's merkle_root is not in roots.log
        2. Snapshot's prev_root doesn't match expected chain
        
        Args:
            snapshot_metadata: Snapshot metadata dictionary
            
        Returns:
            True if rollback detected
        """
        merkle_root = snapshot_metadata.get('merkle_root')
        
        # Check if root is in the log
        roots = self.get_roots()
        root_hashes = [r[0] for r in roots]
        
        if merkle_root not in root_hashes:
            return True  # Unknown root - possible rollback
        
        # Verify prev_root chain
        prev_root = snapshot_metadata.get('prev_root')
        root_index = root_hashes.index(merkle_root)
        
        if root_index == 0:
            # First snapshot
            if prev_root and prev_root != "" and prev_root != "0" * 64:
                return True
        else:
            expected_prev = root_hashes[root_index - 1]
            if prev_root != expected_prev:
                return True
        
        return False
    
    def verify_snapshot_order(self, snapshot_id: str, merkle_root: str) -> None:
        """
        Verify that a snapshot hasn't been replaced by an older one.
        
        Args:
            snapshot_id: ID of the snapshot
            merkle_root: Merkle root of the snapshot
            
        Raises:
            RollbackDetectedError: If rollback is detected
        """
        roots = self.get_roots()
        if not roots:
            return  # No history to check
        
        latest_root = roots[-1][0]
        
        # If this snapshot's root is not the latest, it might be a rollback
        if merkle_root != latest_root:
            # Check if it's an older snapshot being accessed (legitimate)
            root_hashes = [r[0] for r in roots]
            if merkle_root in root_hashes:
                return  # Valid older snapshot
            
            # Unknown root - possible tampering
            raise RollbackDetectedError(
                f"Snapshot {snapshot_id} has unknown merkle_root: {merkle_root}"
            )
    
    def get_chain_length(self) -> int:
        """Get number of roots in the chain."""
        return len(self.get_roots())
    
    def get_root_at_index(self, index: int) -> Optional[str]:
        """
        Get the Merkle root at a specific index.
        
        Args:
            index: Index in the roots log (0-based)
            
        Returns:
            Merkle root at index, or None if out of bounds
        """
        roots = self.get_roots()
        if 0 <= index < len(roots):
            return roots[index][0]
        return None


def create_prev_root_for_new_snapshot(roots_log_path: Union[str, Path]) -> str:
    """
    Get the prev_root value for a new snapshot.
    
    Args:
        roots_log_path: Path to roots.log
        
    Returns:
        prev_root value (latest root or zeros for first snapshot)
    """
    protection = RollbackProtection(roots_log_path)
    latest = protection.get_latest_root()
    
    if latest:
        return latest
    
    # First snapshot - use zeros
    return "0" * 64