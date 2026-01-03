"""
Chunker module - Splits files into fixed-size chunks for content-addressable storage.
Uses fixed-size chunking with configurable chunk size (default 1 MiB).
"""

from pathlib import Path
from typing import Generator, List, Tuple, Union

from .utils import CHUNK_SIZE, sha256_hash


class Chunker:
    """
    Handles splitting files into fixed-size chunks.
    Each chunk is identified by its SHA-256 hash.
    """
    
    def __init__(self, chunk_size: int = CHUNK_SIZE):
        """
        Initialize chunker with specified chunk size.
        
        Args:
            chunk_size: Size of each chunk in bytes (default 1 MiB)
        """
        self.chunk_size = chunk_size
    
    def chunk_file(self, file_path: Union[str, Path]) -> Generator[Tuple[bytes, str], None, None]:
        """
        Split a file into chunks and yield (data, hash) tuples.
        
        Args:
            file_path: Path to the file to chunk
            
        Yields:
            Tuple of (chunk_data, chunk_hash)
        """
        with open(file_path, 'rb') as f:
            while True:
                chunk_data = f.read(self.chunk_size)
                if not chunk_data:
                    break
                chunk_hash = sha256_hash(chunk_data)
                yield (chunk_data, chunk_hash)
    
    def get_chunk_hashes(self, file_path: Union[str, Path]) -> List[str]:
        """
        Get list of chunk hashes for a file without storing data.
        
        Args:
            file_path: Path to the file
            
        Returns:
            List of SHA-256 hashes for each chunk in order
        """
        hashes = []
        for _, chunk_hash in self.chunk_file(file_path):
            hashes.append(chunk_hash)
        return hashes
    
    def calculate_file_hash(self, file_path: Union[str, Path]) -> str:
        """
        Calculate a combined hash representing the entire file's content.
        This is the hash of all chunk hashes concatenated.
        
        Args:
            file_path: Path to the file
            
        Returns:
            SHA-256 hash representing file content
        """
        chunk_hashes = self.get_chunk_hashes(file_path)
        combined = ''.join(chunk_hashes)
        return sha256_hash(combined.encode('utf-8'))


# Default chunker instance
default_chunker = Chunker()


def chunk_file(file_path: Union[str, Path]) -> Generator[Tuple[bytes, str], None, None]:
    """Convenience function using default chunker."""
    return default_chunker.chunk_file(file_path)


def get_chunk_hashes(file_path: Union[str, Path]) -> List[str]:
    """Convenience function using default chunker."""
    return default_chunker.get_chunk_hashes(file_path)