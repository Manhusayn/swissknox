#!/usr/bin/env python3
"""
SwissKnox — Data Evacuation System
Usage:
  swissknox                    # Interactive TUI menu
  swissknox emergency          # Emergency extraction (P0-P2, fastest)
  swissknox backup             # Full backup (all layers)
  swissknox backup --priority 3  # Backup P0-P3 only
  swissknox restore            # Restore from archive
  swissknox verify             # Verify archive integrity
  swissknox list               # List saved archives
  swissknox config             # Show current config
  swissknox --dry-run emergency  # Simulate without writing
"""

import sys
import argparse
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swissknox",
        description="SwissKnox — Data Evacuation System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["emergency", "backup", "restore", "verify", "list", "config"],
        help="Command to run (omit for interactive menu)",
    )
    parser.add_argument(
        "--priority", "-p",
        type=int, default=None, choices=range(6),
        metavar="0-5",
        help="Maximum priority level to include (0=P0 only, 5=everything)",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path, default=None,
        help="Override output directory for this run",
    )
    parser.add_argument(
        "--password",
        type=str, default=None,
        help="Encryption password (not recommended; use interactive prompt instead)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and report what would be collected without copying/encrypting",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable color output",
    )
    parser.add_argument(
        "--version", "-v",
        action="version",
        version="SwissKnox 1.0.0",
    )
    return parser


def main():
    parser = build_parser()
    args   = parser.parse_args()

    if args.no_color:
        import os
        os.environ["NO_COLOR"] = "1"

    # Imports here so --help is fast
    from swissknox.config import Config
    from swissknox.tui    import (
        console, print_banner, print_main_menu,
        show_device_status, run_emergency, run_full_backup,
        run_selective_backup, run_restore, run_verify,
        run_list_archives, run_config,
    )

    config = Config()

    if args.output:
        config.set("output_dir", str(args.output))

    print_banner()

    command = args.command

    # ── Direct command mode ────────────────────────────────────────
    if command == "emergency":
        run_emergency(config, dry_run=args.dry_run)
        return

    if command == "backup":
        if args.priority is not None:
            config.set("emergency.priority_limit", args.priority)
            run_emergency(config, dry_run=args.dry_run)
        else:
            run_full_backup(config, dry_run=args.dry_run)
        return

    if command == "restore":
        run_restore(config)
        return

    if command == "verify":
        run_verify(config)
        return

    if command == "list":
        run_list_archives(config)
        return

    if command == "config":
        run_config(config)
        return

    # ── Interactive menu mode ──────────────────────────────────────
    show_device_status(config)

    while True:
        choice = print_main_menu(config)

        if choice == "1":
            run_emergency(config, dry_run=args.dry_run)
        elif choice == "2":
            run_full_backup(config, dry_run=args.dry_run)
        elif choice == "3":
            run_selective_backup(config, dry_run=args.dry_run)
        elif choice == "4":
            run_restore(config)
        elif choice == "5":
            run_verify(config)
        elif choice == "6":
            run_list_archives(config)
        elif choice == "7":
            run_config(config)
        elif choice.lower() == "q":
            console.print("\n[dim]Stay safe. Keep evacuating.[/dim]\n")
            sys.exit(0)
        else:
            console.print("[red]Unknown option. Try again.[/red]")

        console.print()
        input("Press Enter to return to menu…")
        console.clear()
        print_banner()
        show_device_status(config)


if __name__ == "__main__":
    main()
