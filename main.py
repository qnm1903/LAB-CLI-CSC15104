"""
Main entry point for the backup CLI tool.
Safe Backup & Restore System with Integrity Verification
"""

import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from src.cli import main

if __name__ == "__main__":
    sys.exit(main())