"""
Stage 2 — Summarization worker.
Sends transcript to Claude and saves structured JSON + readable MD.
"""
from __future__ import annotations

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
LOGS_DIR = Path(_cfg["paths"]["logs"])
SUMMARIES_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    filename=LOGS_DIR / "summarization.log",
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
    "You are a professional conference analyst. You receive raw transcripts from conference sessions "
    "and produce structured, accurate summaries. Never invent content not in the transcript. "
    "Always preserve speaker names and exact quotes when they appear."
)

USER_TEMPLATE = """Analyze this conference session transcript and return a JSON object with exactly these fields:
{{
  "file": "{session}",
  "executive_summary": "3-5 sentence overview",
  "key_points": ["point 1", "point 2"],
  "decisions_and_actions": ["item 1"],
  "notable_quotes": [{{"quote": "...", "timestamp": "MM:SS"}}],
  "speakers_identified": ["name or Unknown Speaker 1"],
  "sentiment": "positive|neutral|mixed|negative",
  "topics": ["topic1", "topic2"],
  "duration_estimate": "X minutes"
}}
Return only valid JSON, no markdown, no explanation.
Transcript:
{transcript}"""

MAX_TRANSCRIPT_CHARS = 80_000  # ~20K tokens; chunk if longer


def _chunk_transcript(txt: str, max_chars: int = MAX_TRANSCRIPT_CHARS) -> list[str]:
    if len(txt) <= max_chars:
        return [txt]
    chunks, start = [], 0
    while start < len(txt):
        end = start + max_chars
        # break at newline boundary
        if end < len(txt):
            end = txt.rfind("\n", start, end) or end
        chunks.append(txt[start:end])
        start = end
    return chunks


def summarize_file(session_name: str, transcript_txt: str) -> dict:
    json_out = SUMMARIES_DIR / f"{session_name}_summary.json"
    md_out = SUMMARIES_DIR / f"{session_name}_summary.md"

    if json_out.exists():
        log.info("Skipping %s — summary exists", session_name)
        data = json.loads(json_out.read_text())
        return {"summary_json": data, "summary_md": str(md_out), "token_usage": 0}

    chunks = _chunk_transcript(transcript_txt)
    all_points, all_quotes, all_decisions, all_speakers, all_topics = [], [], [], [], []
    executive_summary, sentiment, duration_estimate = "", "neutral", "unknown"
    total_tokens = 0

    for i, chunk in enumerate(chunks):
        prompt = USER_TEMPLATE.format(session=session_name, transcript=chunk)
        for attempt in range(3):
            try:
                msg = _get_client().messages.create(
                    model="claude-sonnet-4-6",
                    max_tokens=2048,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                )
                total_tokens += msg.usage.input_tokens + msg.usage.output_tokens
                raw = msg.content[0].text.strip()
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1] if "\n" in raw else raw
                    raw = raw.rsplit("```", 1)[0].strip()
                data = json.loads(raw)
                break
            except (json.JSONDecodeError, Exception) as e:
                log.warning("Attempt %d failed for %s chunk %d: %s", attempt + 1, session_name, i, e)
                if attempt == 2:
                    raise
                time.sleep(2)

        if i == 0:
            executive_summary = data.get("executive_summary", "")
            sentiment = data.get("sentiment", "neutral")
            duration_estimate = data.get("duration_estimate", "unknown")

        all_points.extend(data.get("key_points", []))
        all_quotes.extend(data.get("notable_quotes", []))
        all_decisions.extend(data.get("decisions_and_actions", []))
        all_speakers.extend(data.get("speakers_identified", []))
        all_topics.extend(data.get("topics", []))

    merged = {
        "file": session_name,
        "executive_summary": executive_summary,
        "key_points": list(dict.fromkeys(all_points)),
        "decisions_and_actions": list(dict.fromkeys(all_decisions)),
        "notable_quotes": all_quotes[:10],
        "speakers_identified": list(dict.fromkeys(all_speakers)),
        "sentiment": sentiment,
        "topics": list(dict.fromkeys(all_topics)),
        "duration_estimate": duration_estimate,
        "token_usage": total_tokens,
    }

    json_out.write_text(json.dumps(merged, indent=2))
    md_out.write_text(_to_markdown(merged))
    log.info("Summarized %s — %d tokens", session_name, total_tokens)
    console.print(f"[green]Done[/green] {session_name} — {total_tokens} tokens (~${total_tokens * 0.000003:.4f})")

    return {"summary_json": merged, "summary_md": str(md_out), "token_usage": total_tokens}


def _to_markdown(d: dict) -> str:
    lines = [
        f"# Summary: {d['file']}",
        "",
        f"**Duration:** {d['duration_estimate']}  ",
        f"**Sentiment:** {d['sentiment']}  ",
        f"**Speakers:** {', '.join(d['speakers_identified']) or 'Unknown'}",
        "",
        "## Executive Summary",
        d["executive_summary"],
        "",
        "## Key Points",
    ]
    for p in d["key_points"]:
        lines.append(f"- {p}")
    lines += ["", "## Decisions & Actions"]
    for a in d["decisions_and_actions"]:
        lines.append(f"- {a}")
    lines += ["", "## Notable Quotes"]
    for q in d["notable_quotes"]:
        lines.append(f"> \"{q['quote']}\" _{q.get('timestamp', '')}_")
    lines += ["", "## Topics"]
    lines.append(", ".join(d["topics"]))
    return "\n".join(lines)


@click.command()
@click.option("--file", "session_name", default=None, help="Session name (stem of transcript file)")
@click.option("--all", "process_all", is_flag=True, help="Summarize all transcripts")
def main(session_name, process_all):
    if session_name:
        txt = (TRANSCRIPTS_DIR / f"{session_name}.txt").read_text()
        summarize_file(session_name, txt)
    elif process_all:
        for txt_file in sorted(TRANSCRIPTS_DIR.glob("*.txt")):
            name = txt_file.stem
            summarize_file(name, txt_file.read_text())
    else:
        console.print("[red]Provide --file or --all[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
