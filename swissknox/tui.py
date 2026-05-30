"""
SwissKnox Terminal UI
Uses the `rich` library for a production-grade TUI.
Works on macOS, Linux, Windows (Terminal / PowerShell).
"""

import sys
import time
import threading
import getpass
from pathlib import Path
from datetime import datetime
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import (
    Progress, SpinnerColumn, BarColumn,
    TextColumn, TimeElapsedColumn, TaskID,
)
from rich.prompt import Prompt, Confirm
from rich.columns import Columns
from rich.align import Align
from rich.text import Text
from rich.live import Live
from rich.layout import Layout
from rich.rule import Rule
from rich import box
from rich.markup import escape

console = Console()

# ── Color palette ──────────────────────────────────────────────────────
P_COLORS = {
    0: "bold red",
    1: "bold yellow",
    2: "yellow",
    3: "green",
    4: "blue",
    5: "dim white",
}
P_LABELS = {0: "P0", 1: "P1", 2: "P2", 3: "P3", 4: "P4", 5: "P5"}


def print_banner():
    banner = """
[bold red] ███████╗██╗    ██╗██╗███████╗███████╗██╗  ██╗███╗   ██╗ ██████╗ ██╗  ██╗[/bold red]
[bold red] ██╔════╝██║    ██║██║██╔════╝██╔════╝██║ ██╔╝████╗  ██║██╔═══██╗╚██╗██╔╝[/bold red]
[bold red] ███████╗██║ █╗ ██║██║███████╗███████╗█████╔╝ ██╔██╗ ██║██║   ██║ ╚███╔╝ [/bold red]
[bold red] ╚════██║██║███╗██║██║╚════██║╚════██║██╔═██╗ ██║╚██╗██║██║   ██║ ██╔██╗ [/bold red]
[bold red] ███████║╚███╔███╔╝██║███████║███████║██║  ██╗██║ ╚████║╚██████╔╝██╔╝ ██╗[/bold red]
[bold red] ╚══════╝ ╚══╝╚══╝ ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝[/bold red]
"""
    console.print(banner)
    console.print(
        Align.center(
            "[dim]Data Evacuation System  ·  v1.0  ·  "
            "P0→P5 priority extraction  ·  AES-256-GCM[/dim]"
        )
    )
    console.print()


def print_main_menu(config) -> str:
    console.print(Rule("[bold]Main Menu[/bold]", style="dim"))
    console.print()

    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("key", style="bold red", width=4)
    table.add_column("action", style="white")
    table.add_column("desc", style="dim")

    table.add_row("1", "Emergency Extraction",
                  f"P0–P{config.emergency_priority_limit} only · max speed · for dying devices")
    table.add_row("2", "Full Backup",         "All priority layers · complete snapshot")
    table.add_row("3", "Selective Backup",    "Choose which categories to include")
    table.add_row("4", "Restore",             "Decrypt and extract an archive")
    table.add_row("5", "Verify Archive",      "Check integrity of existing backup")
    table.add_row("6", "List Archives",       "Show all saved backups")
    table.add_row("7", "Configuration",       "Edit settings and storage targets")
    table.add_row("q", "Quit",                "")

    console.print(table)
    console.print()
    return Prompt.ask("[bold red]swissknox[/bold red]", default="1")


def show_device_status(config):
    """Show device info and last backup status."""
    from swissknox.collector import Collector
    from pathlib import Path
    import platform

    archives = config.list_archives()
    last_backup = archives[0]["timestamp"] if archives else "Never"

    table = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 1))
    table.add_column("label", style="dim", width=20)
    table.add_column("value", style="white")

    table.add_row("Device",       platform.node())
    table.add_row("OS",           f"{platform.system()} {platform.release()}")
    table.add_row("Last Backup",  last_backup)
    table.add_row("Archives",     str(len(archives)))
    table.add_row("Output Dir",   str(config.output_dir))
    table.add_row("Config",       str(Path.home() / ".swissknox" / "config.json"))

    console.print(Panel(table, title="[bold]Device Status[/bold]", border_style="dim"))
    console.print()


# ------------------------------------------------------------------ #
#  Emergency Mode                                                      #
# ------------------------------------------------------------------ #

def run_emergency(config, dry_run: bool = False):
    console.print()
    console.print(Panel(
        "[bold red]⚡ EMERGENCY EXTRACTION MODE[/bold red]\n\n"
        f"Collecting P0–P{config.emergency_priority_limit} data only.\n"
        "[dim]Passwords · SSH keys · Credentials · Documents · Photos[/dim]\n\n"
        "[yellow]This mode is optimized for speed. The device may die at any time.[/yellow]",
        border_style="red",
        expand=False,
    ))
    console.print()

    if not dry_run:
        password = _get_password("Encryption password")
    else:
        password = "dryrun"

    _run_backup(
        config=config,
        priority_limit=config.emergency_priority_limit,
        label="emergency",
        password=password,
        dry_run=dry_run,
        timeout=config.emergency_timeout,
    )


