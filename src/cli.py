"""
CLI module - Command Line Interface for the backup tool.
Provides commands: init, backup, list-snapshots, verify, restore, audit-verify
With policy enforcement and audit logging.
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from .backup_store import BackupStore
from .snapshot import SnapshotManager
from .utils import BackupError, IntegrityError, PolicyDeniedError, get_os_user
from .policy import Policy, load_policy
from .audit import AuditLog, AuditLogger, STATUS_OK, STATUS_DENY, STATUS_FAIL


def format_timestamp(ms: int) -> str:
    """Format millisecond timestamp to readable string."""
    return datetime.fromtimestamp(ms / 1000).strftime('%Y-%m-%d %H:%M:%S')


def format_size(bytes_size: int) -> str:
    """Format bytes to human readable size."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_size < 1024:
            return f"{bytes_size:.2f} {unit}"
        bytes_size /= 1024
    return f"{bytes_size:.2f} PB"


def get_args_string(args, exclude_keys=None) -> str:
    """Convert args to string for audit logging."""
    exclude = exclude_keys or {'command', 'store_path', 'func'}
    parts = []
    for key, value in vars(args).items():
        if key not in exclude and value is not None:
            parts.append(str(value))
    return ' '.join(parts)


class CLIContext:
    """Holds context for CLI operations including policy and audit."""
    
    def __init__(self, store_path: Path, args):
        self.store_path = store_path
        self.args = args
        self.username = get_os_user()
        
        # Load policy
        self.policy = load_policy(store_path)
        
        # Initialize audit logger if store exists
        if store_path.exists():
            self.audit = AuditLogger(store_path)
        else:
            self.audit = None
    
    def check_permission(self, command: str) -> bool:
        """Check if current user has permission for command."""
        if self.username is None:
            return False
        return self.policy.is_command_allowed(self.username, command)
    
    def log_success(self, command: str, args_str: str = "") -> None:
        """Log successful command."""
        if self.audit and self.username:
            self.audit.log_success(self.username, command, args_str)
    
    def log_denied(self, command: str, args_str: str = "") -> None:
        """Log denied command."""
        if self.audit:
            user = self.username or "UNKNOWN"
            self.audit.log_denied(user, command, args_str)
    
    def log_failed(self, command: str, args_str: str = "") -> None:
        """Log failed command."""
        if self.audit and self.username:
            self.audit.log_failed(self.username, command, args_str)


def enforce_policy(ctx: CLIContext, command: str, args_str: str = "") -> bool:
    """
    Enforce policy for a command.
    Returns True if allowed, prints error and logs if denied.
    """
    if ctx.username is None:
        print("[ERROR] Cannot determine OS username. Access denied.")
        ctx.log_denied(command, args_str)
        return False
    
    if not ctx.check_permission(command):
        role = ctx.policy.get_user_role(ctx.username)
        if role is None:
            print(f"[DENY] User '{ctx.username}' is not defined in policy.")
        else:
            print(f"[DENY] User '{ctx.username}' (role: {role}) cannot run '{command}'.")
        ctx.log_denied(command, args_str)
        return False
    
    return True


def cmd_init(args, ctx: CLIContext) -> int:
    """Handle init command."""
    store_path = Path(args.store_path).resolve()
    args_str = str(store_path)
    
    # For init, we check policy but store might not exist yet
    # So we use a temporary policy check
    if ctx.username is None:
        print("[ERROR] Cannot determine OS username. Access denied.")
        return 1
    
    # Check if user is in policy (must be admin for init)
    temp_policy = load_policy(None)  # Load from current dir if exists
    if not temp_policy.is_command_allowed(ctx.username, 'init'):
        role = temp_policy.get_user_role(ctx.username)
        if role is None:
            print(f"[DENY] User '{ctx.username}' is not defined in policy.")
        else:
            print(f"[DENY] User '{ctx.username}' (role: {role}) cannot run 'init'.")
        return 1
    
    try:
        store = BackupStore(store_path)
        
        if store.is_initialized():
            print(f"[WARNING] Store already initialized at: {store_path}")
            # Log success anyway
            audit = AuditLogger(store_path)
            audit.log_success(ctx.username, 'init', args_str)
            return 0
        
        store.init()
        print(f"[SUCCESS] Initialized backup store at: {store_path}")
        print(f"  - Chunks directory: {store.chunks_path}")
        print(f"  - Snapshots directory: {store.snapshots_path}")
        print(f"  - Journal file: {store.journal_path}")
        print(f"  - Roots log: {store.roots_log_path}")
        print(f"  - Audit log: {store.store_path / 'audit.log'}")
        
        # Log success
        audit = AuditLogger(store_path)
        audit.log_success(ctx.username, 'init', args_str)
        
        return 0
        
    except Exception as e:
        print(f"[ERROR] Failed to initialize store: {e}")
        return 1


