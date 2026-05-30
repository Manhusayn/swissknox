"""
SwissKnox Packer
Compresses staging directory into .tar.gz then AES-256-GCM encrypts it.
Output: swissknox_<timestamp>.tar.gz.enc  +  swissknox_<timestamp>.meta.json
"""

import os
import json
import tarfile
import hashlib
import secrets
import struct
from pathlib import Path
from datetime import datetime

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


PBKDF2_ITERATIONS = 600_000   # OWASP 2024 recommendation
SALT_SIZE         = 32        # bytes
NONCE_SIZE        = 12        # AES-GCM nonce
TAG_SIZE          = 16        # AES-GCM auth tag
CHUNK_SIZE        = 64 * 1024 # 64 KB read chunks


class Packer:
    """Compress + encrypt a staging directory."""

    def __init__(self, staging_dir: Path, output_dir: Path,
                 progress_callback=None):
        self.staging   = staging_dir
        self.output    = output_dir
        self.progress  = progress_callback or (lambda *a, **k: None)
        self.output.mkdir(parents=True, exist_ok=True)

    def pack_and_encrypt(self, password: str,
                         label: str = "backup") -> dict:
        """
        Full pipeline: compress → encrypt → write.
        Returns metadata dict with paths, checksum, sizes.
        """
        ts         = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name  = f"swissknox_{label}_{ts}"
        tar_path   = self.output / f"{base_name}.tar.gz"
        enc_path   = self.output / f"{base_name}.tar.gz.enc"
        meta_path  = self.output / f"{base_name}.meta.json"

        # Step 1: Compress
        self.progress(stage="compress", message="Compressing collected data…")
        original_size = self._compress(tar_path)

        # Step 2: Encrypt
        self.progress(stage="encrypt", message="Encrypting archive (AES-256-GCM)…")
        self._encrypt_file(tar_path, enc_path, password)

        # Cleanup plaintext tar
        tar_path.unlink(missing_ok=True)

        # Step 3: Checksum
        enc_size = enc_path.stat().st_size
        checksum = self._sha256(enc_path)
        ratio    = round((1 - enc_size / max(original_size, 1)) * 100, 1)

        metadata = {
            "version":       "1.0",
            "timestamp":     ts,
            "label":         label,
            "original_size": original_size,
            "encrypted_size": enc_size,
            "compression_ratio_pct": ratio,
            "sha256": checksum,
            "algorithm": "AES-256-GCM",
            "kdf": f"PBKDF2-SHA256 x{PBKDF2_ITERATIONS}",
            "archive": enc_path.name,
        }
        meta_path.write_text(json.dumps(metadata, indent=2))

        self.progress(stage="done", message="Archive ready",
                      enc_path=enc_path, meta_path=meta_path,
                      original_mb=round(original_size / 1e6, 1),
                      encrypted_mb=round(enc_size / 1e6, 1),
                      ratio=ratio)

        return metadata

    # ------------------------------------------------------------------ #
    #  Compression                                                         #
    # ------------------------------------------------------------------ #

    def _compress(self, tar_path: Path) -> int:
        """Create tar.gz of staging dir. Returns uncompressed byte count."""
        uncompressed = 0
        file_count   = 0

        with tarfile.open(tar_path, "w:gz", compresslevel=6) as tar:
            for item in self.staging.rglob("*"):
                if item.is_file():
                    arcname = item.relative_to(self.staging)
                    tar.add(item, arcname=str(arcname))
                    uncompressed += item.stat().st_size
                    file_count   += 1
                    if file_count % 100 == 0:
                        self.progress(
                            stage="compress",
                            message=f"Packed {file_count} files…",
                            bytes_so_far=uncompressed,
                        )
        return uncompressed

    # ------------------------------------------------------------------ #
    #  Encryption                                                          #
    # ------------------------------------------------------------------ #

    def _encrypt_file(self, src: Path, dst: Path, password: str):
        """
        File format:
          [4 bytes magic] [32 bytes salt] [12 bytes nonce] [ciphertext+tag]
        magic = b'SKNX'
        """
        salt  = secrets.token_bytes(SALT_SIZE)
        nonce = secrets.token_bytes(NONCE_SIZE)
        key   = self._derive_key(password, salt)
        aesgcm = AESGCM(key)

        plaintext = src.read_bytes()
        ciphertext = aesgcm.encrypt(nonce, plaintext, None)  # includes 16-byte tag

        with open(dst, "wb") as f:
            f.write(b"SKNX")   # magic
            f.write(salt)
            f.write(nonce)
            f.write(ciphertext)

    @staticmethod
    def _derive_key(password: str, salt: bytes) -> bytes:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=PBKDF2_ITERATIONS,
        )
        return kdf.derive(password.encode("utf-8"))

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
                h.update(chunk)
        return h.hexdigest()


class Unpacker:
    """Decrypt + decompress a SwissKnox archive."""

    def decrypt_and_extract(self, enc_path: Path, password: str,
                             output_dir: Path,
                             progress_callback=None) -> Path:
        progress = progress_callback or (lambda *a, **k: None)
        output_dir.mkdir(parents=True, exist_ok=True)

        progress(stage="decrypt", message="Decrypting archive…")
        with open(enc_path, "rb") as f:
            magic = f.read(4)
            if magic != b"SKNX":
                raise ValueError("Not a valid SwissKnox archive (bad magic bytes)")
            salt  = f.read(SALT_SIZE)
            nonce = f.read(NONCE_SIZE)
            ciphertext = f.read()

        key    = Packer._derive_key(password, salt)
        aesgcm = AESGCM(key)
        try:
            plaintext = aesgcm.decrypt(nonce, ciphertext, None)
        except Exception:
            raise ValueError("Decryption failed — wrong password or corrupted archive")

        progress(stage="extract", message="Extracting files…")
        import io
        with tarfile.open(fileobj=io.BytesIO(plaintext), mode="r:gz") as tar:
            tar.extractall(output_dir)

        progress(stage="done", message="Restored successfully")
        return output_dir

    def verify(self, enc_path: Path, meta_path: Path) -> dict:
        """Verify checksum of encrypted archive against metadata."""
        meta      = json.loads(meta_path.read_text())
        actual    = Packer._sha256(enc_path)
        expected  = meta.get("sha256", "")
        ok        = actual == expected
        return {
            "ok":       ok,
            "expected": expected,
            "actual":   actual,
            "message":  "✓ Archive integrity verified" if ok else "✗ CHECKSUM MISMATCH — archive may be corrupted",
        }
