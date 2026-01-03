"""
src package initialization.
Exports main classes and functions for the backup CLI tool.
"""

from .utils import (
    CHUNK_SIZE,
    sha256_hash,
    sha256_file,
    sha256_string,
    get_os_user,
    BackupError,
    IntegrityError,
    RollbackDetectedError,
    CrashRecoveryError,
    PolicyDeniedError,
)

from .chunker import Chunker, chunk_file, get_chunk_hashes
from .backup_store import BackupStore
from .manifest import Manifest, ManifestBuilder, build_manifest
from .merkle import MerkleTree, compute_merkle_root, verify_merkle_root
from .journal import Journal, JournalOperation, CrashRecovery
from .rollback_protection import RollbackProtection
from .snapshot import Snapshot, SnapshotManager, create_snapshot
from .policy import Policy, PolicyEnforcer, load_policy
from .audit import AuditLog, AuditEntry, AuditLogger, STATUS_OK, STATUS_DENY, STATUS_FAIL


__all__ = [
    # Constants
    'CHUNK_SIZE',
    
    # Utils
    'sha256_hash',
    'sha256_file', 
    'sha256_string',
    'get_os_user',
    
    # Exceptions
    'BackupError',
    'IntegrityError',
    'RollbackDetectedError',
    'CrashRecoveryError',
    'PolicyDeniedError',
    
    # Chunker
    'Chunker',
    'chunk_file',
    'get_chunk_hashes',
    
    # Backup Store
    'BackupStore',
    
    # Manifest
    'Manifest',
    'ManifestBuilder',
    'build_manifest',
    
    # Merkle
    'MerkleTree',
    'compute_merkle_root',
    'verify_merkle_root',
    
    # Journal
    'Journal',
    'JournalOperation',
    'CrashRecovery',
    
    # Rollback Protection
    'RollbackProtection',
    
    # Snapshot
    'Snapshot',
    'SnapshotManager',
    'create_snapshot',
    
    # Policy
    'Policy',
    'PolicyEnforcer',
    'load_policy',
    
    # Audit
    'AuditLog',
    'AuditEntry',
    'AuditLogger',
    'STATUS_OK',
    'STATUS_DENY',
    'STATUS_FAIL',
]