def cmd_backup(args, ctx: CLIContext) -> int:
    """Handle backup command."""
    source_path = Path(args.source_path).resolve()
    label = args.label or ""
    args_str = f"{source_path} --label {label}" if label else str(source_path)
    
    if not enforce_policy(ctx, 'backup', args_str):
        return 1
    
    try:
        store = BackupStore(ctx.store_path)
        
        if not store.is_initialized():
            print(f"[ERROR] Store not initialized at: {ctx.store_path}")
            print("  Run 'init <store_path>' first")
            ctx.log_failed('backup', args_str)
            return 1
        
        if not source_path.is_dir():
            print(f"[ERROR] Source is not a directory: {source_path}")
            ctx.log_failed('backup', args_str)
            return 1
        
        print(f"Creating snapshot of: {source_path}")
        print(f"Label: {label or '(none)'}")
        print(f"User: {ctx.username}")
        print("Processing files...")
        
        manager = SnapshotManager(store)
        snapshot = manager.create_snapshot(source_path, label)
        
        file_count = len(snapshot.manifest.get_file_entries())
        dir_count = len(snapshot.manifest.get_directories())
        
        print(f"\n[SUCCESS] Snapshot created!")
        print(f"  ID: {snapshot.id}")
        print(f"  Label: {snapshot.label or '(none)'}")
        print(f"  Files: {file_count}")
        print(f"  Directories: {dir_count}")
        print(f"  Merkle root: {snapshot.merkle_root[:16]}...")
        print(f"  Created at: {format_timestamp(snapshot.created_at)}")
        
        ctx.log_success('backup', args_str)
        return 0
        
    except Exception as e:
        print(f"[ERROR] Backup failed: {e}")
        ctx.log_failed('backup', args_str)
        return 1


def cmd_list_snapshots(args, ctx: CLIContext) -> int:
    """Handle list-snapshots command."""
    args_str = ""
    
    if not enforce_policy(ctx, 'list-snapshots', args_str):
        return 1
    
    try:
        store = BackupStore(ctx.store_path)
        
        if not store.is_initialized():
            print(f"[ERROR] Store not initialized at: {ctx.store_path}")
            ctx.log_failed('list-snapshots', args_str)
            return 1
        
        manager = SnapshotManager(store)
        snapshots = manager.list_snapshots()
        
        if not snapshots:
            print("No snapshots found.")
            ctx.log_success('list-snapshots', args_str)
            return 0
        
        print(f"Found {len(snapshots)} snapshot(s):\n")
        print(f"{'ID':<25} {'Label':<20} {'Files':<8} {'Created At':<20}")
        print("-" * 75)
        
        for snap in snapshots:
            snap_id = snap["id"]
            label = snap.get("label", "")[:20] or "(none)"
            file_count = snap.get("file_count", 0)
            created = format_timestamp(snap["created_at"])
            print(f"{snap_id:<25} {label:<20} {file_count:<8} {created:<20}")
        
        ctx.log_success('list-snapshots', args_str)
        return 0
        
    except Exception as e:
        print(f"[ERROR] Failed to list snapshots: {e}")
        ctx.log_failed('list-snapshots', args_str)
        return 1


