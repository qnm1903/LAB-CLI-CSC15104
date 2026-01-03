"""
Merkle Tree module - Computes and verifies Merkle roots for snapshots.
Uses SHA-256 for all hash computations.
"""

from typing import List, Optional, Tuple

from .utils import sha256_string
from .manifest import Manifest


class MerkleTree:
    """
    Merkle Tree implementation for snapshot verification.
    Computes a single root hash from file entries in manifest.
    """
    
    def __init__(self, leaf_hashes: List[str]):
        """
        Initialize Merkle tree with leaf hashes.
        
        Args:
            leaf_hashes: List of hashes representing leaf nodes
        """
        self.leaves = leaf_hashes
        self.root: Optional[str] = None
        self.tree: List[List[str]] = []
    
    def compute_root(self) -> str:
        """
        Compute the Merkle root hash.
        
        Returns:
            Merkle root hash string
        """
        if not self.leaves:
            # Empty tree - return hash of empty string
            self.root = sha256_string("")
            return self.root
        
        # Start with leaf level
        current_level = self.leaves.copy()
        self.tree = [current_level]
        
        # Build tree bottom-up
        while len(current_level) > 1:
            next_level = []
            
            # If odd number of nodes, duplicate the last one
            if len(current_level) % 2 == 1:
                current_level.append(current_level[-1])
            
            # Pair nodes and compute parent hashes
            for i in range(0, len(current_level), 2):
                left = current_level[i]
                right = current_level[i + 1]
                parent = sha256_string(left + right)
                next_level.append(parent)
            
            self.tree.append(next_level)
            current_level = next_level
        
        self.root = current_level[0]
        return self.root
    
    def get_proof(self, index: int) -> List[Tuple[str, str]]:
        """
        Get Merkle proof for a leaf at given index.
        
        Args:
            index: Index of the leaf node
            
        Returns:
            List of (sibling_hash, position) tuples
            position is 'L' or 'R' indicating sibling position
        """
        if not self.tree:
            self.compute_root()
        
        proof = []
        current_index = index
        
        for level in self.tree[:-1]:  # Exclude root level
            # Determine sibling
            if current_index % 2 == 0:
                # Current is left child, sibling is right
                sibling_index = current_index + 1
                if sibling_index < len(level):
                    proof.append((level[sibling_index], 'R'))
                else:
                    proof.append((level[current_index], 'R'))  # Duplicate
            else:
                # Current is right child, sibling is left
                sibling_index = current_index - 1
                proof.append((level[sibling_index], 'L'))
            
            # Move to parent level
            current_index = current_index // 2
        
        return proof
    
    @staticmethod
    def verify_proof(leaf_hash: str, proof: List[Tuple[str, str]], root: str) -> bool:
        """
        Verify a Merkle proof.
        
        Args:
            leaf_hash: Hash of the leaf to verify
            proof: List of (sibling_hash, position) tuples
            root: Expected Merkle root
            
        Returns:
            True if proof is valid
        """
        current = leaf_hash
        
        for sibling, position in proof:
            if position == 'L':
                current = sha256_string(sibling + current)
            else:
                current = sha256_string(current + sibling)
        
        return current == root


def compute_file_hash(path: str, chunk_hashes: List[str]) -> str:
    """
    Compute hash for a file entry.
    
    Args:
        path: Relative file path
        chunk_hashes: List of chunk hashes for the file
        
    Returns:
        Hash representing the file entry
    """
    chunks_str = ','.join(chunk_hashes)
    return sha256_string(f"{path}:{chunks_str}")


def compute_merkle_root(manifest: Manifest) -> str:
    """
    Compute Merkle root from a manifest.
    
    Args:
        manifest: Manifest to compute root for
        
    Returns:
        Merkle root hash string
    """
    # Ensure manifest is canonicalized
    manifest.canonicalize()
    
    # Compute leaf hash for each file
    leaf_hashes = []
    for file_entry in manifest.get_file_entries():
        file_hash = compute_file_hash(
            file_entry["path"],
            file_entry["chunks"]
        )
        leaf_hashes.append(file_hash)
    
    # Add directory hashes
    for directory in manifest.get_directories():
        dir_hash = sha256_string(f"DIR:{directory}")
        leaf_hashes.append(dir_hash)
    
    # Build and compute Merkle tree
    tree = MerkleTree(leaf_hashes)
    return tree.compute_root()


def verify_merkle_root(manifest: Manifest, expected_root: str) -> bool:
    """
    Verify that manifest matches expected Merkle root.
    
    Args:
        manifest: Manifest to verify
        expected_root: Expected Merkle root hash
        
    Returns:
        True if manifest matches expected root
    """
    computed_root = compute_merkle_root(manifest)
    return computed_root == expected_root