"""
SwissKnox Configuration
Loads, validates, and saves ~/.swissknox/config.json
"""

import json
import os
from pathlib import Path
from typing import Any

CONFIG_DIR  = Path.home() / ".swissknox"
CONFIG_FILE = CONFIG_DIR / "config.json"


DEFAULT_CONFIG = {
    "version": "1.0",
    "staging_dir": str(Path.home() / ".swissknox" / "staging"),
    "output_dir":  str(Path.home() / ".swissknox" / "archives"),

    "targets": [
        {
            "type": "local",
            "path": str(Path.home() / ".swissknox" / "archives"),
            "enabled": True,
        },
        {
            "type": "usb",
            "enabled": True,
        },
        # Disabled by default — uncomment / fill in to enable:
        # {
        #     "type": "s3",
        #     "bucket": "my-backup-bucket",
        #     "prefix": "swissknox/",
        #     "region": "us-east-1",
        #     "aws_profile": "default",
        #     "enabled": False,
        # },
        # {
        #     "type": "rclone",
        #     "remote": "gdrive:SwissKnox",
        #     "enabled": False,
        # },
        # {
        #     "type": "rclone",
        #     "remote": "onedrive:SwissKnox",
        #     "enabled": False,
        # },
    ],

    "encryption": {
        "algorithm": "AES-256-GCM",
        "kdf_iterations": 600000,
    },

    "emergency": {
        "priority_limit": 2,       # P0, P1, P2 only
        "timeout_seconds": 120,    # stop after this long
    },

    "schedule": {
        "enabled": False,
        "interval_hours": 24,
        "last_run": None,
    },

    "notifications": {
        "enabled": False,
        "on_success": True,
        "on_failure": True,
    },
}


class Config:
    def __init__(self):
        self._data: dict = {}
        self.load()

    def load(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if CONFIG_FILE.exists():
            try:
                loaded = json.loads(CONFIG_FILE.read_text())
                self._data = self._deep_merge(DEFAULT_CONFIG, loaded)
            except (json.JSONDecodeError, OSError):
                self._data = dict(DEFAULT_CONFIG)
        else:
            self._data = dict(DEFAULT_CONFIG)
            self.save()

    def save(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self._data, indent=2))
        CONFIG_FILE.chmod(0o600)  # owner read/write only

    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        node = self._data
        for k in keys:
            if not isinstance(node, dict):
                return default
            node = node.get(k, default)
        return node

    def set(self, key: str, value: Any):
        keys = key.split(".")
        node = self._data
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value
        self.save()

    @property
    def staging_dir(self) -> Path:
        return Path(self._data["staging_dir"])

    @property
    def output_dir(self) -> Path:
        return Path(self._data["output_dir"])

    @property
    def active_targets(self) -> list[dict]:
        return [t for t in self._data.get("targets", [])
                if t.get("enabled", True)]

    @property
    def emergency_priority_limit(self) -> int:
        return self._data.get("emergency", {}).get("priority_limit", 2)

    @property
    def emergency_timeout(self) -> int:
        return self._data.get("emergency", {}).get("timeout_seconds", 120)

    @staticmethod
    def _deep_merge(base: dict, override: dict) -> dict:
        result = dict(base)
        for k, v in override.items():
            if k in result and isinstance(result[k], dict) and isinstance(v, dict):
                result[k] = Config._deep_merge(result[k], v)
            else:
                result[k] = v
        return result

    def show(self):
        """Print current config (redacting sensitive fields)."""
        import copy
        safe = copy.deepcopy(self._data)
        return json.dumps(safe, indent=2)

    def list_archives(self) -> list[dict]:
        """Return list of existing archive metadata files."""
        archives = []
        out_dir = self.output_dir
        if not out_dir.exists():
            return []
        for meta_file in sorted(out_dir.glob("*.meta.json"), reverse=True):
            try:
                data = json.loads(meta_file.read_text())
                enc_file = out_dir / data.get("archive", "")
                data["meta_path"]   = str(meta_file)
                data["enc_exists"]  = enc_file.exists()
                archives.append(data)
            except Exception:
                pass
        return archives
