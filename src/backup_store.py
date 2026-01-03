"""
Backup Store module - Content-addressable storage for chunks.
Stores chunks by their SHA-256 hash with 2-character prefix directories.
"""

import json
import os
from pathlib import Path
from typing import Optional, Union

from .utils import (
    ensure_directory,
    file_exists,
    read_file_bytes,
    safe_write_file,
    sha256_hash,
    IntegrityError,
)


class BackupStore:
    """
    Content-addressable storage for backup chunks.
    Chunks are stored in a directory structure: chunks/<2-char-prefix>/<full-hash>
    """
    
    CHUNKS_DIR = "chunks"
    SNAPSHOTS_DIR = "snapshots"
    STORE_METADATA = "store.json"
    ROOTS_LOG = "roots.log"
    JOURNAL_FILE = "journal.log"
    
    def __init__(self, store_path: Union[str, Path]):
        """
        Initialize backup store.
        
        Args:
            store_path: Path to the backup store directory
        """
        self.store_path = Path(store_path)
        self.chunks_path = self.store_path / self.CHUNKS_DIR
        self.snapshots_path = self.store_path / self.SNAPSHOTS_DIR
        self.metadata_path = self.store_path / self.STORE_METADATA
        self.roots_log_path = self.store_path / self.ROOTS_LOG
        self.journal_path = self.store_path / self.JOURNAL_FILE
    
    def is_initialized(self) -> bool:
        """Check if store is properly initialized."""
        return (
            self.store_path.is_dir() and
            self.chunks_path.is_dir() and
            self.snapshots_path.is_dir() and
            self.metadata_path.exists()
        )
    
    def init(self) -> None:
        """
        Initialize a new backup store.
        Creates necessary directories and metadata files.
        """
        if self.is_initialized():
            raise FileExistsError(f"Store already initialized at {self.store_path}")
        
        # Create directories
        ensure_directory(self.store_path)
        ensure_directory(self.chunks_path)
        ensure_directory(self.snapshots_path)
        
        # Create metadata file
        metadata = {
            "version": "1.0",
            "chunk_size": 1048576,  # 1 MiB
            "hash_algorithm": "sha256",
            "created_at": __import__('time').time()
        }
        safe_write_file(self.metadata_path, json.dumps(metadata, indent=2))
        
        # Create empty roots log
        if not self.roots_log_path.exists():
            self.roots_log_path.touch()
        
        # Create empty journal
        if not self.journal_path.exists():
            self.journal_path.touch()
    
    def _get_chunk_path(self, chunk_hash: str) -> Path:
        """Get the file path for a chunk based on its hash."""
        prefix = chunk_hash[:2]
        return self.chunks_path / prefix / chunk_hash
    
    def chunk_exists(self, chunk_hash: str) -> bool:
        """Check if a chunk already exists in the store."""
        return self._get_chunk_path(chunk_hash).exists()
    
    def save_chunk(self, chunk_hash: str, data: bytes, verify: bool = True) -> bool:
        """
        Save a chunk to the store.
        
        Args:
            chunk_hash: SHA-256 hash of the chunk
            data: Chunk data bytes
            verify: Whether to verify hash matches data
            
        Returns:
            True if chunk was saved, False if already existed
            
        Raises:
            IntegrityError: If verify=True and hash doesn't match data
        """
        if verify:
            computed_hash = sha256_hash(data)
            if computed_hash != chunk_hash:
                raise IntegrityError(
                    f"Chunk hash mismatch: expected {chunk_hash}, got {computed_hash}"
                )
        
        if self.chunk_exists(chunk_hash):
            return False  # Already exists (dedup)
        
        chunk_path = self._get_chunk_path(chunk_hash)
        ensure_directory(chunk_path.parent)
        
        # Write chunk data
        with open(chunk_path, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        
        return True
    
    def load_chunk(self, chunk_hash: str, verify: bool = True) -> bytes:
        """
        Load a chunk from the store.
        
        Args:
            chunk_hash: SHA-256 hash of the chunk
            verify: Whether to verify the loaded data hash
            
        Returns:
            Chunk data bytes
            
        Raises:
            FileNotFoundError: If chunk doesn't exist
            IntegrityError: If verify=True and hash doesn't match
        """
        chunk_path = self._get_chunk_path(chunk_hash)
        
        if not chunk_path.exists():
            raise FileNotFoundError(f"Chunk not found: {chunk_hash}")
        
        data = read_file_bytes(chunk_path)
        
        if verify:
            computed_hash = sha256_hash(data)
            if computed_hash != chunk_hash:
                raise IntegrityError(
                    f"Chunk corrupted: expected {chunk_hash}, got {computed_hash}"
                )
        
        return data
    
    def delete_chunk(self, chunk_hash: str) -> bool:
        """
        Delete a chunk from the store.
        
        Args:
            chunk_hash: SHA-256 hash of the chunk
            
        Returns:
            True if deleted, False if didn't exist
        """
        chunk_path = self._get_chunk_path(chunk_hash)
        if chunk_path.exists():
            chunk_path.unlink()
            return True
        return False
    
    def get_chunk_count(self) -> int:
        """Count total number of chunks in the store."""
        count = 0
        if self.chunks_path.exists():
            for prefix_dir in self.chunks_path.iterdir():
                if prefix_dir.is_dir():
                    count += len(list(prefix_dir.iterdir()))
        return count
    
    def get_store_size(self) -> int:
        """Calculate total size of all chunks in bytes."""
        total = 0
        if self.chunks_path.exists():
            for prefix_dir in self.chunks_path.iterdir():
                if prefix_dir.is_dir():
                    for chunk_file in prefix_dir.iterdir():
                        total += chunk_file.stat().st_size
        return total
    
    def verify_all_chunks(self) -> list:
        """
        Verify integrity of all chunks in the store.
        
        Returns:
            List of corrupted chunk hashes
        """
        corrupted = []
        if self.chunks_path.exists():
            for prefix_dir in self.chunks_path.iterdir():
                if prefix_dir.is_dir():
                    for chunk_file in prefix_dir.iterdir():
                        chunk_hash = chunk_file.name
                        try:
                            self.load_chunk(chunk_hash, verify=True)
                        except IntegrityError:
                            corrupted.append(chunk_hash)
        return corrupted