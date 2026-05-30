"""
SwissKnox Storage Targets
Manages writing finished archives to multiple destinations simultaneously.
Supported: Local path, USB auto-detect, S3, GCS, Azure Blob, rclone (generic)
"""

import os
import sys
import shutil
import subprocess
import json
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
import platform

SYSTEM = platform.system()


@dataclass
class StorageResult:
    target: str
    success: bool
    path: str = ""
    error: str = ""
    size_mb: float = 0.0


class StorageManager:
    """Writes archive + metadata to configured storage targets."""

    def __init__(self, config: dict, progress_callback=None):
        self.config   = config
        self.progress = progress_callback or (lambda *a, **k: None)

    def write_all(self, enc_path: Path, meta_path: Path) -> list[StorageResult]:
        results = []
        targets = self.config.get("targets", [])

        for target in targets:
            kind = target.get("type", "")
            self.progress(stage="storage", message=f"Writing to {kind}…", target=kind)

            if kind == "local":
                r = self._write_local(enc_path, meta_path, target)
            elif kind == "usb":
                r = self._write_usb(enc_path, meta_path, target)
            elif kind == "s3":
                r = self._write_s3(enc_path, meta_path, target)
            elif kind == "gcs":
                r = self._write_gcs(enc_path, meta_path, target)
            elif kind == "azure_blob":
                r = self._write_azure(enc_path, meta_path, target)
            elif kind == "rclone":
                r = self._write_rclone(enc_path, meta_path, target)
            else:
                r = StorageResult(target=kind, success=False,
                                  error=f"Unknown target type: {kind}")
            results.append(r)
            self.progress(
                stage="storage_done",
                message=f"{kind}: {'OK' if r.success else 'FAILED — ' + r.error}",
                result=r,
            )
        return results

    # ------------------------------------------------------------------ #
    #  Local                                                               #
    # ------------------------------------------------------------------ #

    def _write_local(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        dest_dir = Path(cfg.get("path", "/tmp/swissknox_backups")).expanduser()
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(enc, dest_dir / enc.name)
            shutil.copy2(meta, dest_dir / meta.name)
            size_mb = round(enc.stat().st_size / 1e6, 1)
            return StorageResult(
                target="local", success=True,
                path=str(dest_dir / enc.name),
                size_mb=size_mb,
            )
        except Exception as e:
            return StorageResult(target="local", success=False, error=str(e))

    # ------------------------------------------------------------------ #
    #  USB Auto-detect                                                     #
    # ------------------------------------------------------------------ #

    def _write_usb(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        usb_path = self._detect_usb()
        if not usb_path:
            return StorageResult(
                target="usb", success=False,
                error="No USB drive detected. Insert a drive and try again.",
            )
        dest_dir = usb_path / "SwissKnox"
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(enc, dest_dir / enc.name)
            shutil.copy2(meta, dest_dir / meta.name)
            size_mb = round(enc.stat().st_size / 1e6, 1)
            return StorageResult(
                target="usb", success=True,
                path=str(dest_dir / enc.name),
                size_mb=size_mb,
            )
        except Exception as e:
            return StorageResult(target="usb", success=False, error=str(e))

    @staticmethod
    def _detect_usb() -> Optional[Path]:
        """Return the mount point of the first connected USB drive."""
        if SYSTEM == "Darwin":
            volumes = Path("/Volumes")
            for vol in volumes.iterdir():
                if vol.name in ("Macintosh HD", "Recovery", "Preboot", "VM",
                                ".timemachine"):
                    continue
                if vol.is_dir() and os.access(vol, os.W_OK):
                    return vol
        elif SYSTEM == "Linux":
            for base in [Path("/media"), Path("/mnt"), Path("/run/media")]:
                if not base.exists():
                    continue
                for user_dir in base.iterdir():
                    for mount in (user_dir.iterdir() if user_dir.is_dir() else []):
                        if mount.is_dir() and os.access(mount, os.W_OK):
                            return mount
        elif SYSTEM == "Windows":
            import string
            import ctypes
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for i, letter in enumerate(string.ascii_uppercase):
                if bitmask & (1 << i):
                    drive = Path(f"{letter}:\\")
                    if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) == 2:  # DRIVE_REMOVABLE
                        return drive
        return None

    @staticmethod
    def list_usb_drives() -> list[dict]:
        """Return list of detected removable/external drives."""
        drives = []
        if SYSTEM == "Darwin":
            try:
                result = subprocess.run(
                    ["diskutil", "list", "-plist", "external"],
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    import plistlib
                    data = plistlib.loads(result.stdout.encode())
                    for disk in data.get("AllDisksAndPartitions", []):
                        name = disk.get("VolumeName", disk.get("DeviceIdentifier", "USB"))
                        size = disk.get("Size", 0)
                        drives.append({
                            "name": name,
                            "size_gb": round(size / 1e9, 1),
                            "device": disk.get("DeviceIdentifier", ""),
                        })
            except Exception:
                pass
        elif SYSTEM == "Linux":
            try:
                result = subprocess.run(
                    ["lsblk", "-J", "-o", "NAME,SIZE,TYPE,MOUNTPOINT,RM"],
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    data = json.loads(result.stdout)
                    for dev in data.get("blockdevices", []):
                        if dev.get("rm") == "1":  # removable
                            drives.append({
                                "name": dev.get("name", ""),
                                "size_gb": dev.get("size", "?"),
                                "mountpoint": dev.get("mountpoint", ""),
                            })
            except Exception:
                pass
        return drives

    # ------------------------------------------------------------------ #
    #  S3                                                                  #
    # ------------------------------------------------------------------ #

    def _write_s3(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        bucket  = cfg.get("bucket", "")
        prefix  = cfg.get("prefix", "swissknox/")
        region  = cfg.get("region", "us-east-1")
        profile = cfg.get("aws_profile", "default")

        if not bucket:
            return StorageResult(target="s3", success=False,
                                 error="No S3 bucket configured")
        try:
            env = os.environ.copy()
            env["AWS_PROFILE"] = profile

            for src in [enc, meta]:
                s3_key = f"s3://{bucket}/{prefix}{src.name}"
                result = subprocess.run(
                    ["aws", "s3", "cp", str(src), s3_key,
                     "--region", region, "--sse", "AES256"],
                    capture_output=True, text=True, timeout=300, env=env,
                )
                if result.returncode != 0:
                    return StorageResult(
                        target="s3", success=False,
                        error=result.stderr.strip() or result.stdout.strip(),
                    )
            return StorageResult(
                target="s3", success=True,
                path=f"s3://{bucket}/{prefix}{enc.name}",
                size_mb=round(enc.stat().st_size / 1e6, 1),
            )
        except FileNotFoundError:
            return StorageResult(
                target="s3", success=False,
                error="AWS CLI not found. Install with: pip install awscli",
            )
        except Exception as e:
            return StorageResult(target="s3", success=False, error=str(e))

    # ------------------------------------------------------------------ #
    #  GCS                                                                 #
    # ------------------------------------------------------------------ #

    def _write_gcs(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        bucket = cfg.get("bucket", "")
        prefix = cfg.get("prefix", "swissknox/")

        if not bucket:
            return StorageResult(target="gcs", success=False,
                                 error="No GCS bucket configured")
        try:
            for src in [enc, meta]:
                gcs_uri = f"gs://{bucket}/{prefix}{src.name}"
                result = subprocess.run(
                    ["gsutil", "cp", str(src), gcs_uri],
                    capture_output=True, text=True, timeout=300,
                )
                if result.returncode != 0:
                    return StorageResult(
                        target="gcs", success=False,
                        error=result.stderr.strip(),
                    )
            return StorageResult(
                target="gcs", success=True,
                path=f"gs://{bucket}/{prefix}{enc.name}",
                size_mb=round(enc.stat().st_size / 1e6, 1),
            )
        except FileNotFoundError:
            return StorageResult(
                target="gcs", success=False,
                error="gsutil not found. Install Google Cloud SDK.",
            )
        except Exception as e:
            return StorageResult(target="gcs", success=False, error=str(e))

    # ------------------------------------------------------------------ #
    #  Azure Blob                                                          #
    # ------------------------------------------------------------------ #

    def _write_azure(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        account   = cfg.get("storage_account", "")
        container = cfg.get("container", "swissknox")

        if not account:
            return StorageResult(target="azure_blob", success=False,
                                 error="No Azure storage account configured")
        try:
            for src in [enc, meta]:
                result = subprocess.run(
                    ["az", "storage", "blob", "upload",
                     "--account-name", account,
                     "--container-name", container,
                     "--name", src.name,
                     "--file", str(src),
                     "--auth-mode", "login"],
                    capture_output=True, text=True, timeout=300,
                )
                if result.returncode != 0:
                    return StorageResult(
                        target="azure_blob", success=False,
                        error=result.stderr.strip(),
                    )
            return StorageResult(
                target="azure_blob", success=True,
                path=f"https://{account}.blob.core.windows.net/{container}/{enc.name}",
                size_mb=round(enc.stat().st_size / 1e6, 1),
            )
        except FileNotFoundError:
            return StorageResult(
                target="azure_blob", success=False,
                error="Azure CLI not found. Install: https://docs.microsoft.com/en-us/cli/azure/install-azure-cli",
            )
        except Exception as e:
            return StorageResult(target="azure_blob", success=False, error=str(e))

    # ------------------------------------------------------------------ #
    #  rclone (generic — covers Google Drive, OneDrive, Dropbox, etc.)    #
    # ------------------------------------------------------------------ #

    def _write_rclone(self, enc: Path, meta: Path, cfg: dict) -> StorageResult:
        remote = cfg.get("remote", "")   # e.g. "gdrive:SwissKnox" or "onedrive:Backups"

        if not remote:
            return StorageResult(target="rclone", success=False,
                                 error="No rclone remote configured (e.g. 'gdrive:SwissKnox')")
        try:
            for src in [enc, meta]:
                result = subprocess.run(
                    ["rclone", "copy", str(src), remote,
                     "--progress", "--transfers=1"],
                    capture_output=True, text=True, timeout=300,
                )
                if result.returncode != 0:
                    return StorageResult(
                        target="rclone", success=False,
                        error=result.stderr.strip(),
                    )
            return StorageResult(
                target="rclone", success=True,
                path=f"{remote}/{enc.name}",
                size_mb=round(enc.stat().st_size / 1e6, 1),
            )
        except FileNotFoundError:
            return StorageResult(
                target="rclone", success=False,
                error="rclone not found. Install: https://rclone.org/downloads/",
            )
        except Exception as e:
            return StorageResult(target="rclone", success=False, error=str(e))
