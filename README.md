# Lab CLI - Backup & Restore System

**Môn học**: An toàn và Phục hồi Dữ liệu  
**Đồ án**: Sao lưu & Phục hồi Dữ liệu An toàn

## Tổng Quan

Đây là chương trình CLI để sao lưu và phục hồi thư mục dữ liệu theo dạng snapshot với các tính năng:
- Kiểm chứng tính toàn vẹn dữ liệu (Merkle root)
- Chống rollback (Hash chain + roots.log)
- An toàn khi crash (WAL/Journal)
- Content-addressable storage (Deduplication)
- Policy kiểm soát thao tác (Role-based access control)
- Audit log với hash chain (Tamper detection)

## Cài Đặt

```bash
# Cài đặt dependencies
pip install -r requirements.txt

# Hoặc không cần dependencies
python main.py --help
```

## Cấu Trúc Thư Mục

```
Lab CLI/
├── main.py                 # Entry point
├── policy.yaml             # Policy configuration
├── src/                    # Source code
│   ├── __init__.py
│   ├── cli.py              # CLI commands
│   ├── utils.py            # Utilities & helpers
│   ├── chunker.py          # File chunking
│   ├── backup_store.py     # Content-addressable storage
│   ├── manifest.py         # Canonical manifest
│   ├── merkle.py           # Merkle tree
│   ├── snapshot.py         # Snapshot management
│   ├── journal.py          # WAL for crash consistency
│   ├── rollback_protection.py  # Anti-rollback
│   ├── policy.py           # Role-based access control
│   └── audit.py            # Audit log with hash chain
├── store/                  # Backup store (created by init)
│   ├── chunks/             # Stored chunks
│   ├── snapshots/          # Snapshot metadata
│   ├── journal.log         # WAL file
│   ├── roots.log           # Merkle roots history
│   └── audit.log           # Audit log
├── dataset/                # Test data
└── tests/                  # Test scripts
```

## Sử Dụng

### 1. Khởi tạo Backup Store

```bash
python main.py init ./store
```

### 2. Tạo Backup (Snapshot)

```bash
python main.py --store ./store backup ./dataset --label "My backup"
```

### 3. Liệt kê Snapshots

```bash
python main.py --store ./store list-snapshots
```

### 4. Verify Snapshot

```bash
python main.py --store ./store verify <snapshot_id>
```

### 5. Restore Snapshot

```bash
python main.py --store ./store restore <snapshot_id> ./restored
```

## Thông Số

### Chunk Size
- **Kích thước**: 1 MB

### Hash Algorithm
- **Thuật toán**: SHA-256
- **Sử dụng cho**: Chunk Hashing, Merkle Tree, Entry Hash

### Canonical Manifest Format

Manifest được serialize thành JSON với các quy tắc sau để đảm bảo tính tất định:

```json
{
    "directories": ["sorted", "list", "of", "dirs"],
    "files": [
        {
            "chunks": ["chunk_hash_1", "chunk_hash_2"],
            "path": "relative/path/to/file.txt",
            "size": 12345
        }
    ]
}
```

**Quy tắc**:
1. Files được sắp xếp theo `path` (lexicographic ascending)
2. Directories được sắp xếp theo thứ tự tăng dần
3. JSON encoding với `sort_keys=True`, `separators=(',', ':')`
4. Không có whitespace thừa

### Thuật toán Merkle Tree

1. Với mỗi file trong manifest (đã sắp xếp):
   ```
   file_hash = SHA256(path + ":" + join(chunk_hashes, ","))
   ```

2. Với mỗi directory:
   ```
   dir_hash = SHA256("DIR:" + directory_path)
   ```

3. Xây dựng binary Merkle Tree:
   ```
   - Nếu số lượng lẻ, duplicate node cuối
   - parent_hash = SHA256(left_child + right_child)
   - Lặp cho đến khi còn 1 node (root)
   ```

### Chống Rollback

**Cơ chế**: Hash Chain + Append-only Roots Log

1. Mỗi snapshot chứa `prev_root` (Merkle root của snapshot trước)
2. File `roots.log` lưu tất cả Merkle roots theo thứ tự
3. Khi verify: kiểm tra snapshot có trong chuỗi hợp lệ

**Format roots.log**:
```
<merkle_root> <timestamp_ms>
```

**Phát hiện Rollback**:
- Snapshot mới nhất phải có merkle_root khớp với dòng cuối của roots.log
- prev_root của mỗi snapshot phải khớp với snapshot trước

### Journal/WAL (Crash Consistency)

**Format journal.log**:
```
<timestamp>|<txn_id>|<operation>|<data>
```