def cmd_verify(args, ctx: CLIContext) -> int:
    """Handle verify command."""
    snapshot_id = args.snapshot_id
    args_str = snapshot_id
    
    if not enforce_policy(ctx, 'verify', args_str):
        return 1
    
    try:
        store = BackupStore(ctx.store_path)
        
        if not store.is_initialized():
            print(f"[ERROR] Store not initialized at: {ctx.store_path}")
            ctx.log_failed('verify', args_str)
            return 1
        
        print(f"Verifying snapshot: {snapshot_id}")
        print("Checking integrity...")
        
        manager = SnapshotManager(store)
        errors = manager.verify_snapshot(snapshot_id)
        
        if not errors:
            snapshot = manager.get_snapshot(snapshot_id)
            print(f"\n[SUCCESS] Snapshot verified successfully!")
            print(f"  ID: {snapshot.id}")
            print(f"  Merkle root: {snapshot.merkle_root[:16]}...")
            print(f"  Files: {len(snapshot.manifest.get_file_entries())}")
            print(f"  All chunks intact")
            ctx.log_success('verify', args_str)
            return 0
        else:
            print(f"\n[FAIL] Verification failed with {len(errors)} error(s):")
            for error in errors:
                print(f"  - {error}")
            ctx.log_failed('verify', args_str)
            return 1
        
    except FileNotFoundError as e:
        print(f"[ERROR] Snapshot not found: {snapshot_id}")
        ctx.log_failed('verify', args_str)
        return 1
    except Exception as e:
        print(f"[ERROR] Verification failed: {e}")
        ctx.log_failed('verify', args_str)
        return 1


def cmd_restore(args, ctx: CLIContext) -> int:
    """Handle restore command."""
    snapshot_id = args.snapshot_id
    target_path = Path(args.target_path).resolve()
    args_str = f"{snapshot_id} {target_path}"
    
    if not enforce_policy(ctx, 'restore', args_str):
        return 1
    
    try:
        store = BackupStore(ctx.store_path)
        
        if not store.is_initialized():
            print(f"[ERROR] Store not initialized at: {ctx.store_path}")
            ctx.log_failed('restore', args_str)
            return 1
        
        if target_path.exists() and any(target_path.iterdir()):
            if not args.force:
                print(f"[ERROR] Target directory is not empty: {target_path}")
                print("  Use --force to overwrite")
                ctx.log_failed('restore', args_str)
                return 1
        
        print(f"Restoring snapshot: {snapshot_id}")
        print(f"Target: {target_path}")
        print(f"User: {ctx.username}")
        
        manager = SnapshotManager(store)
        
        # Verify before restore
        if not args.skip_verify:
            print("Verifying snapshot integrity...")
            errors = manager.verify_snapshot(snapshot_id)
            if errors:
                print(f"\n[FAIL] Cannot restore - snapshot is corrupted:")
                for error in errors:
                    print(f"  - {error}")
                ctx.log_failed('restore', args_str)
                return 1
        
        print("Restoring files...")
        manager.restore_snapshot(snapshot_id, target_path, verify_first=False)
        
        snapshot = manager.get_snapshot(snapshot_id)
        file_count = len(snapshot.manifest.get_file_entries())
        dir_count = len(snapshot.manifest.get_directories())
        
        print(f"\n[SUCCESS] Snapshot restored!")
        print(f"  Files restored: {file_count}")
        print(f"  Directories restored: {dir_count}")
        print(f"  Target: {target_path}")
        
        ctx.log_success('restore', args_str)
        return 0
        
    except IntegrityError as e:
        print(f"[ERROR] Integrity check failed: {e}")
        ctx.log_failed('restore', args_str)
        return 1
    except FileNotFoundError as e:
        print(f"[ERROR] Snapshot not found: {snapshot_id}")
        ctx.log_failed('restore', args_str)
        return 1
    except Exception as e:
        print(f"[ERROR] Restore failed: {e}")
        ctx.log_failed('restore', args_str)
        return 1


