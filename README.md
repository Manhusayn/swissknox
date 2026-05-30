# SwissKnox 🔒

**Data Evacuation System** — Emergency extraction of critical data from any device.

> "A device is about to die, get lost, be stolen, or wiped. Extract the maximum amount of valuable data in the minimum amount of time."

---

## What it does

Most backup tools back up **files**. SwissKnox backs up your **identity**.

When a laptop dies, what hurts most isn't losing the OS. It's:
- SSH keys + GPG keys
- AWS / Azure / GCP credentials
- Kubernetes configs
- Browser bookmarks + passwords
- `.env` files with API keys
- Documents, photos, notes
- Git repos, Terraform, Ansible code

SwissKnox collects all of this in **priority order**, compresses it, encrypts it with AES-256-GCM, and writes it to every storage target you've configured — simultaneously.

---

## Priority Matrix

| Priority | Data | Emergency Mode? |
|----------|------|----------------|
| P0 | SSH keys, GPG, AWS, K8s, Azure, GCP, .env files, password vaults | ✓ |
| P1 | Documents, Desktop, Notes, shell config, git config, VS Code | ✓ |
| P2 | Browser profiles (bookmarks, history), Photos | ✓ |
| P3 | Git repos, Docker files, Terraform, Ansible, K8s manifests | — |
| P4 | Downloads, Videos | — |
| P5 | Hardware inventory, OS-level data | — |

**Emergency mode stops at P2 by default** — configurable in `~/.swissknox/config.json`.

---

## Installation

### Option 1: pip (recommended)

```bash
pip install swissknox
```

### Option 2: From source

```bash
git clone https://github.com/yourname/swissknox
cd swissknox
pip install -e ".[dev]"
```

### Option 3: Standalone binary (no Python required)

```bash
python build.py
# Output: dist/swissknox  (or SwissKnox.exe on Windows)
```

---

## Usage

### Interactive TUI

```bash
swissknox
```

Launches the full menu with device status, archive list, and all options.

### Emergency extraction (fastest)

```bash
swissknox emergency
```

Collects P0–P2 only, encrypts, writes to all configured targets. Optimized for speed — designed for when the device could die any minute.

### Full backup

```bash
swissknox backup
```

### Backup up to a specific priority

```bash
swissknox backup --priority 3   # P0, P1, P2, P3
```

### Restore

```bash
swissknox restore
```

Prompts to select an archive, enter password, and choose destination.

### Verify archive integrity

```bash
swissknox verify
```

Checks SHA-256 checksums of all saved archives.

### List saved archives

```bash
swissknox list
```

### Dry run (no files written)

```bash
swissknox --dry-run emergency
swissknox --dry-run backup
```

---

## Configuration

Config file: `~/.swissknox/config.json` (created automatically on first run, `chmod 600`).

```json
{
  "staging_dir": "~/.swissknox/staging",
  "output_dir":  "~/.swissknox/archives",

  "targets": [
    { "type": "local", "path": "~/.swissknox/archives", "enabled": true },
    { "type": "usb",   "enabled": true },
    { "type": "s3",    "bucket": "my-bucket", "prefix": "swissknox/",
      "region": "us-east-1", "aws_profile": "default", "enabled": false },
    { "type": "rclone", "remote": "gdrive:SwissKnox", "enabled": false },
    { "type": "rclone", "remote": "onedrive:SwissKnox", "enabled": false }
  ],

  "emergency": {
    "priority_limit": 2,
    "timeout_seconds": 120
  }
}
```

### Storage targets

| Type | Requirements | Notes |
|------|-------------|-------|
| `local` | None | Default — saves to local path |
| `usb` | USB drive inserted | Auto-detects first writable removable drive |
| `s3` | AWS CLI, IAM permissions | `aws s3 cp` with SSE-AES256 |
| `gcs` | `gsutil` installed | Google Cloud Storage |
| `azure_blob` | Azure CLI, logged in | Azure Blob Storage |
| `rclone` | rclone installed + configured | Covers Google Drive, OneDrive, Dropbox, etc. |

---

## Security

- **Encryption:** AES-256-GCM (authenticated encryption)
- **Key derivation:** PBKDF2-SHA256 with 600,000 iterations (OWASP 2024)
- **Salt:** 32 bytes, randomly generated per archive
- **Nonce:** 12 bytes, randomly generated per archive
- **Integrity:** SHA-256 checksum of encrypted archive stored in `.meta.json`
- **Config permissions:** `~/.swissknox/config.json` is `chmod 600`

Archive format:
```
[4 bytes magic: SKNX] [32 bytes salt] [12 bytes nonce] [ciphertext + 16-byte GCM tag]
```

The archive is a `tar.gz` of the staging directory, encrypted as a single blob. There is no way to read any file without the correct password.

---

## Running Tests

```bash
# Install dev deps
pip install -e ".[dev]"

# Run full suite
pytest tests/ -v

# With coverage
pytest tests/ -v --cov=swissknox --cov-report=term-missing
```

---

## Architecture

```
Device
  │
  ├── Collector        discovers & copies data sources → staging dir
  │     ├── P0  identity (ssh, aws, k8s, gpg, .env, vaults)
  │     ├── P1  documents, config, notes, shell
  │     ├── P2  browser, photos
  │     ├── P3  devops code
  │     ├── P4  media
  │     └── P5  system
  │
  ├── Packer           tar.gz → AES-256-GCM encrypt → .enc file
  │
  ├── StorageManager   writes to N targets in parallel
  │     ├── Local path
  │     ├── USB (auto-detected)
  │     ├── S3 / GCS / Azure Blob
  │     └── rclone (Google Drive, OneDrive, Dropbox, …)
  │
  └── TUI              rich-based terminal UI
```

---

## Building a Standalone Binary

```bash
pip install pyinstaller
python build.py
```

Outputs:
- `dist/swissknox` (macOS/Linux)  
- `dist/SwissKnox.exe` (Windows)

The binary includes Python and all dependencies — no Python installation needed on the target machine. This is useful for emergency USB drives.

---

## FAQ

**Does it backup browser passwords?**  
It copies the browser profile directory, which includes `Bookmarks`, `History`, and (where accessible) `Login Data`. The password database is typically encrypted by the OS keychain — SwissKnox copies the encrypted file. On restore, re-signing into Chrome/Firefox with your Google/Firefox account will sync passwords automatically.

**What about cloud-synced data (Google Drive, iCloud)?**  
Add an rclone target to pull from Google Drive, OneDrive, or Dropbox. For iCloud, the local `~/Library/Mobile Documents` directory is included in the collection.

**Is the staging directory safe?**  
Staging is a temp directory that is deleted immediately after the archive is encrypted. The window between collection and encryption is short (seconds to minutes). Run with `sudo` only if needed for specific paths.

**Can I schedule automatic backups?**  
Set `schedule.enabled: true` in config, then add a cron job or launchd agent:
```
# cron: daily at 2am
0 2 * * * /usr/local/bin/swissknox backup --password $(cat ~/.swissknox/.passphrase)
```

---

## License

MIT