**Operations**:
- `BEGIN` - Bắt đầu transaction
- `CHUNK` - Ghi chunk hash đã lưu
- `MANIFEST` - Ghi manifest hash
- `SNAPSHOT` - Ghi snapshot ID
- `ROOT` - Ghi Merkle root
- `COMMIT` - Hoàn thành transaction
- `ABORT` - Hủy transaction

**Recovery Logic**:
1. Khi khởi động, đọc journal
2. Tìm transactions chưa COMMIT
3. Rollback: xóa snapshot metadata của transactions lỗi
4. Clear journal sau recovery

## Test Cases

### Test 1: Backup và Restore

```bash
# Tạo backup
python main.py --store ./store backup ./dataset --label "Test"

# Restore
python main.py --store ./store restore <snapshot_id> ./restored

# So sánh
python -c "import filecmp; print(filecmp.dircmp('./dataset', './restored').diff_files)"
# Expected: []
```

### Test 2: Sửa Chunk (Verify fail)

```bash
# Sửa 1 byte trong chunk
# Tìm một chunk file trong store/chunks/
# Sửa 1 byte bất kỳ

python main.py --store ./store verify <snapshot_id>
# Expected: [FAIL] với thông báo "Corrupted chunk"
```

### Test 3: Sửa Manifest (Verify fail)

```bash
# Sửa file store/snapshots/<snapshot_id>.json
# Thay đổi một giá trị trong manifest

python main.py --store ./store verify <snapshot_id>
# Expected: [FAIL] với thông báo "Merkle root mismatch"
```

### Test 4: Rollback Detection

```bash
# Tạo 2 snapshots
python main.py --store ./store backup ./dataset --label "Snap 1"
python main.py --store ./store backup ./dataset --label "Snap 2"

# Xóa dòng cuối của roots.log (mô phỏng rollback)
# Hoặc thay đổi merkle_root trong snapshot mới

python main.py --store ./store verify <new_snapshot_id>
# Expected: [FAIL] với thông báo "ROLLBACK DETECTED"
```

### Test 5: Crash Recovery

```bash
# Trong journal.log, thêm một transaction chưa commit:
# 1234567890|txn-test|BEGIN|
# 1234567891|txn-test|SNAPSHOT|snap-incomplete

# Chạy bất kỳ lệnh nào
python main.py --store ./store list-snapshots

# snap-incomplete sẽ được dọn dẹp tự động
```

### Test 6: Policy Deny

```bash
# Sửa policy.yaml để user hiện tại là auditor (không được backup)
# users:
#   LENOVO: auditor

python main.py --store ./store backup ./dataset --label "Denied"
# Expected: [DENY] User 'LENOVO' (role: auditor) cannot run 'backup'.

# Kiểm tra audit log có ghi DENY
type store\audit.log
# Expected: dòng cuối có STATUS=DENY
```

### Test 7: Audit Log Integrity

```bash
# Sửa 1 ký tự trong store/audit.log

python main.py --store ./store audit-verify
# Expected: AUDIT CORRUPTED với thông báo lỗi
```

---

## Phần B: Policy & Audit Log

### Policy.yaml

File `policy.yaml` định nghĩa ai được chạy lệnh nào:

```yaml
users:
  LENOVO: admin     # OS username -> role
  alice: admin
  bob: operator
  eve: auditor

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
```

**Xác định USER từ OS**:
- Windows: `getpass.getuser()` (không bao gồm domain)
- Linux/macOS: `whoami` hoặc `SUDO_USER` nếu chạy qua sudo

### Audit Log

Mọi lệnh đều được ghi vào `store/audit.log` với format:

```
<ENTRY_HASH> <PREV_HASH> <UNIX_MS> <USER> <COMMAND> <ARGS_SHA256> <STATUS>
```

**Các trường**:
- `ENTRY_HASH`: SHA256 của dòng (từ prev_hash đến status)
- `PREV_HASH`: Hash của dòng trước (dòng đầu = 64 zeros)
- `UNIX_MS`: Timestamp trong milliseconds
- `USER`: OS username
- `COMMAND`: Tên lệnh
- `ARGS_SHA256`: SHA256 của arguments
- `STATUS`: OK | DENY | FAIL

**Lệnh audit-verify**:
```bash
python main.py --store ./store audit-verify
# Kiểm tra hash chain integrity
```

---

## Giới Hạn Hệ Thống

1. **Không hỗ trợ metadata OS**: owner, permission, mtime không được khôi phục
2. **Single-user operations**: Không hỗ trợ concurrent access
3. **Memory usage**: File lớn được đọc chunk-by-chunk để tiết kiệm RAM
4. **Chunk deletion**: Chưa có garbage collection cho orphaned chunks

## Tài Liệu Tham Khảo

- CMU 15-445/645 - Logging & Recovery
- Stanford CS255 - Merkle root verification
- OWASP Cheat Sheet Series - Logging

---

**Version**: 1.0  
**Python**: 3.10+  
**License**: MIT