# ------------------------------------------------------------------ #
#  Full Backup                                                         #
# ------------------------------------------------------------------ #

def run_full_backup(config, dry_run: bool = False):
    console.print()
    console.print(Panel(
        "[bold green]Full Backup[/bold green]\n\n"
        "Collecting all priority layers: P0 → P5\n"
        "[dim]Identity · Browser · Documents · DevOps · Media · OS[/dim]",
        border_style="green",
        expand=False,
    ))
    console.print()

    if not dry_run:
        password = _get_password("Encryption password")
    else:
        password = "dryrun"

    _run_backup(
        config=config,
        priority_limit=5,
        label="full",
        password=password,
        dry_run=dry_run,
    )


# ------------------------------------------------------------------ #
#  Selective Backup                                                    #
# ------------------------------------------------------------------ #

def run_selective_backup(config, dry_run: bool = False):
    from swissknox.collector import Collector
    import tempfile

    console.print()
    # Show all available items
    probe_staging = Path(tempfile.mkdtemp())
    collector = Collector(probe_staging)

    table = Table(box=box.SIMPLE, show_header=True)
    table.add_column("#",        style="dim", width=4)
    table.add_column("Priority", width=5)
    table.add_column("Name",     style="bold")
    table.add_column("Category", style="dim")
    table.add_column("Description")

    for idx, item in enumerate(collector.items, 1):
        color = P_COLORS.get(item.priority, "white")
        table.add_row(
            str(idx),
            f"[{color}]P{item.priority}[/{color}]",
            item.name,
            item.category,
            item.description,
        )

    console.print(table)
    console.print()
    console.print("[dim]Enter comma-separated numbers (e.g. 1,3,5) or 'all'[/dim]")
    selection = Prompt.ask("Select items")

    if selection.strip().lower() == "all":
        selected_names = None
    else:
        try:
            indices = [int(x.strip()) - 1 for x in selection.split(",")]
            selected_names = [collector.items[i].name for i in indices
                              if 0 <= i < len(collector.items)]
        except ValueError:
            console.print("[red]Invalid selection.[/red]")
            return

    import shutil
    shutil.rmtree(probe_staging, ignore_errors=True)

    if not dry_run:
        password = _get_password("Encryption password")
    else:
        password = "dryrun"

    _run_backup(
        config=config,
        priority_limit=5,
        label="selective",
        password=password,
        dry_run=dry_run,
        items_filter=selected_names,
    )


# ------------------------------------------------------------------ #
#  Core backup runner                                                  #
# ------------------------------------------------------------------ #

