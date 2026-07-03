# Conference Video Processor

Automated pipeline: drop raw conference recordings → get summaries, clips, and a master report.

Powered by **Whisper** (transcription) + **Claude** (AI analysis) + **FFmpeg** (video cutting),
orchestrated by **Conductor OSS** (workflow engine).

---

## Quick Start

### 1. Start Conductor (one-time, needs Docker)

```bash
cd ../conductor
docker compose -f docker/docker-compose.yaml up -d
```

Wait ~60 seconds for the health check to pass, then verify:
```bash
curl http://localhost:8000/api/metadata/taskdefs
```

### 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

Also ensure FFmpeg is installed:
```bash
brew install ffmpeg          # Mac
# or: sudo apt install ffmpeg  # Linux
```

### 3. Configure

Edit `config.json`:
- Set `anthropic_api_key` (or export `ANTHROPIC_API_KEY`)
- Change `whisper_model` to `tiny` (fast) or `large` (accurate)

### 4. Register tasks and workflow with Conductor

```bash
python conductor_setup.py
```

### 5. Start workers (keep running in a terminal)

```bash
python workers.py
```

### 6. Process videos

Drop `.mp4` or `.mov` files into `input/`, then:

```bash
# Process all files
python pipeline.py --all

# Process one file
python pipeline.py --file input/session_01.mp4

# Preview without cutting clips
python pipeline.py --all --dry-run

# Check workflow status
python pipeline.py --status
```

### 7. Watch mode (optional — auto-processes new files)

```bash
python agent.py --watch
```

### 8. Dashboard

```bash
python dashboard.py
# Open http://localhost:5000
```

---

## Architecture

```
input/*.mp4
    │
    ▼
[Conductor Workflow: conference_video_pipeline]
    │
    ├─ Task 1: transcribe_video   ← Whisper (local)
    ├─ Task 2: summarize_transcript ← Claude API
    ├─ Task 3: identify_clips       ← Claude API
    ├─ Task 4: cut_video_clips      ← FFmpeg (local)
    └─ Task 5: generate_report      ← Python
    │
    ▼
transcripts/   summaries/   clips/   reports/
```

Conductor handles retries, sequencing, and status tracking.
`workers.py` polls Conductor and dispatches each task to the matching Python function.

---

## CLI Reference

| Command | Description |
|---|---|
| `python pipeline.py --all` | Trigger workflows for all input files |
| `python pipeline.py --file F` | Trigger workflow for one file |
| `python pipeline.py --dry-run` | Skip FFmpeg cuts |
| `python pipeline.py --status` | Show workflow statuses |
| `python agent.py --watch` | Auto-process new files |
| `python agent.py --process-all` | Trigger all now, exit |
| `python agent.py --status` | Show statuses |
| `python workers.py` | Run Conductor worker host |
| `python dashboard.py` | Start web dashboard |
| `python conductor_setup.py` | Register tasks/workflow (run once) |

---

## Individual stages (bypass Conductor)

```bash
python transcribe.py --all
python summarize.py --all
python identify_clips.py --all
python cut_clips.py --all --dry-run
python cut_clips.py --all
```

---

## Cost estimate

| Item | Cost |
|---|---|
| Whisper | Free (local) |
| FFmpeg | Free (local) |
| Claude API (~8hrs footage) | ~$3–8 total |
| Conductor | Free (self-hosted) |
