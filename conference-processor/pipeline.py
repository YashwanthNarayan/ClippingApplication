"""
Master orchestrator.

Two modes:
  --local   Run all stages in-process (no Conductor needed). Default when Conductor is unreachable.
  --conductor  Force Conductor mode (requires Conductor server + workers.py running).

Usage:
  python pipeline.py --all                  # auto-detects mode
  python pipeline.py --file input/s01.mp4
  python pipeline.py --all --dry-run
  python pipeline.py --all --local
  python pipeline.py --status
"""

import json
import sys
import time
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

with open("config.json") as f:
    _cfg = json.load(f)

BASE = _cfg["conductor"]["server_url"]
WORKFLOW = "conference_video_pipeline"
INPUT_DIR = Path(_cfg["paths"]["input"])
console = Console()


# ---------------------------------------------------------------------------
# Conductor mode
# ---------------------------------------------------------------------------

def _conductor_available() -> bool:
    try:
        requests.get(f"{BASE}/metadata/taskdefs", timeout=3)
        return True
    except Exception:
        return False


def _start_workflow(video_path: str, dry_run: bool = False) -> str:
    session = Path(video_path).stem
    payload = {
        "name": WORKFLOW,
        "version": 2,
        "input": {
            "video_path": str(Path(video_path).resolve()),
            "session_name": session,
            "dry_run": dry_run,
        },
    }
    r = requests.post(f"{BASE}/workflow", json=payload, timeout=10)
    r.raise_for_status()
    wf_id = r.text.strip().strip('"')
    console.print(f"[green]Started[/green] {session} → workflow {wf_id}")
    return wf_id


def _wait_for_workflow(workflow_id: str, session: str, poll_secs: int = 5):
    console.print(f"Waiting for {session} ({workflow_id[:16]}…)")
    while True:
        r = requests.get(f"{BASE}/workflow/{workflow_id}", timeout=10)
        data = r.json()
        status = data.get("status")
        if status in ("COMPLETED", "FAILED", "TERMINATED", "TIMED_OUT"):
            color = "green" if status == "COMPLETED" else "red"
            console.print(f"[{color}]{status}[/{color}] {session}")
            if status != "COMPLETED":
                console.print(f"  [dim]{data.get('reasonForIncompletion', '')}[/dim]")
            return status
        done = sum(1 for t in data.get("tasks", []) if t.get("status") == "COMPLETED")
        total = len(data.get("tasks", []))
        console.print(f"  [{status}] {session} — {done}/{total} tasks")
        time.sleep(poll_secs)


def _run_conductor(files, dry_run: bool, no_wait: bool):
    console.print(f"[bold]Conductor mode[/bold] — server {BASE}")
    wf_ids = {}
    for f in files:
        wf_ids[f.stem] = _start_workflow(str(f), dry_run=dry_run)
    if no_wait:
        console.print("Workflows queued. Check: python pipeline.py --status")
        return
    for session, wf_id in wf_ids.items():
        _wait_for_workflow(wf_id, session)


# ---------------------------------------------------------------------------
# Local mode (no Conductor)
# ---------------------------------------------------------------------------

def _run_local(files, dry_run: bool):
    from transcribe import transcribe_file
    from summarize import summarize_file
    from identify_clips import identify_clips_for_file
    from cut_clips import cut_clips_for_file
    from report import generate_report

    console.print("[bold]Local mode[/bold] — running all stages in-process")

    for video in files:
        session = video.stem
        console.print(Panel(f"Processing: [cyan]{video.name}[/cyan]", expand=False))

        console.print("[yellow]Stage 1/5[/yellow] Transcribing…")
        t = transcribe_file(str(video))

        console.print("[yellow]Stage 2/5[/yellow] Summarizing…")
        s = summarize_file(session, t["transcript_txt"])

        console.print("[yellow]Stage 3/5[/yellow] Identifying clips…")
        c = identify_clips_for_file(session, t["transcript_txt"], s["summary_json"])

        console.print("[yellow]Stage 4/5[/yellow] Cutting clips…")
        cut_clips_for_file(session, str(video), c["clips_json"], dry_run=dry_run)

        console.print("[yellow]Stage 5/5[/yellow] Generating report…")
        path = generate_report(session)
        generate_report()
        console.print(f"[green]Done[/green] {session} — report at {path}")


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

def _print_status():
    try:
        r = requests.get(
            f"{BASE}/workflow/search",
            params={"query": f"workflowType={WORKFLOW}", "size": 20, "sort": "startTime:DESC"},
            timeout=5,
        )
        results = r.json().get("results", [])
    except Exception as e:
        console.print(f"[red]Conductor unreachable: {e}[/red]")
        return

    table = Table(title="Recent Conductor Workflows", show_lines=True)
    table.add_column("Session", style="cyan")
    table.add_column("Status")
    table.add_column("Workflow ID", style="dim")
    for wf in results:
        inp = wf.get("input", {})
        session = inp.get("session_name", "?") if isinstance(inp, dict) else "?"
        status = wf.get("status", "?")
        color = "green" if status == "COMPLETED" else "red" if status in ("FAILED", "TERMINATED") else "yellow"
        table.add_row(session, f"[{color}]{status}[/{color}]", wf.get("workflowId", "?")[:20])
    console.print(table)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

@click.command()
@click.option("--file", "video_file", default=None, help="Single video file to process")
@click.option("--all", "process_all", is_flag=True, help="Process all files in input/")
@click.option("--dry-run", is_flag=True, help="Skip FFmpeg cuts")
@click.option("--local", "force_local", is_flag=True, help="Run locally without Conductor")
@click.option("--conductor", "force_conductor", is_flag=True, help="Force Conductor mode")
@click.option("--status", "show_status", is_flag=True, help="Show Conductor workflow statuses")
@click.option("--no-wait", is_flag=True, help="(Conductor mode) don't poll for completion")
def main(video_file, process_all, dry_run, force_local, force_conductor, show_status, no_wait):
    if show_status:
        _print_status()
        return

    if video_file:
        files = [Path(video_file)]
    elif process_all:
        files = sorted(INPUT_DIR.glob("*.mp4")) + sorted(INPUT_DIR.glob("*.mov"))
    else:
        console.print("[red]Provide --file, --all, or --status[/red]")
        sys.exit(1)

    if not files:
        console.print("[yellow]No video files found in input/[/yellow]")
        sys.exit(0)

    use_conductor = force_conductor or (not force_local and _conductor_available())

    if use_conductor:
        _run_conductor(files, dry_run=dry_run, no_wait=no_wait)
    else:
        if force_conductor:
            console.print("[red]Conductor server unreachable. Start it first.[/red]")
            sys.exit(1)
        console.print("[dim]Conductor not detected — using local mode.[/dim]")
        _run_local(files, dry_run=dry_run)


if __name__ == "__main__":
    main()
