#!/usr/bin/env python3
"""
build.py — Build SwissKnox standalone executables with PyInstaller.

Usage:
    python build.py                   # build for current platform
    python build.py --platform all    # build for all platforms (CI only)
    python build.py --onefile         # single-file binary (default: True)
    python build.py --debug           # enable debug output
"""

import os
import sys
import platform
import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
BUILD = ROOT / "build_cache"


def build(debug: bool = False, onefile: bool = True):
    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        print("PyInstaller not found. Install with: pip install pyinstaller")
        sys.exit(1)

    SYSTEM = platform.system()
    name   = "swissknox"
    if SYSTEM == "Windows":
        name = "SwissKnox"

    args = [
        str(ROOT / "swissknox" / "cli.py"),
        f"--name={name}",
        f"--distpath={DIST}",
        f"--workpath={BUILD}",
        "--clean",
        "--noconfirm",
        # Hidden imports
        "--hidden-import=swissknox.collector",
        "--hidden-import=swissknox.packer",
        "--hidden-import=swissknox.storage",
        "--hidden-import=swissknox.config",
        "--hidden-import=swissknox.tui",
        "--hidden-import=cryptography",
        "--hidden-import=rich",
        "--hidden-import=psutil",
    ]

    if onefile:
        args.append("--onefile")

    if SYSTEM == "Darwin":
        args += [
            "--target-arch=universal2",   # Apple Silicon + Intel
        ]

    if SYSTEM == "Windows":
        # Windows: add icon if available
        icon = ROOT / "assets" / "icon.ico"
        if icon.exists():
            args.append(f"--icon={icon}")

    if debug:
        args += ["--log-level=DEBUG"]
    else:
        args += ["--log-level=WARN"]

    print(f"Building SwissKnox for {SYSTEM}…")
    pyi.run(args)

    # Print output path
    if onefile:
        suffix = ".exe" if SYSTEM == "Windows" else ""
        exe = DIST / f"{name}{suffix}"
        if exe.exists():
            size_mb = round(exe.stat().st_size / 1e6, 1)
            print(f"\n✓ Built: {exe}  ({size_mb} MB)")
        else:
            print(f"\n✗ Build may have failed — check {DIST}")
    else:
        print(f"\n✓ Built to: {DIST}/{name}/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build SwissKnox executables")
    parser.add_argument("--debug",   action="store_true")
    parser.add_argument("--onefile", action="store_true", default=True)
    parser.add_argument("--no-onefile", dest="onefile", action="store_false")
    args = parser.parse_args()
    build(debug=args.debug, onefile=args.onefile)
