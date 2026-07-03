"""Generate CUTROOM system documentation as a polished PDF."""

from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, KeepTogether,
)
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus.flowables import Flowable

W, H = A4

# ── palette ──────────────────────────────────────────────────────────────────
BG       = colors.HexColor("#0c0b0a")
SURFACE  = colors.HexColor("#15130f")
BORDER   = colors.HexColor("#211e18")
AMBER    = colors.HexColor("#e3a857")
GREEN    = colors.HexColor("#6fc28a")
BLUE     = colors.HexColor("#6fa8d6")
RED      = colors.HexColor("#e07a6a")
TEXT     = colors.HexColor("#f2ede3")
MUTED    = colors.HexColor("#8f897e")
DIM      = colors.HexColor("#6b655c")
DIMMER   = colors.HexColor("#3a352e")
WHITE    = colors.white

# ── styles ────────────────────────────────────────────────────────────────────
SS = getSampleStyleSheet()

def s(name, **kw):
    base = kw.pop("parent", "Normal")
    return ParagraphStyle(name, parent=SS[base], **kw)

H1    = s("H1",    fontSize=26, leading=32, textColor=TEXT,  fontName="Helvetica-Bold",
          spaceBefore=0, spaceAfter=8)
H2    = s("H2",    fontSize=15, leading=20, textColor=AMBER, fontName="Helvetica-Bold",
          spaceBefore=18, spaceAfter=6)
H3    = s("H3",    fontSize=11, leading=15, textColor=TEXT,  fontName="Helvetica-Bold",
          spaceBefore=12, spaceAfter=4)
BODY  = s("Body",  fontSize=9,  leading=15, textColor=colors.HexColor("#cfc8bb"),
          fontName="Helvetica", spaceAfter=6, alignment=TA_JUSTIFY)
MONO  = s("Mono",  fontSize=8,  leading=13, textColor=colors.HexColor("#9cc4e6"),
          fontName="Courier", spaceAfter=4)
SMALL = s("Small", fontSize=7.5,leading=11, textColor=DIM,   fontName="Helvetica")
LABEL = s("Label", fontSize=7,  leading=9,  textColor=AMBER, fontName="Helvetica-Bold",
          spaceAfter=3, charSpace=1.5)
SUB   = s("Sub",   fontSize=8.5,leading=13, textColor=MUTED, fontName="Helvetica")
QUOTE = s("Quote", fontSize=9.5,leading=15, textColor=colors.HexColor("#e7e1d6"),
          fontName="Helvetica-Oblique", leftIndent=14, spaceAfter=6)

# ── custom flowables ───────────────────────────────────────────────────────────
class ColorRect(Flowable):
    def __init__(self, w, h, fill, radius=3):
        super().__init__()
        self.w, self.h, self.fill, self.radius = w, h, fill, radius
    def draw(self):
        self.canv.setFillColor(self.fill)
        self.canv.roundRect(0, 0, self.w, self.h, self.radius, fill=1, stroke=0)

class AmberRule(Flowable):
    def __init__(self, w=None):
        super().__init__()
        self._w = w
    def wrap(self, aw, ah):
        self.width = self._w or aw
        self.height = 2
        return self.width, self.height
    def draw(self):
        self.canv.setFillColor(AMBER)
        self.canv.rect(0, 0, self.width, 2, fill=1, stroke=0)

class StageChip(Flowable):
    STAGES = [
        ("T", "Transcribe", GREEN),
        ("S", "Summarize",  AMBER),
        ("I", "Identify",   AMBER),
        ("C", "Cut",        BLUE),
        ("R", "Report",     MUTED),
    ]
    def __init__(self):
        super().__init__()
    def wrap(self, aw, ah):
        self.width = aw
        self.height = 28
        return self.width, self.height
    def draw(self):
        c = self.canv
        step = self.width / len(self.STAGES)
        for i, (letter, label, col) in enumerate(self.STAGES):
            x = i * step
            # arrow body
            c.setFillColor(colors.HexColor("#1a1712"))
            c.setStrokeColor(BORDER)
            c.setLineWidth(0.5)
            c.roundRect(x+2, 2, step-8, 24, 4, fill=1, stroke=1)
            # chip color bar
            c.setFillColor(col)
            c.roundRect(x+2, 2, 5, 24, 2, fill=1, stroke=0)
            # letter
            c.setFillColor(col)
            c.setFont("Helvetica-Bold", 8)
            c.drawString(x+10, 10, letter)
            # label
            c.setFillColor(MUTED)
            c.setFont("Helvetica", 6.5)
            c.drawString(x+20, 10, label)
            # arrow connector
            if i < len(self.STAGES)-1:
                c.setFillColor(DIMMER)
                c.setFont("Helvetica", 9)
                c.drawString(x + step - 8, 9, "›")

def code_block(txt):
    lines = txt.strip().split("\n")
    paras = [Paragraph(ln.replace(" ", "&nbsp;").replace("<","&lt;"), MONO) for ln in lines]
    bg = ColorRect(W - 40*mm, len(lines)*13 + 16, colors.HexColor("#0e0c0a"), radius=5)
    tbl = Table([[bg], *[[p] for p in paras]], colWidths=[W-40*mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#0e0c0a")),
        ("BOX",        (0,0), (-1,-1), 0.5, BORDER),
        ("ROUNDEDCORNERS", [5]),
        ("LEFTPADDING",  (0,0), (-1,-1), 10),
        ("RIGHTPADDING", (0,0), (-1,-1), 10),
        ("TOPPADDING",   (0,0), (0,0), 8),
        ("BOTTOMPADDING",(0,-1),(-1,-1), 8),
        ("TOPPADDING",   (0,1), (-1,-1), 1),
        ("BOTTOMPADDING",(0,1), (-1,-2), 1),
    ]))
    # simpler: just a table with background
    rows = [[Paragraph(ln.replace(" ", "&nbsp;").replace("<","&lt;"), MONO)] for ln in lines]
    tbl2 = Table(rows, colWidths=[W-40*mm])
    tbl2.setStyle(TableStyle([
        ("BACKGROUND",   (0,0),(-1,-1), colors.HexColor("#0e0c0a")),
        ("BOX",          (0,0),(-1,-1), 0.5, BORDER),
        ("LEFTPADDING",  (0,0),(-1,-1), 12),
        ("RIGHTPADDING", (0,0),(-1,-1), 12),
        ("TOPPADDING",   (0,0),(-1,-1), 2),
        ("BOTTOMPADDING",(0,0),(-1,-1), 2),
        ("TOPPADDING",   (0,0),(0,0),   8),
        ("BOTTOMPADDING",(0,-1),(-1,-1),8),
    ]))
    return tbl2

