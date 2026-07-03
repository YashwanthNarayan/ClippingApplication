"""Browser dashboard — CUTROOM design. Flask on localhost:5001."""

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

import requests
from flask import Flask, jsonify, render_template_string, request, send_file, Response
from markupsafe import Markup
from werkzeug.utils import secure_filename

with open("config.json") as f:
    _cfg = json.load(f)

CONDUCTOR_BASE   = _cfg.get("conductor", {}).get("server_url", "http://localhost:8000/api")
WORKFLOW         = "conference_video_pipeline"
INPUT_DIR        = Path(_cfg["paths"]["input"])
TRANSCRIPTS_DIR  = Path(_cfg["paths"]["transcripts"])
SUMMARIES_DIR    = Path(_cfg["paths"]["summaries"])
CLIPS_DIR        = Path(_cfg["paths"]["clips"])
REPORTS_DIR      = Path(_cfg["paths"]["reports"])
APPROVALS_FILE   = Path("clip_approvals.json")

_AUTH_PASSWORD = _cfg.get("auth_password", "")
_MAX_UPLOAD_MB = _cfg.get("max_upload_mb", 1024)
_JOB_TTL_HOURS = _cfg.get("job_ttl_hours", 24)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = _MAX_UPLOAD_MB * 1024 * 1024


# ── auth ──────────────────────────────────────────────────────────────────────

def _check_auth():
    if not _AUTH_PASSWORD:
        return True
    auth = request.authorization
    return bool(auth and auth.password == _AUTH_PASSWORD)

def _auth_required():
    return Response(
        "Authentication required",
        401,
        {"WWW-Authenticate": 'Basic realm="Cutroom"'},
    )

# ── helpers ───────────────────────────────────────────────────────────────────

def _conductor_workflows(size=50):
    try:
        r = requests.get(
            f"{CONDUCTOR_BASE}/workflow/search",
            params={"query": f"workflowType={WORKFLOW}", "size": size, "sort": "startTime:DESC"},
            timeout=5,
        )
        return r.json().get("results", [])
    except Exception:
        return []

def _wf_session(wf):
    inp = wf.get("input", {})
    return inp.get("session_name", "?") if isinstance(inp, dict) else "?"

def _stage_index(tasks):
    return sum(1 for t in tasks if t.get("status") == "COMPLETED")

def _active_stage_name(tasks):
    """Return name of the task currently IN_PROGRESS, or None."""
    for t in tasks:
        if t.get("status") == "IN_PROGRESS":
            return t.get("taskDefName","")
    return None

def _load_approvals():
    if APPROVALS_FILE.exists():
        try:
            return json.loads(APPROVALS_FILE.read_text())
        except Exception:
            pass
    return {}

def _save_approvals(data):
    APPROVALS_FILE.write_text(json.dumps(data, indent=2))

STAGE_NAMES  = ["transcribe_video","summarize_transcript","identify_clips","cut_video_clips","generate_report"]
STAGE_SHORT  = ["T","S","I","C","R"]
STAGE_LABELS = ["Transcribe","Summarize","Identify","Cut","Report"]

# ── shared HTML shell ─────────────────────────────────────────────────────────

SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · CUTROOM</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600;700&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0}
::-webkit-scrollbar{width:8px;height:8px}
::-webkit-scrollbar-thumb{background:#2a2620;border-radius:6px;border:2px solid #0c0b0a}
::-webkit-scrollbar-track{background:transparent}
html,body{background:#0c0b0a;color:#f2ede3;font-family:'Hanken Grotesk',sans-serif;font-size:14px;height:100%}
button{font-family:inherit;cursor:pointer}
a{text-decoration:none}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes fadein{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}

.app{display:flex;width:100vw;height:100vh;overflow:hidden;background:#0c0b0a;position:relative}
.grain{position:fixed;inset:0;z-index:60;pointer-events:none;mix-blend-mode:overlay;opacity:.06;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}

/* sidebar */
.sidebar{width:240px;flex:0 0 240px;height:100vh;border-right:1px solid #211e18;background:#100e0c;display:flex;flex-direction:column;position:relative}
.sidebar-stripe{position:absolute;top:0;right:0;width:5px;height:100%;
  background:repeating-linear-gradient(180deg,transparent 0 11px,rgba(227,168,87,.18) 11px 17px,transparent 17px 28px);opacity:.45}
.sidebar-logo{padding:22px 20px 18px;display:flex;align-items:center;gap:11px;border-bottom:1px solid #1b1813}
.logo-icon{width:32px;height:32px;border-radius:9px;background:rgba(227,168,87,.15);border:1px solid rgba(227,168,87,.32);display:flex;align-items:center;justify-content:center;flex:0 0 32px}
.logo-name{font:700 16px/1 'Hanken Grotesk';letter-spacing:.6px;color:#f4f0e8}
.logo-sub{font:500 9px/1 'JetBrains Mono';letter-spacing:1.6px;color:#6b655c;margin-top:4px;text-transform:uppercase}
.nav{padding:14px 12px;display:flex;flex-direction:column;gap:3px;flex:1}
.nav-section{font:600 9px/1 'JetBrains Mono';letter-spacing:1.6px;color:#544f47;text-transform:uppercase;padding:6px 11px 11px}
.nav-item{display:flex;align-items:center;gap:11px;width:100%;padding:9px 11px;border-radius:9px;
  border:1px solid transparent;background:transparent;color:#8f897e;
  font:500 13px/1 'Hanken Grotesk';text-align:left;letter-spacing:.2px;text-decoration:none;
  transition:background .15s,color .15s}
.nav-item:hover{background:rgba(255,245,230,.035);color:#cfc8bb}
.nav-item.active{border-color:rgba(227,168,87,.24);background:rgba(227,168,87,.11);color:#f4f0e8;font-weight:600}
.nav-badge{font:600 10px/1 'JetBrains Mono';padding:2px 6px;border-radius:5px}
.nav-badge-blue{background:rgba(111,168,214,.16);color:#9cc4e6}
.nav-badge-amber{background:rgba(227,168,87,.16);color:#e3a857}
.sidebar-status{padding:14px;border-top:1px solid #1b1813}
.status-card{background:#15130f;border:1px solid #211e18;border-radius:11px;padding:13px 14px}
.status-dot{width:7px;height:7px;border-radius:50%;background:#6fc28a;animation:pulse 1.7s infinite;flex:0 0 7px}
.status-label{font:600 12px/1 'Hanken Grotesk';color:#e7e1d6}
.status-meta{font:500 10.5px/1.7 'JetBrains Mono';color:#7c766c;margin-top:8px;white-space:pre-line}

/* main */
.main{flex:1;height:100vh;overflow-y:auto;position:relative}
.topbar{position:sticky;top:0;z-index:30;backdrop-filter:blur(14px);background:rgba(12,11,10,.82);
  border-bottom:1px solid #1b1813;padding:0 40px;height:60px;
  display:flex;align-items:center;justify-content:space-between}
.topbar-crumb{font:500 11px/1 'JetBrains Mono';color:#6b655c;letter-spacing:.5px}
.topbar-sep{color:#3a352e}
.topbar-page{font:600 13px/1 'Hanken Grotesk';color:#cfc8bb}
.topbar-pill{display:flex;align-items:center;gap:7px;padding:7px 12px;border:1px solid #211e18;border-radius:8px;background:#15130f}
.topbar-pill-dot{width:6px;height:6px;border-radius:50%;background:#6fc28a}
.topbar-pill-text{font:500 11px/1 'JetBrains Mono';color:#9a9388}
.avatar{width:32px;height:32px;border-radius:50%;background:linear-gradient(135deg,#2a2620,#181510);border:1px solid #2f2a22;display:flex;align-items:center;justify-content:center;font:600 12px/1 'Hanken Grotesk';color:#cfc8bb}
.content{padding:34px 40px 90px;max-width:1180px;margin:0 auto;animation:fadein .25s ease}

/* typography */
.eyebrow{font:500 11px/1 'JetBrains Mono';letter-spacing:2px;color:#e3a857;text-transform:uppercase;margin-bottom:13px}
.page-title{font:400 40px/1 'Instrument Serif';color:#f4f0e8;letter-spacing:.3px}
.page-sub{font:400 14px/1.5 'Hanken Grotesk';color:#8f897e;margin-top:11px}
.section-label{font:600 10px/1 'JetBrains Mono';letter-spacing:1.5px;color:#6b655c;text-transform:uppercase;margin-bottom:14px}

/* panels */
.panel{background:#15130f;border:1px solid #211e18;border-radius:14px}
.panel-lg{background:#15130f;border:1px solid #211e18;border-radius:16px}

/* stat cards */
.stats-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:26px}
.stat-card{background:#15130f;border:1px solid #211e18;border-radius:14px;padding:20px}
.stat-val{font:400 38px/1 'Instrument Serif';color:#f4f0e8}
.stat-lbl{font:600 10px/1 'JetBrains Mono';letter-spacing:1px;color:#7c766c;text-transform:uppercase;margin-top:11px}

/* table rows */
.table-row{display:flex;align-items:center;gap:16px;padding:15px 20px;border-bottom:1px solid #1b1813}
.table-row:last-child{border-bottom:none}
.thumb{width:48px;height:31px;border-radius:5px;flex:0 0 48px;background:repeating-linear-gradient(125deg,#221e18 0 5px,#191510 5px 10px);position:relative;border:1px solid #2a2620}
.thumb-play{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}

/* badges */
.badge{font:600 11px/1 'Hanken Grotesk';padding:6px 11px;border-radius:7px}
.badge-green{background:rgba(111,200,138,.13);color:#7fcf99}
.badge-blue{background:rgba(111,168,214,.14);color:#9cc4e6}
.badge-amber{background:rgba(227,168,87,.14);color:#e3a857}
.badge-gray{background:#1c1915;color:#8f897e}
.badge-red{background:rgba(224,122,106,.14);color:#ee9d8f}
.badge-sm{font:600 10px/1 'JetBrains Mono';padding:4px 9px;border-radius:6px;text-transform:uppercase;letter-spacing:.5px}

/* progress bar */
.prog-track{height:4px;border-radius:2px;background:#211e18;overflow:hidden}
.prog-fill{height:100%;border-radius:2px;transition:width .4s}

/* stage chips */
.chip{padding:5px 9px;border-radius:6px;font:600 10px/1 'JetBrains Mono'}
.chip-done{background:rgba(111,200,138,.13);color:#7fcf99}
.chip-active{background:rgba(227,168,87,.18);color:#e3a857;animation:pulse 1.4s infinite}
.chip-pending{background:#1a1712;color:#5f5950}

/* upload zone */
.drop-zone{border:1.5px dashed #34302a;border-radius:16px;padding:42px 32px;text-align:center;background:#120f0d;position:relative;overflow:hidden;margin-bottom:30px;transition:border-color .2s,background .2s;cursor:pointer}
.drop-zone:hover,.drop-zone.over{border-color:rgba(227,168,87,.55);background:#15110d}
.drop-zone input[type=file]{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop-stripe{position:absolute;left:0;right:0;height:8px;background:repeating-linear-gradient(90deg,transparent 0 14px,#211e18 14px 22px)}
.drop-icon{width:54px;height:54px;margin:0 auto 16px;border-radius:14px;background:rgba(227,168,87,.12);border:1px solid rgba(227,168,87,.28);display:flex;align-items:center;justify-content:center}
.browse-btn{margin-top:20px;font:600 13px/1 'Hanken Grotesk';padding:10px 20px;border-radius:9px;border:none;background:#e3a857;color:#1a1206}
.browse-btn:hover{opacity:.9}
.up-bar{display:none;margin-top:16px;height:6px;border-radius:3px;background:#2a2620;overflow:hidden}
.up-fill{height:100%;background:#e3a857;width:0%;border-radius:3px;transition:width .3s}
.up-status{margin-top:10px;font:500 12px/1 'JetBrains Mono';color:#7c766c}

/* summaries */
.sum-card{background:#15130f;border:1px solid #211e18;border-radius:16px;overflow:hidden;margin-bottom:16px}
.sum-header{padding:22px 24px;cursor:pointer;display:flex;align-items:flex-start;justify-content:space-between;gap:20px}
.sum-header:hover{background:rgba(255,245,230,.015)}
.sum-body{border-top:1px solid #1b1813;padding:26px 24px;display:grid;grid-template-columns:1fr 1fr;gap:30px}
.sum-arrow{font:300 22px/1 'Hanken Grotesk';color:#7c766c;transition:transform .2s;flex:0 0 auto}
.bullet-dot-amber{width:5px;height:5px;border-radius:50%;background:#e3a857;margin-top:7px;flex:0 0 5px}
.bullet-dot-blue{width:5px;height:5px;border-radius:50%;background:#6fa8d6;margin-top:7px;flex:0 0 5px}
.quote-block{border-left:2px solid rgba(227,168,87,.55);padding:8px 0 8px 16px}
.quote-text{font:400 15px/1.45 'Instrument Serif';font-style:italic;color:#e7e1d6}
.quote-tc{font:500 10.5px/1 'JetBrains Mono';color:#6b655c;margin-top:7px}

/* clips page */
.clips-grid{display:grid;grid-template-columns:340px 1fr;gap:22px;align-items:start}
.clip-row-btn{display:block;width:100%;text-align:left;padding:13px 14px;border-radius:11px;border:1px solid #211e18;background:#15130f;cursor:pointer;margin-bottom:9px;transition:border-color .15s}
.clip-row-btn:hover{border-color:#3a352e}
.clip-row-btn.sel{border-color:rgba(227,168,87,.42);background:rgba(227,168,87,.08)}
.clip-num{font:400 24px/1 'Instrument Serif';width:28px;text-align:center;flex:0 0 28px;color:#5f5950}
.clip-num.sel{color:#e3a857}

/* preview box */
.preview-box{border:1px solid #2a2620;border-radius:14px;overflow:hidden;position:relative;aspect-ratio:16/9;background:#000;margin-bottom:0;cursor:pointer}
.preview-bg{position:absolute;inset:0;background:radial-gradient(ellipse at center,#16120d 0%,#070504 100%)}
.preview-lines{position:absolute;inset:0;background:repeating-linear-gradient(0deg,rgba(255,255,255,.022) 0 1px,transparent 1px 3px)}
.tc-display{font:400 56px/1 'JetBrains Mono';color:#e7e1d6;letter-spacing:3px;text-shadow:0 4px 30px rgba(0,0,0,.7)}
.tc-label{font:500 11px/1 'JetBrains Mono';letter-spacing:2.5px;color:#e3a857;text-transform:uppercase}
.play-overlay{width:74px;height:74px;border-radius:50%;background:rgba(18,16,13,.5);backdrop-filter:blur(4px);border:1px solid rgba(255,255,255,.16);display:flex;align-items:center;justify-content:center;padding-left:4px;transition:opacity .2s}

/* transport */
.transport-panel{background:#15130f;border:1px solid #211e18;border-radius:14px;padding:18px 20px;margin-bottom:0}
.t-btn{width:36px;height:36px;border-radius:9px;border:1px solid #2f2a22;background:#1c1915;color:#cfc8bb;display:flex;align-items:center;justify-content:center;transition:border-color .15s,color .15s}
.t-btn:hover{border-color:#3a352e;color:#fff}
.play-btn{width:48px;height:48px;border-radius:11px;border:none;background:#e3a857;color:#1a1206;display:flex;align-items:center;justify-content:center}
.play-btn:hover{opacity:.9}

/* trim track */
#trim-track{position:relative;height:60px;border-radius:9px;background:#100e0c;border:1px solid #211e18;cursor:pointer;overflow:hidden;touch-action:none;user-select:none;margin-top:10px}
.trim-grid{position:absolute;inset:0;background:repeating-linear-gradient(90deg,#211e18 0 1px,transparent 1px 6px);opacity:.6;pointer-events:none}
#trim-region{position:absolute;top:0;bottom:0;background:rgba(227,168,87,.15);border-left:2px solid #e3a857;border-right:2px solid #e3a857;pointer-events:none}
#trim-in-handle,#trim-out-handle{position:absolute;top:0;bottom:0;width:16px;margin-left:-8px;cursor:ew-resize;display:flex;align-items:center;justify-content:center;touch-action:none;z-index:3}
.handle-bar{width:6px;height:62%;border-radius:3px;background:#e3a857;box-shadow:0 0 12px rgba(227,168,87,.65)}
#playhead{position:absolute;top:-2px;bottom:-2px;width:2px;background:#fff;box-shadow:0 0 8px rgba(255,255,255,.55);pointer-events:none;z-index:4}
#playhead::before{content:'';position:absolute;top:-2px;left:-3px;width:8px;height:8px;border-radius:50%;background:#fff}

/* meta + action panel */
.meta-panel{background:#15130f;border:1px solid #211e18;border-radius:14px;padding:20px 22px;margin-bottom:0}
.action-btn{font:600 13px/1 'Hanken Grotesk';padding:11px 17px;border-radius:9px;border:1px solid #2f2a22;background:#1c1915;color:#cfc8bb;display:inline-flex;align-items:center;gap:8px;transition:border-color .15s,color .15s}
.action-btn:hover{border-color:#3a352e;color:#fff}
.action-btn-green{border-color:rgba(111,200,138,.5)!important;background:rgba(111,200,138,.16)!important;color:#8fdca6!important}
.action-btn-red{border-color:rgba(224,122,106,.5)!important;background:rgba(224,122,106,.16)!important;color:#ee9d8f!important}
.action-btn-recut{font:600 12px/1 'Hanken Grotesk';padding:10px 14px;border-radius:9px;border:1px solid #2f2a22;background:#1c1915;color:#9a9388;transition:color .15s,border-color .15s}
.action-btn-recut:hover{color:#cfc8bb;border-color:#3a352e}
.action-btn-export{font:600 12px/1 'Hanken Grotesk';padding:10px 16px;border-radius:9px;border:1px solid rgba(227,168,87,.35);background:rgba(227,168,87,.12);color:#e3a857;display:inline-flex;align-items:center;gap:7px}
.action-btn-export:hover{background:rgba(227,168,87,.18)}

/* report */
.report-body{background:#15130f;border:1px solid #211e18;border-radius:16px;padding:38px 42px;max-width:840px}
.cost-grid{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:#211e18;border:1px solid #211e18;border-radius:11px;overflow:hidden;margin-bottom:30px}
.cost-cell{background:#15130f;padding:13px 16px;display:flex;justify-content:space-between}
</style>
</head>
<body>
<div class="app">
<div class="grain"></div>

<!-- SIDEBAR -->
<aside class="sidebar">
  <div class="sidebar-stripe"></div>
  <div class="sidebar-logo">
    <div class="logo-icon">
      <svg width="17" height="17" viewBox="0 0 16 16" fill="none" stroke="#e3a857" stroke-width="1.5" stroke-linecap="round">
        <circle cx="4" cy="4" r="2"/><circle cx="4" cy="12" r="2"/>
        <path d="M5.7 5.3 13 11"/><path d="M5.7 10.7 13 5"/>
      </svg>
    </div>
    <div>
      <div class="logo-name">CUTROOM</div>
      <div class="logo-sub">Clip Pipeline</div>
    </div>
  </div>
  <nav class="nav">
    <div class="nav-section">Workspace</div>
    <a href="/" class="nav-item {{ 'active' if active=='overview' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.2" y="2.2" width="5.6" height="5.6" rx="1.2"/><rect x="10.2" y="2.2" width="5.6" height="5.6" rx="1.2"/><rect x="2.2" y="10.2" width="5.6" height="5.6" rx="1.2"/><rect x="10.2" y="10.2" width="5.6" height="5.6" rx="1.2"/></svg>
      <span style="flex:1">Overview</span>
    </a>
    <a href="/files" class="nav-item {{ 'active' if active=='files' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11.5V3"/><path d="M5.6 6.2 9 2.8l3.4 3.4"/><path d="M2.6 11v3.6h12.8V11"/></svg>
      <span style="flex:1">Files</span>
      {% if file_count %}<span class="nav-badge nav-badge-blue">{{ file_count }}</span>{% endif %}
    </a>
    <a href="/summaries" class="nav-item {{ 'active' if active=='summaries' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="3" y1="4.6" x2="15" y2="4.6"/><line x1="3" y1="9" x2="15" y2="9"/><line x1="3" y1="13.4" x2="10.5" y2="13.4"/></svg>
      <span style="flex:1">Summaries</span>
    </a>
    <a href="/clips" class="nav-item {{ 'active' if active=='clips' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.4" y="3.6" width="13.2" height="10.8" rx="1.6"/><line x1="2.4" y1="7" x2="15.6" y2="7"/><line x1="2.4" y1="11" x2="15.6" y2="11"/><line x1="6.2" y1="3.6" x2="6.2" y2="14.4"/><line x1="11.8" y1="3.6" x2="11.8" y2="14.4"/></svg>
      <span style="flex:1">Clips</span>
      {% if clip_count %}<span class="nav-badge nav-badge-amber">{{ clip_count }}</span>{% endif %}
    </a>
    <a href="/report" class="nav-item {{ 'active' if active=='report' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M4.2 2.6h6.4L14 6v9.4H4.2z"/><path d="M10.4 2.6V6H14"/><line x1="6.6" y1="9.2" x2="11.4" y2="9.2"/><line x1="6.6" y1="12" x2="11.4" y2="12"/></svg>
      <span style="flex:1">Report</span>
    </a>
    <a href="/downloads" class="nav-item {{ 'active' if active=='downloads' else '' }}">
      <svg width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 12V3"/><path d="M5.6 8.4 9 12l3.4-3.6"/><path d="M2.6 14.5v1.5h12.8v-1.5"/></svg>
      <span style="flex:1">Downloads</span>
      {% if clip_count %}<span class="nav-badge nav-badge-amber">{{ clip_count }}</span>{% endif %}
    </a>
  </nav>
  <div class="sidebar-status">
    <div class="status-card">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:10px">
        <span class="status-dot"></span>
        <span class="status-label">Pipeline live</span>
      </div>
      <div class="status-meta" id="sidebar-meta">{{ sidebar_meta }}</div>
    </div>
  </div>
</aside>

<!-- MAIN -->
<main class="main">
  <header class="topbar">
    <div style="display:flex;align-items:center;gap:11px">
      <span class="topbar-crumb">CUTROOM</span>
      <span class="topbar-sep">/</span>
      <span class="topbar-page">{{ page_label }}</span>
    </div>
    <div style="display:flex;align-items:center;gap:10px">
      <div class="topbar-pill">
        <span class="topbar-pill-dot"></span>
        <span class="topbar-pill-text">All systems go</span>
      </div>
      <div class="avatar">VC</div>
    </div>
  </header>
  <div class="content">
    {{ content }}
  </div>
</main>
</div>

<script>
// ── upload ──────────────────────────────────────────────────────────────────
(function(){
  const zone = document.getElementById('drop-zone');
  const inp  = document.getElementById('file-inp');
  const bar  = document.getElementById('up-bar');
  const fill = document.getElementById('up-fill');
  const stat = document.getElementById('up-stat');
  if (!zone) return;
  ['dragenter','dragover'].forEach(e => zone.addEventListener(e, ev => { ev.preventDefault(); zone.classList.add('over'); }));
  ['dragleave','drop'].forEach(e => zone.addEventListener(e, ev => { ev.preventDefault(); zone.classList.remove('over'); }));
  zone.addEventListener('drop', ev => go(ev.dataTransfer.files));
  inp.addEventListener('change', () => go(inp.files));
  function go(files) {
    const valid = Array.from(files).filter(f => /\.(mp4|mov|mkv|avi)$/i.test(f.name));
    if (!valid.length) { if(stat) stat.textContent = 'No valid video files (.mp4 .mov .mkv .avi)'; return; }
    if(bar) bar.style.display = 'block';
    if(stat) stat.textContent = 'Uploading ' + valid.length + ' file(s)…';
    let done = 0;
    valid.forEach(file => {
      const fd = new FormData(); fd.append('file', file);
      const xhr = new XMLHttpRequest();
      xhr.upload.onprogress = e => { if (e.lengthComputable && fill) fill.style.width = Math.round(e.loaded/e.total*100)+'%'; };
      xhr.onload = () => {
        done++;
        if(fill) fill.style.width = Math.round(done/valid.length*100)+'%';
        if (done === valid.length) {
          if(stat) stat.textContent = '✓ ' + done + ' file(s) uploaded — triggering pipeline…';
          valid.forEach(f => {
            const stem = f.name.replace(/\.[^.]+$/, '');
            fetch('/trigger-upload/' + encodeURIComponent(stem)).then(() => {
              if(stat) stat.innerHTML = '✓ Pipeline running · <a href="/" style="color:#e3a857">Watch Overview →</a>';
            }).catch(() => {
              if(stat) stat.innerHTML = '✓ Uploaded · <a href="/files" style="color:#e3a857">Go to Files →</a>';
            });
          });
        }
      };
      xhr.open('POST', '/upload'); xhr.send(fd);
    });
  }
})();

// ── summary toggles ─────────────────────────────────────────────────────────
function toggleSum(id) {
  const body  = document.getElementById('sum-body-' + id);
  const arrow = document.getElementById('sum-arrow-' + id);
  if (!body) return;
  const open = body.style.display !== 'none';
  body.style.display    = open ? 'none' : 'grid';
  arrow.style.transform = open ? '' : 'rotate(90deg)';
}

// ── overview polling ─────────────────────────────────────────────────────────
(function(){
  const tbody = document.getElementById('wf-rows');
  if (!tbody) return;
  async function poll() {
    try {
      const data = await fetch('/api/status').then(r => r.json());
      const running = data.filter(w => w.status === 'RUNNING').length;
      const queued  = data.filter(w => w.status === 'SCHEDULED').length;
      const sm = document.getElementById('sidebar-meta');
      if (sm) sm.textContent = running + ' running · ' + queued + ' queued\nConductor · :8000';
      const el = id => document.getElementById(id);
      if (el('s-total'))     el('s-total').textContent     = data.length;
      if (el('s-completed')) el('s-completed').textContent = data.filter(w => w.status==='COMPLETED').length;
      if (el('s-running'))   el('s-running').textContent   = running;

      const STAGE_NAMES = ['transcribe_video','summarize_transcript','identify_clips','cut_video_clips','generate_report'];
      const STAGE_SHORT = ['T','S','I','C','R'];
      tbody.innerHTML = data.map(wf => {
        const stage = STAGE_NAMES.reduce((acc,n,i) => {
          const t = wf.tasks.find(t => t.name === n);
          return t && t.status === 'COMPLETED' ? i+1 : acc;
        }, 0);
        const pct = Math.round(stage/5*100);
        const chips = STAGE_NAMES.map((n,i) => {
          const t = wf.tasks.find(t => t.name === n);
          const s = t ? t.status : '';
          const cls = s === 'COMPLETED' ? 'chip chip-done' : (s === 'IN_PROGRESS' ? 'chip chip-active' : 'chip chip-pending');
          return '<span class="' + cls + '">' + STAGE_SHORT[i] + '</span>';
        }).join('');
        const sc = {COMPLETED:'badge badge-green',RUNNING:'badge badge-blue',FAILED:'badge badge-red',SCHEDULED:'badge badge-gray'}[wf.status] || 'badge badge-gray';
        const sl = {COMPLETED:'Completed',RUNNING:'Running',FAILED:'Failed',TERMINATED:'Terminated',SCHEDULED:'Queued'}[wf.status] || wf.status;
        const fillCls = wf.status === 'COMPLETED' ? 'prog-fill' : 'prog-fill';
        const fillBg = wf.status === 'COMPLETED' ? '#6fc28a' : '#e3a857';
        return '<div class="table-row">'
          + '<div class="thumb"><div class="thumb-play"><svg width="10" height="10" viewBox="0 0 12 12" fill="#5f5950"><path d="M3.5 2.2 10 6l-6.5 3.8z"/></svg></div></div>'
          + '<div style="flex:1;min-width:0"><div style="font:600 13.5px/1.2 \'Hanken Grotesk\';color:#eae4d9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + wf.session + '</div>'
          + '<div style="font:500 11px/1 \'JetBrains Mono\';color:#6b655c;margin-top:6px">' + (wf.workflowId||'').slice(0,20) + '…</div></div>'
          + '<div style="display:flex;gap:4px">' + chips + '</div>'
          + '<div style="width:110px">'
          + '<div class="prog-track" style="margin-bottom:7px"><div class="prog-fill" style="width:' + pct + '%;background:' + fillBg + '"></div></div>'
          + '<div style="font:500 9.5px/1 \'JetBrains Mono\';color:#6b655c;text-transform:uppercase;letter-spacing:.5px">' + stage + '/5 stages</div>'
          + '</div>'
          + '<div style="flex:0 0 96px;display:flex;justify-content:flex-end"><span class="' + sc + '">' + sl + '</span></div>'
          + '</div>';
      }).join('') || '<div style="padding:40px;text-align:center;font:500 13px/1 JetBrains Mono;color:#544f47">No workflows yet</div>';
    } catch(e) {}
  }
  poll(); setInterval(poll, 3000);
})();

// ── clips interactive engine ─────────────────────────────────────────────────
(function(){
  if (!window.CLIPS_DATA) return;

  const SESSION = window.CLIP_SESSION || '';
  const video   = document.getElementById('main-video');
  if (!video) return;

  let SRC = window.CLIP_SRC_SECS || 0;  // updated once metadata loads
  let state = {
    sel:   0,
    inPts:  {},   // idx -> seconds
    outPts: {},   // idx -> seconds
    appr:   {},   // idx -> 'approved'|'rejected'|'pending'
  };

  // ── helpers ─────────────────────────────────────────────────────────────────
  function el(id) { return document.getElementById(id); }

  function tcToSec(tc) {
    if (!tc) return 0;
    const p = tc.split(':').map(Number);
    if (p.length === 3) return p[0]*3600 + p[1]*60 + p[2];
    return p[0]*60 + (p[1]||0);
  }
  function secToTC(s) {
    s = Math.max(0, s);
    const h = Math.floor(s/3600), m = Math.floor((s%3600)/60), ss = Math.floor(s%60);
    if (h) return h+':'+String(m).padStart(2,'0')+':'+String(ss).padStart(2,'0');
    return m+':'+String(ss).padStart(2,'0');
  }
  function durLabel(d) { d=Math.round(d); return d<60 ? d+'s' : secToTC(d); }
  function pct(s) { return SRC > 0 ? Math.min(100, Math.max(0, s/SRC*100)) : 0; }

  // ── init state from clip data ────────────────────────────────────────────────
  CLIPS_DATA.forEach((c, i) => {
    state.inPts[i]  = tcToSec(c.timestamp_start);
    state.outPts[i] = tcToSec(c.timestamp_end);
    state.appr[i]   = window.CLIP_APPR ? (window.CLIP_APPR[i] || 'pending') : 'pending';
  });

  // ── video event wiring ───────────────────────────────────────────────────────
  video.addEventListener('loadedmetadata', () => {
    SRC = video.duration;
    // seek to first clip's in-point
    video.currentTime = state.inPts[0] || 0;
    renderTrim();
    el('dur-label').textContent = secToTC(SRC);
  });

  video.addEventListener('timeupdate', () => {
    const t   = video.currentTime;
    const i   = state.sel;
    const out = state.outPts[i];
    // loop back to in-point when playback reaches out-point
    if (!video.paused && t >= out) {
      video.currentTime = state.inPts[i];
    }
    renderPlayhead(t);
  });

  video.addEventListener('play',  () => { el('icon-play').style.display='none';  el('icon-pause').style.display='block'; el('play-overlay').style.display='none'; });
  video.addEventListener('pause', () => { el('icon-play').style.display='block'; el('icon-pause').style.display='none';  el('play-overlay').style.display='flex'; });

  // click on video toggles play/pause
  video.addEventListener('click', () => video.paused ? video.play() : video.pause());

  // ── render helpers ───────────────────────────────────────────────────────────
  function renderPlayhead(t) {
    const ph = el('playhead');
    if (ph) ph.style.left = pct(t)+'%';
    const tc = el('transport-tc');
    if (tc) tc.innerHTML = secToTC(t) + ' <span style="color:#544f47">/ ' + secToTC(SRC) + '</span>';
  }

  function renderTrim() {
    const i   = state.sel;
    const inn = state.inPts[i], out = state.outPts[i];
    const region = el('trim-region');
    if (region) { region.style.left = pct(inn)+'%'; region.style.width = (pct(out)-pct(inn))+'%'; }
    const ih = el('trim-in-handle');  if (ih) ih.style.left = pct(inn)+'%';
    const oh = el('trim-out-handle'); if (oh) oh.style.left = pct(out)+'%';
    const tr = el('trim-range');
    if (tr) tr.textContent = secToTC(inn) + ' → ' + secToTC(out) + ' · ' + durLabel(out - inn);
  }

  function renderMeta() {
    const i    = state.sel;
    const clip = CLIPS_DATA[i];
    if (!clip) return;
    const appr = state.appr[i];

    el('preview-speaker') && (el('preview-speaker').textContent = clip.speaker||'Unknown');
    el('meta-title')      && (el('meta-title').textContent = '"' + (clip.title||'') + '"');
    el('meta-desc')       && (el('meta-desc').textContent  = clip.description||'');

    const prio = clip.priority||'low';
    const prioEl = el('meta-prio');
    if (prioEl) {
      prioEl.textContent = prio + ' priority';
      prioEl.className = 'badge-sm ' + ({high:'badge-sm badge-amber',medium:'badge-sm badge-blue',low:'badge-sm badge-gray'}[prio]||'badge-sm badge-gray');
    }
    el('meta-speaker') && (el('meta-speaker').textContent = clip.speaker||'Unknown');

    const appBtn = el('btn-approve');
    const rejBtn = el('btn-reject');
    if (appBtn) appBtn.className = 'action-btn' + (appr==='approved' ? ' action-btn-green' : '');
    if (rejBtn) rejBtn.className = 'action-btn' + (appr==='rejected' ? ' action-btn-red'  : '');

    // download button — show if clip file was already cut, hide otherwise
    const dlBtn = el('btn-download');
    const fname = clip.suggested_filename || '';
    if (dlBtn) {
      if (fname) {
        fetch('/api/clip-exists/'+encodeURIComponent(fname))
          .then(r=>r.json()).then(d=>{
            if (d.exists) {
              dlBtn.href     = '/download/clip/' + fname;
              dlBtn.download = fname;
              dlBtn.style.display = 'inline-flex';
            } else {
              dlBtn.style.display = 'none';
            }
          }).catch(()=>{ dlBtn.style.display='none'; });
      } else {
        dlBtn.style.display = 'none';
      }
    }

    // list rows
    CLIPS_DATA.forEach((c, idx) => {
      const row = el('clip-row-'+idx);
      if (row) row.className = 'clip-row-btn' + (idx===i ? ' sel' : '');
      const num = el('clip-num-'+idx);
      if (num) num.className = 'clip-num' + (idx===i ? ' sel' : '');
      const badge = el('appr-badge-'+idx);
      if (badge) {
        const a = state.appr[idx];
        badge.textContent = {approved:'Approved',rejected:'Rejected',pending:'Review'}[a]||'Review';
        badge.className   = {approved:'badge-sm badge-green',rejected:'badge-sm badge-red',pending:'badge-sm badge-gray'}[a]||'badge-sm badge-gray';
      }
    });
  }

  // ── public controls ──────────────────────────────────────────────────────────
  window.selectClip = function(idx) {
    video.pause();
    state.sel = idx;
    video.currentTime = state.inPts[idx];
    renderTrim();
    renderMeta();
  };

  window.togglePlay = function() {
    if (video.paused) {
      // make sure we're inside the clip window
      if (video.currentTime >= state.outPts[state.sel] || video.currentTime < state.inPts[state.sel])
        video.currentTime = state.inPts[state.sel];
      video.play();
    } else {
      video.pause();
    }
  };

  window.jumpIn  = function() { video.pause(); video.currentTime = state.inPts[state.sel];  };
  window.jumpOut = function() { video.pause(); video.currentTime = state.outPts[state.sel]; };

  window.approveClip = function() {
    const i = state.sel;
    state.appr[i] = state.appr[i]==='approved' ? 'pending' : 'approved';
    renderMeta();
    fetch('/api/set-approval/'+SESSION+'/'+i, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:state.appr[i]})});
  };
  window.rejectClip = function() {
    const i = state.sel;
    state.appr[i] = state.appr[i]==='rejected' ? 'pending' : 'rejected';
    renderMeta();
    fetch('/api/set-approval/'+SESSION+'/'+i, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:state.appr[i]})});
  };
  window.recutClip = function() {
    state.appr[state.sel] = 'pending';
    renderMeta();
    fetch('/api/set-approval/'+SESSION+'/'+state.sel, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:'pending'})});
  };

  function secToFFmpeg(s) {
    // always return HH:MM:SS for FFmpeg
    s = Math.max(0, Math.floor(s));
    const h = Math.floor(s/3600), m = Math.floor((s%3600)/60), ss = s%60;
    return String(h).padStart(2,'0')+':'+String(m).padStart(2,'0')+':'+String(ss).padStart(2,'0');
  }

  const EXPORT_ICON = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 12.5v1.5h10v-1.5"/></svg>';
  const CHECK_ICON  = '<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5 6.5 12 13 4.5"/></svg>';

  window.exportClip = function() {
    const i   = state.sel;
    const btn = el('btn-export');
    if (!btn || btn.disabled) return;
    btn.innerHTML = '<span style="display:inline-block;width:12px;height:12px;border-radius:50%;border:2px solid rgba(255,255,255,.3);border-top-color:#e3a857;animation:spin .7s linear infinite;vertical-align:middle;margin-right:6px"></span>Exporting…';
    btn.disabled = true;

    fetch('/api/export/'+SESSION+'/'+i, {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        start: secToFFmpeg(state.inPts[i]),
        end:   secToFFmpeg(state.outPts[i]),
      })
    })
    .then(r => r.json())
    .then(d => {
      if (!d.job_id) {
        btn.disabled = false;
        btn.innerHTML = '✗ ' + (d.error || 'Error');
        return;
      }
      // poll for job completion
      const jobId = d.job_id;
      let dots = 0;
      const poll = setInterval(() => {
        dots = (dots + 1) % 4;
        btn.innerHTML = '<span style="display:inline-block;width:12px;height:12px;border-radius:50%;border:2px solid rgba(255,255,255,.3);border-top-color:#e3a857;animation:spin .7s linear infinite;vertical-align:middle;margin-right:6px"></span>Exporting' + '.'.repeat(dots);
        fetch('/api/export-status/'+jobId)
          .then(r => r.json())
          .then(job => {
            if (job.status !== 'done') return;
            clearInterval(poll);
            btn.disabled = false;
            if (job.ok) {
              const mb = job.size ? (job.size/1048576).toFixed(1) + ' MB' : '';
              btn.innerHTML = CHECK_ICON + ' Exported';
              state.appr[i] = 'approved';
              renderMeta();
              // show / update the download button next to export
              let dlBtn = el('btn-download');
              if (!dlBtn) {
                dlBtn = document.createElement('a');
                dlBtn.id = 'btn-download';
                dlBtn.style.cssText = 'display:inline-flex;align-items:center;gap:8px;font:600 13px/1 \'Hanken Grotesk\';padding:11px 17px;border-radius:9px;border:1px solid rgba(227,168,87,.35);background:rgba(227,168,87,.12);color:#e3a857;text-decoration:none';
                dlBtn.innerHTML = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 13.5h10"/></svg> Download ' + mb;
                btn.parentNode.insertBefore(dlBtn, btn.nextSibling);
              }
              dlBtn.href = '/download/clip/' + job.file;
              dlBtn.download = job.file;
              dlBtn.style.display = 'inline-flex';
              // toast
              const notice = document.createElement('div');
              notice.style.cssText = 'position:fixed;bottom:28px;right:28px;background:#15130f;border:1px solid rgba(111,200,138,.4);border-radius:12px;padding:16px 20px;font:500 12px/1.6 JetBrains Mono;color:#7fcf99;z-index:99;box-shadow:0 8px 32px rgba(0,0,0,.6);display:flex;flex-direction:column;gap:10px';
              notice.innerHTML = '<div>✓ Clip exported · ' + mb + '</div>'
                + '<a href="/download/clip/' + job.file + '" download="' + job.file + '" style="display:inline-flex;align-items:center;gap:7px;background:#e3a857;color:#1a1206;font:600 12px/1 Hanken Grotesk;padding:9px 14px;border-radius:8px;text-decoration:none">'
                + '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 13.5h10"/></svg>'
                + ' Save to device</a>'
                + '<div style="color:#6b655c;font-size:10px">' + job.file + '</div>';
              document.body.appendChild(notice);
              setTimeout(() => notice.remove(), 8000);
            } else {
              btn.innerHTML = '✗ ' + (job.error||'Export failed').slice(0,50);
            }
            setTimeout(() => {
              btn.innerHTML = EXPORT_ICON + ' Export';
            }, 5000);
          })
          .catch(() => { clearInterval(poll); btn.disabled=false; btn.innerHTML=EXPORT_ICON+' Export'; });
      }, 600);
    })
    .catch(err => {
      btn.disabled = false;
      btn.innerHTML = '✗ Network error';
      setTimeout(() => { btn.innerHTML = EXPORT_ICON + ' Export'; }, 3000);
    });
  };

  // ── trim track drag ──────────────────────────────────────────────────────────
  let drag = null;
  function pctFromEvent(e) {
    const track = el('trim-track');
    if (!track) return 0;
    const r = track.getBoundingClientRect();
    return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
  }
  function onMove(e) {
    if (!drag || SRC === 0) return;
    const sec = pctFromEvent(e) * SRC;
    const i   = state.sel;
    const inn = state.inPts[i], out = state.outPts[i];
    if (drag === 'in') {
      state.inPts[i] = Math.min(sec, out - 0.5);
      if (video.currentTime < state.inPts[i]) video.currentTime = state.inPts[i];
    } else if (drag === 'out') {
      state.outPts[i] = Math.max(sec, inn + 0.5);
      if (video.currentTime > state.outPts[i]) video.currentTime = state.outPts[i];
    } else {
      // seek
      video.currentTime = Math.min(out, Math.max(inn, sec));
    }
    renderTrim();
  }
  function onUp() {
    drag = null;
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup',   onUp);
  }
  function startDrag(which) {
    return function(e) {
      e.preventDefault();
      if (which !== 'seek') e.stopPropagation();
      drag = which;
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup',   onUp);
      onMove(e);
    };
  }
  const track = el('trim-track');
  if (track) track.addEventListener('pointerdown', startDrag('seek'));
  const ih = el('trim-in-handle');
  if (ih) ih.addEventListener('pointerdown', startDrag('in'));
  const oh = el('trim-out-handle');
  if (oh) oh.addEventListener('pointerdown', startDrag('out'));

  // initial metadata render
  renderMeta();
})();
</script>
</body>
</html>"""

# ── render helper ─────────────────────────────────────────────────────────────

def render(content, active="overview", page_label="Overview"):
    videos     = list(INPUT_DIR.glob("*.mp4")) + list(INPUT_DIR.glob("*.mov"))
    all_clips  = list(CLIPS_DIR.glob("*_clips.json"))
    total_clips = 0
    for f in all_clips:
        try:
            total_clips += len(json.loads(f.read_text()))
        except Exception:
            pass

    wfs      = _conductor_workflows(size=10)
    running  = sum(1 for w in wfs if w.get("status") == "RUNNING")
    queued   = sum(1 for w in wfs if w.get("status") == "SCHEDULED")
    sidebar_meta = f"{running} running · {queued} queued\nConductor · :8000"

    return render_template_string(
        SHELL,
        content=Markup(content),
        active=active,
        page_label=page_label,
        file_count=len(videos) or "",
        clip_count=total_clips or "",
        sidebar_meta=sidebar_meta,
        title=page_label,
    )

# ── pages ─────────────────────────────────────────────────────────────────────

@app.route("/")
def overview():
    if not _check_auth():
        return _auth_required()
    wfs        = _conductor_workflows()
    total      = len(wfs)
    completed  = sum(1 for w in wfs if w.get("status") == "COMPLETED")
    running_n  = sum(1 for w in wfs if w.get("status") == "RUNNING")
    all_clips  = list(CLIPS_DIR.glob("*_clips.json"))
    total_clips = 0
    for f in all_clips:
        try: total_clips += len(json.loads(f.read_text()))
        except Exception: pass

    stats_html = "".join(f"""
<div class="stat-card">
  <div class="stat-val" id="{sid}">{val}</div>
  <div class="stat-lbl">{lbl}</div>
</div>""" for sid, val, lbl in [
        ("s-total",     total,       "Sessions"),
        ("s-completed", completed,   "Completed"),
        ("s-clips",     total_clips, "Clips Found"),
        ("s-running",   running_n,   "Running Now"),
    ])

    # Active pipeline card
    running_wf = next((w for w in wfs if w.get("status") == "RUNNING"), None)
    stepper_html = ""
    if running_wf:
        session = _wf_session(running_wf)
        tasks   = running_wf.get("tasks", [])
        stage_i = _stage_index(tasks)
        active_name = _active_stage_name(tasks)
        bars = ""
        for i, (lbl, name) in enumerate(zip(STAGE_LABELS, STAGE_NAMES)):
            done   = i < stage_i
            active = name == active_name
            dot_s  = ("background:#6fc28a" if done else
                      "background:#e3a857;animation:pulse 1.4s infinite" if active else
                      "background:#2f2a22")
            lbl_c  = "#cfc8bb" if done else "#f2ede3" if active else "#6b655c"
            note   = "Done" if done else ("Active" if active else "Queued")
            fill_w = "100%" if done else ("60%" if active else "0")
            fill_bg = "#6fc28a" if done else "#e3a857"
            bars += f"""
<div style="flex:1">
  <div style="display:flex;align-items:center;gap:7px;margin-bottom:9px">
    <span style="width:7px;height:7px;border-radius:50%;{dot_s};flex:0 0 7px"></span>
    <span style="font:600 11px/1 'Hanken Grotesk';color:{lbl_c}">{lbl}</span>
  </div>
  <div class="prog-track"><div class="prog-fill" style="width:{fill_w};background:{fill_bg}"></div></div>
  <div style="font:500 9.5px/1 'JetBrains Mono';color:#6b655c;margin-top:8px;text-transform:uppercase;letter-spacing:.5px">{note}</div>
</div>"""
        stepper_html = f"""
<div style="background:linear-gradient(180deg,#181510,#141210);border:1px solid #2a2620;border-radius:16px;padding:24px;margin-bottom:28px">
  <div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:24px">
    <div style="display:flex;align-items:center;gap:13px">
      <span style="width:9px;height:9px;border-radius:50%;background:#6fa8d6;box-shadow:0 0 0 4px rgba(111,168,214,.13);animation:pulse 1.6s infinite;flex:0 0 9px;margin-top:4px"></span>
      <div>
        <div style="font:600 15px/1.2 'Hanken Grotesk';color:#f2ede3">{session}</div>
        <div style="font:500 11px/1 'JetBrains Mono';color:#7c766c;margin-top:6px">Pipeline running · {stage_i}/5 stages done</div>
      </div>
    </div>
    <span class="badge badge-blue">Running</span>
  </div>
  <div style="display:flex;gap:9px">{bars}</div>
</div>"""

    rows_html = ""
    for wf in wfs[:8]:
        session = _wf_session(wf)
        tasks   = wf.get("tasks", [])
        stage   = _stage_index(tasks)
        status  = wf.get("status", "")
        pct     = stage / 5 * 100
        cls     = {"COMPLETED":"badge-green","RUNNING":"badge-blue","FAILED":"badge-red"}.get(status,"badge-gray")
        lbl     = {"COMPLETED":"Completed","RUNNING":"Running","FAILED":"Failed","SCHEDULED":"Queued","TERMINATED":"Terminated"}.get(status, status)
        fill_bg = "#6fc28a" if status == "COMPLETED" else "#e3a857" if status == "RUNNING" else "#2f2a22"
        chips_html = ""
        for j, (sname, slbl) in enumerate(zip(STAGE_NAMES, STAGE_SHORT)):
            t = next((t for t in tasks if t.get("taskDefName") == sname), None)
            s = t.get("status","") if t else ""
            c = "chip-done" if s == "COMPLETED" else "chip-active" if s == "IN_PROGRESS" else "chip-pending"
            chips_html += f'<span class="chip {c}">{slbl}</span>'
        try:
            clips_n = len(json.loads((CLIPS_DIR/f"{session}_clips.json").read_text()))
        except Exception:
            clips_n = 0
        rows_html += f"""
<div class="table-row">
  <div class="thumb"><div class="thumb-play"><svg width="10" height="10" viewBox="0 0 12 12" fill="#5f5950"><path d="M3.5 2.2 10 6l-6.5 3.8z"/></svg></div></div>
  <div style="flex:1;min-width:0">
    <div style="font:600 13.5px/1.2 'Hanken Grotesk';color:#eae4d9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{session}</div>
    <div style="font:500 11px/1 'JetBrains Mono';color:#6b655c;margin-top:6px">{stage}/5 stages</div>
  </div>
  <div style="display:flex;gap:4px">{chips_html}</div>
  <div style="width:110px">
    <div class="prog-track" style="margin-bottom:7px"><div class="prog-fill" style="width:{pct:.0f}%;background:{fill_bg}"></div></div>
    <div style="font:500 9.5px/1 'JetBrains Mono';color:#6b655c">{stage}/5</div>
  </div>
  <div style="flex:0 0 96px;display:flex;justify-content:flex-end"><span class="badge {cls}">{lbl}</span></div>
  <div style="flex:0 0 62px;text-align:right;font:500 11px/1 'JetBrains Mono';color:#8f897e">{clips_n or "—"} clips</div>
</div>"""

    if not rows_html:
        rows_html = '<div style="padding:40px;text-align:center;font:500 13px/1 \'JetBrains Mono\';color:#544f47">No workflows yet — upload a video on the Files page</div>'

    content = f"""
<div style="margin-bottom:26px">
  <div class="eyebrow">Pipeline</div>
  <h1 class="page-title">Cutting room overview</h1>
  <p class="page-sub">Whisper → Claude → FFmpeg, orchestrated by Conductor. Live status across every session.</p>
</div>
<div class="stats-grid">{stats_html}</div>
{stepper_html}
<div class="section-label">Recent sessions</div>
<div class="panel-lg" style="overflow:hidden" id="wf-rows">{rows_html}</div>"""
    return render(content, "overview", "Overview")


@app.route("/files")
def files():
    if not _check_auth():
        return _auth_required()
    wfs = _conductor_workflows()
    # build active-stage map by session
    session_stage_map = {}  # session -> (done_count, active_stage_name)
    for wf in wfs:
        if wf.get("status") not in ("RUNNING","SCHEDULED"):
            continue
        tasks = wf.get("tasks",[])
        session_stage_map[_wf_session(wf)] = (_stage_index(tasks), _active_stage_name(tasks))

    videos = sorted(list(INPUT_DIR.glob("*.mp4")) + list(INPUT_DIR.glob("*.mov")))
    rows_html = ""
    for v in videos:
        session = v.stem
        size_mb = v.stat().st_size / 1_048_576
        size_s  = f"{size_mb:.0f} MB" if size_mb < 1000 else f"{size_mb/1024:.1f} GB"
        # disk-derived stage
        disk_done = [
            (TRANSCRIPTS_DIR/f"{session}.txt").exists(),
            (SUMMARIES_DIR/f"{session}_summary.json").exists(),
            (CLIPS_DIR/f"{session}_clips.json").exists(),
        ]
        clips_cut = len(list(CLIPS_DIR.glob(f"clip_*_{session}*.mp4")))
        disk_done.append(clips_cut > 0)
        # from conductor
        cond_done, active_name = session_stage_map.get(session, (sum(disk_done), None))
        done_count = max(sum(disk_done), cond_done)

        chips_html = ""
        for j, (sname, sletter) in enumerate(zip(STAGE_NAMES, STAGE_SHORT)):
            if j < done_count:
                cls = "chip chip-done"
            elif sname == active_name:
                cls = "chip chip-active"
            else:
                cls = "chip chip-pending"
            chips_html += f'<span class="{cls}">{sletter}</span>'

        pct = done_count / 5 * 100
        if done_count == 5:
            status_cls, status_lbl = "badge badge-green", "Complete"
            fill_bg = "#6fc28a"
            note    = f"{clips_cut} clips cut"
        elif done_count > 0 or active_name:
            status_cls, status_lbl = "badge badge-blue", "Processing"
            fill_bg = "#e3a857"
            note    = (STAGE_LABELS[STAGE_NAMES.index(active_name)] if active_name else "Processing") + "…"
        else:
            status_cls, status_lbl = "badge badge-gray", "Queued"
            fill_bg = "#2f2a22"
            note    = "Waiting"

        rows_html += f"""
<div style="padding:16px 20px;border-bottom:1px solid #1b1813;display:flex;align-items:center;gap:18px">
  <div class="thumb"><div class="thumb-play"><svg width="10" height="10" viewBox="0 0 12 12" fill="#5f5950"><path d="M3.5 2.2 10 6l-6.5 3.8z"/></svg></div></div>
  <div style="flex:0 0 220px;min-width:0">
    <div style="font:600 13px/1.2 'Hanken Grotesk';color:#eae4d9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{v.name}</div>
    <div style="font:500 11px/1 'JetBrains Mono';color:#6b655c;margin-top:6px">{size_s}</div>
  </div>
  <div style="flex:1;display:flex;gap:5px">{chips_html}</div>
  <div style="flex:0 0 130px">
    <div class="prog-track" style="margin-bottom:7px"><div class="prog-fill" style="width:{pct:.0f}%;background:{fill_bg}"></div></div>
    <div style="font:500 9.5px/1 'JetBrains Mono';color:#6b655c;text-transform:uppercase;letter-spacing:.5px">{note}</div>
  </div>
  <div style="flex:0 0 96px;display:flex;justify-content:flex-end"><span class="{status_cls}">{status_lbl}</span></div>
  <a href="/trigger/{session}" class="action-btn-export" style="font:600 12px/1 'Hanken Grotesk';padding:8px 14px;border-radius:8px">▶ Run</a>
</div>"""

    if not rows_html:
        rows_html = '<div style="padding:40px;text-align:center;font:500 13px/1 \'JetBrains Mono\';color:#544f47">No files yet — upload one below</div>'

    content = f"""
<div style="margin-bottom:24px">
  <div class="eyebrow">Input</div>
  <h1 class="page-title">Files &amp; processing queue</h1>
  <p class="page-sub">Drop raw recordings — the pipeline transcribes, summarises, finds clip-worthy moments, and cuts them.</p>
</div>
<div class="drop-zone" id="drop-zone">
  <div class="drop-stripe" style="top:0"></div>
  <div class="drop-stripe" style="bottom:0"></div>
  <input type="file" id="file-inp" accept=".mp4,.mov,.mkv,.avi" multiple>
  <div class="drop-icon">
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#e3a857" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M4 15v4.5h16V15"/></svg>
  </div>
  <div style="font:600 17px/1 'Hanken Grotesk';color:#f2ede3">Drop video files to begin</div>
  <div style="font:400 13px/1 'Hanken Grotesk';color:#8f897e;margin-top:8px">MP4 · MOV · MKV · AVI — up to 50 GB each</div>
  <button class="browse-btn">Browse files</button>
  <div class="up-bar" id="up-bar"><div class="up-fill" id="up-fill"></div></div>
  <div class="up-status" id="up-stat"></div>
</div>
<div class="section-label">Queue · {len(videos)} file{"s" if len(videos)!=1 else ""}</div>
<div class="panel-lg" style="overflow:hidden">{rows_html}</div>"""
    return render(content, "files", "Files")


@app.route("/trigger/<session>")
def trigger(session):
    if not _check_auth():
        return _auth_required()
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
  <div style="font:500 11px/1.5 'JetBrains Mono';color:#6b655c;margin-bottom:20px">Running locally — check back in a few minutes</div>
  <a href="/" class="action-btn-export">← Watch on Overview</a>
</div>"""
    return render(content, "overview", "Overview")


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


@app.route("/upload", methods=["POST"])
def upload():
    if not _check_auth():
        return _auth_required()
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "no file"}), 400
    name = secure_filename(f.filename)
    if not any(name.lower().endswith(x) for x in (".mp4",".mov",".mkv",".avi")):
        return jsonify({"error": "unsupported"}), 400
    # Check size before saving
    f.seek(0, 2)
    size_mb = f.tell() / 1_048_576
    f.seek(0)
    if size_mb > _MAX_UPLOAD_MB:
        return jsonify({"error": f"File too large — max {_MAX_UPLOAD_MB} MB"}), 413
    f.save(str(INPUT_DIR / name))
    return jsonify({"name": name}), 200


@app.route("/summaries")
def summaries():
    if not _check_auth():
        return _auth_required()
    md_files = sorted(SUMMARIES_DIR.glob("*_summary.md"))

    if not md_files:
        content = """
<div style="margin-bottom:24px"><div class="eyebrow">Analysis</div><h1 class="page-title">Session summaries</h1></div>
<div class="panel" style="padding:32px;text-align:center;color:#6b655c;font:500 13px/1 'JetBrains Mono'">No summaries yet — run the pipeline on a video file.</div>"""
        return render(content, "summaries", "Summaries")

    cards_html = ""
    for i, md in enumerate(md_files):
        session  = md.stem.replace("_summary","")
        jp       = SUMMARIES_DIR / f"{session}_summary.json"
        data     = json.loads(jp.read_text()) if jp.exists() else {}

        sentiment  = data.get("sentiment","")
        speakers   = data.get("speakers_identified",[])
        duration   = data.get("duration_estimate","")
        topics     = data.get("topics",[])[:10]
        key_points = data.get("key_points",[])
        decisions  = data.get("decisions_and_actions",[])
        quotes     = data.get("notable_quotes",[])
        exec_sum   = data.get("executive_summary","")
        tokens     = data.get("token_usage",0)

        sent_cls = {"positive":"badge-sm badge-green","negative":"badge-sm badge-red",
                    "mixed":"badge-sm badge-amber","neutral":"badge-sm badge-gray"}.get(sentiment,"badge-sm badge-gray")

        topic_chips = "".join(
            f'<span style="font:500 11px/1 \'Hanken Grotesk\';padding:5px 10px;border-radius:6px;background:#1c1915;border:1px solid #2a2620;color:#9a9388">{t}</span>'
            for t in topics)

        meta_parts = []
        if duration: meta_parts.append(duration.upper())
        if speakers: meta_parts.append(f"{len(speakers)} SPEAKER{'S' if len(speakers)!=1 else ''}")
        if tokens:   meta_parts.append(f"{tokens:,} TOKENS")

        key_html = "".join(f'<div style="display:flex;gap:11px;margin-bottom:13px"><span class="bullet-dot-amber"></span><span style="font:400 13px/1.6 \'Hanken Grotesk\';color:#cfc8bb">{p}</span></div>' for p in key_points)
        dec_html = "".join(f'<div style="display:flex;gap:11px;margin-bottom:13px"><span class="bullet-dot-blue"></span><span style="font:400 13px/1.6 \'Hanken Grotesk\';color:#cfc8bb">{d}</span></div>' for d in decisions)
        spk_html = "".join(f'<span style="font:500 11px/1 \'JetBrains Mono\';padding:5px 10px;border-radius:6px;background:#1c1915;color:#9a9388">{s}</span>' for s in speakers)
        q_html   = "".join(f'<div class="quote-block"><div class="quote-text">"{q.get("quote","")}"</div><div class="quote-tc">{q.get("timestamp","")}</div></div>' for q in quotes[:6])

        open_first = "display:grid" if i == 0 else "display:none"
        arrow_rot  = "transform:rotate(90deg)" if i == 0 else ""

        cards_html += f"""
<div class="sum-card">
  <div class="sum-header" onclick="toggleSum('{i}')">
    <div style="flex:1;min-width:0">
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px">
        <h3 style="font:600 17px/1.2 'Hanken Grotesk';color:#f2ede3;margin:0">{session}</h3>
        <span class="{sent_cls}">{sentiment}</span>
      </div>
      <div style="font:500 11px/1 'JetBrains Mono';color:#7c766c;margin-bottom:14px">{" · ".join(meta_parts)}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px">{topic_chips}</div>
    </div>
    <span class="sum-arrow" id="sum-arrow-{i}" style="{arrow_rot}">›</span>
  </div>
  <div class="sum-body" id="sum-body-{i}" style="{open_first}">
    <div style="grid-column:1/-1">
      <div class="section-label">Executive summary</div>
      <p style="font:400 14px/1.7 'Hanken Grotesk';color:#cfc8bb;margin:0">{exec_sum}</p>
    </div>
    <div>
      <div class="section-label">Key points</div>
      {key_html or '<span style="color:#544f47;font-size:12px">None identified</span>'}
    </div>
    <div>
      <div class="section-label">Decisions &amp; actions</div>
      {dec_html or '<span style="color:#544f47;font-size:12px">None identified</span>'}
      <div class="section-label" style="margin-top:20px">Speakers</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px">{spk_html}</div>
    </div>
    <div style="grid-column:1/-1">
      <div class="section-label">Notable quotes</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">{q_html}</div>
    </div>
  </div>
</div>"""

    # sessions still processing
    for v in INPUT_DIR.glob("*.mp4"):
        if not (SUMMARIES_DIR / f"{v.stem}_summary.json").exists():
            cards_html += f"""
<div style="background:#120f0d;border:1px dashed #2a2620;border-radius:16px;padding:20px 24px;display:flex;align-items:center;justify-content:space-between;margin-bottom:16px">
  <div>
    <div style="font:600 15px/1.2 'Hanken Grotesk';color:#8f897e">{v.stem}</div>
    <div style="font:500 11px/1 'JetBrains Mono';color:#6b655c;margin-top:6px">Summary not yet generated</div>
  </div>
  <div style="display:flex;align-items:center;gap:9px">
    <span style="width:14px;height:14px;border-radius:50%;border:2px solid #2f2a22;border-top-color:#e3a857;animation:spin .8s linear infinite"></span>
    <span style="font:600 11px/1 'JetBrains Mono';color:#9cc4e6;text-transform:uppercase;letter-spacing:.5px">Processing</span>
  </div>
</div>"""

    content = f"""
<div style="margin-bottom:24px">
  <div class="eyebrow">Analysis</div>
  <h1 class="page-title">Session summaries</h1>
  <p class="page-sub">Claude-generated executive summaries, key points, decisions, and notable quotes.</p>
</div>
{cards_html}"""
    return render(content, "summaries", "Summaries")


@app.route("/clips")
def clips_page():
    if not _check_auth():
        return _auth_required()
    clip_files = sorted(CLIPS_DIR.glob("*_clips.json"))
    if not clip_files:
        content = """
<div style="margin-bottom:24px"><div class="eyebrow">Review</div><h1 class="page-title">Clip review</h1></div>
<div class="panel" style="padding:32px;text-align:center;color:#6b655c;font:500 13px/1 'JetBrains Mono'">No clips identified yet — run the pipeline first.</div>"""
        return render(content, "clips", "Clip Review")

    # pick session from query param, default to most recently modified
    all_sessions = [f.stem.replace("_clips","") for f in clip_files]
    req_session  = request.args.get("session","")
    if req_session in all_sessions:
        sel_session = req_session
    else:
        # default to most recently modified file
        sel_session = max(clip_files, key=lambda f: f.stat().st_mtime).stem.replace("_clips","")

    sel_file    = CLIPS_DIR / f"{sel_session}_clips.json"
    all_clips   = json.loads(sel_file.read_text())
    total_clips = len(all_clips)

    approvals = _load_approvals()
    session_appr = approvals.get(sel_session, {})
    appr_js = json.dumps({str(i): session_appr.get(str(i), "pending") for i in range(len(all_clips))})

    # figure out source duration (from transcript if available)
    src_secs = 1260
    transcript = TRANSCRIPTS_DIR / f"{sel_session}.txt"
    # fallback: use last clip end time
    if all_clips:
        last_tc = all_clips[-1].get("timestamp_end","")
        if last_tc:
            parts = last_tc.split(":")
            if len(parts) == 3:
                src_secs = int(parts[0])*3600 + int(parts[1])*60 + int(parts[2]) + 60
            elif len(parts) == 2:
                src_secs = int(parts[0])*60 + int(parts[1]) + 60

    PRIO_MAP = {"high":"badge-sm badge-amber","medium":"badge-sm badge-blue","low":"badge-sm badge-gray"}

    list_html = ""
    for idx, c in enumerate(all_clips):
        cut      = (CLIPS_DIR / c.get("suggested_filename","")).exists() if c.get("suggested_filename") else False
        appr_st  = session_appr.get(str(idx), "pending")
        appr_cls = {"approved":"badge-sm badge-green","rejected":"badge-sm badge-red","pending":"badge-sm badge-gray"}[appr_st]
        appr_lbl = {"approved":"Approved","rejected":"Rejected","pending":"Review"}[appr_st]
        c_title  = c.get("title","")
        c_start  = c.get("timestamp_start","")
        c_end    = c.get("timestamp_end","")
        c_dur    = c.get("duration_seconds",0)
        c_num    = str(idx+1).zfill(2)
        list_html += f"""
<button class="clip-row-btn {'sel' if idx==0 else ''}" id="clip-row-{idx}" onclick="selectClip({idx})">
  <div style="display:flex;align-items:center;gap:12px">
    <div class="clip-num {'sel' if idx==0 else ''}" id="clip-num-{idx}">{c_num}</div>
    <div style="flex:1;min-width:0">
      <div style="font:600 13px/1.3 'Hanken Grotesk';color:#eae4d9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{c_title}</div>
      <div style="font:500 11px/1 'JetBrains Mono';color:#7c766c;margin-top:6px">{c_start}–{c_end} · {c_dur}s</div>
    </div>
    <span class="{appr_cls}" id="appr-badge-{idx}">{appr_lbl}</span>
  </div>
</button>"""

    first = all_clips[0] if all_clips else {}
    appr0 = session_appr.get("0","pending")
    cut0  = bool(first.get("suggested_filename") and (CLIPS_DIR / first["suggested_filename"]).exists())

    # session switcher tabs
    session_tabs = ""
    for s in all_sessions:
        n_clips = len(json.loads((CLIPS_DIR / f"{s}_clips.json").read_text()))
        active_style = "background:rgba(227,168,87,.13);border-color:rgba(227,168,87,.35);color:#f4f0e8;" if s == sel_session else "background:#15130f;border-color:#211e18;color:#8f897e;"
        session_tabs += f'<a href="/clips?session={s}" style="display:inline-flex;align-items:center;gap:8px;padding:8px 14px;border-radius:9px;border:1px solid;{active_style}font:600 12px/1 \'Hanken Grotesk\';text-decoration:none;white-space:nowrap">{s} <span style="font:600 10px/1 \'JetBrains Mono\';padding:2px 7px;border-radius:5px;background:rgba(255,255,255,.07);color:inherit">{n_clips}</span></a>'

    content = f"""
<div style="margin-bottom:20px">
  <div class="eyebrow">Review · {total_clips} identified</div>
  <h1 class="page-title">Clip review</h1>
  <p class="page-sub" style="margin-bottom:16px">Drag the in / out handles to trim. Click the video or play button to preview. Export cuts with FFmpeg.</p>
  <div style="display:flex;gap:8px;flex-wrap:wrap">{session_tabs}</div>
</div>
<div class="clips-grid">
  <!-- left list -->
  <div>
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:12px">
      <span class="section-label" style="margin-bottom:0">Identified clips</span>
      <span style="font:500 10px/1 'JetBrains Mono';color:#544f47">src · {sel_session}</span>
    </div>
    {list_html}
  </div>

  <!-- right panel -->
  <div style="display:flex;flex-direction:column;gap:16px">
    <!-- real video preview -->
    <div class="preview-box" id="preview-box" style="cursor:default">
      <video id="main-video"
        src="/video/{sel_session}"
        style="position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#000"
        preload="metadata"
        playsinline>
      </video>
      <!-- overlay badges (pointer-events:none so clicks pass to video) -->
      <div style="position:absolute;top:12px;left:14px;font:500 10px/1 'JetBrains Mono';color:rgba(255,255,255,.55);letter-spacing:1px;pointer-events:none">SRC · {sel_session}</div>
      <div style="position:absolute;top:12px;right:14px;display:flex;align-items:center;gap:6px;pointer-events:none">
        <span style="width:6px;height:6px;border-radius:50%;background:#e3a857"></span>
        <span style="font:500 10px/1 'JetBrains Mono';color:rgba(255,255,255,.55);letter-spacing:1px">PREVIEW</span>
      </div>
      <div style="position:absolute;bottom:12px;left:14px;font:500 11px/1 'Hanken Grotesk';color:rgba(255,255,255,.7);pointer-events:none" id="preview-speaker">{first.get('speaker','Unknown')}</div>
      <!-- big play/pause overlay when paused -->
      <div id="play-overlay" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none">
        <div style="width:74px;height:74px;border-radius:50%;background:rgba(18,16,13,.55);backdrop-filter:blur(4px);border:1px solid rgba(255,255,255,.18);display:flex;align-items:center;justify-content:center;padding-left:5px">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="#f2ede3"><path d="M7 4.5 19 12 7 19.5z"/></svg>
        </div>
      </div>
    </div>

    <!-- transport + trim -->
    <div class="transport-panel">
      <div style="display:flex;align-items:center;gap:13px;margin-bottom:18px">
        <button class="t-btn" onclick="jumpIn()" title="Jump to in-point">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor"><rect x="3" y="3" width="2" height="10" rx="1"/><path d="M13 3.5 6.5 8l6.5 4.5z"/></svg>
        </button>
        <button class="play-btn" id="btn-play" onclick="togglePlay()">
          <svg id="icon-play" width="19" height="19" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5 19 12 7 19.5z"/></svg>
          <svg id="icon-pause" style="display:none" width="17" height="17" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>
        </button>
        <button class="t-btn" onclick="jumpOut()" title="Jump to out-point">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor"><path d="M3 3.5 9.5 8 3 12.5z"/><rect x="11" y="3" width="2" height="10" rx="1"/></svg>
        </button>
        <div style="flex:1"></div>
        <div style="font:500 13px/1 'JetBrains Mono';color:#e7e1d6" id="transport-tc">0:00 <span style="color:#544f47">/ …</span></div>
      </div>

      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px">
        <span class="section-label" style="margin-bottom:0">Trim — clip window</span>
        <span style="font:500 11px/1 'JetBrains Mono';color:#e3a857" id="trim-range">
          {first.get('timestamp_start','')} → {first.get('timestamp_end','')} · {first.get('duration_seconds',0)}s
        </span>
      </div>
      <div id="trim-track">
        <div class="trim-grid"></div>
        <div id="trim-region" style="left:0%;width:100%"></div>
        <div id="trim-in-handle" style="left:0%"><div class="handle-bar"></div></div>
        <div id="trim-out-handle" style="left:100%"><div class="handle-bar"></div></div>
        <div id="playhead" style="left:0%"></div>
      </div>
      <div style="display:flex;justify-content:space-between;margin-top:9px">
        <span style="font:500 10px/1 'JetBrains Mono';color:#544f47">0:00</span>
        <span style="font:500 10px/1 'JetBrains Mono';color:#544f47" id="dur-label">…</span>
      </div>
    </div>

    <!-- meta + actions -->
    <div class="meta-panel">
      <div style="display:flex;align-items:center;gap:9px;margin-bottom:15px">
        <span class="{PRIO_MAP.get(first.get('priority','low'),'badge-sm badge-gray')}" id="meta-prio">{first.get('priority','low')} priority</span>
        <span style="font:500 11px/1 'JetBrains Mono';padding:5px 10px;border-radius:6px;background:#1c1915;color:#9a9388" id="meta-speaker">{first.get('speaker','Unknown')}</span>
      </div>
      <div style="font:400 22px/1.45 'Instrument Serif';font-style:italic;color:#f2ede3;margin-bottom:13px" id="meta-title">"{first.get('title','')}"</div>
      <p style="font:400 13.5px/1.7 'Hanken Grotesk';color:#9a9388;margin:0 0 22px" id="meta-desc">{first.get('description','')}</p>
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <button id="btn-approve" class="action-btn {'action-btn-green' if appr0=='approved' else ''}" onclick="approveClip()">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5 6.5 12 13 4.5"/></svg>
          Approve clip
        </button>
        <button id="btn-reject" class="action-btn {'action-btn-red' if appr0=='rejected' else ''}" onclick="rejectClip()">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>
          Reject
        </button>
        <div style="flex:1"></div>
        <button class="action-btn-recut" onclick="recutClip()">Re-cut</button>
        <button id="btn-export" class="action-btn-export" onclick="exportClip()">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 12.5v1.5h10v-1.5"/></svg>
          Export
        </button>
        {f'''<a id="btn-download" href="/download/clip/{first.get('suggested_filename','')}"
           download="{first.get('suggested_filename','')}"
           style="display:inline-flex;align-items:center;gap:8px;font:600 13px/1 'Hanken Grotesk';padding:11px 17px;border-radius:9px;border:1px solid rgba(227,168,87,.35);background:rgba(227,168,87,.12);color:#e3a857;text-decoration:none">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 13.5h10"/></svg>
          Download
        </a>''' if cut0 else ''}
      </div>
    </div>
  </div>
</div>

<script>
window.CLIPS_DATA    = {json.dumps(all_clips)};
window.CLIP_SESSION  = '{sel_session}';
window.CLIP_SRC_SECS = {src_secs};
window.CLIP_APPR     = {appr_js};
</script>"""

    return render(content, "clips", "Clip Review")


@app.route("/report")
def report():
    if not _check_auth():
        return _auth_required()
    master = REPORTS_DIR / "project1_report.md"
    if not master.exists():
        content = """
<div style="margin-bottom:24px"><div class="eyebrow">Export</div><h1 class="page-title">Master report</h1></div>
<div class="panel" style="padding:32px;text-align:center;color:#6b655c;font:500 13px/1 'JetBrains Mono'">No report yet — complete a pipeline run first.</div>"""
        return render(content, "report", "Master Report")

    sum_files   = list(SUMMARIES_DIR.glob("*_summary.json"))
    total_tokens = 0
    total_clips  = 0
    all_kp       = []
    all_clip_rows = ""
    exec_sum     = ""
    session_name = ""
    sentiment    = ""
    duration     = ""
    n_speakers   = 0

    for sf in sum_files:
        try:
            d = json.loads(sf.read_text())
            total_tokens += d.get("token_usage", 0)
            if not exec_sum:
                exec_sum    = d.get("executive_summary","")
                session_name = d.get("file", sf.stem.replace("_summary",""))
                sentiment    = d.get("sentiment","")
                duration     = d.get("duration_estimate","")
                n_speakers   = len(d.get("speakers_identified",[]))
            all_kp.extend(d.get("key_points",[]))
        except Exception:
            pass

    PRIO_MAP = {"high":"badge-sm badge-amber","medium":"badge-sm badge-blue","low":"badge-sm badge-gray"}
    for cf in sorted(CLIPS_DIR.glob("*_clips.json")):
        try:
            clips = json.loads(cf.read_text())
            total_clips += len(clips)
            for c in clips:
                p    = c.get("priority","low")
                pcls = PRIO_MAP.get(p,"badge-sm badge-gray")
                tc   = f"{c.get('timestamp_start','')}–{c.get('timestamp_end','')}"
                all_clip_rows += f"""
<div style="display:flex;align-items:center;gap:14px;padding:13px 16px;border-bottom:1px solid #1b1813">
  <span style="font:500 11px/1 'JetBrains Mono';color:#7c766c;flex:0 0 220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{c.get('suggested_filename','')}</span>
  <span style="font:500 13px/1.3 'Hanken Grotesk';color:#e7e1d6;flex:1">{c.get('title','')}</span>
  <span style="font:500 11px/1 'JetBrains Mono';color:#9a9388;flex:0 0 130px;text-align:right">{tc}</span>
  <span style="flex:0 0 60px;display:flex;justify-content:flex-end"><span class="{pcls}">{p}</span></span>
</div>"""
        except Exception:
            pass

    cost = total_tokens * 0.000003
    kp_html = "".join(f'<div style="display:flex;gap:12px;margin-bottom:13px"><span class="bullet-dot-amber" style="margin-top:8px"></span><span style="font:400 13.5px/1.65 \'Hanken Grotesk\';color:#cfc8bb">{p}</span></div>' for p in all_kp[:8])
    sent_color = {"positive":"#7fcf99","negative":"#ee9d8f","mixed":"#e3a857"}.get(sentiment,"#e7e1d6")
    gen_date   = time.strftime("%Y-%m-%d")

    content = f"""
<div style="margin-bottom:24px">
  <div class="eyebrow">Export</div>
  <h1 class="page-title">Master report</h1>
  <p class="page-sub">Auto-generated at the end of every pipeline run — one document across all processed sessions.</p>
</div>
<div class="report-body">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;border-bottom:1px solid #1b1813;padding-bottom:22px;margin-bottom:28px">
    <div>
      <div style="font:600 10px/1 'JetBrains Mono';letter-spacing:1.5px;color:#6b655c;text-transform:uppercase;margin-bottom:10px">Conference processing report</div>
      <h2 style="font:400 30px/1.1 'Instrument Serif';color:#f4f0e8;margin:0">{session_name}</h2>
    </div>
    <div style="text-align:right;font:500 11px/1.7 'JetBrains Mono';color:#6b655c">Generated {gen_date}<br>{len(sum_files)} session{"s" if len(sum_files)!=1 else ""}</div>
  </div>
  <div style="display:flex;gap:26px;margin-bottom:28px">
    <div><div style="font:600 9.5px/1 'JetBrains Mono';letter-spacing:1px;color:#6b655c;text-transform:uppercase;margin-bottom:7px">Duration</div><div style="font:500 14px/1 'Hanken Grotesk';color:#e7e1d6">{duration}</div></div>
    <div style="width:1px;background:#211e18"></div>
    <div><div style="font:600 9.5px/1 'JetBrains Mono';letter-spacing:1px;color:#6b655c;text-transform:uppercase;margin-bottom:7px">Sentiment</div><div style="font:500 14px/1 'Hanken Grotesk';color:{sent_color}">{sentiment.title()}</div></div>
    <div style="width:1px;background:#211e18"></div>
    <div><div style="font:600 9.5px/1 'JetBrains Mono';letter-spacing:1px;color:#6b655c;text-transform:uppercase;margin-bottom:7px">Speakers</div><div style="font:500 14px/1 'Hanken Grotesk';color:#e7e1d6">{n_speakers} identified</div></div>
    <div style="width:1px;background:#211e18"></div>
    <div><div style="font:600 9.5px/1 'JetBrains Mono';letter-spacing:1px;color:#6b655c;text-transform:uppercase;margin-bottom:7px">Clips</div><div style="font:500 14px/1 'Hanken Grotesk';color:#e7e1d6">{total_clips} found</div></div>
  </div>
  <p style="font:400 14.5px/1.75 'Hanken Grotesk';color:#cfc8bb;margin:0 0 30px">{exec_sum}</p>
  <div style="font:600 10px/1 'JetBrains Mono';letter-spacing:1.5px;color:#e3a857;text-transform:uppercase;margin-bottom:14px">Key points</div>
  <div style="margin-bottom:30px">{kp_html}</div>
  <div style="font:600 10px/1 'JetBrains Mono';letter-spacing:1.5px;color:#e3a857;text-transform:uppercase;margin-bottom:14px">Clips</div>
  <div style="border:1px solid #211e18;border-radius:11px;overflow:hidden;margin-bottom:30px">{all_clip_rows or '<div style="padding:16px;color:#544f47;font:500 12px/1 JetBrains Mono">No clips yet</div>'}</div>
  <div style="font:600 10px/1 'JetBrains Mono';letter-spacing:1.5px;color:#e3a857;text-transform:uppercase;margin-bottom:14px">Cost summary</div>
  <div class="cost-grid">
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">Sessions</span><span style="font:500 13px/1 'JetBrains Mono';color:#e7e1d6">{len(sum_files)}</span></div>
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">Clips identified</span><span style="font:500 13px/1 'JetBrains Mono';color:#e7e1d6">{total_clips}</span></div>
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">API tokens</span><span style="font:500 13px/1 'JetBrains Mono';color:#e7e1d6">{total_tokens:,}</span></div>
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">Estimated API cost</span><span style="font:500 13px/1 'JetBrains Mono';color:#e3a857">${cost:.4f}</span></div>
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">Transcription</span><span style="font:500 13px/1 'JetBrains Mono';color:#7fcf99">$0.00 · local</span></div>
    <div class="cost-cell"><span style="font:400 13px/1 'Hanken Grotesk';color:#9a9388">Video cutting</span><span style="font:500 13px/1 'JetBrains Mono';color:#7fcf99">$0.00 · local</span></div>
  </div>
</div>"""
    return render(content, "report", "Master Report")


# ── API endpoints ─────────────────────────────────────────────────────────────

@app.route("/video/<session>")
def serve_video(session):
    """Stream the source video with range-request support so <video> can seek."""
    if not _check_auth():
        return _auth_required()
    video = next(INPUT_DIR.glob(f"{session}.*"), None)
    if not video:
        return "Not found", 404

    file_size = video.stat().st_size
    range_header = request.headers.get("Range", None)

    mime = "video/mp4" if video.suffix.lower() in (".mp4", ".m4v") else "video/quicktime"

    if not range_header:
        return send_file(str(video), mimetype=mime)

    # Parse Range header: "bytes=start-end"
    byte_range = range_header.replace("bytes=", "")
    parts = byte_range.split("-")
    start = int(parts[0])
    end   = int(parts[1]) if parts[1] else file_size - 1
    end   = min(end, file_size - 1)
    length = end - start + 1

    with open(video, "rb") as f:
        f.seek(start)
        data = f.read(length)

    rv = Response(data, 206, mimetype=mime)
    rv.headers["Content-Range"]  = f"bytes {start}-{end}/{file_size}"
    rv.headers["Accept-Ranges"]  = "bytes"
    rv.headers["Content-Length"] = str(length)
    return rv


@app.route("/api/pipeline-status/<session>")
def api_pipeline_status(session):
    if not _check_auth():
        return _auth_required()
    with _pipeline_lock:
        job = _pipeline_jobs.get(session, {"status": "idle", "stage": None, "error": None})
    return jsonify(job)


@app.route("/api/status")
def api_status():
    wfs = _conductor_workflows(size=20)
    out = []
    for wf in wfs:
        tasks = wf.get("tasks", [])
        out.append({
            "session":    _wf_session(wf),
            "status":     wf.get("status"),
            "workflowId": wf.get("workflowId"),
            "tasks":      [{"name": t.get("taskDefName",""), "status": t.get("status","")} for t in tasks],
            "done":       _stage_index(tasks),
            "total":      len(tasks),
        })
    return jsonify(out)


@app.route("/api/set-approval/<session>/<int:clip_idx>", methods=["POST"])
def set_approval(session, clip_idx):
    if not _check_auth():
        return _auth_required()
    data = request.get_json(force=True)
    status = data.get("status","pending")
    approvals = _load_approvals()
    if session not in approvals:
        approvals[session] = {}
    approvals[session][str(clip_idx)] = status
    _save_approvals(approvals)
    return jsonify({"ok": True})


# ── in-memory export job store ────────────────────────────────────────────────
_export_jobs: dict = {}   # job_id -> {status, file, size, error}
_pipeline_jobs: dict = {}  # session -> {status, stage, error}
_pipeline_lock = threading.Lock()


def _run_pipeline_job(session: str, video_path: str):
    """Run all pipeline stages for one video in a background thread."""
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).parent))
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
            _pipeline_jobs[session] = {
                "status": "error",
                "stage": "failed",
                "error": traceback.format_exc()[-800:],
            }


def _cleanup_old_sessions():
    """Delete all files for sessions older than job_ttl_hours."""
    import time as _time
    ttl = _JOB_TTL_HOURS * 3600
    now = _time.time()
    dirs = [INPUT_DIR, TRANSCRIPTS_DIR, SUMMARIES_DIR, CLIPS_DIR, REPORTS_DIR]
    seen = set()
    for d in dirs:
        if not d.exists():
            continue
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


def _schedule_cleanup():
    import time as _time
    while True:
        _time.sleep(3600)
        try:
            _cleanup_old_sessions()
        except Exception:
            pass


def _run_export(job_id, cmd, out_path, out_name, session, clip_idx):
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, timeout=600)
        approvals = _load_approvals()
        if session not in approvals:
            approvals[session] = {}
        approvals[session][str(clip_idx)] = "approved"
        _save_approvals(approvals)
        _export_jobs[job_id] = {
            "status": "done",
            "ok": True,
            "file": out_name,
            "size": out_path.stat().st_size,
        }
    except subprocess.CalledProcessError as e:
        _export_jobs[job_id] = {
            "status": "done",
            "ok": False,
            "error": e.stderr.decode()[-400:],
        }
    except Exception as e:
        _export_jobs[job_id] = {"status": "done", "ok": False, "error": str(e)}


def _tc_to_seconds(tc: str) -> float:
    parts = str(tc).split(":")
    parts = [float(p) for p in parts]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return parts[0] * 60 + parts[1]


def _load_segments_for_session(session: str) -> list:
    transcript_json = TRANSCRIPTS_DIR / f"{session}.json"
    if not transcript_json.exists():
        return []
    try:
        data = json.loads(transcript_json.read_text())
        segs = data.get("segments", [])
        return sorted(segs, key=lambda s: s["start"])
    except Exception:
        return []


def _snap_to_segments(start_sec: float, end_sec: float, segments: list, lead_in: int = 1):
    if not segments:
        return (max(0.0, start_sec - 2), end_sec + 2)
    before = [i for i, s in enumerate(segments) if s["end"] <= start_sec]
    if before:
        lead_idx = max(0, before[-1] - lead_in + 1)
    else:
        lead_idx = 0
    snapped_start = segments[lead_idx]["start"]
    snapped_end = None
    for s in segments:
        if s["start"] <= end_sec <= s["end"]:
            snapped_end = s["end"]
            break
    if snapped_end is None:
        after = [s for s in segments if s["start"] > end_sec]
        snapped_end = after[0]["end"] if after else segments[-1]["end"]
    if snapped_end <= snapped_start:
        return (max(0.0, start_sec - 2), end_sec + 2)
    return (snapped_start, snapped_end)


@app.route("/api/export/<session>/<int:clip_idx>", methods=["POST"])
def api_export(session, clip_idx):
    clips_path = CLIPS_DIR / f"{session}_clips.json"
    if not clips_path.exists():
        return jsonify({"ok": False, "error": "clips not found"}), 404
    clips_data = json.loads(clips_path.read_text())
    if clip_idx >= len(clips_data):
        return jsonify({"ok": False, "error": "index out of range"}), 404
    clip = clips_data[clip_idx]

    data  = request.get_json(force=True) or {}
    start = data.get("start") or clip.get("timestamp_start", "")
    end   = data.get("end")   or clip.get("timestamp_end",   "")

    start_sec = _tc_to_seconds(start)
    end_sec   = _tc_to_seconds(end)

    segments = _load_segments_for_session(session)
    snapped_start, snapped_end = _snap_to_segments(start_sec, end_sec, segments)

    clip_dur  = snapped_end - snapped_start
    vfade_out = max(0.0, clip_dur - 0.5)
    afade_out = max(0.0, clip_dur - 0.4)

    video = next(INPUT_DIR.glob(f"{session}.*"), None)
    if not video:
        return jsonify({"ok": False, "error": f"source video not found for session '{session}'"}), 404

    import shutil
    ffmpeg_bin = shutil.which("ffmpeg") or str(Path.home() / "bin" / "ffmpeg")
    out_name   = clip.get("suggested_filename") or f"clip_{clip_idx+1:02d}_{session}.mp4"
    out_path   = CLIPS_DIR / out_name

    cmd = [
        ffmpeg_bin, "-y",
        "-i", str(video.resolve()),
        "-ss", str(snapped_start),
        "-to", str(snapped_end),
        "-vf", f"fade=t=in:st=0:d=0.5,fade=t=out:st={vfade_out:.3f}:d=0.5",
        "-af", f"afade=t=in:st=0:d=0.4,afade=t=out:st={afade_out:.3f}:d=0.4",
        "-c:v", "libx264", "-c:a", "aac",
        "-avoid_negative_ts", "make_zero",
        str(out_path.resolve()),
    ]

    job_id = str(uuid.uuid4())[:8]
    _export_jobs[job_id] = {"status": "running"}
    t = threading.Thread(target=_run_export, args=(job_id, cmd, out_path, out_name, session, clip_idx), daemon=True)
    t.start()
    return jsonify({"job_id": job_id})


@app.route("/api/export-status/<job_id>")
def api_export_status(job_id):
    job = _export_jobs.get(job_id)
    if not job:
        return jsonify({"status": "unknown"}), 404
    return jsonify(job)


@app.route("/api/clip-exists/<filename>")
def api_clip_exists(filename):
    safe = Path(filename).name
    return jsonify({"exists": (CLIPS_DIR / safe).exists()})


@app.route("/download/clip/<filename>")
def download_clip(filename):
    """Send a clip file as a browser download (saves to user's Downloads folder)."""
    if not _check_auth():
        return _auth_required()
    safe = Path(filename).name
    fpath = CLIPS_DIR / safe
    if not fpath.exists() or fpath.suffix.lower() not in (".mp4", ".mov", ".mkv"):
        return "Not found", 404
    return send_file(
        str(fpath.resolve()),
        mimetype="video/mp4",
        as_attachment=True,
        download_name=safe,
    )


@app.route("/downloads")
def downloads_page():
    """Page listing every cut clip across all sessions with download buttons."""
    if not _check_auth():
        return _auth_required()
    mp4s = sorted(CLIPS_DIR.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)

    if not mp4s:
        content = """
<div style="margin-bottom:24px"><div class="eyebrow">Downloads</div><h1 class="page-title">Clip downloads</h1></div>
<div class="panel" style="padding:32px;text-align:center;color:#6b655c;font:500 13px/1 'JetBrains Mono'">No clips cut yet — export clips from the Clips page first.</div>"""
        return render(content, "clips", "Downloads")

    rows = ""
    for f in mp4s:
        size_mb = f.stat().st_size / 1_048_576
        size_s  = f"{size_mb:.1f} MB"
        name    = f.name
        rows += f"""
<div style="display:flex;align-items:center;gap:16px;padding:14px 20px;border-bottom:1px solid #1b1813">
  <div class="thumb"><div class="thumb-play"><svg width="10" height="10" viewBox="0 0 12 12" fill="#5f5950"><path d="M3.5 2.2 10 6l-6.5 3.8z"/></svg></div></div>
  <div style="flex:1;min-width:0">
    <div style="font:600 13px/1.2 'Hanken Grotesk';color:#eae4d9;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{name}</div>
    <div style="font:500 11px/1 'JetBrains Mono';color:#6b655c;margin-top:6px">{size_s}</div>
  </div>
  <a href="/download/clip/{name}" download="{name}"
     style="display:inline-flex;align-items:center;gap:8px;font:600 13px/1 'Hanken Grotesk';padding:10px 16px;border-radius:9px;background:#e3a857;color:#1a1206;text-decoration:none;flex:0 0 auto">
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v8M5 7l3 3 3-3"/><path d="M3 13.5h10"/></svg>
    Download
  </a>
</div>"""

    content = f"""
<div style="margin-bottom:24px">
  <div class="eyebrow">Downloads</div>
  <h1 class="page-title">Clip downloads</h1>
  <p class="page-sub">All exported clips — click Download to save each one to your device.</p>
</div>
<div class="section-label">{len(mp4s)} clip{"s" if len(mp4s)!=1 else ""} ready</div>
<div class="panel-lg" style="overflow:hidden">{rows}</div>"""
    return render(content, "clips", "Downloads")


_cleanup_old_sessions()
threading.Thread(target=_schedule_cleanup, daemon=True).start()

if __name__ == "__main__":
    port = _cfg.get("flask_port", 5001)
    print(f"CUTROOM → http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
