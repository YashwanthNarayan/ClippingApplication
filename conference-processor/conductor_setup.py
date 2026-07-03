"""
Registers Conductor task definitions and the conference-processor workflow.
Run once before starting workers: python conductor_setup.py
"""

import json
import sys
import requests

with open("config.json") as f:
    config = json.load(f)

BASE = config["conductor"]["server_url"]


def post(path, payload):
    r = requests.post(f"{BASE}{path}", json=payload, timeout=10)
    r.raise_for_status()
    return r


def put(path, payload):
    r = requests.put(f"{BASE}{path}", json=payload, timeout=10)
    r.raise_for_status()
    return r


TASK_DEFS = [
    {
        "name": "transcribe_video",
        "description": "Run Whisper on a raw video file and save .txt and .json transcripts",
        "ownerEmail": "pipeline@local",
        "retryCount": 2,
        "timeoutSeconds": 3600,
        "responseTimeoutSeconds": 3600,
        "inputKeys": ["video_path", "session_name"],
        "outputKeys": ["transcript_txt", "transcript_json", "duration_seconds"],
    },
    {
        "name": "summarize_transcript",
        "description": "Send transcript to Claude and save structured summary",
        "ownerEmail": "pipeline@local",
        "retryCount": 3,
        "timeoutSeconds": 300,
        "responseTimeoutSeconds": 300,
        "inputKeys": ["transcript_txt", "session_name"],
        "outputKeys": ["summary_json", "summary_md", "token_usage"],
    },
    {
        "name": "identify_clips",
        "description": "Ask Claude to identify the top N clip moments",
        "ownerEmail": "pipeline@local",
        "retryCount": 3,
        "timeoutSeconds": 300,
        "responseTimeoutSeconds": 300,
        "inputKeys": ["transcript_txt", "summary_json", "session_name"],
        "outputKeys": ["clips_json", "ffmpeg_script"],
    },
    {
        "name": "cut_video_clips",
        "description": "Execute FFmpeg commands to cut identified clips",
        "ownerEmail": "pipeline@local",
        "retryCount": 1,
        "timeoutSeconds": 3600,
        "responseTimeoutSeconds": 3600,
        "inputKeys": ["video_path", "clips_json", "session_name", "dry_run"],
        "outputKeys": ["clips_cut", "output_files"],
    },
    {
        "name": "generate_report",
        "description": "Combine all summaries and clip lists into master report",
        "ownerEmail": "pipeline@local",
        "retryCount": 1,
        "timeoutSeconds": 120,
        "responseTimeoutSeconds": 120,
        "inputKeys": ["session_name", "summary_json", "clips_json"],
        "outputKeys": ["report_path"],
    },
]

WORKFLOW_DEF = {
    "name": "conference_video_pipeline",
    "description": "End-to-end conference video processing: transcribe → summarize → identify clips → cut clips → report",
    "version": 2,
    "tasks": [
        {
            "name": "transcribe_video",
            "taskReferenceName": "transcribe_ref",
            "type": "SIMPLE",
            "inputParameters": {
                "video_path": "${workflow.input.video_path}",
                "session_name": "${workflow.input.session_name}",
            },
        },
        {
            "name": "summarize_transcript",
            "taskReferenceName": "summarize_ref",
            "type": "SIMPLE",
            "inputParameters": {
                "session_name": "${workflow.input.session_name}",
            },
        },
        {
            "name": "identify_clips",
            "taskReferenceName": "identify_clips_ref",
            "type": "SIMPLE",
            "inputParameters": {
                "session_name": "${workflow.input.session_name}",
            },
        },
        {
            "name": "cut_video_clips",
            "taskReferenceName": "cut_clips_ref",
            "type": "SIMPLE",
            "inputParameters": {
                "video_path": "${workflow.input.video_path}",
                "session_name": "${workflow.input.session_name}",
                "dry_run": "${workflow.input.dry_run}",
            },
        },
        {
            "name": "generate_report",
            "taskReferenceName": "report_ref",
            "type": "SIMPLE",
            "inputParameters": {
                "session_name": "${workflow.input.session_name}",
            },
        },
    ],
    "outputParameters": {
        "transcript_txt_path": "${transcribe_ref.output.transcript_txt_path}",
        "summary_md_path": "${summarize_ref.output.summary_md_path}",
        "clips_json_path": "${identify_clips_ref.output.clips_json_path}",
        "report_path": "${report_ref.output.report_path}",
        "clips_cut": "${cut_clips_ref.output.clips_cut}",
    },
    "failureWorkflow": "",
    "schemaVersion": 2,
    "restartable": True,
    "workflowStatusListenerEnabled": False,
    "ownerEmail": "pipeline@local",
    "timeoutPolicy": "ALERT_ONLY",
    "timeoutSeconds": 0,
}


def main():
    print("Connecting to Conductor at", BASE)
    try:
        requests.get(f"{BASE}/metadata/taskdefs", timeout=5).raise_for_status()
    except Exception as e:
        print(f"Cannot reach Conductor server: {e}")
        print("Start it with: cd conductor && docker compose -f docker/docker-compose.yaml up -d")
        sys.exit(1)

    print("Registering task definitions...")
    post("/metadata/taskdefs", TASK_DEFS)
    print(f"  Registered {len(TASK_DEFS)} tasks.")

    print("Registering workflow definition...")
    try:
        put("/metadata/workflow", [WORKFLOW_DEF])
    except requests.HTTPError:
        post("/metadata/workflow", [WORKFLOW_DEF])
    print("  Registered workflow: conference_video_pipeline v1")
    print("Done. Run python workers.py to start processing.")


if __name__ == "__main__":
    main()