def info_table(rows, col_w=None):
    col_w = col_w or [55*mm, W-40*mm-55*mm]
    tbl = Table(
        [[Paragraph(f'<font color="#e3a857"><b>{k}</b></font>', SMALL),
          Paragraph(v, BODY)] for k, v in rows],
        colWidths=col_w,
    )
    tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0,0),(-1,-1), colors.HexColor("#100e0c")),
        ("BOX",          (0,0),(-1,-1), 0.5, BORDER),
        ("INNERGRID",    (0,0),(-1,-1), 0.3, BORDER),
        ("LEFTPADDING",  (0,0),(-1,-1), 10),
        ("RIGHTPADDING", (0,0),(-1,-1), 10),
        ("TOPPADDING",   (0,0),(-1,-1), 7),
        ("BOTTOMPADDING",(0,0),(-1,-1), 7),
        ("VALIGN",       (0,0),(-1,-1), "TOP"),
    ]))
    return tbl

def badge(txt, col):
    return Paragraph(
        f'<font color="{col.hexval() if hasattr(col,"hexval") else col}"><b>[{txt}]</b></font>',
        SMALL
    )

def bullet(txt, col=AMBER):
    return Paragraph(f'<font color="{col.hexval() if hasattr(col,"hexval") else "#e3a857"}">•</font>  {txt}', BODY)

def sp(h=6):
    return Spacer(1, h)

def section_label(txt):
    return Paragraph(txt.upper(), LABEL)

# ── page template ─────────────────────────────────────────────────────────────
def on_page(canvas, doc):
    canvas.saveState()
    # dark background
    canvas.setFillColor(BG)
    canvas.rect(0, 0, W, H, fill=1, stroke=0)
    # left accent stripe
    canvas.setFillColor(AMBER)
    canvas.rect(0, 0, 3, H, fill=1, stroke=0)
    # footer
    canvas.setFillColor(DIM)
    canvas.setFont("Courier", 7)
    canvas.drawString(20*mm, 10*mm, "CUTROOM · Conference Video Processor")
    canvas.drawRightString(W-14*mm, 10*mm, f"Page {doc.page}")
    canvas.restoreState()

# ── build ─────────────────────────────────────────────────────────────────────
out_path = "/Users/yashwanth/VideoClipping/CUTROOM_Documentation.pdf"
doc = SimpleDocTemplate(
    out_path,
    pagesize=A4,
    leftMargin=20*mm, rightMargin=14*mm,
    topMargin=16*mm,  bottomMargin=18*mm,
)

story = []

# ═══════════════════════════════════════════════════════════════════════════════
# COVER
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Spacer(1, 30),
    AmberRule(),
    sp(10),
    Paragraph("CUTROOM", s("cvr1", fontSize=46, leading=50, textColor=TEXT, fontName="Helvetica-Bold")),
    Paragraph("Conference Video Processor", s("cvr2", fontSize=18, leading=24, textColor=AMBER, fontName="Helvetica")),
    sp(6),
    Paragraph("Complete System Documentation", s("cvr3", fontSize=11, leading=14, textColor=MUTED, fontName="Helvetica")),
    sp(20),
    AmberRule(),
    sp(14),
    Paragraph(
        "A fully local, privacy-first video processing pipeline that transcribes conference recordings "
        "with Whisper, summarises them with Claude, automatically identifies the most valuable clip "
        "moments, cuts them with FFmpeg, and presents everything in a dark-theme browser dashboard — "
        "all orchestrated by Netflix's Conductor workflow engine.",
        s("cvrb", fontSize=10.5, leading=17, textColor=colors.HexColor("#cfc8bb"),
          fontName="Helvetica", alignment=TA_JUSTIFY)
    ),
    sp(20),
    info_table([
        ("Stack",       "Python 3.9 · OpenAI Whisper · Anthropic Claude Sonnet · FFmpeg · Flask · Conductor OSS"),
        ("Privacy",     "Video never leaves your machine. Only text transcripts are sent to the Anthropic API."),
        ("Dashboard",   "http://localhost:5001  (start with: python3 dashboard.py)"),
        ("Workers",     "python3 workers.py  (start before submitting workflows)"),
        ("Conductor",   "java -jar conductor-lite.jar  (workflow orchestration on :8000)"),
    ]),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# TABLE OF CONTENTS (manual)
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("Contents", H1),
    AmberRule(80*mm),
    sp(14),
]
toc_items = [
    ("1", "System Architecture",             "How all the components fit together"),
    ("2", "The Five-Stage Pipeline",          "What happens to your video, step by step"),
    ("3", "Stage 1 — Transcription",          "Whisper converts audio to timestamped text"),
    ("4", "Stage 2 — Summarisation",          "Claude reads the transcript and extracts meaning"),
    ("5", "Stage 3 — Clip Identification",    "How Claude decides which moments to clip"),
    ("6", "Stage 4 — Video Cutting",          "FFmpeg cuts the source video precisely"),
    ("7", "Stage 5 — Report Generation",      "Aggregated report across all sessions"),
    ("8", "Conductor Orchestration",          "How workflows are tracked and retried"),
    ("9", "The Dashboard — Feature by Feature","Every page and control explained"),
    ("10","File & Data Layout",               "Where every file lives on disk"),
    ("11","Privacy & Cost Model",             "What leaves the machine, what stays local"),
    ("12","Troubleshooting",                  "Common issues and how to fix them"),
]
for num, title, desc in toc_items:
    story.append(
        Paragraph(
            f'<font color="#e3a857"><b>{num}.</b></font>  '
            f'<font color="#f2ede3"><b>{title}</b></font>  '
            f'<font color="#6b655c">— {desc}</font>',
            s("toc", fontSize=9, leading=16, fontName="Helvetica")
        )
    )
