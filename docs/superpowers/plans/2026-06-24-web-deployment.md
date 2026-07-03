# Web Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy the Cutroom conference video processor as a public web app at ~$5–10/month with zero cloud ML costs.

**Architecture:** Replace Conductor OSS (Java, complex) with a lightweight in-process job queue so the Flask app can run on a single VPS. The pipeline already has a `--local` mode in `pipeline.py` that calls all stages directly — the web layer just needs to dispatch into it asynchronously and show live progress. Video files live on the server's disk; users download their clips directly.

**Tech Stack:** Python 3.9, Flask + Gunicorn, Nginx, Whisper (local), FFmpeg, Anthropic API, systemd, Let's Encrypt (Certbot). Recommended host: Hetzner CX22 (2 vCPU, 4 GB RAM, 40 GB SSD, ~€4/mo) — enough for `whisper base` model with one video in queue at a time.

---

## Cost Breakdown

| Item | Monthly |
|---|---|
| Hetzner CX22 VPS | ~$5 |
| Anthropic API (Claude) | ~$0.01–0.05/video |
| Domain (optional) | $1/mo |
| SSL (Let's Encrypt) | Free |
| **Total** | **~$5–7/mo** |

Whisper runs on-device (CPU). FFmpeg runs on-device. Only the summarization + clip-ID calls hit the Anthropic API (~500–2000 tokens per video = fractions of a cent).

---

## What changes vs. what stays

| Component | Change |
|---|---|
| `pipeline.py` | Already has `_run_local()` — **no change needed** |
| `transcribe.py`, `summarize.py`, `identify_clips.py`, `cut_clips.py`, `report.py` | **No change needed** |
| `dashboard.py` | Replace Conductor trigger routes with async job queue, add progress SSE endpoint, add simple password auth, add cleanup cron |
| `config.json` | Add `max_upload_mb`, `job_ttl_hours`, `auth_password` fields |
| New: `deploy/` folder | nginx config, systemd service, deploy script |

---

## File Structure

```
conference-processor/
  dashboard.py          ← modify: replace Conductor triggers, add queue, auth, SSE
  config.json           ← modify: add deployment fields
  requirements.txt      ← modify: add gunicorn, remove conductor-python

deploy/
  nginx.conf            ← create: reverse proxy config
  cutroom.service       ← create: systemd unit
  setup.sh              ← create: one-shot server setup script
  deploy.sh             ← create: rsync + restart script (run from your Mac)
```

---

## Task 1: Add job queue and local pipeline trigger to dashboard.py

The two Conductor routes (`/trigger/<session>` and `/trigger-upload/<session>`) currently POST to the Conductor Java server. Replace them with an in-process job queue that runs `pipeline._run_local()` in a background thread. Reuse the same `_export_jobs` pattern already in `dashboard.py`.

**Files:**
- Modify: `conference-processor/dashboard.py`

- [ ] **Step 1: Add job queue dict and imports near the top of dashboard.py (after the existing `_export_jobs` dict)**

Find the line `_export_jobs: dict = {}` and add below it:

```python
_pipeline_jobs: dict = {}  # session -> {status, stage, error}
_pipeline_lock = threading.Lock()
```

Also ensure `import threading` is already at the top (it is).

- [ ] **Step 2: Add `_run_pipeline_job` background function**

Add this function before the Flask routes (good place: right after `_run_export`):

```python
def _run_pipeline_job(session: str, video_path: str):
    """Run all pipeline stages for one video in a background thread."""
    import sys, os
    sys.path.insert(0, str(Path(__file__).parent))
    os.chdir(Path(__file__).parent)

    try:
        from transcribe import transcribe_file
        from summarize import summarize_file
        from identify_clips import identify_clips_for_file
        from cut_clips import cut_clips_for_file
        from report import generate_report

        def _stage(name):
            with _pipeline_lock:
                _pipeline_jobs[session] = {"status": "running", "stage": name, "error": None}

        _stage("transcribing")
        t = transcribe_file(video_path)

        _stage("summarising")
        s = summarize_file(session, t["transcript_txt"])

        _stage("identifying clips")
        c = identify_clips_for_file(session, t["transcript_txt"], s["summary_json"])

        _stage("cutting clips")
        cut_clips_for_file(session, video_path, c["clips_json"])

        _stage("generating report")
        generate_report(session)
        generate_report()

        with _pipeline_lock:
            _pipeline_jobs[session] = {"status": "done", "stage": "complete", "error": None}

    except Exception as e:
        import traceback
        with _pipeline_lock:
            _pipeline_jobs[session] = {"status": "error", "stage": "failed", "error": traceback.format_exc()[-800:]}
```

- [ ] **Step 3: Replace `/trigger/<session>` route**

Find and replace the entire `@app.route("/trigger/<session>")` function:

```python
@app.route("/trigger/<session>")
def trigger(session):
    video = next(INPUT_DIR.glob(f"{session}.*"), None)
    if not video:
        return render(f'<p style="color:#8f897e">No video found for {session}</p>', "files", "Files")

    with _pipeline_lock:
        existing = _pipeline_jobs.get(session, {})
    if existing.get("status") == "running":
        content = f"""
<div style="margin-bottom:24px"><div class="eyebrow">Pipeline</div><h1 class="page-title">Already running</h1></div>
<div class="panel" style="padding:24px;max-width:560px">
  <div style="font:600 15px/1.2 'Hanken Grotesk';color:#e3a857;margin-bottom:8px">⏳ {session}</div>
  <div style="font:500 11px/1.5 'JetBrains Mono';color:#6b655c;margin-bottom:20px">Stage: {existing.get('stage', '…')}</div>
  <a href="/" class="action-btn-export">← Back to Overview</a>
</div>"""
        return render(content, "overview", "Overview")

    t = threading.Thread(target=_run_pipeline_job, args=(session, str(video.resolve())), daemon=True)
    t.start()
    content = f"""
<div style="margin-bottom:24px"><div class="eyebrow">Pipeline</div><h1 class="page-title">Pipeline started</h1></div>
<div class="panel" style="padding:24px;max-width:560px">
  <div style="font:600 15px/1.2 'Hanken Grotesk';color:#7fcf99;margin-bottom:8px">✓ {session}</div>
  <div style="font:500 11px/1.5 'JetBrains Mono';color:#6b655c;margin-bottom:20px">Running locally — no Conductor needed</div>
  <a href="/" class="action-btn-export">← Watch on Overview</a>
</div>"""
    return render(content, "overview", "Overview")
```

- [ ] **Step 4: Replace `/trigger-upload/<session>` route**

Find and replace the entire `@app.route("/trigger-upload/<session>")` function:

```python
@app.route("/trigger-upload/<session>")
def trigger_upload(session):
    video = next(INPUT_DIR.glob(f"{session}.*"), None)
    if not video:
        return jsonify({"error": "not found"}), 404

    with _pipeline_lock:
        existing = _pipeline_jobs.get(session, {})
    if existing.get("status") == "running":
        return jsonify({"status": "already_running", "stage": existing.get("stage")}), 200

    t = threading.Thread(target=_run_pipeline_job, args=(session, str(video.resolve())), daemon=True)
    t.start()
    return jsonify({"status": "started"}), 200
```

- [ ] **Step 5: Add `/api/pipeline-status/<session>` polling endpoint**

Add this new route (place it near the other `/api/` routes):

```python
@app.route("/api/pipeline-status/<session>")
def api_pipeline_status(session):
    with _pipeline_lock:
        job = _pipeline_jobs.get(session, {"status": "idle", "stage": None, "error": None})
    return jsonify(job)
```

- [ ] **Step 6: Verify no import of `requests` is needed for Conductor calls**

Check that `CONDUCTOR_BASE` and `_conductor_workflows` are still used elsewhere (the home page overview shows workflow history). Leave them in place — they degrade gracefully when Conductor is unreachable. The `requests` import stays.

- [ ] **Step 7: Smoke-test locally**

```bash
cd /Users/yashwanth/VideoClipping/conference-processor
python3 dashboard.py
```

Upload a short test video, click Run, then poll:
```
curl http://localhost:5001/api/pipeline-status/<session>
```
Expected: `{"status": "running", "stage": "transcribing", "error": null}`

---

## Task 2: Add simple password auth

Public web — anyone who finds the URL can upload videos and use your Anthropic API key. Add HTTP Basic Auth with a single password configured in `config.json`.

**Files:**
- Modify: `conference-processor/dashboard.py`
- Modify: `conference-processor/config.json`

- [ ] **Step 1: Add auth password to config.json**

```json
{
  "auth_password": "change-me-before-deploy",
  "max_upload_mb": 1024,
  "job_ttl_hours": 24,
  ...existing fields...
}
```

- [ ] **Step 2: Add auth check function to dashboard.py**

Add near the top (after config load):

```python
_AUTH_PASSWORD = _cfg.get("auth_password", "")

def _check_auth(req) -> bool:
    if not _AUTH_PASSWORD:
        return True
    auth = req.authorization
    return bool(auth and auth.password == _AUTH_PASSWORD)

def _auth_required():
    return Response(
        "Authentication required",
        401,
        {"WWW-Authenticate": 'Basic realm="Cutroom"'},
    )
```

- [ ] **Step 3: Add auth to all page routes**

Add `if not _check_auth(request): return _auth_required()` as the FIRST line of each of these route functions:
- `index()`
- `files_page()`
- `summaries()`
- `clips()`
- `report_page()`
- `downloads()`
- `trigger()`
- `trigger_upload()`
- `upload()`
- `api_export()`
- `api_pipeline_status()`

The video-serving and download routes should also be protected:
- `serve_video()`
- `download_clip()`

- [ ] **Step 4: Test auth locally**

```bash
curl -u :change-me-before-deploy http://localhost:5001/
# should return 200 with HTML

curl http://localhost:5001/
# should return 401
```

---

## Task 3: Add file size limit and old-file cleanup

Without this, users can fill the disk. Add upload size enforcement and a cleanup job that deletes sessions older than `job_ttl_hours`.

**Files:**
- Modify: `conference-processor/dashboard.py`

- [ ] **Step 1: Enforce upload size in the `/upload` route**

Add at the top of the `upload()` function (after the auth check):

```python
max_mb = _cfg.get("max_upload_mb", 1024)
f.seek(0, 2)
size_mb = f.tell() / 1_048_576
f.seek(0)
if size_mb > max_mb:
    return jsonify({"error": f"File too large — max {max_mb} MB"}), 413
```

- [ ] **Step 2: Add cleanup function**

Add after `_run_pipeline_job`:

```python
def _cleanup_old_sessions():
    """Delete sessions (all associated files) older than job_ttl_hours."""
    import time
    ttl = _cfg.get("job_ttl_hours", 24) * 3600
    now = time.time()
    dirs = [INPUT_DIR, TRANSCRIPTS_DIR, SUMMARIES_DIR, CLIPS_DIR, REPORTS_DIR]
    seen = set()
    for d in dirs:
        for f in d.iterdir():
            if f.is_file() and (now - f.stat().st_mtime) > ttl:
                session = f.stem.split("_")[0]
                if session not in seen:
                    seen.add(session)
                    for dd in dirs:
                        for ff in dd.glob(f"{session}*"):
                            try:
                                ff.unlink()
                            except Exception:
                                pass
```

- [ ] **Step 3: Run cleanup on startup and schedule it every hour**

Add at the bottom of `dashboard.py`, before `app.run(...)`:

```python
def _schedule_cleanup():
    import time
    while True:
        time.sleep(3600)
        try:
            _cleanup_old_sessions()
        except Exception:
            pass

_cleanup_old_sessions()
threading.Thread(target=_schedule_cleanup, daemon=True).start()
```

---

## Task 4: Update requirements.txt and remove Conductor dependency

- [ ] **Step 1: Replace requirements.txt**

```
openai-whisper>=20231117
anthropic>=0.25.0
flask>=3.0.0
gunicorn>=21.2.0
rich>=13.7.0
click>=8.1.7
requests>=2.31.0
markupsafe>=2.1.0
```

Remove `conductor-python`, `watchdog`, `ffmpeg-python` (not actually imported), `python-dotenv`.

- [ ] **Step 2: Verify locally**

```bash
cd /Users/yashwanth/VideoClipping/conference-processor
pip install -r requirements.txt
python3 dashboard.py
```

Expected: starts on port 5001 without errors.

---

## Task 5: Create Nginx config

Nginx sits in front of Gunicorn. It handles SSL termination, serves large file uploads efficiently, and applies a client-side upload size limit.

**Files:**
- Create: `deploy/nginx.conf`

- [ ] **Step 1: Write nginx.conf**

```nginx
server {
    listen 80;
    server_name _;
    client_max_body_size 2G;

    location / {
        proxy_pass http://127.0.0.1:5001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 3600;
        proxy_send_timeout 3600;
        proxy_request_buffering off;
    }

    location /video/ {
        proxy_pass http://127.0.0.1:5001;
        proxy_set_header Range $http_range;
        proxy_set_header If-Range $http_if_range;
        proxy_buffering off;
        proxy_read_timeout 3600;
    }
}
```

Note: Start with HTTP on port 80. After pointing your domain at the server, run `certbot --nginx` to upgrade to HTTPS automatically. Certbot will rewrite this file.

---

## Task 6: Create systemd service

Systemd ensures the app restarts after crashes or reboots.

**Files:**
- Create: `deploy/cutroom.service`

- [ ] **Step 1: Write the systemd unit**

```ini
[Unit]
Description=Cutroom Video Processor
After=network.target

[Service]
Type=simple
User=cutroom
WorkingDirectory=/opt/cutroom
ExecStart=/opt/cutroom/venv/bin/gunicorn \
    --workers 1 \
    --threads 4 \
    --timeout 3600 \
    --bind 127.0.0.1:5001 \
    dashboard:app
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

**Why `--workers 1 --threads 4`:** Whisper and FFmpeg are CPU-bound. Multiple workers would run them in parallel, competing for CPU and RAM. One worker with 4 threads lets the web requests stay responsive while one long-running pipeline job runs in a background thread.

---

## Task 7: Create server setup script

One script that provisions a fresh Ubuntu 22.04 VPS from zero to running.

**Files:**
- Create: `deploy/setup.sh`

- [ ] **Step 1: Write setup.sh**

```bash
#!/bin/bash
# Run as root on a fresh Ubuntu 22.04 VPS.
# Usage: bash setup.sh

set -e

echo "=== Updating packages ==="
apt-get update && apt-get upgrade -y

echo "=== Installing system deps ==="
apt-get install -y python3 python3-pip python3-venv ffmpeg nginx certbot python3-certbot-nginx git curl

echo "=== Creating app user ==="
useradd -r -s /bin/bash -d /opt/cutroom -m cutroom 2>/dev/null || true

echo "=== Setting up app directory ==="
mkdir -p /opt/cutroom
chown cutroom:cutroom /opt/cutroom

echo "=== Copying app files ==="
# (deploy.sh does this — run it from your Mac after setup.sh)

echo "=== Installing nginx config ==="
cp /opt/cutroom/deploy/nginx.conf /etc/nginx/sites-available/cutroom
ln -sf /etc/nginx/sites-available/cutroom /etc/nginx/sites-enabled/cutroom
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo "=== Installing systemd service ==="
cp /opt/cutroom/deploy/cutroom.service /etc/systemd/system/cutroom.service
systemctl daemon-reload
systemctl enable cutroom

echo ""
echo "=== Setup complete ==="
echo "Next steps:"
echo "  1. Run deploy.sh from your Mac to upload the app files"
echo "  2. On the server: cd /opt/cutroom && python3 -m venv venv && venv/bin/pip install -r requirements.txt"
echo "  3. Edit /opt/cutroom/config.json — set auth_password and anthropic_api_key"
echo "  4. systemctl start cutroom"
echo "  5. Visit http://<server-ip> to verify"
echo "  6. (Optional) certbot --nginx -d yourdomain.com for HTTPS"
```

- [ ] **Step 2: Make it executable**

```bash
chmod +x deploy/setup.sh
```

---

## Task 8: Create deploy script (run from your Mac)

Rsync the app files to the server and restart the service.

**Files:**
- Create: `deploy/deploy.sh`

- [ ] **Step 1: Write deploy.sh**

```bash
#!/bin/bash
# Run from your Mac to push the latest code to the server.
# Usage: SERVER=root@<your-server-ip> bash deploy/deploy.sh

set -e
SERVER=${SERVER:-"root@YOUR_SERVER_IP"}

echo "=== Syncing files to $SERVER ==="
rsync -avz --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='input/*' \
  --exclude='transcripts/*' \
  --exclude='summaries/*' \
  --exclude='clips/*' \
  --exclude='reports/*' \
  --exclude='logs/*' \
  --exclude='*.log' \
  /Users/yashwanth/VideoClipping/conference-processor/ \
  $SERVER:/opt/cutroom/

rsync -avz /Users/yashwanth/VideoClipping/deploy/ $SERVER:/opt/cutroom/deploy/

echo "=== Installing dependencies on server ==="
ssh $SERVER "cd /opt/cutroom && python3 -m venv venv && venv/bin/pip install -r requirements.txt -q"

echo "=== Creating data directories ==="
ssh $SERVER "mkdir -p /opt/cutroom/{input,transcripts,summaries,clips,reports,logs} && chown -R cutroom:cutroom /opt/cutroom"

echo "=== Restarting service ==="
ssh $SERVER "systemctl restart cutroom && systemctl status cutroom --no-pager"

echo ""
echo "=== Deploy complete ==="
echo "Visit: http://$SERVER"
```

- [ ] **Step 2: Make it executable**

```bash
chmod +x deploy/deploy.sh
```

---

## Task 9: Provision the server and go live

This task is done manually on a terminal — not automated.

- [ ] **Step 1: Create a Hetzner CX22 server**

  Go to [hetzner.com/cloud](https://www.hetzner.com/cloud), create account, click "Add Server":
  - Location: any (Falkenstein is cheapest)
  - Image: Ubuntu 22.04
  - Type: Shared CPU → CX22 (2 vCPU, 4 GB, 40 GB SSD, ~€4/mo)
  - SSH key: add your Mac's public key (`~/.ssh/id_rsa.pub`)
  - Name: `cutroom`

  Note the server's IP address.

- [ ] **Step 2: SSH in and run setup script**

```bash
ssh root@<SERVER_IP>
# (on server) copy setup.sh content and run it:
bash /path/to/setup.sh
```

Or from your Mac:
```bash
ssh root@<SERVER_IP> 'bash -s' < deploy/setup.sh
```

- [ ] **Step 3: Deploy app files from your Mac**

```bash
cd /Users/yashwanth/VideoClipping
SERVER=root@<SERVER_IP> bash deploy/deploy.sh
```

- [ ] **Step 4: Set the API key and password on the server**

```bash
ssh root@<SERVER_IP>
nano /opt/cutroom/config.json
# Set: "anthropic_api_key": "sk-ant-..."
#      "auth_password": "your-strong-password"
systemctl restart cutroom
```

- [ ] **Step 5: Verify the app is running**

```bash
curl http://<SERVER_IP>/api/status
# Should return JSON, not a connection error
```

Open `http://<SERVER_IP>` in a browser — enter password — you should see the Cutroom dashboard.

- [ ] **Step 6 (optional): Add HTTPS with a domain**

If you have a domain, point an A record at the server IP, then:
```bash
ssh root@<SERVER_IP>
certbot --nginx -d yourdomain.com
```
Certbot rewrites the nginx config to redirect HTTP→HTTPS and sets up auto-renewal.

---

## Self-Review

**Spec coverage:**
- ✅ Minimal cost (~$5/mo VPS, no paid ML services)
- ✅ Conductor removed from hot path (graceful fallback kept for UI status display)
- ✅ Password auth so strangers can't burn your API key
- ✅ File size limit enforced at upload
- ✅ Old file cleanup so disk doesn't fill
- ✅ Nginx handles large uploads and video streaming
- ✅ systemd auto-restarts on crash/reboot
- ✅ One-command deploy from Mac
- ✅ HTTPS path documented

**Gaps / known limitations:**
- One video processes at a time (single worker). If two users upload simultaneously, the second waits in the OS thread scheduler. This is intentional — a VPS with 2 vCPU can't run two Whisper jobs efficiently anyway.
- No progress bar in the UI for the pipeline stages (only the export jobs have live polling). The `api/pipeline-status/<session>` endpoint is wired up — adding a live UI is a nice follow-up but not blocking for launch.
- The `_conductor_workflows()` call on the Overview page will fail silently (returns `[]`) when Conductor isn't running, which is fine — the rest of the page works.
