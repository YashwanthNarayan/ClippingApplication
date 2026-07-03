"""
Stage 5 — Report generator.
Combines all summaries and clip lists into master project1_report.md
"""

import json
from datetime import datetime
from pathlib import Path

with open("config.json") as f:
    _cfg = json.load(f)

SUMMARIES_DIR = Path(_cfg["paths"]["summaries"])
CLIPS_DIR = Path(_cfg["paths"]["clips"])
REPORTS_DIR = Path(_cfg["paths"]["reports"])
REPORTS_DIR.mkdir(exist_ok=True)


def generate_report(session_name: str = None) -> str:
    """Generate per-session or master report. Returns path to report file."""
    if session_name:
        return _session_report(session_name)
    return _master_report()


def _session_report(session_name: str) -> str:
    summary_path = SUMMARIES_DIR / f"{session_name}_summary.json"
    clips_path = CLIPS_DIR / f"{session_name}_clips.json"
    out = REPORTS_DIR / f"{session_name}_report.txt"

    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    clips = json.loads(clips_path.read_text()) if clips_path.exists() else []

    lines = [
        f"SESSION REPORT: {session_name}",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "=" * 60,
        "",
        "EXECUTIVE SUMMARY",
        summary.get("executive_summary", "N/A"),
        "",
        f"Duration: {summary.get('duration_estimate', 'N/A')}",
        f"Sentiment: {summary.get('sentiment', 'N/A')}",
        f"Speakers: {', '.join(summary.get('speakers_identified', ['Unknown']))}",
        "",
        "KEY POINTS",
    ]
    for p in summary.get("key_points", []):
        lines.append(f"  • {p}")
    lines += ["", "CLIPS IDENTIFIED"]
    for c in clips:
        lines.append(
            f"  [{c['clip_number']}] {c['title']} ({c['timestamp_start']}–{c['timestamp_end']}) "
            f"[{c['priority']}] {c['description']}"
        )
    out.write_text("\n".join(lines))
    return str(out)


def _master_report() -> str:
    out = REPORTS_DIR / "project1_report.md"
    sessions = sorted(SUMMARIES_DIR.glob("*_summary.json"))
    total_tokens = 0
    all_clips = 0

    lines = [
        "# Conference Processing Report",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"**Sessions processed:** {len(sessions)}",
        "",
        "---",
        "",
    ]

    for sp in sessions:
        name = sp.stem.replace("_summary", "")
        summary = json.loads(sp.read_text())
        clips_path = CLIPS_DIR / f"{name}_clips.json"
        clips = json.loads(clips_path.read_text()) if clips_path.exists() else []
        total_tokens += summary.get("token_usage", 0)
        all_clips += len(clips)

        lines += [
            f"## {name}",
            "",
            f"**Duration:** {summary.get('duration_estimate', 'N/A')} | "
            f"**Sentiment:** {summary.get('sentiment', 'N/A')} | "
            f"**Speakers:** {', '.join(summary.get('speakers_identified', ['?']))}",
            "",
            summary.get("executive_summary", ""),
            "",
            "**Key Points**",
        ]
        for p in summary.get("key_points", [])[:5]:
            lines.append(f"- {p}")
        lines += ["", "**Clips**"]
        for c in clips:
            lines.append(
                f"- `{c['suggested_filename']}` — {c['title']} "
                f"({c['timestamp_start']}–{c['timestamp_end']}) [{c['priority']}]"
            )
        lines.append("")

    cost = total_tokens * 0.000003
    lines += [
        "---",
        "",
        "## Cost Summary",
        f"| Item | Value |",
        f"|---|---|",
        f"| Sessions | {len(sessions)} |",
        f"| Total clips identified | {all_clips} |",
        f"| Total API tokens | {total_tokens:,} |",
        f"| Estimated API cost | ${cost:.4f} |",
        f"| Transcription cost | $0.00 (local Whisper) |",
        f"| Video cutting cost | $0.00 (local FFmpeg) |",
    ]

    out.write_text("\n".join(lines))
    return str(out)
