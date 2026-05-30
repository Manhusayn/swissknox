"""
SwissKnox Collector
Discovers and extracts data from all known sources on the current device.
Priority tiers: P0 (identity/secrets) → P5 (OS image)
"""

import os
import sys
import shutil
import sqlite3
import json
import platform
import subprocess
import glob
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime, timedelta

SYSTEM = platform.system()  # 'Darwin', 'Linux', 'Windows'
HOME   = Path.home()


@dataclass
class CollectionItem:
    name: str
    priority: int          # 0-5
    source_paths: list[Path]
    category: str          # e.g. 'identity', 'browser', 'devops'
    estimated_size_mb: float = 0.0
    description: str = ""
    collected_files: list[Path] = field(default_factory=list)
    errors: list[str]      = field(default_factory=list)
    skipped: bool          = False
    skip_reason: str       = ""


class Collector:
    """Discovers all collectible items and copies them into a staging directory."""

    def __init__(self, staging_dir: Path, progress_callback=None):
        self.staging   = staging_dir
        self.progress  = progress_callback or (lambda *a, **k: None)
        self.items: list[CollectionItem] = []
        self._build_manifest()

    # ------------------------------------------------------------------ #
    #  Manifest — what can we collect?                                     #
    # ------------------------------------------------------------------ #

    def _build_manifest(self):
        self.items = [
            # ── P0 Identity & Secrets ──────────────────────────────────
            CollectionItem(
                name="SSH Keys",
                priority=0,
                category="identity",
                description="~/.ssh — private/public keys, known_hosts, config",
                source_paths=self._existing([HOME / ".ssh"]),
            ),
            CollectionItem(
                name="GPG Keys",
                priority=0,
                category="identity",
                description="GnuPG keyring export",
                source_paths=self._existing([HOME / ".gnupg"]),
            ),
            CollectionItem(
                name="AWS Credentials",
                priority=0,
                category="identity",
                description="~/.aws — credentials, config, profiles",
                source_paths=self._existing([HOME / ".aws"]),
            ),
            CollectionItem(
                name="Kubernetes Config",
                priority=0,
                category="identity",
                description="~/.kube — kubeconfig, cluster contexts",
                source_paths=self._existing([HOME / ".kube"]),
            ),
            CollectionItem(
                name="Azure Credentials",
                priority=0,
                category="identity",
                description="~/.azure — service principal, token cache",
                source_paths=self._existing([HOME / ".azure"]),
            ),
            CollectionItem(
                name="GCP Credentials",
                priority=0,
                category="identity",
                description="~/.config/gcloud — ADC, service accounts",
                source_paths=self._existing([HOME / ".config" / "gcloud"]),
            ),
            CollectionItem(
                name="Terraform State",
                priority=0,
                category="devops",
                description="Local .terraform dirs and *.tfstate files",
                source_paths=self._glob_collect(HOME, "**/*.tfstate", limit=50),
            ),
            CollectionItem(
                name="Password Manager Vaults",
                priority=0,
                category="identity",
                description="Bitwarden / KeePassXC local vault files",
                source_paths=self._find_password_vaults(),
            ),
            CollectionItem(
                name="Environment Files",
                priority=0,
                category="identity",
                description=".env files (may contain API keys/secrets)",
                source_paths=self._glob_collect(HOME, "**/.env", limit=100) +
                             self._glob_collect(HOME, "**/.env.*", limit=100),
            ),

            # ── P1 Documents & Config ──────────────────────────────────
            CollectionItem(
                name="Documents",
                priority=1,
                category="personal",
                description="~/Documents",
                source_paths=self._existing([
                    HOME / "Documents",
                    HOME / "docs",
                ]),
            ),
            CollectionItem(
                name="Desktop",
                priority=1,
                category="personal",
                description="~/Desktop",
                source_paths=self._existing([HOME / "Desktop"]),
            ),
            CollectionItem(
                name="Notes",
                priority=1,
                category="personal",
                description="Apple Notes DB / Obsidian vaults / Notion exports",
                source_paths=self._find_notes(),
            ),
            CollectionItem(
                name="Shell History & RC Files",
                priority=1,
                category="config",
                description=".bashrc .zshrc .bash_history .zsh_history etc.",
                source_paths=self._existing([
                    HOME / ".bashrc",
                    HOME / ".zshrc",
                    HOME / ".bash_profile",
                    HOME / ".profile",
                    HOME / ".bash_history",
                    HOME / ".zsh_history",
                    HOME / ".config" / "fish",
                ]),
            ),
            CollectionItem(
                name="SSH Config",
                priority=1,
                category="config",
                description="SSH client config, authorized_keys",
                source_paths=self._existing([HOME / ".ssh" / "config"]),
            ),
            CollectionItem(
                name="Git Config",
                priority=1,
                category="config",
                description="Global git config and credentials",
                source_paths=self._existing([
                    HOME / ".gitconfig",
                    HOME / ".git-credentials",
                ]),
            ),
            CollectionItem(
                name="VS Code Settings",
                priority=1,
                category="config",
                description="VS Code settings, keybindings, extensions list",
                source_paths=self._find_vscode(),
            ),
            CollectionItem(
                name="Vim / Neovim Config",
                priority=1,
                category="config",
                description=".vimrc, init.vim, init.lua",
                source_paths=self._existing([
                    HOME / ".vimrc",
                    HOME / ".config" / "nvim",
                    HOME / ".vim",
                ]),
            ),

            # ── P2 Browser Data ────────────────────────────────────────
            CollectionItem(
                name="Chrome / Chromium Profile",
                priority=2,
                category="browser",
                description="Bookmarks, history, extensions list",
                source_paths=self._find_chrome_bookmarks(),
            ),
            CollectionItem(
                name="Firefox Profile",
                priority=2,
                category="browser",
                description="Bookmarks, history (places.sqlite)",
                source_paths=self._find_firefox(),
            ),
            CollectionItem(
                name="Brave Profile",
                priority=2,
                category="browser",
                description="Bookmarks, history",
                source_paths=self._find_brave_bookmarks(),
            ),

            # ── P2 Photos ─────────────────────────────────────────────
            CollectionItem(
                name="Pictures",
                priority=2,
                category="personal",
                description="~/Pictures",
                source_paths=self._existing([
                    HOME / "Pictures",
                    HOME / "Photos",
                ]),
            ),

            # ── P3 Dev & DevOps Code ───────────────────────────────────
            CollectionItem(
                name="Git Repositories",
                priority=3,
                category="devops",
                description="Local git repos (~/code, ~/projects, ~/repos, ~/src)",
                source_paths=self._find_git_repos(),
            ),
            CollectionItem(
                name="Docker Configs",
                priority=3,
                category="devops",
                description="docker-compose files, Dockerfiles",
                source_paths=self._glob_collect(HOME, "**/docker-compose*.yml", limit=50) +
                             self._glob_collect(HOME, "**/Dockerfile*", limit=50),
            ),
            CollectionItem(
                name="Ansible Playbooks",
                priority=3,
                category="devops",
                description="*.yml playbooks outside node_modules",
                source_paths=self._find_ansible(),
            ),
            CollectionItem(
                name="Terraform Code",
                priority=3,
                category="devops",
                description="*.tf files",
                source_paths=self._glob_collect(HOME, "**/*.tf", limit=200),
            ),
            CollectionItem(
                name="Kubernetes Manifests",
                priority=3,
                category="devops",
                description="K8s YAML manifests",
                source_paths=self._find_k8s_manifests(),
            ),
            CollectionItem(
                name="npm / pip Configs",
                priority=3,
                category="config",
                description=".npmrc, .piprc, pip.conf, pyproject.toml",
                source_paths=self._existing([
                    HOME / ".npmrc",
                    HOME / ".pip",
                    HOME / ".config" / "pip",
                ]),
            ),

            # ── P4 Media & Downloads ───────────────────────────────────
            CollectionItem(
                name="Downloads",
                priority=4,
                category="personal",
                description="~/Downloads",
                source_paths=self._existing([HOME / "Downloads"]),
            ),
            CollectionItem(
                name="Videos",
                priority=4,
                category="personal",
                description="~/Videos / ~/Movies",
                source_paths=self._existing([
                    HOME / "Videos",
                    HOME / "Movies",
                ]),
            ),

            # ── P5 System ─────────────────────────────────────────────
            CollectionItem(
                name="Hardware Inventory",
                priority=5,
                category="system",
                description="System hardware report (JSON)",
                source_paths=[],   # generated at collection time
            ),
        ]
        # Filter out items with no sources (except system-generated)
        self.items = [i for i in self.items
                      if i.source_paths or i.name == "Hardware Inventory"]

    # ------------------------------------------------------------------ #
    #  Path helpers                                                        #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _existing(paths: list[Path]) -> list[Path]:
        return [p for p in paths if p.exists()]

    @staticmethod
    def _glob_collect(base: Path, pattern: str, limit: int = 100) -> list[Path]:
        results = []
        try:
            for p in base.glob(pattern):
                if any(skip in str(p) for skip in [
                    "node_modules", ".git", "__pycache__",
                    ".cache", "site-packages", "dist", "build"
                ]):
                    continue
                results.append(p)
                if len(results) >= limit:
                    break
        except (PermissionError, OSError):
            pass
        return results

    def _find_password_vaults(self) -> list[Path]:
        candidates = [
            HOME / ".config" / "Bitwarden",
            HOME / "Library" / "Application Support" / "Bitwarden",
            HOME / "AppData" / "Roaming" / "Bitwarden",
        ]
        vaults = list(self._existing(candidates))
        # KeePass .kdbx files
        vaults += self._glob_collect(HOME, "**/*.kdbx", limit=20)
        return vaults

    def _find_notes(self) -> list[Path]:
        candidates = []
        # Obsidian vaults: look for .obsidian marker
        for p in HOME.glob("**/.obsidian"):
            candidates.append(p.parent)
        # Apple Notes (macOS)
        notes_db = HOME / "Library" / "Group Containers" / \
                   "group.com.apple.notes" / "NoteStore.sqlite"
        if notes_db.exists():
            candidates.append(notes_db.parent)
        # Joplin
        joplin = HOME / ".config" / "joplin-desktop"
        if joplin.exists():
            candidates.append(joplin)
        return list(set(candidates))[:10]

    def _find_chrome_bookmarks(self) -> list[Path]:
        paths = {
            "Darwin":  HOME / "Library" / "Application Support" / "Google" / "Chrome",
            "Linux":   HOME / ".config" / "google-chrome",
            "Windows": HOME / "AppData" / "Local" / "Google" / "Chrome" / "User Data",
        }
        base = paths.get(SYSTEM)
        if not base or not base.exists():
            return []
        bookmarks = list(base.glob("*/Bookmarks")) + list(base.glob("Default/Bookmarks"))
        history   = list(base.glob("*/History"))
        return bookmarks + history

    def _find_brave_bookmarks(self) -> list[Path]:
        paths = {
            "Darwin":  HOME / "Library" / "Application Support" / "BraveSoftware" / "Brave-Browser",
            "Linux":   HOME / ".config" / "BraveSoftware" / "Brave-Browser",
            "Windows": HOME / "AppData" / "Local" / "BraveSoftware" / "Brave-Browser" / "User Data",
        }
        base = paths.get(SYSTEM)
        if not base or not base.exists():
            return []
        return list(base.glob("*/Bookmarks")) + list(base.glob("Default/Bookmarks"))

    def _find_firefox(self) -> list[Path]:
        paths = {
            "Darwin":  HOME / "Library" / "Application Support" / "Firefox" / "Profiles",
            "Linux":   HOME / ".mozilla" / "firefox",
            "Windows": HOME / "AppData" / "Roaming" / "Mozilla" / "Firefox" / "Profiles",
        }
        base = paths.get(SYSTEM)
        if not base or not base.exists():
            return []
        # Copy just the key files, not the whole profile (can be huge)
        results = []
        for profile_dir in base.glob("*.default*"):
            for fname in ["places.sqlite", "key4.db", "logins.json", "bookmarkbackups"]:
                p = profile_dir / fname
                if p.exists():
                    results.append(p)
        return results

    def _find_vscode(self) -> list[Path]:
        paths = {
            "Darwin":  HOME / "Library" / "Application Support" / "Code" / "User",
            "Linux":   HOME / ".config" / "Code" / "User",
            "Windows": HOME / "AppData" / "Roaming" / "Code" / "User",
        }
        base = paths.get(SYSTEM)
        if not base or not base.exists():
            # Try Cursor IDE
            cursor_paths = {
                "Darwin": HOME / "Library" / "Application Support" / "Cursor" / "User",
                "Linux":  HOME / ".config" / "Cursor" / "User",
            }
            base = cursor_paths.get(SYSTEM)
        if not base or not base.exists():
            return []
        results = []
        for fname in ["settings.json", "keybindings.json", "snippets"]:
            p = base / fname
            if p.exists():
                results.append(p)
        return results

    def _find_git_repos(self) -> list[Path]:
        search_dirs = [
            HOME / "code", HOME / "projects", HOME / "repos",
            HOME / "src", HOME / "workspace", HOME / "dev",
            HOME / "Development",
        ]
        repos = []
        for search_dir in search_dirs:
            if not search_dir.exists():
                continue
            for git_dir in search_dir.glob("**/.git"):
                repo = git_dir.parent
                # Skip nested .git (submodules)
                if repo == git_dir.parent and len(repos) < 200:
                    repos.append(repo)
        return repos

    def _find_ansible(self) -> list[Path]:
        candidates = []
        for p in HOME.glob("**/playbook*.yml"):
            if "node_modules" not in str(p) and ".git" not in str(p):
                candidates.append(p.parent)
                if len(candidates) >= 50:
                    break
        return list(set(candidates))

    def _find_k8s_manifests(self) -> list[Path]:
        dirs = set()
        for pattern in ["**/*.yaml", "**/*.yml"]:
            for p in self._glob_collect(HOME, pattern, limit=500):
                try:
                    text = p.read_text(errors="ignore")
                    if "apiVersion" in text and "kind:" in text:
                        dirs.add(p.parent)
                        if len(dirs) >= 50:
                            return list(dirs)
                except (PermissionError, OSError):
                    pass
        return list(dirs)

    # ------------------------------------------------------------------ #
    #  Collect                                                             #
    # ------------------------------------------------------------------ #

    def collect(self, priority_limit: int = 5,
                items_filter: Optional[list[str]] = None) -> list[CollectionItem]:
        """
        Copy selected items into self.staging.
        priority_limit: only collect items with priority <= this value
        items_filter: if given, only collect items whose name matches
        """
        self.staging.mkdir(parents=True, exist_ok=True)
        to_collect = [
            i for i in self.items
            if i.priority <= priority_limit
            and (items_filter is None or i.name in items_filter)
        ]
        total = len(to_collect)
        for idx, item in enumerate(to_collect):
            self.progress(
                step=idx,
                total=total,
                item=item.name,
                priority=item.priority,
            )
            self._collect_item(item)

        # Always collect hardware inventory (fast)
        hw_item = next((i for i in self.items if i.name == "Hardware Inventory"), None)
        if hw_item:
            self._collect_hardware(hw_item)

        return to_collect

    def _collect_item(self, item: CollectionItem):
        dest_root = self.staging / f"P{item.priority}_{item.category}" / item.name.replace(" ", "_")
        dest_root.mkdir(parents=True, exist_ok=True)
        for src in item.source_paths:
            try:
                if src.is_dir():
                    dest = dest_root / src.name
                    if dest.exists():
                        shutil.rmtree(dest)
                    shutil.copytree(
                        src, dest,
                        ignore=shutil.ignore_patterns(
                            "*.pyc", "__pycache__", "node_modules",
                            ".cache", "CachedData", "Cache", "cache",
                        ),
                        dirs_exist_ok=True,
                    )
                    item.collected_files.append(dest)
                else:
                    shutil.copy2(src, dest_root / src.name)
                    item.collected_files.append(dest_root / src.name)
            except PermissionError as e:
                item.errors.append(f"Permission denied: {src}")
            except OSError as e:
                item.errors.append(f"OS error copying {src}: {e}")

    def _collect_hardware(self, item: CollectionItem):
        report = {"timestamp": datetime.now().isoformat(), "system": SYSTEM}
        try:
            import psutil
            report["cpu"] = {
                "physical_cores": psutil.cpu_count(logical=False),
                "logical_cores":  psutil.cpu_count(logical=True),
                "freq_mhz":       psutil.cpu_freq().current if psutil.cpu_freq() else None,
            }
            vm = psutil.virtual_memory()
            report["memory"] = {
                "total_gb": round(vm.total / 1e9, 2),
                "available_gb": round(vm.available / 1e9, 2),
            }
            report["disks"] = [
                {
                    "device": p.device,
                    "mountpoint": p.mountpoint,
                    "fstype": p.fstype,
                    "total_gb": round(psutil.disk_usage(p.mountpoint).total / 1e9, 2),
                }
                for p in psutil.disk_partitions()
                if p.mountpoint and not p.mountpoint.startswith("/sys")
            ]
        except Exception as e:
            report["error"] = str(e)

        # OS-specific extras
        if SYSTEM == "Darwin":
            try:
                sp = subprocess.run(
                    ["system_profiler", "SPHardwareDataType", "-json"],
                    capture_output=True, text=True, timeout=10
                )
                if sp.returncode == 0:
                    report["macos_hardware"] = json.loads(sp.stdout)
            except Exception:
                pass
        elif SYSTEM == "Linux":
            try:
                lshw = subprocess.run(
                    ["lshw", "-json", "-quiet"],
                    capture_output=True, text=True, timeout=15
                )
                if lshw.returncode == 0:
                    report["lshw"] = json.loads(lshw.stdout)
            except Exception:
                pass

        dest = self.staging / "system" / "hardware-report.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report, indent=2, default=str))
        item.collected_files.append(dest)

    # ------------------------------------------------------------------ #
    #  Helpers                                                             #
    # ------------------------------------------------------------------ #

    def get_items_by_priority(self, priority: int) -> list[CollectionItem]:
        return [i for i in self.items if i.priority == priority]

    def estimate_size(self, priority_limit: int = 5) -> float:
        """Rough size estimate in MB for items up to priority_limit."""
        total_mb = 0.0
        for item in self.items:
            if item.priority > priority_limit:
                continue
            for p in item.source_paths:
                try:
                    if p.is_file():
                        total_mb += p.stat().st_size / 1e6
                    elif p.is_dir():
                        total_mb += sum(
                            f.stat().st_size for f in p.rglob("*") if f.is_file()
                        ) / 1e6
                except (PermissionError, OSError):
                    pass
        return round(total_mb, 1)
