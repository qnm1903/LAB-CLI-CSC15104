"""
Manifest module - Creates and manages canonical manifests for snapshots.
Manifests describe the directory tree structure and file-to-chunks mapping.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .chunker import get_chunk_hashes
from .utils import get_relative_path, sha256_string


class Manifest:
    """
    Represents a canonical manifest for a snapshot.
    Contains file-to-chunks mapping and directory structure.
    """
    
    def __init__(self):
        """Initialize empty manifest."""
        self.files: List[Dict[str, Any]] = []
        self.directories: List[str] = []
    
    def add_file(self, relative_path: str, chunk_hashes: List[str], size: int) -> None:
        """
        Add a file entry to the manifest.
        
        Args:
            relative_path: Relative path from source root (forward slashes)
            chunk_hashes: Ordered list of chunk hashes for the file
            size: File size in bytes
        """
        self.files.append({
            "path": relative_path,
            "chunks": chunk_hashes,
            "size": size
        })
    
    def add_directory(self, relative_path: str) -> None:
        """
        Add a directory entry to the manifest.
        
        Args:
            relative_path: Relative path from source root (forward slashes)
        """
        if relative_path and relative_path not in self.directories:
            self.directories.append(relative_path)
    
    def canonicalize(self) -> None:
        """
        Sort manifest entries to ensure deterministic ordering.
        Must be called before serialization.
        """
        # Sort files by path (lexicographic ascending)
        self.files.sort(key=lambda f: f["path"])
        
        # Sort directories (lexicographic ascending)
        self.directories.sort()
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert manifest to dictionary.
        
        Returns:
            Dictionary representation of manifest
        """
        return {
            "files": self.files,
            "directories": self.directories
        }
    
    def to_json(self) -> str:
        """
        Serialize manifest to canonical JSON string.
        Uses sorted keys and no extra whitespace for determinism.
        
        Returns:
            Canonical JSON string
        """
        self.canonicalize()
        return json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(',', ':'),
            ensure_ascii=False
        )
    
    def get_hash(self) -> str:
        """
        Get SHA-256 hash of the canonical manifest.
        
        Returns:
            SHA-256 hash string
        """
        return sha256_string(self.to_json())
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Manifest':
        """
        Create manifest from dictionary.
        
        Args:
            data: Dictionary with 'files' and 'directories' keys
            
        Returns:
            Manifest instance
        """
        manifest = cls()
        manifest.files = data.get("files", [])
        manifest.directories = data.get("directories", [])
        return manifest
    
    @classmethod
    def from_json(cls, json_string: str) -> 'Manifest':
        """
        Create manifest from JSON string.
        
        Args:
            json_string: JSON string representation
            
        Returns:
            Manifest instance
        """
        return cls.from_dict(json.loads(json_string))
    
    def get_file_entries(self) -> List[Dict[str, Any]]:
        """Get list of file entries."""
        return self.files
    
    def get_directories(self) -> List[str]:
        """Get list of directories."""
        return self.directories
    
    def get_all_chunk_hashes(self) -> set:
        """Get set of all unique chunk hashes referenced in manifest."""
        hashes = set()
        for file_entry in self.files:
            hashes.update(file_entry["chunks"])
        return hashes


class ManifestBuilder:
    """
    Builds a manifest from a source directory.
    Walks the directory tree and chunks all files.
    """
    
    def __init__(self, source_path: Union[str, Path]):
        """
        Initialize builder with source directory.
        
        Args:
            source_path: Path to source directory to snapshot
        """
        self.source_path = Path(source_path).resolve()
        self.manifest = Manifest()
    
    def build(self) -> Manifest:
        """
        Build manifest from source directory.
        Walks all files and directories, computing chunk hashes.
        
        Returns:
            Complete manifest for the source directory
        """
        if not self.source_path.is_dir():
            raise NotADirectoryError(f"Source path is not a directory: {self.source_path}")
        
        # Walk directory tree
        for root, dirs, files in os.walk(self.source_path):
            root_path = Path(root)
            
            # Add directories
            for dir_name in dirs:
                dir_path = root_path / dir_name
                relative = get_relative_path(dir_path, self.source_path)
                self.manifest.add_directory(relative)
            
            # Add files
            for file_name in files:
                file_path = root_path / file_name
                relative = get_relative_path(file_path, self.source_path)
                
                # Get file size
                size = file_path.stat().st_size
                
                # Get chunk hashes
                chunk_hashes = get_chunk_hashes(file_path)
                
                self.manifest.add_file(relative, chunk_hashes, size)
        
        # Canonicalize before returning
        self.manifest.canonicalize()
        
        return self.manifest


def build_manifest(source_path: Union[str, Path]) -> Manifest:
    """
    Convenience function to build manifest from source directory.
    
    Args:
        source_path: Path to source directory
        
    Returns:
        Manifest for the directory
    """
    builder = ManifestBuilder(source_path)
    return builder.build()