def _run_backup(
    config,
    priority_limit: int,
    label: str,
    password: str,
    dry_run: bool = False,
    timeout: Optional[int] = None,
    items_filter: Optional[list[str]] = None,
):
    import shutil
    import tempfile
    from swissknox.collector import Collector
    from swissknox.packer    import Packer
    from swissknox.storage   import StorageManager

    staging = Path(tempfile.mkdtemp(prefix="swissknox_"))
    output  = config.output_dir
    output.mkdir(parents=True, exist_ok=True)

    start_time   = time.time()
    collected    = []
    errors       = []

    # ── Phase 1: Collect ─────────────────────────────────────────────
    collect_log: list[str] = []

    with Progress(
        SpinnerColumn(style="bold red"),
        TextColumn("[bold]{task.description}"),
        BarColumn(bar_width=30),
        TextColumn("[dim]{task.fields[status]}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(
            "Collecting",
            total=100,
            status="scanning…",
        )

        def on_progress(step=0, total=1, item="", priority=0, **kwargs):
            pct  = int((step / max(total, 1)) * 100)
            color = P_COLORS.get(priority, "white")
            progress.update(
                task,
                completed=pct,
                description=f"[{color}]P{priority}[/{color}] {item[:40]}",
                status=f"{step}/{total}",
            )
            collect_log.append(f"P{priority} {item}")

        collector = Collector(staging, progress_callback=on_progress)

        if dry_run:
            progress.update(task, completed=100, status="[dim](dry run)[/dim]")
            time.sleep(0.5)
        else:
            collected = collector.collect(
                priority_limit=priority_limit,
                items_filter=items_filter,
            )

        progress.update(task, completed=100, status="done")

    # Print collection summary
    _print_collection_summary(collected or collector.items[:10], errors)

    if dry_run:
        console.print("[yellow]Dry run — skipping pack/encrypt/upload.[/yellow]")
        shutil.rmtree(staging, ignore_errors=True)
        return

    # ── Phase 2: Pack & Encrypt ───────────────────────────────────────
    console.print()
    with Progress(
        SpinnerColumn(style="bold red"),
        TextColumn("[bold]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Packing", total=None)

        def on_pack(stage="", message="", **kwargs):
            progress.update(task, description=message)

        packer   = Packer(staging, output, progress_callback=on_pack)
        metadata = packer.pack_and_encrypt(password=password, label=label)

    enc_path  = output / metadata["archive"]
    meta_path = output / metadata["archive"].replace(".tar.gz.enc", ".meta.json")

    console.print(
        f"[green]✓[/green] Archive: [bold]{enc_path.name}[/bold]  "
        f"({round(metadata['encrypted_size'] / 1e6, 1)} MB  "
        f"compressed {metadata['compression_ratio_pct']}%)"
    )
    console.print(f"[dim]  SHA-256: {metadata['sha256'][:32]}…[/dim]")

    # ── Phase 3: Upload to storage targets ───────────────────────────
    console.print()
    storage_cfg = {"targets": config.active_targets}
    storage_mgr = StorageManager(storage_cfg, progress_callback=lambda **k: None)
    results     = storage_mgr.write_all(enc_path, meta_path)

    _print_storage_summary(results)

    # ── Cleanup ───────────────────────────────────────────────────────
    shutil.rmtree(staging, ignore_errors=True)

    elapsed = round(time.time() - start_time, 1)
    console.print()
    console.print(
        Panel(
            f"[bold green]✓ Backup Complete[/bold green]\n\n"
            f"Elapsed:    [bold]{elapsed}s[/bold]\n"
            f"Original:   [bold]{round(metadata['original_size'] / 1e6, 1)} MB[/bold]\n"
            f"Compressed: [bold]{round(metadata['encrypted_size'] / 1e6, 1)} MB[/bold]\n"
            f"Ratio:      [bold]{metadata['compression_ratio_pct']}%[/bold]\n"
            f"Targets:    [bold]{sum(1 for r in results if r.success)}/{len(results)} succeeded[/bold]",
            border_style="green",
            expand=False,
        )
    )


def _print_collection_summary(items, errors):
    console.print()
    table = Table(box=box.SIMPLE, show_header=True, padding=(0, 1))
    table.add_column("Priority", width=6)
    table.add_column("Item",     style="bold", width=30)
    table.add_column("Files",    justify="right", width=6)
    table.add_column("Status")

    for item in items:
        if hasattr(item, "skipped") and item.skipped:
            status = f"[dim]skipped — {item.skip_reason}[/dim]"
        elif hasattr(item, "errors") and item.errors:
            status = f"[yellow]{len(item.errors)} error(s)[/yellow]"
        elif not hasattr(item, "source_paths") or not item.source_paths:
            status = "[dim]not found[/dim]"
        else:
            status = "[green]✓[/green]"

        color    = P_COLORS.get(item.priority, "white")
        file_cnt = len(item.collected_files) if hasattr(item, "collected_files") else "—"

        table.add_row(
            f"[{color}]P{item.priority}[/{color}]",
            item.name[:28],
            str(file_cnt),
            status,
        )

    console.print(Panel(table, title="[bold]Collection Summary[/bold]", border_style="dim"))


def _print_storage_summary(results):
    console.print()
    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("target", style="bold", width=16)
    table.add_column("status", width=10)
    table.add_column("path",   style="dim")

    for r in results:
        if r.success:
            status = f"[green]✓ {r.size_mb} MB[/green]"
        else:
            status = f"[red]✗ failed[/red]"
        table.add_row(r.target, status, escape(r.path or r.error))

    console.print(Panel(table, title="[bold]Storage[/bold]", border_style="dim"))


# ------------------------------------------------------------------ #
#  Restore                                                             #
# ------------------------------------------------------------------ #

def run_restore(config):
    archives = config.list_archives()
    if not archives:
        console.print("[yellow]No archives found in output directory.[/yellow]")
        return

    console.print()
    table = Table(box=box.SIMPLE)
    table.add_column("#",          width=4)
    table.add_column("Timestamp",  style="bold")
    table.add_column("Label")
    table.add_column("Size (MB)",  justify="right")
    table.add_column("SHA-256 (prefix)", style="dim")

    for i, arc in enumerate(archives, 1):
        table.add_row(
            str(i),
            arc.get("timestamp", "?"),
            arc.get("label", "?"),
            str(round(arc.get("encrypted_size", 0) / 1e6, 1)),
            arc.get("sha256", "")[:16] + "…",
        )

    console.print(table)
    console.print()

    choice = Prompt.ask("Select archive number", default="1")
    try:
        idx = int(choice) - 1
        arc = archives[idx]
    except (ValueError, IndexError):
        console.print("[red]Invalid selection.[/red]")
        return

    enc_path  = config.output_dir / arc["archive"]
    meta_path = Path(arc["meta_path"])

    if not enc_path.exists():
        console.print(f"[red]Archive file not found: {enc_path}[/red]")
        return

    password    = _get_password("Decryption password")
    restore_dir = Path(Prompt.ask(
        "Restore destination",
        default=str(Path.home() / "swissknox_restore"),
    ))

    from swissknox.packer import Unpacker

    with Progress(
        SpinnerColumn(style="bold red"),
        TextColumn("[bold]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Restoring", total=None)

        def on_restore(stage="", message="", **kwargs):
            progress.update(task, description=message)

        try:
            unpacker = Unpacker()
            unpacker.decrypt_and_extract(
                enc_path, password, restore_dir,
                progress_callback=on_restore,
            )
        except ValueError as e:
            console.print(f"\n[bold red]✗ {e}[/bold red]")
            return

    console.print(f"\n[green]✓ Restored to:[/green] [bold]{restore_dir}[/bold]")


# ------------------------------------------------------------------ #
#  Verify                                                              #
# ------------------------------------------------------------------ #

def run_verify(config):
    archives = config.list_archives()
    if not archives:
        console.print("[yellow]No archives found.[/yellow]")
        return

    console.print()
    console.print("[bold]Verifying all archives…[/bold]")
    console.print()

    from swissknox.packer import Unpacker

    table = Table(box=box.SIMPLE)
    table.add_column("Archive",  style="bold")
    table.add_column("Result")
    table.add_column("SHA-256 Match")

    for arc in archives:
        enc_path  = config.output_dir / arc["archive"]
        meta_path = Path(arc["meta_path"])
        if not enc_path.exists():
            table.add_row(arc["archive"], "[red]✗ file missing[/red]", "—")
            continue
        try:
            result = Unpacker().verify(enc_path, meta_path)
            ok_str = "[green]✓ match[/green]" if result["ok"] else "[red]✗ MISMATCH[/red]"
            table.add_row(enc_path.name[:50], ok_str, result["actual"][:24] + "…")
        except Exception as e:
            table.add_row(arc["archive"], f"[red]error: {e}[/red]", "—")

    console.print(table)


# ------------------------------------------------------------------ #
#  List archives                                                       #
# ------------------------------------------------------------------ #

def run_list_archives(config):
    archives = config.list_archives()
    if not archives:
        console.print("[yellow]No archives found in output directory.[/yellow]")
        return

    console.print()
    table = Table(box=box.SIMPLE_HEAVY, title="Saved Archives")
    table.add_column("Timestamp",  style="bold")
    table.add_column("Label")
    table.add_column("Orig (MB)",  justify="right")
    table.add_column("Enc (MB)",   justify="right")
    table.add_column("Ratio",      justify="right")
    table.add_column("Exists", width=6)

    for arc in archives:
        exists = "[green]✓[/green]" if arc.get("enc_exists") else "[red]✗[/red]"
        table.add_row(
            arc.get("timestamp", "?"),
            arc.get("label", "?"),
            str(round(arc.get("original_size", 0) / 1e6, 1)),
            str(round(arc.get("encrypted_size", 0) / 1e6, 1)),
            str(arc.get("compression_ratio_pct", "?")) + "%",
            exists,
        )

    console.print(table)


# ------------------------------------------------------------------ #
#  Config viewer                                                       #
# ------------------------------------------------------------------ #

def run_config(config):
    console.print()
    console.print(Panel(
        config.show(),
        title=f"[bold]Config — {Path.home() / '.swissknox' / 'config.json'}[/bold]",
        border_style="dim",
    ))
    console.print("[dim]Edit ~/.swissknox/config.json to change settings.[/dim]")


# ------------------------------------------------------------------ #
#  Password prompt (masked)                                            #
# ------------------------------------------------------------------ #

def _get_password(prompt: str) -> str:
    while True:
        pw1 = getpass.getpass(f"{prompt}: ")
        if not pw1:
            console.print("[red]Password cannot be empty.[/red]")
            continue
        pw2 = getpass.getpass("Confirm password: ")
        if pw1 != pw2:
            console.print("[red]Passwords do not match. Try again.[/red]")
            continue
        if len(pw1) < 8:
            console.print("[yellow]Warning: short password. Recommend 12+ characters.[/yellow]")
        return pw1
