"""
Stage 1 — Transcription worker.
Whisper runs locally; no API key needed.
"""

import json
import logging
import os
import sys
from pathlib import Path

import click
import whisper

# Ensure ffmpeg static binary is on PATH for the Whisper subprocess
_FFMPEG_DIR = str(Path.home() / "bin")
if _FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

with open("config.json") as f:
    _cfg = json.load(f)

TRANSCRIPTS_DIR = Path(_cfg["paths"]["transcripts"])
LOGS_DIR = Path(_cfg["paths"]["logs"])
WHISPER_MODEL = _cfg["whisper_model"]

TRANSCRIPTS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    filename=LOGS_DIR / "transcription.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)
console = Console()


def transcribe_file(video_path: str, model_name: str = WHISPER_MODEL) -> dict:
    """Transcribe one video file. Returns paths to saved txt and json."""
    video = Path(video_path)
    session = video.stem
    txt_out = TRANSCRIPTS_DIR / f"{session}.txt"
    json_out = TRANSCRIPTS_DIR / f"{session}.json"

    if txt_out.exists() and json_out.exists():
        log.info("Skipping %s — already transcribed", video.name)
        console.print(f"[yellow]Skip[/yellow] {video.name} — already transcribed")
        txt_content = txt_out.read_text()
        return {
            "transcript_txt": txt_content,
            "transcript_json": str(json_out),
            "duration_seconds": _duration_from_txt(txt_content),
        }

    log.info("Transcribing %s with model=%s", video.name, model_name)
    model = whisper.load_model(model_name)
    result = model.transcribe(str(video), verbose=False)

    # Write human-readable txt with timestamps
    lines = []
    for seg in result["segments"]:
        mm, ss = divmod(int(seg["start"]), 60)
        hh, mm = divmod(mm, 60)
        lines.append(f"[{hh:02d}:{mm:02d}:{ss:02d}] {seg['text'].strip()}")
    txt_content = "\n".join(lines)
    txt_out.write_text(txt_content)

    # Write json with word-level timestamps
    json_out.write_text(json.dumps(result, indent=2))

    duration = result["segments"][-1]["end"] if result["segments"] else 0
    log.info("Transcribed %s — %.0fs, %d segments", video.name, duration, len(result["segments"]))
    console.print(f"[green]Done[/green] {video.name} — {duration:.0f}s, {len(result['segments'])} segments")

    return {
        "transcript_txt": txt_content,
        "transcript_json": str(json_out),
        "duration_seconds": duration,
    }


def _duration_from_txt(txt: str) -> float:
    """Parse last timestamp from txt to estimate duration."""
    for line in reversed(txt.splitlines()):
        if line.startswith("["):
            ts = line[1:9]
            h, m, s = ts.split(":")
            return int(h) * 3600 + int(m) * 60 + int(s)
    return 0


@click.command()
@click.option("--file", "video_file", default=None, help="Single video file to transcribe")
@click.option("--all", "process_all", is_flag=True, help="Transcribe all files in input/")
@click.option("--model", default=WHISPER_MODEL, help="Whisper model size")
def main(video_file, process_all, model):
    input_dir = Path(_cfg["paths"]["input"])

    if video_file:
        files = [Path(video_file)]
    elif process_all:
        files = sorted(input_dir.glob("*.mp4")) + sorted(input_dir.glob("*.mov"))
    else:
        console.print("[red]Provide --file or --all[/red]")
        sys.exit(1)

    if not files:
        console.print("[yellow]No video files found.[/yellow]")
        sys.exit(0)

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as p:
        task = p.add_task("Transcribing...", total=len(files))
        for f in files:
            p.update(task, description=f"Transcribing {f.name}")
            transcribe_file(str(f), model)
            p.advance(task)


if __name__ == "__main__":
    main()
