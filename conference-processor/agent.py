"""
Autonomous watch mode — monitors input/ and triggers Conductor workflows
automatically when new video files appear.
"""

import json
import sys
import time
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.table import Table
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

with open("config.json") as f:
    _cfg = json.load(f)

BASE = _cfg["conductor"]["server_url"]
WORKFLOW = "conference_video_pipeline"
INPUT_DIR = Path(_cfg["paths"]["input"])
WATCH_DELAY = _cfg.get("watch_delay_seconds", 30)
console = Console()

_pending: dict[str, float] = {}  # path → scheduled fire time
_triggered: set[str] = set()     # paths already fired


def _trigger(video_path: str, dry_run: bool = False) -> str:
    session = Path(video_path).stem
    payload = {
        "name": WORKFLOW,
        "version": 1,
        "input": {
            "video_path": str(Path(video_path).resolve()),
            "session_name": session,
            "dry_run": dry_run,
        },
    }
    r = requests.post(f"{BASE}/workflow", json=payload, timeout=10)
    r.raise_for_status()
    wf_id = r.text.strip().strip('"')
    console.print(f"[green]Triggered[/green] {session} → {wf_id}")
    return wf_id


class _VideoHandler(FileSystemEventHandler):
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run

    def on_created(self, event):
        if event.is_directory:
            return
        p = Path(event.src_path)
        if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".avi") and str(p) not in _triggered:
            _pending[str(p)] = time.time() + WATCH_DELAY
            console.print(f"[yellow]Queued[/yellow] {p.name} — fires in {WATCH_DELAY}s")


def _process_pending(dry_run: bool):
    now = time.time()
    ready = [p for p, fire_at in list(_pending.items()) if now >= fire_at]
    for path in sorted(ready):
        del _pending[path]
        if path in _triggered:
            continue
        _triggered.add(path)
        try:
            _trigger(path, dry_run=dry_run)
        except Exception as e:
            console.print(f"[red]Failed to trigger {Path(path).name}: {e}[/red]")
            _triggered.discard(path)


def _print_status():
    try:
        r = requests.get(
            f"{BASE}/workflow/search",
            params={"query": f"workflowType={WORKFLOW}", "size": 20, "sort": "startTime:DESC"},
            timeout=10,
        )
        results = r.json().get("results", [])
    except Exception as e:
        console.print(f"[red]Conductor unreachable: {e}[/red]")
        return

    table = Table(title="Workflow Status", show_lines=True)
    table.add_column("Session", style="cyan")
    table.add_column("Status")
    table.add_column("ID", style="dim")
    for wf in results:
        inp = wf.get("input", {})
        session = inp.get("session_name", "?") if isinstance(inp, dict) else "?"
        status = wf.get("status", "?")
        color = "green" if status == "COMPLETED" else "red" if status in ("FAILED", "TERMINATED") else "yellow"
        table.add_row(session, f"[{color}]{status}[/{color}]", wf.get("workflowId", "?")[:16])
    console.print(table)


@click.command()
@click.option("--watch", is_flag=True, help="Watch input/ for new files")
@click.option("--process-all", is_flag=True, help="Trigger workflows for all files now, then exit")
@click.option("--status", "show_status", is_flag=True, help="Print workflow statuses")
@click.option("--dry-run", is_flag=True, help="Skip FFmpeg cuts")
def main(watch, process_all, show_status, dry_run):
    if show_status:
        _print_status()
        return

    if process_all:
        files = sorted(INPUT_DIR.glob("*.mp4")) + sorted(INPUT_DIR.glob("*.mov"))
        if not files:
            console.print("[yellow]No video files in input/[/yellow]")
            return
        for f in files:
            _trigger(str(f), dry_run=dry_run)
        return

    if watch:
        console.print(f"[bold]Watching[/bold] {INPUT_DIR.resolve()} (delay={WATCH_DELAY}s)")
        console.print("Ctrl+C to stop\n")
        handler = _VideoHandler(dry_run=dry_run)
        observer = Observer()
        observer.schedule(handler, str(INPUT_DIR), recursive=False)
        observer.start()
        try:
            while True:
                _process_pending(dry_run=dry_run)
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()
        return

    console.print("[red]Provide --watch, --process-all, or --status[/red]")
    sys.exit(1)


if __name__ == "__main__":
    main()