story.append(PageBreak())

# ═══════════════════════════════════════════════════════════════════════════════
# 1. ARCHITECTURE
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("1. System Architecture", H1),
    AmberRule(),
    sp(10),
    Paragraph(
        "CUTROOM is made of four independent processes that communicate through files on disk and "
        "Conductor's REST API. Nothing is tightly coupled — you can restart any single component "
        "without losing work, because every stage reads from and writes to named files keyed by "
        "session name.",
        BODY
    ),
    sp(8),
    StageChip(),
    sp(10),
    info_table([
        ("conductor-lite.jar",
         "The workflow engine (Netflix OSS). Runs on port 8000. Tracks which tasks are "
         "queued, running, completed, or failed. Provides retry logic and a REST API."),
        ("workers.py",
         "A long-running Python process that polls Conductor for tasks and executes them. "
         "Contains all five worker functions decorated with @worker_task."),
        ("dashboard.py",
         "A Flask web server on port 5001. Reads output files directly from disk and polls "
         "Conductor's /workflow/search API every 3 seconds to show live status."),
        ("pipeline.py",
         "A CLI tool for manually triggering a workflow. The dashboard also triggers "
         "workflows via /trigger-upload/<session> after a file upload completes."),
    ]),
    sp(10),
    Paragraph("Data flow", H3),
    Paragraph(
        "Large data (transcripts, summaries, clip lists) never passes through Conductor — "
        "Conductor's task I/O can't handle 15 KB+ payloads reliably. Instead, workers write "
        "output to disk and the next worker reads from disk. Conductor only passes lightweight "
        "metadata: the session name and video path.",
        BODY
    ),
    code_block(
        "Conductor task I/O (lightweight):\n"
        "  → session_name: 'keynote_ai_summit'\n"
        "  → video_path:   '/…/input/keynote_ai_summit.mp4'\n"
        "\n"
        "Disk (where the real data lives):\n"
        "  transcripts/keynote_ai_summit.txt          ← Stage 1 writes\n"
        "  summaries/keynote_ai_summit_summary.json   ← Stage 2 writes\n"
        "  clips/keynote_ai_summit_clips.json         ← Stage 3 writes\n"
        "  clips/clip_01_*.mp4  …  clip_05_*.mp4     ← Stage 4 writes\n"
        "  reports/keynote_ai_summit_report.txt       ← Stage 5 writes"
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 2. THE PIPELINE
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("2. The Five-Stage Pipeline", H1),
    AmberRule(),
    sp(10),
    Paragraph(
        "When you upload a video and click Run (or drop a file on the Files page), the dashboard "
        "POSTs to Conductor's /workflow endpoint with the workflow name "
        "'conference_video_pipeline' (version 2). Conductor queues five tasks in sequence. "
        "workers.py polls Conductor every 100 ms, picks up each task as soon as it's scheduled, "
        "executes it, and reports the result back to Conductor.",
        BODY
    ),
    sp(8),
]