def cmd_audit_verify(args, ctx: CLIContext) -> int:
    """Handle audit-verify command."""
    args_str = ""
    
    if not enforce_policy(ctx, 'audit-verify', args_str):
        return 1
    
    try:
        store = BackupStore(ctx.store_path)
        
        if not store.is_initialized():
            print(f"[ERROR] Store not initialized at: {ctx.store_path}")
            return 1
        
        audit_log = AuditLog(ctx.store_path / "audit.log")
        
        print("Verifying audit log integrity...")
        is_valid, errors = audit_log.verify()
        
        if is_valid:
            head_hash = audit_log.get_head_hash()
            entry_count = audit_log.get_entry_count()
            print(f"\nAUDIT OK")
            print(f"  Entries: {entry_count}")
            if head_hash:
                print(f"  Head hash: {head_hash[:32]}...")
            ctx.log_success('audit-verify', args_str)
            return 0
        else:
            print(f"\nAUDIT CORRUPTED")
            print(f"  Found {len(errors)} error(s):")
            for error in errors:
                print(f"  - {error}")
            ctx.log_failed('audit-verify', args_str)
            return 1
        
    except Exception as e:
        print(f"[ERROR] Audit verification failed: {e}")
        ctx.log_failed('audit-verify', args_str)
        return 1


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="backup-cli",
        description="Secure backup and restore CLI tool with integrity verification, policy enforcement, and audit logging"
    )
    
    parser.add_argument(
        "--store", "-s",
        dest="store_path",
        default="./store",
        help="Path to backup store (default: ./store)"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # init command
    init_parser = subparsers.add_parser("init", help="Initialize a new backup store")
    init_parser.add_argument(
        "store_path",
        nargs="?",
        default=None,
        help="Path to create backup store"
    )
    
    # backup command
    backup_parser = subparsers.add_parser("backup", help="Create a new snapshot")
    backup_parser.add_argument(
        "source_path",
        help="Path to directory to backup"
    )
    backup_parser.add_argument(
        "--label", "-l",
        default="",
        help="Label for the snapshot"
    )
    
    # list-snapshots command
    list_parser = subparsers.add_parser("list-snapshots", help="List all snapshots")
    
    # verify command
    verify_parser = subparsers.add_parser("verify", help="Verify a snapshot's integrity")
    verify_parser.add_argument(
        "snapshot_id",
        help="ID of snapshot to verify"
    )
    
    # restore command
    restore_parser = subparsers.add_parser("restore", help="Restore a snapshot")
    restore_parser.add_argument(
        "snapshot_id",
        help="ID of snapshot to restore"
    )
    restore_parser.add_argument(
        "target_path",
        help="Path to restore to"
    )
    restore_parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="Overwrite existing files"
    )
    restore_parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip integrity verification before restore"
    )
    
    # audit-verify command
    audit_parser = subparsers.add_parser("audit-verify", help="Verify audit log integrity")
    
    return parser


def main(argv=None) -> int:
    """Main entry point for CLI."""
    parser = create_parser()
    args = parser.parse_args(argv)
    
    if not args.command:
        parser.print_help()
        return 0
    
    # Handle store path from init command or global option
    if args.command == "init":
        if args.store_path is None:
            # Use global store path
            args.store_path = parser.parse_args([]).store_path
        store_path = Path(args.store_path).resolve()
    else:
        # Non-init commands use --store option
        if not hasattr(args, 'store_path') or args.store_path is None:
            args.store_path = "./store"
        store_path = Path(args.store_path).resolve()
    
    # Create CLI context with policy and audit
    ctx = CLIContext(store_path, args)
    
    # Dispatch to command handler
    commands = {
        "init": cmd_init,
        "backup": cmd_backup,
        "list-snapshots": cmd_list_snapshots,
        "verify": cmd_verify,
        "restore": cmd_restore,
        "audit-verify": cmd_audit_verify,
    }
    
    handler = commands.get(args.command)
    if handler:
        return handler(args, ctx)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())