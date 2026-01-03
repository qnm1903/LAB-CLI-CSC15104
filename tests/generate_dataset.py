#!/usr/bin/env python3
"""
Test dataset generator for backup CLI testing.
Creates a dataset with various file types and sizes for testing backup/restore.
"""

import os
import random
import string
import hashlib
from pathlib import Path


def random_bytes(size: int) -> bytes:
    """Generate random bytes of specified size."""
    return bytes(random.getrandbits(8) for _ in range(size))


def random_text(size: int) -> str:
    """Generate random text of approximately specified size."""
    chars = string.ascii_letters + string.digits + string.punctuation + ' \n\t'
    return ''.join(random.choice(chars) for _ in range(size))


def create_test_dataset(base_path: Path, target_size_mb: int = 50, file_count: int = 500):
    """
    Create a test dataset with various files.
    
    Args:
        base_path: Directory to create dataset in
        target_size_mb: Approximate total size in MB
        file_count: Approximate number of files to create
    """
    base_path = Path(base_path)
    base_path.mkdir(parents=True, exist_ok=True)
    
    # Calculate average file size
    avg_size = (target_size_mb * 1024 * 1024) // file_count
    
    # Define file types and their proportions
    file_types = [
        ('text', '.txt', 0.3),
        ('code', '.py', 0.2),
        ('config', '.json', 0.1),
        ('log', '.log', 0.15),
        ('data', '.dat', 0.15),
        ('binary', '.bin', 0.1),
    ]
    
    # Define subdirectory structure
    subdirs = [
        '',
        'src',
        'src/models',
        'src/utils',
        'data',
        'data/raw',
        'data/processed',
        'logs',
        'config',
        'assets',
        'assets/images',
        'tests',
    ]
    
    # Create subdirectories
    for subdir in subdirs:
        (base_path / subdir).mkdir(parents=True, exist_ok=True)
    
    print(f"Creating test dataset...")
    print(f"  Target size: ~{target_size_mb} MB")
    print(f"  Target files: ~{file_count}")
    
    total_size = 0
    created_files = 0
    
    for i in range(file_count):
        # Select random file type
        file_type, ext, _ = random.choices(file_types, weights=[t[2] for t in file_types])[0]
        
        # Select random subdirectory
        subdir = random.choice(subdirs)
        
        # Generate filename
        filename = f"file_{i:04d}{ext}"
        file_path = base_path / subdir / filename
        
        # Generate file size (vary around average)
        size = int(avg_size * random.uniform(0.1, 3.0))
        size = max(100, min(size, 10 * 1024 * 1024))  # 100B to 10MB
        
        # Generate content based on type
        if file_type in ('text', 'log'):
            content = random_text(size).encode('utf-8')
        elif file_type == 'code':
            content = generate_python_code(size).encode('utf-8')
        elif file_type == 'config':
            content = generate_json_config(size).encode('utf-8')
        else:
            content = random_bytes(size)
        
        # Write file
        with open(file_path, 'wb') as f:
            f.write(content)
        
        total_size += len(content)
        created_files += 1
        
        if created_files % 100 == 0:
            print(f"  Created {created_files} files...")
    
    # Create some duplicate files (for dedup testing)
    print("  Creating duplicate files for dedup testing...")
    sample_files = list(base_path.rglob('*.txt'))[:5]
    for i, sample in enumerate(sample_files):
        if sample.exists():
            dup_path = base_path / f"duplicate_{i}.txt"
            with open(sample, 'rb') as src:
                with open(dup_path, 'wb') as dst:
                    dst.write(src.read())
    
    print(f"\n[SUCCESS] Test dataset created!")
    print(f"  Location: {base_path}")
    print(f"  Total files: {created_files}")
    print(f"  Total size: {total_size / (1024*1024):.2f} MB")
    print(f"  Directories: {len(subdirs)}")


def generate_python_code(size: int) -> str:
    """Generate fake Python code."""
    templates = [
        'def function_{n}(x, y):\n    """Docstring for function."""\n    result = x + y\n    return result\n\n',
        'class Class_{n}:\n    def __init__(self):\n        self.value = {n}\n    \n    def method(self):\n        return self.value * 2\n\n',
        '# Comment line {n}\nimport os\nimport sys\n\nVARIABLE_{n} = "{text}"\n\n',
        'for i in range({n}):\n    print(f"Iteration {{i}}")\n    if i % 2 == 0:\n        continue\n\n',
    ]
    
    code = "#!/usr/bin/env python3\n\"\"\"\nGenerated test file.\n\"\"\"\n\n"
    n = 0
    while len(code) < size:
        template = random.choice(templates)
        code += template.format(n=n, text=random_text(20))
        n += 1
    
    return code[:size]


def generate_json_config(size: int) -> str:
    """Generate fake JSON config."""
    import json
    
    config = {
        "version": "1.0.0",
        "settings": {},
        "features": [],
        "metadata": {}
    }
    
    n = 0
    current_size = len(json.dumps(config))
    
    while current_size < size:
        config["settings"][f"setting_{n}"] = {
            "enabled": random.choice([True, False]),
            "value": random.randint(0, 1000),
            "description": random_text(50)
        }
        config["features"].append({
            "name": f"feature_{n}",
            "active": random.choice([True, False])
        })
        n += 1
        current_size = len(json.dumps(config, indent=2))
    
    return json.dumps(config, indent=2)[:size]


if __name__ == "__main__":
    import sys
    
    # Default values
    dataset_path = Path("./dataset")
    size_mb = 50
    file_count = 500
    
    # Parse arguments
    if len(sys.argv) > 1:
        dataset_path = Path(sys.argv[1])
    if len(sys.argv) > 2:
        size_mb = int(sys.argv[2])
    if len(sys.argv) > 3:
        file_count = int(sys.argv[3])
    
    create_test_dataset(dataset_path, size_mb, file_count)