pipeline_data = [
    ["Stage", "Task name", "What it does", "Input", "Output"],
    ["1 — T", "transcribe_video",     "Convert audio → text with Whisper",         "video_path",   ".txt transcript"],
    ["2 — S", "summarize_transcript", "Send transcript to Claude, get JSON summary","session_name", "_summary.json"],
    ["3 — I", "identify_clips",       "Claude picks top 5 clip moments",           "session_name", "_clips.json"],
    ["4 — C", "cut_video_clips",      "FFmpeg cuts each clip from source video",    "session_name", "clip_NN_*.mp4"],
    ["5 — R", "generate_report",      "Aggregate all sessions into master report",  "session_name", "_report.txt + project1_report.md"],
]
col_w = [22*mm, 40*mm, 60*mm, 28*mm, 42*mm]
pt = Table(pipeline_data, colWidths=col_w)
pt.setStyle(TableStyle([
    ("BACKGROUND",   (0,0),(-1,0),  colors.HexColor("#1a1712")),
    ("BACKGROUND",   (0,1),(-1,-1), colors.HexColor("#100e0c")),
    ("TEXTCOLOR",    (0,0),(-1,0),  AMBER),
    ("TEXTCOLOR",    (0,1),(-1,-1), colors.HexColor("#cfc8bb")),
    ("FONTNAME",     (0,0),(-1,0),  "Helvetica-Bold"),
    ("FONTNAME",     (0,1),(-1,-1), "Helvetica"),
    ("FONTSIZE",     (0,0),(-1,-1), 7.5),
    ("LEADING",      (0,0),(-1,-1), 11),
    ("BOX",          (0,0),(-1,-1), 0.5, BORDER),
    ("INNERGRID",    (0,0),(-1,-1), 0.3, BORDER),
    ("LEFTPADDING",  (0,0),(-1,-1), 8),
    ("RIGHTPADDING", (0,0),(-1,-1), 8),
    ("TOPPADDING",   (0,0),(-1,-1), 6),
    ("BOTTOMPADDING",(0,0),(-1,-1), 6),
    ("VALIGN",       (0,0),(-1,-1), "TOP"),
    ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#100e0c"), colors.HexColor("#0e0c0a")]),
]))
story += [pt, sp(10),
    Paragraph(
        "Each stage is idempotent — it checks whether its output file already exists before running. "
        "This means you can re-trigger a workflow after a crash and it will skip completed stages "
        "automatically, starting from where it left off.",
        BODY
    ),
    Paragraph(
        "Multiple sessions run independently. Session A's Stage 2 can be running in parallel with "
        "Session B's Stage 4 — there is no global lock.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 3. TRANSCRIPTION
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("3. Stage 1 — Transcription", H1),
    AmberRule(),
    sp(8),
    section_label("How it works"),
    Paragraph(
        "transcribe.py uses OpenAI's Whisper model running entirely on your machine. "
        "No audio ever leaves your device. Whisper internally calls FFmpeg to decode the video's "
        "audio track before processing — that's why FFmpeg must be on your PATH.",
        BODY
    ),
    sp(6),
    code_block(
        "import whisper\n"
        "model = whisper.load_model('base')   # ~145 MB, loaded once\n"
        "result = model.transcribe(video_path, verbose=False)\n"
        "# result contains:\n"
        "#   'text'     – full transcript as a single string\n"
        "#   'segments' – list of {start, end, text} dicts with timestamps\n"
        "#   'language' – detected language code"
    ),
    sp(6),
    section_label("Whisper models"),
    info_table([
        ("tiny",   "39 MB  · fastest · lowest accuracy · good for testing"),
        ("base",   "145 MB · fast    · decent accuracy · default in config.json"),
        ("small",  "461 MB · medium  · good accuracy   · recommended for production"),
        ("medium", "1.4 GB · slow    · high accuracy"),
        ("large",  "2.9 GB · slowest · best accuracy   · ~real-time speed on M-series Mac"),
    ], col_w=[30*mm, W-40*mm-30*mm]),
    sp(6),
    Paragraph(
        "Change the model in config.json: set \"whisper_model\": \"small\" (or any of the above). "
        "The model downloads automatically on first use.",
        BODY
    ),
    sp(6),
    section_label("Output files"),
    info_table([
        ("transcripts/<session>.txt",  "Plain text of the full transcript. Read by Stage 2 and Stage 3."),
        ("transcripts/<session>.json", "JSON with per-segment timestamps — {start, end, text} list."),
    ]),
    sp(6),
    section_label("Skip logic"),
    Paragraph(
        "If both .txt and .json already exist for a session, Stage 1 returns immediately without "
        "re-running Whisper. This is critical for long videos — you don't want to re-transcribe "
        "a 2-hour keynote after a Stage 3 failure.",
        BODY
    ),
    sp(6),
    section_label("Segment timestamps"),
    Paragraph(
        "Whisper returns word-level or segment-level timestamps depending on model size. "
        "These are stored in the JSON file. Stage 3 (clip identification) asks Claude to "
        "reference these timestamps when specifying where clips start and end.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 4. SUMMARISATION
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("4. Stage 2 — Summarisation", H1),
    AmberRule(),
    sp(8),
    section_label("How it works"),
    Paragraph(
        "summarize.py reads the .txt transcript from disk and sends it to Claude "
        "(claude-sonnet-4-6) via the Anthropic API. The transcript can be up to 80,000 "
        "characters (~20,000 tokens) in a single call. For longer transcripts it splits into "
        "chunks and merges the results.",
        BODY
    ),
    sp(6),
    section_label("System prompt"),
    Paragraph(
        "The system prompt instructs Claude to act as a professional conference analyst and "
        "never invent content not present in the transcript. It is told to preserve speaker "
        "names and exact quotes.",
        BODY
    ),
    sp(6),
    section_label("What Claude is asked to extract"),
    ]
summary_fields = [
    ("executive_summary",       "3–5 sentence overview of the session"),
    ("key_points",              "Bulleted list of the most important ideas discussed"),
    ("decisions_and_actions",   "Any decisions made or action items assigned"),
    ("notable_quotes",          "Direct quotes with their MM:SS timestamp"),
    ("speakers_identified",     "Names of speakers, or 'Unknown Speaker N' if unnamed"),
    ("sentiment",               "Overall tone: positive / neutral / mixed / negative"),
    ("topics",                  "Keywords and topic tags for the session"),
    ("duration_estimate",       "Human-readable duration estimate (e.g. '48 minutes')"),
    ("token_usage",             "Total API tokens used — shown in the report's cost grid"),
]
for field, desc in summary_fields:
    story.append(Paragraph(f'<font color="#e3a857"><b>{field}</b></font>  — {desc}', SUB))

story += [
    sp(8),
    section_label("Output files"),
    info_table([
        ("summaries/<session>_summary.json", "Structured JSON with all fields above. Read by Stage 3 and the Report page."),
        ("summaries/<session>_summary.md",   "Human-readable Markdown version. Not used by the pipeline."),
    ]),
    sp(6),
    section_label("Chunking for long transcripts"),
    Paragraph(
        "If the transcript is longer than 80,000 characters, summarize.py splits it at newline "
        "boundaries and calls Claude once per chunk. The executive summary and sentiment come "
        "from the first chunk; key points, decisions, quotes, speakers, and topics are merged "
        "across all chunks using dict.fromkeys() to deduplicate.",
        BODY
    ),
    sp(6),
    section_label("Retry logic"),
    Paragraph(
        "Each Claude call is retried up to 3 times with a 2-second delay between attempts. "
        "If Claude returns a response wrapped in markdown code fences (```json ... ```), the "
        "fences are stripped before JSON parsing.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 5. CLIP IDENTIFICATION
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("5. Stage 3 — Clip Identification", H1),
    AmberRule(),
    sp(8),
    section_label("What this stage does"),
    Paragraph(
        "This is the core intelligence of the pipeline. identify_clips.py sends both the full "
        "transcript (up to 60,000 chars) and the Stage 2 summary JSON to Claude and asks it to "
        "act as a professional video editor's assistant, identifying the top N moments worth "
        "preserving as standalone clips.",
        BODY
    ),
    sp(6),
    section_label("How Claude decides what to clip"),
    Paragraph(
        "Claude is given the full transcript text with timestamps. It reads the summary to understand "
        "the overall context and most important themes, then searches the transcript for moments that "
        "satisfy one of these labels:",
        BODY
    ),
    ]
clip_types = [
    ("key_moment",    "A pivotal, high-value moment that captures the core argument or insight"),
    ("notable_quote", "A standalone quotable line — powerful, memorable, or shareable"),
    ("decision",      "A moment where a clear decision or commitment is stated"),
    ("qa",            "A strong question-and-answer exchange with standalone value"),
    ("introduction",  "The speaker's intro — useful as a standalone context clip"),
    ("closing",       "Closing statement or call to action"),
]
for label, desc in clip_types:
    story.append(Paragraph(f'<font color="#6fa8d6"><b>{label}</b></font>  — {desc}', SUB))

story += [
    sp(8),
    section_label("The prompt Claude receives"),
    Paragraph(
        "Claude is given the number of clips to identify (from config.json, default 5), "
        "the full transcript, and the summary JSON. It is instructed to return a JSON array only — "
        "no explanation, no markdown. Each element of the array must contain:",
        BODY
    ),
    code_block(
        "[\n"
        "  {\n"
        '    "clip_number":        1,\n'
        '    "label":              "notable_quote",\n'
        '    "title":              "Fear Itself",\n'
        '    "description":        "Why this clip matters (one sentence)",\n'
        '    "timestamp_start":    "00:02:14",\n'
        '    "timestamp_end":      "00:02:52",\n'
        '    "duration_seconds":   38,\n'
        '    "speaker":            "Franklin D. Roosevelt",\n'
        '    "priority":           "high",\n'
        '    "suggested_filename": "clip_01_fear_itself.mp4"\n'
        "  },\n"
        "  …\n"
        "]"
    ),
    sp(6),
    section_label("Priority ranking"),
    Paragraph(
        "Claude assigns a priority of high / medium / low to each clip based on:",
        BODY
    ),
    bullet("How quotable or self-contained the moment is out of context"),
    bullet("Whether it captures a decision, key insight, or emotional peak"),
    bullet("Whether it can stand alone without needing surrounding context to make sense"),
    bullet("The speaker's prominence in the session"),
    sp(6),
    section_label("Timestamp accuracy"),
    Paragraph(
        "Whisper's segment timestamps are embedded in the transcript text that Claude reads. "
        "Claude is instructed to use these exact timestamps for start and end, but it may adjust "
        "slightly to include a natural lead-in or trailing pause. The trim handles in the Clip "
        "Review UI let you fine-tune the in/out points before exporting.",
        BODY
    ),
    sp(6),
    section_label("Configuring clip count"),
    Paragraph(
        "Edit max_clips_per_session in config.json to change how many clips Claude identifies "
        "per session. Default is 5. Setting it higher gives more options to review but uses "
        "more API tokens and increases Stage 4 processing time.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 6. VIDEO CUTTING
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("6. Stage 4 — Video Cutting", H1),
    AmberRule(),
    sp(8),
    section_label("How it works"),
    Paragraph(
        "cut_clips.py reads the clips JSON from Stage 3 and calls FFmpeg once per clip, "
        "using the start/end timestamps to extract each segment from the source video. "
        "All cutting is done locally — no video data leaves your machine.",
        BODY
    ),
    sp(6),
    code_block(
        "ffmpeg \\\n"
        "  -i 'input/session.mp4'          # source video\n"
        "  -ss 00:02:14                     # seek to start\n"
        "  -to 00:02:52                     # cut at end\n"
        "  -c:v libx264                     # re-encode video (H.264)\n"
        "  -c:a aac                         # re-encode audio (AAC)\n"
        "  -avoid_negative_ts make_zero     # fix timestamp issues\n"
        "  'clips/clip_01_fear_itself.mp4'"
    ),
    sp(6),
    section_label("Re-encoding vs stream copy"),
    Paragraph(
        "The pipeline re-encodes (libx264 + aac) rather than stream-copying because stream "
        "copy can leave frames before the cut point or produce files that don't seek cleanly "
        "in browsers. Re-encoding guarantees a clean I-frame at the start of every clip.",
        BODY
    ),
    sp(6),
    section_label("Custom trim via the dashboard"),
    Paragraph(
        "In the Clip Review UI you can drag the amber in/out handles on the trim track. "
        "When you click Export, the dashboard sends the adjusted timestamps to "
        "/api/export/<session>/<clip_idx>, which runs FFmpeg with those new times instead "
        "of Claude's original suggestion.",
        BODY
    ),
    sp(6),
    section_label("Output files"),
    info_table([
        ("clips/<suggested_filename>.mp4",  "The cut clip. Filename comes from Claude's suggestion in Stage 3."),
        ("clips/<session>_commands.sh",     "Shell script with all FFmpeg commands — useful for re-running manually."),
    ]),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 7. REPORT
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("7. Stage 5 — Report Generation", H1),
    AmberRule(),
    sp(8),
    Paragraph(
        "report.py reads all summary JSON files and all clip JSON files in the summaries/ and "
        "clips/ directories and produces two outputs:",
        BODY
    ),
    info_table([
        ("Per-session report",  "reports/<session>_report.txt — plain text summary of one session. "
                                "Generated at Stage 5 of that session's workflow."),
        ("Master report",       "reports/project1_report.md — aggregates every processed session. "
                                "Regenerated at the end of every workflow run, so it always reflects "
                                "all sessions processed so far."),
    ]),
    sp(6),
    Paragraph(
        "The master report is what the Report page in the dashboard displays. It always shows "
        "all sessions — adding a new session doesn't replace the old content, it appends.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 8. CONDUCTOR
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("8. Conductor Orchestration", H1),
    AmberRule(),
    sp(8),
    section_label("What Conductor does"),
    Paragraph(
        "Conductor (Netflix OSS) is a workflow engine that manages task queues, retries, "
        "timeouts, and state persistence. When you submit a workflow, Conductor stores its "
        "state in memory and exposes it via a REST API. If workers.py crashes and restarts, "
        "Conductor re-queues any in-progress tasks automatically after a timeout.",
        BODY
    ),
    sp(6),
    section_label("Workflow definition"),
    Paragraph(
        "The workflow 'conference_video_pipeline' version 2 is registered in conductor_setup.py. "
        "It defines five SIMPLE tasks in sequence. Each task has a timeout of 3600 seconds (1 hour) "
        "and 3 retry attempts with a 30-second delay.",
        BODY
    ),
    sp(6),
    section_label("Polling model"),
    Paragraph(
        "workers.py uses the conductor-python SDK's TaskHandler with a thread pool. Each worker "
        "function is decorated with @worker_task(task_definition_name='...'). The SDK polls "
        "Conductor's /tasks/poll endpoint every ~100 ms per task type and calls the decorated "
        "function when a task is available.",
        BODY
    ),
    sp(6),
    section_label("Key Conductor API endpoints used by the dashboard"),
    info_table([
        ("POST /api/workflow",
         "Trigger a new workflow run. Body: {name, version, input: {video_path, session_name}}"),
        ("GET /api/workflow/search",
         "List recent workflow runs with status and task details. Dashboard polls this every 3s."),
        ("GET /api/workflow/{id}",
         "Get full details of one workflow including per-task status and output."),
        ("GET /api/metadata/taskdefs",
         "Health-check used by pipeline.py to detect if Conductor is running."),
    ]),
    sp(6),
    section_label("Fallback: local mode"),
    Paragraph(
        "If Conductor is not running when you use pipeline.py --all, it detects this and falls "
        "back to running all five stages in-process sequentially. The dashboard does not have "
        "this fallback — it always submits to Conductor.",
        BODY
    ),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 9. DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("9. The Dashboard — Feature by Feature", H1),
    AmberRule(),
    sp(8),
    Paragraph(
        "The dashboard is a Flask app (dashboard.py) running on port 5001. It uses Jinja2 "
        "render_template_string with Markup() for HTML-safe injection. All pages are server-side "
        "rendered; JavaScript is used only for live polling, drag interactions, and video playback.",
        BODY
    ),
    sp(8),

    Paragraph("Overview page  /", H2),
    info_table([
        ("4-stat grid",
         "Sessions total · Completed · Clips Found · Running Now. These numbers update every "
         "3 seconds via polling /api/status from JavaScript."),
        ("Active pipeline card",
         "Shows the currently RUNNING workflow with a 5-stage progress bar. Each bar fills "
         "when its task status becomes COMPLETED. Only appears when a workflow is running."),
        ("Recent sessions table",
         "Lists the last 20 workflows sorted by start time, showing T/S/I/C/R stage chips, "
         "a progress bar (N/5 stages), and a status badge."),
    ]),

    Paragraph("Files page  /files", H2),
    info_table([
        ("Drag-and-drop upload zone",
         "Drop .mp4, .mov, .mkv, or .avi files. Multiple files at once are supported. "
         "Uses XMLHttpRequest to POST to /upload with progress tracking. After each file "
         "uploads, it automatically calls /trigger-upload/<session> to start the pipeline."),
        ("T/S/I/C/R stage chips",
         "Per-file chips showing which stages are complete. T=Transcribe (green if .txt exists), "
         "S=Summarize (green if _summary.json exists), I=Identify (green if _clips.json exists), "
         "C=Cut (green if any clip .mp4 exists), R=Report."),
        ("Run button",
         "Re-triggers the pipeline for a specific file via /trigger/<session>. Useful if a "
         "stage failed and you want to re-run from the beginning."),
    ]),

    Paragraph("Summaries page  /summaries", H2),
    info_table([
        ("Collapsible cards",
         "One card per processed session. Click the header or › arrow to expand. The first "
         "card is open by default. Each card remembers its open/closed state via JS."),
        ("2-column expanded layout",
         "Left column: Key Points (amber bullet dots). Right column: Decisions & Actions "
         "(blue bullet dots) + Speakers list."),
        ("Executive summary",
         "Full-width at the top of the expanded section. Claude's 3–5 sentence overview."),
        ("Notable quotes",
         "2-column grid of amber-left-bordered quote blocks with italic Instrument Serif text "
         "and the MM:SS timestamp below each quote."),
        ("Topic chips",
         "Claude's keyword tags shown in the collapsed header — useful for quick scanning."),
        ("Processing placeholders",
         "Sessions that have a video in input/ but no summary yet show a spinner card with "
         "'Processing' in blue."),
    ]),

    Paragraph("Clips page  /clips?session=<name>", H2),
    info_table([
        ("Session tabs",
         "Amber-highlighted tabs at the top — one per session that has a _clips.json file. "
         "Switching tabs navigates to /clips?session=<name>, showing that session's clips and "
         "loading the correct source video. Each tab shows the clip count badge."),
        ("Left clip list",
         "Numbered list of all clips identified by Claude. Each row shows title, timecode "
         "range, duration, and an approval badge (Review / Approved / Rejected). "
         "Click a row to load that clip in the right panel."),
        ("Real video preview",
         "An HTML5 <video> element served from /video/<session> with HTTP Range request "
         "support for seeking. The video loads the source file and seeks to the clip's "
         "in-point on selection."),
        ("Play/Pause",
         "The amber play button and clicking the video itself toggle playback. While playing, "
         "the video automatically loops back to the in-point when it reaches the out-point."),
        ("Jump to In / Jump to Out",
         "Transport buttons that seek the video exactly to the trim handle positions."),
        ("Trim track",
         "A draggable timeline showing the full source video. The amber region highlights "
         "the current clip window. Drag the left handle to move the in-point, drag the right "
         "handle to move the out-point. Clicking anywhere else on the track seeks the video."),
        ("Approve / Reject",
         "Toggle buttons that mark a clip's status. State is persisted in clip_approvals.json "
         "on disk and shown as a badge in the left list. Approve auto-sets when you Export."),
        ("Export button",
         "Calls /api/export/<session>/<idx> with the current trim positions. Flask runs FFmpeg "
         "server-side and returns {ok: true} on success. Button shows 'Exporting…' during "
         "the cut, then 'Exported' or an error message."),
        ("Re-cut",
         "Resets the approval status back to 'Review' so you can adjust and export again."),
    ]),

    Paragraph("Report page  /report", H2),
    info_table([
        ("Master report",
         "Reads project1_report.md and all _summary.json files to render a live view. "
         "Always reflects all sessions — not just the most recent."),
        ("Cost grid",
         "2-column grid showing: sessions count, clips found, total API tokens used, "
         "estimated cost (tokens × $0.000003), transcription cost ($0.00 local), "
         "video cutting cost ($0.00 local)."),
        ("Key points",
         "Combined key points from all sessions with amber bullet dots."),
        ("Clips table",
         "All identified clips across all sessions with filename, title, timecode range, "
         "and priority badge."),
    ]),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 10. FILE LAYOUT
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("10. File & Data Layout", H1),
    AmberRule(),
    sp(8),
    code_block(
        "/Users/yashwanth/VideoClipping/conference-processor/\n"
        "│\n"
        "├── config.json              # all settings (API key, model, paths, ports)\n"
        "├── conductor_setup.py       # registers task defs + workflow with Conductor\n"
        "├── workers.py               # long-running Conductor worker process\n"
        "├── dashboard.py             # Flask web server (port 5001)\n"
        "├── pipeline.py              # CLI trigger tool\n"
        "│\n"
        "├── transcribe.py            # Stage 1: Whisper wrapper\n"
        "├── summarize.py             # Stage 2: Claude summarisation\n"
        "├── identify_clips.py        # Stage 3: Claude clip identification\n"
        "├── cut_clips.py             # Stage 4: FFmpeg wrapper\n"
        "├── report.py                # Stage 5: report generator\n"
        "│\n"
        "├── clip_approvals.json      # persists approve/reject state from the UI\n"
        "│\n"
        "├── input/                   # drop .mp4/.mov files here\n"
        "│   └── session_name.mp4\n"
        "│\n"
        "├── transcripts/             # Stage 1 output\n"
        "│   ├── session_name.txt\n"
        "│   └── session_name.json\n"
        "│\n"
        "├── summaries/               # Stage 2 output\n"
        "│   ├── session_name_summary.json\n"
        "│   └── session_name_summary.md\n"
        "│\n"
        "├── clips/                   # Stage 3 + 4 output\n"
        "│   ├── session_name_clips.json\n"
        "│   ├── session_name_commands.sh\n"
        "│   ├── clip_01_short_title.mp4\n"
        "│   └── … clip_05_*.mp4\n"
        "│\n"
        "├── reports/                 # Stage 5 output\n"
        "│   ├── session_name_report.txt\n"
        "│   └── project1_report.md   ← master report (all sessions)\n"
        "│\n"
        "└── logs/\n"
        "    ├── transcription.log\n"
        "    ├── summarization.log\n"
        "    └── clips.log"
    ),
    sp(6),
    Paragraph("Key config.json settings", H3),
    info_table([
        ("whisper_model",          "tiny / base / small / medium / large  (default: base)"),
        ("max_clips_per_session",  "How many clips Claude identifies per session  (default: 5)"),
        ("flask_port",             "Dashboard port  (default: 5001)"),
        ("conductor.server_url",   "Conductor REST API base URL  (default: http://localhost:8000/api)"),
        ("anthropic_api_key",      "Your Anthropic API key (or set ANTHROPIC_API_KEY env var)"),
    ]),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 11. PRIVACY & COST
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("11. Privacy & Cost Model", H1),
    AmberRule(),
    sp(8),
    section_label("What leaves your machine"),
    ]
privacy_rows = [
    ("Video files",   "NEVER",  "All video processing (transcription, FFmpeg cutting) is 100% local."),
    ("Audio",         "NEVER",  "Whisper processes audio in-memory. No audio is transmitted."),
    ("Transcripts",   "YES",    "The plain-text transcript is sent to the Anthropic API for Stage 2 and 3."),
    ("Summary JSON",  "YES",    "The Stage 2 JSON summary is included in the Stage 3 clip-ID prompt."),
    ("Clip MP4s",     "NEVER",  "Cut clips are stored locally only. Never uploaded anywhere."),
]
pr = Table(
    [["Data", "Leaves machine?", "Notes"]] + privacy_rows,
    colWidths=[30*mm, 30*mm, W-40*mm-60*mm]
)
pr.setStyle(TableStyle([
    ("BACKGROUND",   (0,0),(-1,0),  colors.HexColor("#1a1712")),
    ("BACKGROUND",   (0,1),(-1,-1), colors.HexColor("#100e0c")),
    ("TEXTCOLOR",    (0,0),(-1,0),  AMBER),
    ("TEXTCOLOR",    (1,1),(1,-1),  GREEN),
    ("TEXTCOLOR",    (1,3),(1,3),   RED),
    ("TEXTCOLOR",    (1,4),(1,4),   RED),
    ("TEXTCOLOR",    (0,1),( 0,-1), colors.HexColor("#cfc8bb")),
    ("TEXTCOLOR",    (2,1),( 2,-1), DIM),
    ("FONTNAME",     (0,0),(-1,-1), "Helvetica"),
    ("FONTNAME",     (0,0),(-1,0),  "Helvetica-Bold"),
    ("FONTNAME",     (1,1),(1,-1),  "Helvetica-Bold"),
    ("FONTSIZE",     (0,0),(-1,-1), 8),
    ("BOX",          (0,0),(-1,-1), 0.5, BORDER),
    ("INNERGRID",    (0,0),(-1,-1), 0.3, BORDER),
    ("LEFTPADDING",  (0,0),(-1,-1), 8),
    ("RIGHTPADDING", (0,0),(-1,-1), 8),
    ("TOPPADDING",   (0,0),(-1,-1), 6),
    ("BOTTOMPADDING",(0,0),(-1,-1), 6),
]))
story += [pr, sp(10)]
story += [
    section_label("Estimated API cost"),
    info_table([
        ("Typical 1-hour keynote",
         "~15,000 tokens total (Stage 2 + Stage 3). At $3/M input + $15/M output = ~$0.05 per session."),
        ("20-minute session",
         "~5,000 tokens = ~$0.015 per session."),
        ("Transcription",
         "$0.00 — Whisper is local, no cloud API."),
        ("Video cutting",
         "$0.00 — FFmpeg is local."),
        ("Conductor",
         "$0.00 — open-source, self-hosted."),
    ]),
    PageBreak(),
]

# ═══════════════════════════════════════════════════════════════════════════════
# 12. TROUBLESHOOTING
# ═══════════════════════════════════════════════════════════════════════════════
story += [
    Paragraph("12. Troubleshooting", H1),
    AmberRule(),
    sp(8),
    info_table([
        ("'ffmpeg not found' during transcription",
         "Whisper calls ffmpeg as a subprocess. Make sure ~/bin/ffmpeg exists and is executable. "
         "The fix in transcribe.py injects ~/bin into os.environ['PATH'] at import time."),
        ("Clips page shows 'No clips yet' after processing",
         "The clip JSON exists per session. Use the session tabs at the top of /clips to "
         "switch to the correct session. The URL is /clips?session=<session_name>."),
        ("Old session data disappears after new upload",
         "It doesn't — all output is keyed by session name (the video filename stem). "
         "Switching sessions in the UI's tabs shows all sessions independently."),
        ("Stage 3 fails with 'Expecting value: line 1 column 1'",
         "Claude returned an empty or markdown-wrapped response. The code strips ```json``` "
         "fences automatically. If it still fails, check logs/clips.log for the raw response."),
        ("Workers show as FAILED in Conductor",
         "Check logs/ directory for the specific error. Common causes: missing API key "
         "(set ANTHROPIC_API_KEY env var or put it in config.json), video file moved, "
         "or Whisper model not downloaded yet."),
        ("Dashboard shows '0 Running, 0 Completed'",
         "Either Conductor is not running (start it with java -jar conductor-lite.jar) or "
         "workers.py is not running. Both must be running for the pipeline to work."),
        ("Video won't play in Clip Review",
         "The browser needs HTTP Range request support to seek into a large file. This is "
         "implemented in the /video/<session> Flask route. If using Firefox and it fails, "
         "try Chrome or Safari."),
        ("Pipeline triggers but nothing happens",
         "Make sure workers.py is running in a separate terminal before submitting workflows. "
         "The workflow will sit in SCHEDULED state in Conductor indefinitely until a worker "
         "picks it up."),
        ("Re-transcribing to improve accuracy",
         "Delete transcripts/<session>.txt and transcripts/<session>.json, then re-run. "
         "The pipeline will redo Stage 1 from scratch while skipping Stage 2 and beyond "
         "if their outputs still exist."),
        ("Changing clip count mid-session",
         "Update max_clips_per_session in config.json. Delete clips/<session>_clips.json "
         "and re-trigger. Stage 3 will re-run and identify the new count."),
    ]),
    sp(10),
    section_label("Startup checklist"),
    Paragraph("Run these in separate terminals before using the dashboard:", BODY),
    code_block(
        "# Terminal 1 — Conductor\n"
        "cd ~/VideoClipping\n"
        "~/java/jdk-21.0.5+11/bin/java -jar conductor-lite.jar\n"
        "\n"
        "# Terminal 2 — Workers\n"
        "cd ~/VideoClipping/conference-processor\n"
        "python3 workers.py\n"
        "\n"
        "# Terminal 3 — Dashboard\n"
        "cd ~/VideoClipping/conference-processor\n"
        "python3 dashboard.py\n"
        "\n"
        "# Then open: http://localhost:5001"
    ),
    sp(14),
    AmberRule(),
    sp(8),
    Paragraph(
        "CUTROOM Conference Video Processor · Built with Whisper · Claude Sonnet · FFmpeg · Conductor OSS",
        s("footer_c", fontSize=7.5, textColor=DIM, fontName="Helvetica", alignment=TA_CENTER)
    ),
]

doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
print(f"PDF written to {out_path}")
