# Cutroom — Claude Setup Guide

This file tells Claude how to set up this project from scratch on a new machine. When a user gives you this codebase, follow every step below in order. Do not skip steps. Do not ask the user to do things you can do yourself.

---

## What this project is

Cutroom is a local video processing pipeline. It:
1. Takes a conference/lecture video file
2. Transcribes it with Whisper (runs 100% locally — no cloud)
3. Sends the transcript text to the Anthropic API (Claude) to identify key moments and generate a summary
4. Cuts those moments into short clips using FFmpeg
5. Shows everything in a web dashboard at `http://localhost:5001`

**Privacy model:** Video never leaves the machine. Only text (transcript) touches the Anthropic API.

---

## Prerequisites you must verify first

Before doing anything else, run these checks:

```bash
python3 --version
```
Must be **3.9 or higher**. If not, tell the user to install Python 3.9+ from python.org and stop here.

```bash
pip3 --version
```
Must return a version. If missing, tell the user to install pip and stop here.

Check the OS:
```bash
uname -s
```
Returns `Darwin` (macOS) or `Linux`. The FFmpeg download step differs by OS — note which one you're on.

---

## Step 1 — Install FFmpeg

FFmpeg is the video-cutting engine. It must be at `~/bin/ffmpeg` exactly (the code is hardcoded to look there first).

**Check if it's already there:**
```bash
ls ~/bin/ffmpeg
```
If that file exists and is executable, skip to Step 2.

**If not, install it:**

```bash
mkdir -p ~/bin
```

**On macOS (Apple Silicon — M1/M2/M3/M4/M5 and any future Apple chip):**
```bash
curl -L "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip" -o /tmp/ffmpeg.zip
unzip -o /tmp/ffmpeg.zip -d ~/bin/
chmod +x ~/bin/ffmpeg
```

**On macOS (Intel x86_64):**
```bash
curl -L "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip" -o /tmp/ffmpeg.zip
unzip -o /tmp/ffmpeg.zip -d ~/bin/
chmod +x ~/bin/ffmpeg
```

**On Linux (x86_64):**
```bash
curl -L "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz" -o /tmp/ffmpeg.tar.xz
tar -xf /tmp/ffmpeg.tar.xz -C /tmp/
cp /tmp/ffmpeg-*-amd64-static/ffmpeg ~/bin/ffmpeg
chmod +x ~/bin/ffmpeg
```

**Verify it works:**
```bash
~/bin/ffmpeg -version
```
Must print version info starting with `ffmpeg version`. If it errors, the download failed — try again or tell the user to download FFmpeg manually from ffmpeg.org and place the binary at `~/bin/ffmpeg`.

---

## Step 2 — Install Python dependencies

