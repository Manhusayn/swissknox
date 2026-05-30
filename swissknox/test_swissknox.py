"""
SwissKnox Test Suite
Run: pytest tests/ -v
"""

import os
import json
import pytest
import tempfile
from pathlib import Path


# ──────────────────────────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_home(tmp_path):
    """Creates a fake home directory with test data."""
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "id_rsa").write_text("-----BEGIN RSA PRIVATE KEY-----\nFAKEKEY\n-----END RSA PRIVATE KEY-----")
    (ssh_dir / "id_rsa.pub").write_text("ssh-rsa AAAAFAKEPUBKEY user@test")
    (ssh_dir / "config").write_text("Host github.com\n  User git")

    aws_dir = tmp_path / ".aws"
    aws_dir.mkdir()
    (aws_dir / "credentials").write_text("[default]\naws_access_key_id=AKIAIOSFODNN7EXAMPLE\naws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
    (aws_dir / "config").write_text("[default]\nregion = us-east-1\noutput = json")

    docs = tmp_path / "Documents"
    docs.mkdir()
    (docs / "important.txt").write_text("Critical document content")
    (docs / "notes.md").write_text("# Notes\n\nImportant notes here.")

    pics = tmp_path / "Pictures"
    pics.mkdir()
    (pics / "photo1.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)  # Fake JPEG
    (pics / "photo2.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)

    (tmp_path / ".gitconfig").write_text('[user]\n\tname = Test User\n\temail = test@example.com')

    return tmp_path


@pytest.fixture
def staging_dir(tmp_path):
    return tmp_path / "staging"


@pytest.fixture
def output_dir(tmp_path):
    return tmp_path / "output"


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    """Override config to use tmp_path."""
    config_path = tmp_path / ".swissknox"
    config_path.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    return config_path


# ──────────────────────────────────────────────────────────────────
# Config Tests
# ──────────────────────────────────────────────────────────────────

class TestConfig:
    def test_default_config_created(self, tmp_path, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        from swissknox.config import Config
        cfg = Config()
        assert cfg.staging_dir is not None
        assert cfg.output_dir  is not None

    def test_get_nested_key(self, tmp_path, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        from swissknox.config import Config
        cfg = Config()
        limit = cfg.get("emergency.priority_limit")
        assert isinstance(limit, int)
        assert 0 <= limit <= 5

    def test_set_and_persist(self, tmp_path, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        from swissknox.config import Config
        cfg = Config()
        cfg.set("emergency.priority_limit", 1)
        cfg2 = Config()
        assert cfg2.get("emergency.priority_limit") == 1

    def test_active_targets_filters_disabled(self, tmp_path, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        from swissknox.config import Config
        cfg = Config()
        # Manually set one target disabled
        cfg._data["targets"] = [
            {"type": "local", "path": "/tmp", "enabled": True},
            {"type": "s3",    "bucket": "x",  "enabled": False},
        ]
        active = cfg.active_targets
        assert len(active) == 1
        assert active[0]["type"] == "local"


# ──────────────────────────────────────────────────────────────────
# Collector Tests
# ──────────────────────────────────────────────────────────────────

class TestCollector:
    def test_manifest_builds(self, staging_dir):
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        assert len(collector.items) > 0

    def test_all_items_have_priority(self, staging_dir):
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        for item in collector.items:
            assert 0 <= item.priority <= 5

    def test_items_sorted_by_priority(self, staging_dir):
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        priorities = [i.priority for i in collector.items]
        assert priorities == sorted(priorities)

    def test_collect_ssh_keys(self, tmp_home, staging_dir, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        # Find the SSH item
        ssh_item = next((i for i in collector.items if "SSH" in i.name), None)
        assert ssh_item is not None
        assert len(ssh_item.source_paths) > 0
        assert (tmp_home / ".ssh").resolve() in [p.resolve() for p in ssh_item.source_paths]

    def test_collect_p0_only(self, tmp_home, staging_dir, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        from swissknox.collector import Collector

        progress_calls = []

        def on_progress(**kwargs):
            progress_calls.append(kwargs)

        collector = Collector(staging_dir, progress_callback=on_progress)
        collected = collector.collect(priority_limit=0)

        # Should only have P0 items
        assert all(i.priority == 0 for i in collected)

    def test_collect_writes_files(self, tmp_home, staging_dir, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        collector.collect(priority_limit=2)
        # Staging dir should have content
        all_files = list(staging_dir.rglob("*"))
        assert len(all_files) > 0

    def test_hardware_inventory_created(self, tmp_home, staging_dir, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        hw_item = next(i for i in collector.items if i.name == "Hardware Inventory")
        collector._collect_hardware(hw_item)
        hw_report = staging_dir / "system" / "hardware-report.json"
        assert hw_report.exists()
        data = json.loads(hw_report.read_text())
        assert "timestamp" in data
        assert "system" in data

    def test_items_filter(self, tmp_home, staging_dir, monkeypatch):
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        collected = collector.collect(
            priority_limit=5,
            items_filter=["SSH Keys"],
        )
        assert all(i.name == "SSH Keys" for i in collected)

    def test_estimate_size_returns_float(self, staging_dir):
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        size = collector.estimate_size(priority_limit=2)
        assert isinstance(size, float)
        assert size >= 0.0

    def test_no_crash_on_empty_home(self, tmp_path, staging_dir, monkeypatch):
        """Should not crash when home directory has no common data."""
        empty_home = tmp_path / "empty_home"
        empty_home.mkdir()
        monkeypatch.setattr("pathlib.Path.home", lambda: empty_home)
        from swissknox.collector import Collector
        collector = Collector(staging_dir)
        collected = collector.collect(priority_limit=2)
        # May be empty but should not raise
        assert isinstance(collected, list)


# ──────────────────────────────────────────────────────────────────
# Packer Tests
# ──────────────────────────────────────────────────────────────────

class TestPacker:
    def _make_staging(self, tmp_path) -> Path:
        staging = tmp_path / "staging"
        staging.mkdir()
        (staging / "secret.txt").write_text("my secret data 1234")
        (staging / "docs").mkdir()
        (staging / "docs" / "file1.md").write_text("# Doc 1\nContent here")
        (staging / "docs" / "file2.md").write_text("# Doc 2\nMore content")
        return staging

    def test_pack_and_encrypt_creates_files(self, tmp_path):
        from swissknox.packer import Packer
        staging = self._make_staging(tmp_path)
        output  = tmp_path / "output"
        packer  = Packer(staging, output)
        meta    = packer.pack_and_encrypt(password="testpass123", label="test")

        enc_path  = output / meta["archive"]
        meta_path = output / meta["archive"].replace(".tar.gz.enc", ".meta.json")

        assert enc_path.exists()
        assert meta_path.exists()
        assert enc_path.stat().st_size > 0

    def test_encrypted_starts_with_magic(self, tmp_path):
        from swissknox.packer import Packer
        staging = self._make_staging(tmp_path)
        packer  = Packer(staging, tmp_path / "out")
        meta    = packer.pack_and_encrypt(password="testpass123")
        enc     = (tmp_path / "out") / meta["archive"]
        assert enc.read_bytes()[:4] == b"SKNX"

    def test_wrong_password_fails(self, tmp_path):
        from swissknox.packer import Packer, Unpacker
        staging = self._make_staging(tmp_path)
        output  = tmp_path / "out"
        packer  = Packer(staging, output)
        meta    = packer.pack_and_encrypt(password="correct_password")
        enc     = output / meta["archive"]

        with pytest.raises(ValueError, match="Decryption failed"):
            Unpacker().decrypt_and_extract(enc, "wrong_password", tmp_path / "restore")

    def test_decrypt_and_extract_restores_files(self, tmp_path):
        from swissknox.packer import Packer, Unpacker
        staging = self._make_staging(tmp_path)
        output  = tmp_path / "out"
        packer  = Packer(staging, output)
        meta    = packer.pack_and_encrypt(password="mypassword")
        enc     = output / meta["archive"]
        restore = tmp_path / "restore"

        Unpacker().decrypt_and_extract(enc, "mypassword", restore)
        assert (restore / "secret.txt").exists()
        assert (restore / "secret.txt").read_text() == "my secret data 1234"

    def test_verify_passes_on_intact_archive(self, tmp_path):
        from swissknox.packer import Packer, Unpacker
        staging = self._make_staging(tmp_path)
        output  = tmp_path / "out"
        packer  = Packer(staging, output)
        meta    = packer.pack_and_encrypt(password="testpass")
        enc     = output / meta["archive"]
        m_path  = output / meta["archive"].replace(".tar.gz.enc", ".meta.json")
        result  = Unpacker().verify(enc, m_path)
        assert result["ok"] is True

    def test_verify_fails_on_tampered_archive(self, tmp_path):
        from swissknox.packer import Packer, Unpacker
        staging  = self._make_staging(tmp_path)
        output   = tmp_path / "out"
        packer   = Packer(staging, output)
        meta     = packer.pack_and_encrypt(password="testpass")
        enc      = output / meta["archive"]
        m_path   = output / meta["archive"].replace(".tar.gz.enc", ".meta.json")

        # Tamper with archive
        data = bytearray(enc.read_bytes())
        data[-10] ^= 0xFF
        enc.write_bytes(bytes(data))

        result = Unpacker().verify(enc, m_path)
        assert result["ok"] is False

    def test_metadata_contains_required_fields(self, tmp_path):
        from swissknox.packer import Packer
        staging = self._make_staging(tmp_path)
        packer  = Packer(staging, tmp_path / "out")
        meta    = packer.pack_and_encrypt(password="pass")
        for field in ["version", "timestamp", "sha256", "algorithm", "kdf",
                      "original_size", "encrypted_size", "archive"]:
            assert field in meta, f"Missing metadata field: {field}"

    def test_large_file_roundtrip(self, tmp_path):
        """Test with a larger payload to ensure chunked IO works."""
        from swissknox.packer import Packer, Unpacker
        staging = tmp_path / "staging"
        staging.mkdir()
        # Write 5 MB of data
        (staging / "big.bin").write_bytes(os.urandom(5 * 1024 * 1024))
        output  = tmp_path / "out"
        packer  = Packer(staging, output)
        meta    = packer.pack_and_encrypt(password="bigfile_pass")
        enc     = output / meta["archive"]
        restore = tmp_path / "restore"
        Unpacker().decrypt_and_extract(enc, "bigfile_pass", restore)
        restored = restore / "big.bin"
        assert restored.exists()
        assert restored.stat().st_size == 5 * 1024 * 1024


# ──────────────────────────────────────────────────────────────────
# Storage Tests
# ──────────────────────────────────────────────────────────────────

class TestStorage:
    def test_local_write_success(self, tmp_path):
        from swissknox.storage import StorageManager
        enc  = tmp_path / "archive.tar.gz.enc"
        meta = tmp_path / "archive.meta.json"
        enc.write_bytes(b"SKNX" + b"\x00" * 100)
        meta.write_text('{"test": true}')

        dest = tmp_path / "local_dest"
        cfg  = {"targets": [{"type": "local", "path": str(dest), "enabled": True}]}
        mgr  = StorageManager(cfg)
        results = mgr.write_all(enc, meta)

        assert len(results) == 1
        assert results[0].success
        assert (dest / enc.name).exists()

    def test_local_write_creates_dir(self, tmp_path):
        from swissknox.storage import StorageManager
        enc  = tmp_path / "archive.tar.gz.enc"
        enc.write_bytes(b"SKNX" + b"\x00" * 50)
        meta = tmp_path / "archive.meta.json"
        meta.write_text("{}")

        deep_dest = tmp_path / "a" / "b" / "c"
        cfg = {"targets": [{"type": "local", "path": str(deep_dest), "enabled": True}]}
        mgr = StorageManager(cfg)
        results = mgr.write_all(enc, meta)

        assert results[0].success
        assert deep_dest.exists()

    def test_unknown_target_fails_gracefully(self, tmp_path):
        from swissknox.storage import StorageManager
        enc  = tmp_path / "archive.enc"
        enc.write_bytes(b"test")
        meta = tmp_path / "archive.meta.json"
        meta.write_text("{}")
        cfg  = {"targets": [{"type": "ftp", "enabled": True}]}
        mgr  = StorageManager(cfg)
        results = mgr.write_all(enc, meta)
        assert not results[0].success
        assert "Unknown target" in results[0].error

    def test_usb_not_found_returns_clear_error(self, tmp_path, monkeypatch):
        from swissknox.storage import StorageManager
        # Monkeypatch _detect_usb to return None
        monkeypatch.setattr("swissknox.storage.StorageManager._detect_usb",
                            staticmethod(lambda: None))
        enc  = tmp_path / "a.enc"
        enc.write_bytes(b"test")
        meta = tmp_path / "a.meta.json"
        meta.write_text("{}")
        cfg  = {"targets": [{"type": "usb", "enabled": True}]}
        mgr  = StorageManager(cfg)
        results = mgr.write_all(enc, meta)
        assert not results[0].success
        assert "No USB" in results[0].error

    def test_s3_missing_bucket_fails(self, tmp_path):
        from swissknox.storage import StorageManager
        enc  = tmp_path / "a.enc"
        enc.write_bytes(b"test")
        meta = tmp_path / "a.meta.json"
        meta.write_text("{}")
        cfg  = {"targets": [{"type": "s3", "bucket": "", "enabled": True}]}
        mgr  = StorageManager(cfg)
        results = mgr.write_all(enc, meta)
        assert not results[0].success


# ──────────────────────────────────────────────────────────────────
# Integration
# ──────────────────────────────────────────────────────────────────

class TestIntegration:
    def test_full_pipeline_emergency(self, tmp_home, tmp_path, monkeypatch):
        """Collect → Pack → Encrypt → Write local → Verify."""
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_home)
        import shutil

        from swissknox.collector import Collector
        from swissknox.packer    import Packer, Unpacker
        from swissknox.storage   import StorageManager

        staging = tmp_path / "staging"
        output  = tmp_path / "output"
        restore = tmp_path / "restore"

        # Collect P0 only
        collector = Collector(staging)
        collector.collect(priority_limit=0)

        # Pack + encrypt
        packer = Packer(staging, output)
        meta   = packer.pack_and_encrypt(password="integration_test_pass!", label="emergency")
        enc    = output / meta["archive"]
        m_path = output / meta["archive"].replace(".tar.gz.enc", ".meta.json")

        # Verify
        result = Unpacker().verify(enc, m_path)
        assert result["ok"]

        # Write to local
        dest_dir = tmp_path / "local"
        cfg = {"targets": [{"type": "local", "path": str(dest_dir), "enabled": True}]}
        storage = StorageManager(cfg)
        results = storage.write_all(enc, m_path)
        assert results[0].success

        # Restore
        Unpacker().decrypt_and_extract(
            dest_dir / enc.name, "integration_test_pass!", restore
        )
        assert restore.exists()
        all_restored = list(restore.rglob("*"))
        assert len(all_restored) > 0

        shutil.rmtree(staging, ignore_errors=True)
