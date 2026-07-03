"""
Conductor worker host.
Workers pass session_name and video_path through Conductor.
All large data (transcripts, summaries, clips) is read/written to disk — never
passed as Conductor task parameters to avoid payload-size issues.
"""

import json
import logging
import time
from pathlib import Path

from conductor.client.automator.task_handler import TaskHandler
from conductor.client.configuration.configuration import Configuration
from conductor.client.worker.worker_task import worker_task

from transcribe import transcribe_file
from summarize import summarize_file
from identify_clips import identify_clips_for_file
from cut_clips import cut_clips_for_file
from report import generate_report

with open("config.json") as f:
    _cfg = json.load(f)

_paths = _cfg["paths"]
TRANSCRIPTS_DIR = Path(_paths["transcripts"])
SUMMARIES_DIR   = Path(_paths["summaries"])
CLIPS_DIR       = Path(_paths["clips"])

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

conf = Configuration(server_api_url=_cfg["conductor"]["server_url"])


@worker_task(task_definition_name="transcribe_video")
def transcribe_task(video_path: str, session_name: str) -> dict:
    log.info("[transcribe] %s", session_name)
    result = transcribe_file(video_path)
    # Return only lightweight metadata; content lives on disk
    return {
        "session_name": session_name,
        "duration_seconds": result["duration_seconds"],
        "transcript_txt_path": str(TRANSCRIPTS_DIR / f"{session_name}.txt"),
        "transcript_json_path": result["transcript_json"],
    }


@worker_task(task_definition_name="summarize_transcript")
def summarize_task(session_name: str) -> dict:
    log.info("[summarize] %s", session_name)
    txt = (TRANSCRIPTS_DIR / f"{session_name}.txt").read_text()
    result = summarize_file(session_name, txt)
    return {
        "session_name": session_name,
        "summary_json_path": str(SUMMARIES_DIR / f"{session_name}_summary.json"),
        "summary_md_path": result["summary_md"],
        "token_usage": result["token_usage"],
    }


@worker_task(task_definition_name="identify_clips")
def identify_clips_task(session_name: str) -> dict:
    log.info("[identify_clips] %s", session_name)
    txt     = (TRANSCRIPTS_DIR / f"{session_name}.txt").read_text()
    summary = json.loads((SUMMARIES_DIR / f"{session_name}_summary.json").read_text())
    result  = identify_clips_for_file(session_name, txt, summary)
    return {
        "session_name": session_name,
        "clips_json_path": str(CLIPS_DIR / f"{session_name}_clips.json"),
        "ffmpeg_script": result["ffmpeg_script"],
    }


@worker_task(task_definition_name="cut_video_clips")
def cut_clips_task(video_path: str, session_name: str, dry_run: bool = False) -> dict:
    log.info("[cut_clips] %s dry_run=%s", session_name, dry_run)
    clips = json.loads((CLIPS_DIR / f"{session_name}_clips.json").read_text())
    result = cut_clips_for_file(session_name, video_path, clips, dry_run=dry_run)
    return {
        "session_name": session_name,
        "clips_cut": result["clips_cut"],
        "output_files": result["output_files"],
    }


@worker_task(task_definition_name="generate_report")
def report_task(session_name: str) -> dict:
    log.info("[report] %s", session_name)
    path = generate_report(session_name)
    generate_report()  # refresh master report
    return {"session_name": session_name, "report_path": path}


def main():
    print("Starting Conductor worker host...")
    print(f"  Server: {_cfg['conductor']['server_url']}")
    print("  Ctrl+C to stop\n")

    with TaskHandler(configuration=conf) as handler:
        handler.start_processes()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nStopping workers...")


if __name__ == "__main__":
    main()