Navigate to the app directory:
```bash
cd /path/to/conference-processor
```
(Use the actual path where the user's codebase lives — look for the folder containing `dashboard.py` and `config.json`.)

Install all dependencies:
```bash
pip3 install -r requirements.txt
```

This installs: Flask, Gunicorn, Whisper, Anthropic SDK, Rich, Click, Requests, Markupsafe, Werkzeug.

**Whisper also needs ffmpeg accessible on PATH. Add ~/bin to PATH for this shell:**
```bash
export PATH="$HOME/bin:$PATH"
```

**Verify Whisper installed correctly:**
```bash
python3 -c "import whisper; print('Whisper OK')"
```
Must print `Whisper OK`. If it fails with a torch error, run:
```bash
pip3 install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
pip3 install openai-whisper
```

**Verify Anthropic SDK:**
```bash
python3 -c "import anthropic; print('Anthropic OK')"
```
Must print `Anthropic OK`.

---

## Step 3 — Create required directories

The app expects these folders to exist inside the `conference-processor` directory:
```bash
cd /path/to/conference-processor
mkdir -p input transcripts summaries clips reports logs
```

---

## Step 4 — Set the Anthropic API key

Open `config.json` in the `conference-processor` folder. It looks like this:
```json
{
  "anthropic_api_key": "",
  ...
}
```

Ask the user: **"What is your Anthropic API key?"**

Their key starts with `sk-ant-`. Once you have it, set it in config.json:
```bash
# Replace YOUR_KEY_HERE with the actual key
python3 -c "
import json
with open('config.json') as f:
    cfg = json.load(f)
cfg['anthropic_api_key'] = 'YOUR_KEY_HERE'
with open('config.json', 'w') as f:
    json.dump(cfg, f, indent=2)
print('API key set.')
"
```

**Never print the API key back to the user or log it anywhere.**

If the user doesn't have an Anthropic API key, tell them to get one at console.anthropic.com — it's pay-per-use, very cheap (~$0.01–0.05 per video processed).

---

## Step 5 — Verify the config is correct

Run this to check everything looks right:
```bash
python3 -c "
import json
with open('config.json') as f:
    cfg = json.load(f)
key = cfg.get('anthropic_api_key', '')
print('API key set:', bool(key and key.startswith('sk-ant-')))
print('Whisper model:', cfg.get('whisper_model', 'base'))
print('Max clips per session:', cfg.get('max_clips_per_session', 5))
print('Paths:', list(cfg.get('paths', {}).values()))
"
```

Expected output:
```
API key set: True
Whisper model: base
Max clips per session: 5
Paths: ['input', 'transcripts', 'summaries', 'clips', 'reports', 'logs']
```

If `API key set: False`, go back to Step 4.

---

## Step 6 — Start the dashboard

```bash
cd /path/to/conference-processor
export PATH="$HOME/bin:$PATH"
python3 dashboard.py
```

You should see:
```
CUTROOM → http://localhost:5001
```

**Open http://localhost:5001 in the browser.** The dashboard should load with the Cutroom dark-theme UI.

If you see a port conflict error (`Address already in use`), find and kill the existing process:
```bash
lsof -ti:5001 | xargs kill -9
python3 dashboard.py
```

---

## Step 7 — Test with a video

To verify the full pipeline works:

1. Copy any `.mp4` or `.mov` file into the `input/` folder:
   ```bash
   cp /path/to/any-video.mp4 /path/to/conference-processor/input/
   ```

2. In the dashboard, click **Files** in the sidebar — you should see the video listed.

3. Click **▶ Run** next to the video.

4. The pipeline will run through 5 stages (this takes a few minutes — Whisper transcription is the slow part):
   - Transcribing (Whisper, local, no internet)
   - Summarising (Anthropic API)
   - Identifying clips (Anthropic API)
   - Cutting clips (FFmpeg, local)
   - Generating report (local)

5. When done, click **Clips** in the sidebar — you should see the identified clip moments with video previews.

---

## Troubleshooting

### "No module named 'whisper'"
```bash
pip3 install openai-whisper
```

### "ffmpeg not found" or transcription fails immediately
```bash
ls ~/bin/ffmpeg          # must exist
~/bin/ffmpeg -version    # must print version info
export PATH="$HOME/bin:$PATH"  # add to PATH
```
To make this permanent, add `export PATH="$HOME/bin:$PATH"` to `~/.zshrc` (macOS) or `~/.bashrc` (Linux).

### "anthropic.AuthenticationError"
The API key in config.json is wrong or missing. Redo Step 4.

### Dashboard loads but pipeline never finishes / hangs on transcribing
Whisper is running — it just takes time. On a 1-hour video with the `base` model, expect 5–15 minutes on CPU. Check the log:
```bash
tail -f /path/to/conference-processor/logs/transcription.log
```

### Want faster transcription?
Change `whisper_model` in config.json from `"base"` to `"tiny"` (faster, less accurate) or `"small"` (slower, more accurate). The `base` model is a good default.

### Port 5001 already in use
```bash
lsof -ti:5001 | xargs kill -9
```

### "ModuleNotFoundError: No module named 'torch'"
Whisper requires PyTorch. Install it:
```bash
pip3 install torch --index-url https://download.pytorch.org/whl/cpu
```
Then retry `pip3 install openai-whisper`.

---

## File layout reference

```
conference-processor/
  dashboard.py        ← Flask web UI (run this to start the app)
  pipeline.py         ← Orchestrates all 5 stages
  transcribe.py       ← Stage 1: Whisper transcription
  summarize.py        ← Stage 2: Claude summary
  identify_clips.py   ← Stage 3: Claude clip identification
  cut_clips.py        ← Stage 4: FFmpeg clip cutting
  report.py           ← Stage 5: Report generation
  config.json         ← All configuration (edit API key here)
  requirements.txt    ← Python dependencies

  input/              ← Drop your video files here
  transcripts/        ← Whisper output (auto-created)
  summaries/          ← Claude summaries (auto-created)
  clips/              ← Cut video clips (auto-created)
  reports/            ← Session reports (auto-created)
  logs/               ← Log files (auto-created)
```

---

## Quick-start checklist (for Claude to tick off)

- [ ] Python 3.9+ confirmed
- [ ] `~/bin/ffmpeg` exists and runs
- [ ] `pip3 install -r requirements.txt` succeeded
- [ ] `import whisper` works
- [ ] `import anthropic` works
- [ ] `input/`, `transcripts/`, `summaries/`, `clips/`, `reports/`, `logs/` directories exist
- [ ] `anthropic_api_key` set in config.json (starts with `sk-ant-`)
- [ ] `python3 dashboard.py` starts without errors
- [ ] http://localhost:5001 loads in browser

All boxes checked = setup complete.
