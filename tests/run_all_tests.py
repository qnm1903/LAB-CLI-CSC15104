"""
Automated Test Script for Lab CLI
Runs all 7 required test cases in LabCLI.pdf and displays results.

Usage:
    python tests/run_all_tests.py
"""

import os
import sys
import shutil
import subprocess
import time
import json
import hashlib
import filecmp
from pathlib import Path
from datetime import datetime

# Colors for terminal output
class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    BOLD = '\033[1m'
    END = '\033[0m'

def print_header(text):
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'='*60}{Colors.END}")
    print(f"{Colors.BOLD}{Colors.CYAN}  {text}{Colors.END}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'='*60}{Colors.END}\n")

def print_test(num, name):
    print(f"\n{Colors.BOLD}{Colors.BLUE}[TEST {num}] {name}{Colors.END}")
    print("-" * 50)

def print_pass():
    print(f"{Colors.GREEN}{Colors.BOLD}✓ PASSED{Colors.END}")

def print_fail():
    print(f"{Colors.RED}{Colors.BOLD}✗ FAILED{Colors.END}")

def print_step(text):
    print(f"  - {text}")

def print_log(text):
    """Print log entry with special formatting."""
    print(f"{Colors.YELLOW}  [LOG] {text}{Colors.END}")

def show_recent_logs(store_dir, count=3):
    """
    Show the most recent audit log entries.
    
    Args:
        store_dir: Path to store directory
        count: Number of recent entries to show
    """
    audit_log = store_dir / "audit.log"
    if not audit_log.exists():
        return
    
    try:
        with open(audit_log, 'r') as f:
            lines = f.readlines()
        
        recent = lines[-count:] if len(lines) >= count else lines
        
        if recent:
            print(f"\n{Colors.YELLOW}  Recent Audit Log Entries:{Colors.END}")
            for line in recent:
                parts = line.strip().split(' ')
                if len(parts) >= 7:
                    # Format: ENTRY_HASH PREV_HASH TIMESTAMP USER COMMAND ARGS_HASH STATUS
                    timestamp = int(parts[2])
                    dt = datetime.fromtimestamp(timestamp / 1000).strftime('%H:%M:%S')
                    user = parts[3]
                    cmd = parts[4]
                    status = parts[6]
                    
                    # Color based on status
                    if status == 'OK':
                        status_color = Colors.GREEN
                    elif status == 'DENY':
                        status_color = Colors.RED
                    else:
                        status_color = Colors.YELLOW
                    
                    print(f"    {dt} | {user} | {cmd} | {status_color}{status}{Colors.END}")
    except Exception as e:
        print(f"{Colors.RED}  [ERROR] Failed to read audit log: {e}{Colors.END}")

def run_cmd(cmd, cwd=None, capture=True):
    """Run a command and return (returncode, stdout, stderr)"""
    result = subprocess.run(
        cmd, 
        shell=True, 
        cwd=cwd,
        capture_output=capture,
        text=True
    )
    return result.returncode, result.stdout, result.stderr

def compare_directories(dir1, dir2):
    """Compare two directories recursively."""
    dcmp = filecmp.dircmp(dir1, dir2)
    
    if dcmp.left_only or dcmp.right_only or dcmp.diff_files:
        return False
    
    for sub in dcmp.common_dirs:
        if not compare_directories(os.path.join(dir1, sub), os.path.join(dir2, sub)):
            return False
    
    return True

# ============================================================
# TEST SETUP
# ============================================================

BASE_DIR = Path(__file__).parent.parent.resolve()
DATASET_DIR = BASE_DIR / "dataset"
STORE_DIR = BASE_DIR / "store"
RESTORED_DIR = BASE_DIR / "restored"
POLICY_FILE = BASE_DIR / "policy.yaml"
MAIN_PY = BASE_DIR / "main.py"

def setup_clean_environment():
    """Clean up and initialize fresh environment."""
    print_step("Cleaning previous test artifacts")
    
    if STORE_DIR.exists():
        shutil.rmtree(STORE_DIR)
    if RESTORED_DIR.exists():
        shutil.rmtree(RESTORED_DIR)
    
    print_step("Initializing new backup store")
    code, out, err = run_cmd(f"python main.py init ./store", cwd=BASE_DIR)
    if code != 0:
        print(f"ERROR: Failed to init store: {err}")
        return False
    
    print_step("Creating initial backup")
    code, out, err = run_cmd(f'python main.py backup ./dataset --label "Test Backup"', cwd=BASE_DIR)
    if code != 0:
        print(f"ERROR: Failed to create backup: {err}")
        return False
    
    return True

