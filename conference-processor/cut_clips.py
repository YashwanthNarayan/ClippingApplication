"""
Stage 4 — Video cutting worker.
Reads the FFmpeg command file and executes each cut via subprocess.
"""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn, TimeElapsedColumn

with open("config.json") as f:
    _cfg = json.load(f)

CLIPS_DIR = Path(_cfg["paths"]["clips"])
LOGS_DIR = Path(_cfg["paths"]["logs"])

logging.basicConfig(
    filename=LOGS_DIR / "cutting.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)
console = Console()


def _ts_to_seconds(ts: str) -> float:
    parts = ts.split(":")
    parts = [float(p) for p in parts]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return parts[0] * 60 + parts[1]


def _load_segments(session_name: str) -> list:
    transcript_json = Path(_cfg["paths"]["transcripts"]) / f"{session_name}.json"
    if not transcript_json.exists():
        return []
    try:
        data = json.loads(transcript_json.read_text())
        segs = data.get("segments", [])
        return sorted(segs, key=lambda s: s["start"])
    except Exception:
        return []


def snap_to_segments(start_sec: float, end_sec: float, segments: list, lead_in: int = 1):
    """Snap start/end to Whisper segment boundaries. Returns (snapped_start, snapped_end)."""
    if not segments:
        return (max(0.0, start_sec - 2), end_sec + 2)

    # Find last segment fully before start_sec, walk back lead_in for natural lead-in
    before = [i for i, s in enumerate(segments) if s["end"] <= start_sec]
    if before:
        anchor = before[-1]
        lead_idx = max(0, anchor - lead_in + 1)
    else:
        lead_idx = 0
    snapped_start = segments[lead_idx]["start"]

    # Find segment containing end_sec, or first segment whose end exceeds it
    snapped_end = None
    for s in segments:
        if s["start"] <= end_sec <= s["end"]:
            snapped_end = s["end"]
            break
    if snapped_end is None:
        after = [s for s in segments if s["start"] > end_sec]
        snapped_end = after[0]["end"] if after else segments[-1]["end"]

    if snapped_end <= snapped_start:
        log.warning("snap produced invalid range (%.2f, %.2f), falling back to buffer", snapped_start, snapped_end)
        return (max(0.0, start_sec - 2), end_sec + 2)

    return (snapped_start, snapped_end)


def cut_clips_for_file(
    session_name: str,
    video_path: str,
    clips_json: list,
    dry_run: bool = False,
) -> dict:
    output_files = []
    clips_cut = 0

    segments = _load_segments(session_name)
    has_segments = bool(segments)

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Cutting {session_name}", total=len(clips_json))

        for clip in clips_json:
            fname = CLIPS_DIR / clip["suggested_filename"]
            if fname.exists():
                log.info("Skipping %s — already exists", fname.name)
                progress.advance(task)
                output_files.append(str(fname))
                clips_cut += 1
                continue

            raw_start = _ts_to_seconds(clip["timestamp_start"])
            raw_end = _ts_to_seconds(clip["timestamp_end"])

            snapped_start, snapped_end = snap_to_segments(raw_start, raw_end, segments)

            clip_dur = snapped_end - snapped_start
            vfade_out = max(0.0, clip_dur - 0.5)
            afade_out = max(0.0, clip_dur - 0.4)

            cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-ss", str(snapped_start),
                "-to", str(snapped_end),
                "-vf", f"fade=t=in:st=0:d=0.5,fade=t=out:st={vfade_out:.3f}:d=0.5",
                "-af", f"afade=t=in:st=0:d=0.4,afade=t=out:st={afade_out:.3f}:d=0.4",
                "-c:v", "libx264",
                "-c:a", "aac",
                "-avoid_negative_ts", "make_zero",
                str(fname),
            ]

            snap_note = "snapped" if has_segments else "buffered"
            progress.update(task, description=f"Cutting ({snap_note}): {clip['title']}")

            if dry_run:
                console.print(f"[dim][DRY RUN] {' '.join(cmd)}[/dim]")
                progress.advance(task)
                continue

            log.info("Running: %s", " ".join(cmd))
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                log.error("FFmpeg failed for %s: %s", fname.name, result.stderr[-500:])
                console.print(f"[red]FAIL[/red] {clip['title']}: {result.stderr[-200:]}")
            else:
                log.info("Cut %s — %.1f MB", fname.name, fname.stat().st_size / 1_048_576)
                console.print(f"[green]Cut[/green] {fname.name}")
                output_files.append(str(fname))
                clips_cut += 1

            progress.advance(task)

    return {"clips_cut": clips_cut, "output_files": output_files}


@click.command()
@click.option("--file", "session_name", default=None)
@click.option("--all", "process_all", is_flag=True)
@click.option("--dry-run", is_flag=True)
def main(session_name, process_all, dry_run):
    input_dir = Path(_cfg["paths"]["input"])

    if session_name:
        sessions = [session_name]
    elif process_all:
        sessions = [f.stem for f in sorted((Path(_cfg["paths"]["clips"])).glob("*_clips.json"))]
        sessions = [s.replace("_clips", "") for s in sessions]
    else:
        console.print("[red]Provide --file or --all[/red]")
        sys.exit(1)

    for name in sessions:
        clips_path = CLIPS_DIR / f"{name}_clips.json"
        clips = json.loads(clips_path.read_text())
        videos = list(input_dir.glob(f"{name}.*"))
        if not videos:
            console.print(f"[red]No video found for {name}[/red]")
            continue
        cut_clips_for_file(name, str(videos[0]), clips, dry_run=dry_run)


if __name__ == "__main__":
    main()
