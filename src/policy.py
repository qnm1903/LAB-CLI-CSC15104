"""
Policy module - Role-based access control for backup CLI commands.
Loads policy from YAML file and enforces permissions based on OS user.
"""

import os
import yaml
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from .utils import get_os_user, PolicyDeniedError


# Default roles and their allowed commands
DEFAULT_ROLES = {
    "admin": ["init", "backup", "list-snapshots", "verify", "restore", "audit-verify"],
    "operator": ["backup", "list-snapshots", "verify", "restore", "audit-verify"],
    "auditor": ["list-snapshots", "verify", "audit-verify"],
}


class Policy:
    """
    Role-based access control policy.
    Determines which users can run which commands.
    """
    
    def __init__(self, policy_path: Optional[Union[str, Path]] = None):
        """
        Initialize policy from file or defaults.
        
        Args:
            policy_path: Path to policy.yaml file
        """
        self.policy_path = Path(policy_path) if policy_path else None
        self.users: Dict[str, str] = {}  # osUserName -> role
        self.roles: Dict[str, List[str]] = DEFAULT_ROLES.copy()
        
        if self.policy_path and self.policy_path.exists():
            self._load_policy()
    
    def _load_policy(self) -> None:
        """Load policy from YAML file."""
        try:
            with open(self.policy_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f) or {}
            
            # Load users mapping
            self.users = data.get('users', {})
            
            # Load roles (merge with defaults)
            if 'roles' in data:
                for role, commands in data['roles'].items():
                    self.roles[role] = commands
                    
        except yaml.YAMLError as e:
            raise ValueError(f"Invalid policy YAML: {e}")
    
    def get_user_role(self, username: str) -> Optional[str]:
        """
        Get the role assigned to a user.
        
        Args:
            username: OS username
            
        Returns:
            Role name or None if user not in policy
        """
        return self.users.get(username)
    
    def get_role_commands(self, role: str) -> List[str]:
        """
        Get list of commands allowed for a role.
        
        Args:
            role: Role name
            
        Returns:
            List of allowed command names
        """
        return self.roles.get(role, [])
    
    def is_command_allowed(self, username: str, command: str) -> bool:
        """
        Check if a user is allowed to run a command.
        
        Args:
            username: OS username
            command: Command name (e.g., 'backup', 'restore')
            
        Returns:
            True if allowed
        """
        role = self.get_user_role(username)
        if role is None:
            return False
        
        allowed_commands = self.get_role_commands(role)
        return command in allowed_commands
    
    def check_permission(self, command: str) -> str:
        """
        Check permission for current OS user to run a command.
        
        Args:
            command: Command name
            
        Returns:
            Username if allowed
            
        Raises:
            PolicyDeniedError: If user not allowed or cannot determine user
        """
        username = get_os_user()
        
        if username is None:
            raise PolicyDeniedError(
                "Cannot determine OS username. Access denied."
            )
        
        if not self.is_command_allowed(username, command):
            role = self.get_user_role(username)
            if role is None:
                raise PolicyDeniedError(
                    f"User '{username}' is not defined in policy. Access denied."
                )
            else:
                raise PolicyDeniedError(
                    f"User '{username}' (role: {role}) is not allowed to run '{command}'. Access denied."
                )
        
        return username
    
    def get_current_user(self) -> Optional[str]:
        """Get current OS username."""
        return get_os_user()
    
    def list_users(self) -> Dict[str, str]:
        """Get all users and their roles."""
        return self.users.copy()
    
    def list_roles(self) -> Dict[str, List[str]]:
        """Get all roles and their allowed commands."""
        return self.roles.copy()


class PolicyEnforcer:
    """
    Enforces policy for CLI commands.
    Integrates with audit logging.
    """
    
    def __init__(self, policy: Policy, audit_log=None):
        """
        Initialize policy enforcer.
        
        Args:
            policy: Policy instance
            audit_log: Optional AuditLog instance for logging
        """
        self.policy = policy
        self.audit_log = audit_log
    
    def enforce(self, command: str, args: str = "") -> str:
        """
        Enforce policy for a command.
        
        Args:
            command: Command name
            args: Command arguments (for audit logging)
            
        Returns:
            Username if allowed
            
        Raises:
            PolicyDeniedError: If denied
        """
        username = self.policy.get_current_user()
        
        try:
            username = self.policy.check_permission(command)
            return username
            
        except PolicyDeniedError as e:
            # Log denied access if audit log available
            if self.audit_log:
                self.audit_log.log_entry(
                    user=username or "UNKNOWN",
                    command=command,
                    args=args,
                    status="DENY"
                )
            raise


def load_policy(store_path: Optional[Union[str, Path]] = None) -> Policy:
    """
    Load policy from store or default locations.
    
    Args:
        store_path: Path to backup store (checks store/policy.yaml)
        
    Returns:
        Policy instance
    """
    # Try locations in order:
    # 1. Store directory
    # 2. Current directory
    # 3. Default (no file)
    
    locations = []
    
    if store_path:
        store_path = Path(store_path)
        locations.append(store_path / "policy.yaml")
        locations.append(store_path.parent / "policy.yaml")
    
    locations.append(Path("policy.yaml"))
    locations.append(Path("./policy.yaml"))
    
    for path in locations:
        if path.exists():
            return Policy(path)
    
    # Return default policy (empty users)
    return Policy()


def create_default_policy_file(path: Union[str, Path]) -> None:
    """
    Create a default policy.yaml file.
    
    Args:
        path: Path to create policy file
    """
    default_policy = """# Policy configuration for backup CLI
# Users are identified by OS username

users:
  # Map OS username to role
  # Format: username: role
  # Windows: use DOMAIN\\Username or just Username
  # Linux/macOS: use username from whoami

  # Example users (replace with actual usernames):
  # alice: admin
  # bob: operator
  # eve: auditor

roles:
  admin:
    - init
    - backup
    - list-snapshots
    - verify
    - restore
    - audit-verify
  
  operator:
    - backup
    - list-snapshots
    - verify
    - restore
    - audit-verify
  
  auditor:
    - list-snapshots
    - verify
    - audit-verify
"""
    
    with open(path, 'w', encoding='utf-8') as f:
        f.write(default_policy)