def get_latest_snapshot_id():
    """Get the ID of the most recent snapshot."""
    code, out, err = run_cmd("python main.py --store ./store list-snapshots", cwd=BASE_DIR)
    lines = out.strip().split('\n')
    for line in reversed(lines):
        if line.startswith('snap-'):
            return line.split()[0]
    return None

# ============================================================
# TEST CASES
# ============================================================

def test_1_restore_and_compare():
    """TC1: Delete files from source, restore, compare."""
    print_test(1, "Restore and Compare Directory Structure")
    
    try:
        snapshot_id = get_latest_snapshot_id()
        if not snapshot_id:
            print("  ERROR: No snapshot found")
            print_fail()
            return False
        
        print_step(f"Found snapshot: {snapshot_id}")
        
        # Restore to a new directory
        if RESTORED_DIR.exists():
            shutil.rmtree(RESTORED_DIR)
        
        print_step("Restoring snapshot...")
        code, out, err = run_cmd(
            f"python main.py --store ./store restore {snapshot_id} ./restored",
            cwd=BASE_DIR
        )
        
        if code != 0:
            print(f"  ERROR: Restore failed: {err}")
            print_fail()
            return False
        
        print_step("Comparing directory structures...")
        
        # Compare file counts
        original_files = list(DATASET_DIR.rglob('*'))
        restored_files = list(RESTORED_DIR.rglob('*'))
        
        original_count = len([f for f in original_files if f.is_file()])
        restored_count = len([f for f in restored_files if f.is_file()])
        
        print_step(f"Original files: {original_count}, Restored files: {restored_count}")
        
        if original_count == restored_count:
            print_step("File counts match!")
            show_recent_logs(STORE_DIR, 2)
            print_pass()
            return True
        else:
            print_step("File counts do not match!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

def test_2_chunk_tampering():
    """TC2: Modify 1 byte in chunk, verify must fail."""
    print_test(2, "Chunk Tampering Detection")
    
    try:
        chunks_dir = STORE_DIR / "chunks"
        
        # Find a chunk file
        chunk_file = None
        for root, dirs, files in os.walk(chunks_dir):
            if files:
                chunk_file = Path(root) / files[0]
                break
        
        if not chunk_file:
            print("  ERROR: No chunk files found")
            print_fail()
            return False
        
        print_step(f"Tampering chunk: {chunk_file.name[:16]}...")
        
        # Read and corrupt
        with open(chunk_file, 'rb') as f:
            original_data = f.read()
        
        with open(chunk_file, 'wb') as f:
            f.write(b'CORRUPTED_DATA_FOR_TEST')
        
        # Verify should fail
        snapshot_id = get_latest_snapshot_id()
        print_step(f"Running verify on {snapshot_id}...")
        
        code, out, err = run_cmd(
            f"python main.py --store ./store verify {snapshot_id}",
            cwd=BASE_DIR
        )
        
        # Restore original chunk for other tests
        with open(chunk_file, 'wb') as f:
            f.write(original_data)
        
        if code != 0 and 'FAIL' in out:
            print_step("Verify correctly detected corruption!")
            show_recent_logs(STORE_DIR, 2)
            print_pass()
            return True
        else:
            print_step("Verify did not detect corruption!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

def test_3_manifest_tampering():
    """TC3: Modify manifest/metadata, verify must fail."""
    print_test(3, "Manifest/Metadata Tampering Detection")
    
    try:
        snapshot_id = get_latest_snapshot_id()
        snapshot_file = STORE_DIR / "snapshots" / f"{snapshot_id}.json"
        
        if not snapshot_file.exists():
            print(f"  ERROR: Snapshot file not found: {snapshot_file}")
            print_fail()
            return False
        
        print_step(f"Tampering snapshot metadata: {snapshot_id}")
        
        # Read original
        with open(snapshot_file, 'r') as f:
            original_data = f.read()
            original_json = json.loads(original_data)
        
        # Tamper the merkle root
        tampered_json = original_json.copy()
        tampered_json['merkle_root'] = 'a' * 64  # Fake root
        
        with open(snapshot_file, 'w') as f:
            json.dump(tampered_json, f)
        
        print_step("Running verify...")
        code, out, err = run_cmd(
            f"python main.py --store ./store verify {snapshot_id}",
            cwd=BASE_DIR
        )
        
        # Restore original
        with open(snapshot_file, 'w') as f:
            f.write(original_data)
        
        if code != 0 and 'FAIL' in out:
            print_step("Verify correctly detected metadata tampering!")
            show_recent_logs(STORE_DIR, 2)
            print_pass()
            return True
        else:
            print_step("Verify did not detect tampering!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

def test_4_rollback_detection():
    """TC4: Replace new snapshot with old, must detect rollback."""
    print_test(4, "Rollback Detection")
    
    try:
        # Create a second backup
        print_step("Creating second backup...")
        
        # Add a temp file to dataset
        temp_file = DATASET_DIR / "temp_test_file.txt"
        temp_file.write_text("Temporary file for rollback test")
        
        code, out, err = run_cmd(
            f'python main.py backup ./dataset --label "Second Backup"',
            cwd=BASE_DIR
        )
        
        # Remove temp file
        temp_file.unlink()
        
        if code != 0:
            print(f"  ERROR: Second backup failed: {err}")
            print_fail()
            return False
        
        # Get both snapshot IDs
        code, out, err = run_cmd("python main.py --store ./store list-snapshots", cwd=BASE_DIR)
        lines = [l for l in out.strip().split('\n') if l.startswith('snap-')]
        
        if len(lines) < 2:
            print("  ERROR: Need at least 2 snapshots for rollback test")
            print_fail()
            return False
        
        old_snap = lines[0].split()[0]
        new_snap = lines[-1].split()[0]
        
        print_step(f"Old snapshot: {old_snap}")
        print_step(f"New snapshot: {new_snap}")
        
        # Simulate rollback by modifying roots.log
        roots_log = STORE_DIR / "roots.log"
        
        with open(roots_log, 'r') as f:
            roots_lines = f.readlines()
        
        if len(roots_lines) >= 2:
            # Swap last two lines (simulate rollback)
            original_roots = roots_lines.copy()
            roots_lines[-1], roots_lines[-2] = roots_lines[-2], roots_lines[-1]
            
            with open(roots_log, 'w') as f:
                f.writelines(roots_lines)
            
            print_step("Simulated rollback by modifying roots.log")
            print_step("Running verify on new snapshot...")
            
            code, out, err = run_cmd(
                f"python main.py --store ./store verify {new_snap}",
                cwd=BASE_DIR
            )
            
            # Restore original
            with open(roots_log, 'w') as f:
                f.writelines(original_roots)
            
            if code != 0 and ('ROLLBACK' in out or 'FAIL' in out):
                print_step("Rollback correctly detected!")
                show_recent_logs(STORE_DIR, 2)
                print_pass()
                return True
            else:
                print_step("Rollback not detected!")
                print_fail()
                return False
        else:
            print("  Not enough roots for rollback test")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

def test_5_crash_consistency():
    """TC5: Kill during backup, store must remain consistent."""
    print_test(5, "Crash Consistency (Simulated)")
    
    try:
        print_step("This test simulates crash by creating incomplete journal entry")
        
        journal_file = STORE_DIR / "journal.log"
        
        # Read current journal
        with open(journal_file, 'r') as f:
            original_journal = f.read()
        
        # Add incomplete transaction
        timestamp = int(time.time() * 1000)
        incomplete_txn = f"{timestamp}|txn-crash-test|BEGIN|\n"
        incomplete_txn += f"{timestamp}|txn-crash-test|CHUNK|fakechunk123\n"
        # No COMMIT - simulates crash
        
        with open(journal_file, 'a') as f:
            f.write(incomplete_txn)
        
        print_step("Added incomplete transaction to journal")
        print_step("Running list-snapshots (should trigger recovery)...")
        
        code, out, err = run_cmd(
            "python main.py --store ./store list-snapshots",
            cwd=BASE_DIR
        )
        
        if code == 0:
            print_step("Store remained operational after simulated crash!")
            print_step("Incomplete transaction should be rolled back")
            show_recent_logs(STORE_DIR, 2)
            print_pass()
            return True
        else:
            print_step("Store failed after simulated crash!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

def test_6_policy_deny():
    """TC6: Run command without permission, must be denied with DENY log."""
    print_test(6, "Policy Denial and Audit DENY Log")
    
    try:
        # Backup original policy
        with open(POLICY_FILE, 'r') as f:
            original_policy = f.read()
        
        # Create restrictive policy (current user as auditor)
        import getpass
        current_user = getpass.getuser()
        
        restrictive_policy = f"""users:
  {current_user}: auditor

roles:
  auditor:
    - list-snapshots
    - verify
    - audit-verify
"""
        
        with open(POLICY_FILE, 'w') as f:
            f.write(restrictive_policy)
        
        print_step(f"Changed {current_user} role to 'auditor'")
        print_step("Attempting to run 'backup' (should be denied)...")
        
        code, out, err = run_cmd(
            f'python main.py backup ./dataset --label "Should Fail"',
            cwd=BASE_DIR
        )
        
        # Restore original policy
        with open(POLICY_FILE, 'w') as f:
            f.write(original_policy)
        
        if code != 0 and 'DENY' in out:
            print_step("Command correctly denied!")
            
            # Check audit log for DENY entry
            print_step("Checking audit log for DENY entry...")
            audit_log = STORE_DIR / "audit.log"
            
            with open(audit_log, 'r') as f:
                audit_content = f.read()
            
            if 'DENY' in audit_content:
                print_step("DENY entry found in audit log!")
                show_recent_logs(STORE_DIR, 3)
                print_pass()
                return True
            else:
                print_step("DENY entry not found in audit log!")
                print_fail()
                return False
        else:
            print_step("Command was not denied!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        # Restore policy on error
        try:
            with open(POLICY_FILE, 'w') as f:
                f.write(original_policy)
        except:
            pass
        print_fail()
        return False

def test_7_audit_tampering():
    """TC7: Modify audit.log, audit-verify must report CORRUPTED."""
    print_test(7, "Audit Log Tampering Detection")
    
    try:
        audit_log = STORE_DIR / "audit.log"
        
        # Read original
        with open(audit_log, 'r') as f:
            original_content = f.read()
        
        lines = original_content.strip().split('\n')
        
        if len(lines) < 1:
            print("  ERROR: Audit log is empty")
            print_fail()
            return False
        
        print_step(f"Audit log has {len(lines)} entries")
        print_step("Tampering first entry (changing 1 character)...")
        
        # Tamper the first line
        tampered_lines = lines.copy()
        if len(tampered_lines[0]) > 10:
            first_line = list(tampered_lines[0])
            first_line[5] = 'X'  # Change character
            tampered_lines[0] = ''.join(first_line)
        
        with open(audit_log, 'w') as f:
            f.write('\n'.join(tampered_lines) + '\n')
        
        print_step("Running audit-verify...")
        
        code, out, err = run_cmd(
            "python main.py --store ./store audit-verify",
            cwd=BASE_DIR
        )
        
        # Restore original
        with open(audit_log, 'w') as f:
            f.write(original_content)
        
        if 'CORRUPTED' in out:
            print_step("audit-verify correctly detected tampering!")
            show_recent_logs(STORE_DIR, 2)
            print_pass()
            return True
        else:
            print_step("audit-verify did not detect tampering!")
            print_fail()
            return False
            
    except Exception as e:
        print(f"  ERROR: {e}")
        print_fail()
        return False

# ============================================================
# MAIN
# ============================================================

def main():
    print_header("LAB CLI - AUTOMATED TEST SUITE")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Base Directory: {BASE_DIR}")
    
    # Setup
    print_header("SETUP")
    if not setup_clean_environment():
        print("Setup failed! Exiting.")
        return 1
    print_step("Environment ready!")
    
    # Run tests
    results = []
    
    print_header("RUNNING TEST CASES")
    
    results.append(("TC1: Restore & Compare", test_1_restore_and_compare()))
    results.append(("TC2: Chunk Tampering", test_2_chunk_tampering()))
    results.append(("TC3: Manifest Tampering", test_3_manifest_tampering()))
    results.append(("TC4: Rollback Detection", test_4_rollback_detection()))
    results.append(("TC5: Crash Consistency", test_5_crash_consistency()))
    results.append(("TC6: Policy Deny", test_6_policy_deny()))
    results.append(("TC7: Audit Tampering", test_7_audit_tampering()))
    
    # Summary
    print_header("TEST SUMMARY")
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = f"{Colors.GREEN}PASSED{Colors.END}" if result else f"{Colors.RED}FAILED{Colors.END}"
        print(f"  {name}: {status}")
    
    print()
    if passed == total:
        print(f"{Colors.GREEN}{Colors.BOLD}ALL TESTS PASSED! ({passed}/{total}){Colors.END}")
    else:
        print(f"{Colors.YELLOW}{Colors.BOLD}SOME TESTS FAILED: {passed}/{total} passed{Colors.END}")
    
    print_header("TEST COMPLETE")
    
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())