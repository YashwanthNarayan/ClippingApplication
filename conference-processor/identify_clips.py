"""
Stage 3 — Clip identification worker.
Claude reads transcript + summary and returns the top N clip moments.
"""

import json
import logging
import sys
import time
from pathlib import Path

import anthropic
import click
from rich.console import Console

with open("config.json") as f:
    _cfg = json.load(f)

TRANSCRIPTS_DIR = Path(_cfg["paths"]["transcripts"])
SUMMARIES_DIR = Path(_cfg["paths"]["summaries"])
CLIPS_DIR = Path(_cfg["paths"]["clips"])
LOGS_DIR = Path(_cfg["paths"]["logs"])
CLIPS_DIR.mkdir(exist_ok=True)
MAX_CLIPS = _cfg.get("max_clips_per_session", 5)

logging.basicConfig(
    filename=LOGS_DIR / "clips.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)
console = Console()

_client = None


def _get_client():
    global _client
    if _client is None:
        key = _cfg.get("anthropic_api_key") or __import__("os").environ.get("ANTHROPIC_API_KEY", "")
        _client = anthropic.Anthropic(api_key=key)
    return _client


SYSTEM_PROMPT = (
    "You are a professional video editor's assistant specialising in conference content. "
    "You identify the most impactful moments — strong quotes, key decisions, memorable exchanges, "
    "and Q&A worth preserving as standalone clips. "
    "Choose timestamps that land at the start and end of a complete sentence — never mid-word or mid-phrase."
)

USER_TEMPLATE = """Review this transcript and summary. Identify the {n} most valuable clips.
Return a JSON array:
[
  {{
    "clip_number": 1,
    "label": "key_moment|notable_quote|decision|qa|introduction|closing",
    "title": "Short title (5 words max)",
    "description": "One sentence why this clip matters",
    "timestamp_start": "HH:MM:SS",
    "timestamp_end": "HH:MM:SS",
    "duration_seconds": 45,
    "speaker": "Name or Unknown",
    "priority": "high|medium|low",
    "suggested_filename": "clip_01_short_title.mp4"
  }}
]
Return only the JSON array.
Transcript:
{transcript}
Summary:
{summary}"""


def identify_clips_for_file(session_name: str, transcript_txt: str, summary_json: dict) -> dict:
    clips_out = CLIPS_DIR / f"{session_name}_clips.json"
    sh_out = CLIPS_DIR / f"{session_name}_commands.sh"

    if clips_out.exists():
        log.info("Skipping %s — clips already identified", session_name)
        clips = json.loads(clips_out.read_text())
        return {"clips_json": clips, "ffmpeg_script": str(sh_out)}

    prompt = USER_TEMPLATE.format(
        n=MAX_CLIPS,
        transcript=transcript_txt[:60_000],
        summary=json.dumps(summary_json, indent=2),
    )

    clips = None
    for attempt in range(3):
        try:
            msg = _get_client().messages.create(
                model="claude-sonnet-4-6",
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = msg.content[0].text.strip()
            # Strip markdown code fences if present
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1] if "\n" in raw else raw
                raw = raw.rsplit("```", 1)[0].strip()
            clips = json.loads(raw)
            break
        except (json.JSONDecodeError, Exception) as e:
            log.warning("Attempt %d failed for %s: %s", attempt + 1, session_name, e)
            if attempt == 2:
                raise
            time.sleep(2)

    clips_out.write_text(json.dumps(clips, indent=2))

    # Generate FFmpeg shell script
    input_video_glob = list(Path(_cfg["paths"]["input"]).glob(f"{session_name}.*"))
    input_video = str(input_video_glob[0]) if input_video_glob else f"input/{session_name}.mp4"
    buffer = _cfg.get("clip_buffer_seconds", 2)
    sh_lines = ["#!/bin/bash", f"# FFmpeg clip commands for {session_name}", ""]
    for clip in clips:
        start = clip["timestamp_start"]
        end = clip["timestamp_end"]
        fname = clip["suggested_filename"]
        out_path = CLIPS_DIR / fname
        sh_lines.append(f"# Clip {clip['clip_number']}: {clip['title']}")
        sh_lines.append(
            f'ffmpeg -i "{input_video}" -ss {start} -to {end} '
            f'-c:v libx264 -c:a aac -avoid_negative_ts make_zero "{out_path}"'
        )
        sh_lines.append("")
    sh_out.write_text("\n".join(sh_lines))
    sh_out.chmod(0o755)

    log.info("Identified %d clips for %s", len(clips), session_name)
    console.print(f"[green]Done[/green] {session_name} — {len(clips)} clips identified")
    return {"clips_json": clips, "ffmpeg_script": str(sh_out)}


@click.command()
@click.option("--file", "session_name", default=None)
@click.option("--all", "process_all", is_flag=True)
def main(session_name, process_all):
    if session_name:
        sessions = [session_name]
    elif process_all:
        sessions = [f.stem for f in sorted(TRANSCRIPTS_DIR.glob("*.txt"))]
    else:
        console.print("[red]Provide --file or --all[/red]")
        sys.exit(1)

    for name in sessions:
        txt = (TRANSCRIPTS_DIR / f"{name}.txt").read_text()
        summary = json.loads((SUMMARIES_DIR / f"{name}_summary.json").read_text())
        identify_clips_for_file(name, txt, summary)


if __name__ == "__main__":
    main()
