"""
Unified Final Submission Generator (DOCX + PDF).
Generates:
  - Submission/Final_Assignment.docx
  - Submission/Final_Assignment.pdf
  - Submission/Bojja_Sai_Megha_Varshini_GITAM_2023000925.pdf

Reads real content directly from:
  - Section_B_Answers/Q4-Q20.md
  - Section_B_Answers/Behavioral_Answers.md
  - Section_B_Answers/Technical_Article.md
  - Q1/Q2/Q3 real JSON test reports (when present)
Never fabricates test results, links, consent, or screenshots.
"""

import json
import re
import shutil
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Image,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = ROOT / "Submission"
SUBMISSION_DIR.mkdir(parents=True, exist_ok=True)

PDF_NAMED_PATH = SUBMISSION_DIR / "Bojja_Sai_Megha_Varshini_GITAM_2023000925.pdf"
PDF_GENERIC_PATH = SUBMISSION_DIR / "Final_Assignment.pdf"
DOCX_PATH = SUBMISSION_DIR / "Final_Assignment.docx"

NAVY = colors.HexColor("#0F2942")
BLUE = colors.HexColor("#1D5B8E")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748B")
CODE_BG = colors.HexColor("#F1F5F9")
ALERT_BG = colors.HexColor("#FEF3C7")
ALERT_BORDER = colors.HexColor("#D97706")
BORDER_GRAY = colors.HexColor("#CBD5E1")

# Editable URL placeholders (replace ONLY with your real verified URLs!)
DRIVE_LINKS = {
    "Q1": "[INSERT REAL Q1 GOOGLE DRIVE FOLDER LINK]",
    "Q2": "[INSERT REAL Q2 GOOGLE DRIVE FOLDER LINK]",
    "Q3": "[INSERT REAL Q3 GOOGLE DRIVE FOLDER LINK]",
    "Q23": "[INSERT REAL Q23 GOOGLE DRIVE VIDEO LINK]",
}


def load_json_safe(path: Path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def parse_md_blocks(md_text: str):
    """Lightweight Markdown -> structured blocks parser (headings, code fences, tables, lists, paragraphs)."""
    lines = md_text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Code fence
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(code_lines), lang))
            i += 1
            continue

        # Horizontal rule
        if stripped in ("---", "***", "___"):
            blocks.append(("hr", ""))
            i += 1
            continue

        # Headings
        if stripped.startswith("# "):
            blocks.append(("h1", stripped[2:].strip()))
            i += 1
            continue
        if stripped.startswith("## "):
            blocks.append(("h2", stripped[3:].strip()))
            i += 1
            continue
        if stripped.startswith("### "):
            blocks.append(("h3", stripped[4:].strip()))
            i += 1
            continue

        # Blockquote
        if stripped.startswith("> "):
            quote_lines = []
            while i < len(lines) and lines[i].strip().startswith("> "):
                quote_lines.append(lines[i].strip()[2:])
                i += 1
            blocks.append(("quote", " ".join(quote_lines)))
            continue

        # Markdown table
        if stripped.startswith("|") and stripped.endswith("|"):
            table_rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_str = lines[i].strip().strip("|")
                cells = [c.strip() for c in row_str.split("|")]
                # Skip separator row (---)
                if not all(re.match(r"^:?-{2,}:?$", c) for c in cells):
                    table_rows.append(cells)
                i += 1
            if table_rows:
                blocks.append(("table", table_rows))
            continue

        # Bullet list
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ul", items))
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            blocks.append(("ol", items))
            continue

        # Paragraph
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt.startswith("#")
                or nxt.startswith("```")
                or nxt.startswith("> ")
                or nxt.startswith("|")
                or nxt in ("---", "***")
                or re.match(r"^[-*]\s+", nxt)
                or re.match(r"^\d+\.\s+", nxt)
            ):
                break
            para_lines.append(nxt)
            i += 1
        blocks.append(("p", " ".join(para_lines)))

    return blocks


def md_inline_to_rl(text: str) -> str:
    """Convert inline markdown (**bold**, *italic*, `code`, URLs) to ReportLab XML markup safely."""
    s = escape(text)
    # Code spans
    s = re.sub(r"`([^`]+)`", r'<font face="Courier" size="8.2" color="#0F2942">\1</font>', s)
    # Bold
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    # Italic
    s = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", s)
    # Plain URLs to clickable links
    s = re.sub(
        r"(https?://[^\s<>),]+)",
        r'<link href="\1" color="#1D5B8E"><u>\1</u></link>',
        s,
    )
    return s


def strip_md_inline(text: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return s


def add_page_number_footer(canvas, doc):
    canvas.saveState()
    page_num = canvas.getPageNumber()
    canvas.setStrokeColor(BORDER_GRAY)
    canvas.setLineWidth(0.5)
    canvas.line(doc.leftMargin, 0.55 * inch, A4[0] - doc.rightMargin, 0.55 * inch)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(doc.leftMargin, 0.38 * inch, "Frugal Testing – AI-Native Software Engineer Intern | Bojja Sai Megha Varshini (2023000925)")
    canvas.drawRightString(A4[0] - doc.rightMargin, 0.38 * inch, f"Page {page_num}")
    canvas.restoreState()


def build_styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("TitleCustom", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=NAVY, spaceAfter=8, alignment=0),
        "subtitle": ParagraphStyle("SubCustom", parent=base["Normal"], fontName="Helvetica", fontSize=11.5, leading=16, textColor=BLUE, spaceAfter=14),
        "h1": ParagraphStyle("H1Custom", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=NAVY, spaceBefore=14, spaceAfter=6, keepWithNext=True),
        "h2": ParagraphStyle("H2Custom", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=BLUE, spaceBefore=10, spaceAfter=4, keepWithNext=True),
        "h3": ParagraphStyle("H3Custom", parent=base["Heading3"], fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=SLATE, spaceBefore=7, spaceAfter=3, keepWithNext=True),
        "body": ParagraphStyle("BodyCustom", parent=base["Normal"], fontName="Helvetica", fontSize=8.9, leading=12.4, textColor=colors.HexColor("#1E293B"), spaceAfter=4),
        "quote": ParagraphStyle("QuoteCustom", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=8.7, leading=12, textColor=colors.HexColor("#92400E"), backColor=ALERT_BG, borderPadding=6, borderWidth=0.6, borderColor=ALERT_BORDER, spaceBefore=4, spaceAfter=7),
        "code": ParagraphStyle("CodeCustom", fontName="Courier", fontSize=7.4, leading=9.8, textColor=colors.HexColor("#0F172A"), backColor=CODE_BG, borderPadding=6, borderWidth=0.5, borderColor=BORDER_GRAY, spaceBefore=3, spaceAfter=6),
        "cell": ParagraphStyle("CellCustom", fontName="Helvetica", fontSize=8.3, leading=11, textColor=colors.HexColor("#1E293B")),
        "cell_head": ParagraphStyle("CellHead", fontName="Helvetica-Bold", fontSize=8.4, leading=11, textColor=colors.white),
    }


def wrap_code_block(text: str, width: int = 92) -> str:
    out_lines = []
    for raw_line in text.splitlines():
        if len(raw_line) <= width:
            out_lines.append(raw_line)
        else:
            indent = len(raw_line) - len(raw_line.lstrip(" "))
            wrapped = textwrap.wrap(
                raw_line,
                width=width,
                subsequent_indent=" " * (indent + 2),
                break_long_words=False,
                break_on_hyphens=False,
            )
            out_lines.extend(wrapped if wrapped else [raw_line])
    return "\n".join(out_lines)


def render_md_to_story(story, md_text: str, styles, skip_first_h1: bool = True):
    blocks = parse_md_blocks(md_text)
    skipped = False
    for blk in blocks:
        kind = blk[0]
        if kind == "h1":
            if skip_first_h1 and not skipped:
                skipped = True
                continue
            story.append(Paragraph(md_inline_to_rl(blk[1]), styles["h1"]))
        elif kind == "h2":
            story.append(Paragraph(md_inline_to_rl(blk[1]), styles["h2"]))
        elif kind == "h3":
            story.append(Paragraph(md_inline_to_rl(blk[1]), styles["h3"]))
        elif kind == "p":
            story.append(Paragraph(md_inline_to_rl(blk[1]), styles["body"]))
        elif kind == "quote":
            story.append(Paragraph(md_inline_to_rl(blk[1]), styles["quote"]))
        elif kind == "hr":
            story.append(Spacer(1, 2))
            story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER_GRAY, spaceAfter=4))
        elif kind == "code":
            story.append(Preformatted(wrap_code_block(blk[1], width=94), styles["code"]))
        elif kind == "ul":
            items = [ListItem(Paragraph(md_inline_to_rl(x), styles["body"]), leftIndent=12) for x in blk[1]]
            story.append(ListFlowable(items, bulletType="bullet", bulletFontSize=7, spaceAfter=3))
        elif kind == "ol":
            items = [ListItem(Paragraph(md_inline_to_rl(x), styles["body"]), leftIndent=12) for x in blk[1]]
            story.append(ListFlowable(items, bulletType="1", spaceAfter=4))
        elif kind == "table":
            rows = blk[1]
            data = []
            for r_idx, row in enumerate(rows):
                st = styles["cell_head"] if r_idx == 0 else styles["cell"]
                data.append([Paragraph(md_inline_to_rl(c), st) for c in row])
            tbl = Table(data, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                        ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(tbl)
            story.append(Spacer(1, 6))


def generate_pdf():
    styles = build_styles()
    doc = SimpleDocTemplate(
        str(PDF_NAMED_PATH),
        pagesize=A4,
        leftMargin=0.62 * inch,
        rightMargin=0.62 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.7 * inch,
        title="Frugal Testing – AI-Native Software Engineer Intern Assignment",
        author="Bojja Sai Megha Varshini",
    )
    story = []

    # Cover Page
    story.append(Spacer(1, 0.7 * inch))
    story.append(Paragraph("FRUGAL TESTING × BUILDNEXTECH", styles["subtitle"]))
    story.append(Paragraph("AI-Native Software Engineer Intern<br/>Assignment 5 – Unified Final Submission", styles["title"]))
    story.append(HRFlowable(width="100%", thickness=2, color=NAVY, spaceBefore=6, spaceAfter=18))

    profile_rows = [
        ["Field", "Candidate Details"],
        ["Full Name", "Bojja Sai Megha Varshini"],
        ["College / University", "GITAM University"],
        ["Degree", "B.Tech – Computer Science and Engineering"],
        ["Roll Number", "2023000925"],
        ["Country", "India"],
        ["Preferred Language", "Python"],
        ["Browser Automation", "Playwright (Chromium + CDP)"],
        ["API Framework", "Python Requests / Node.js Express"],
        ["IDE", "VS Code / Antigravity"],
        ["Email / Phone", "[ADD EMAIL]  |  [ADD PHONE]"],
        ["LinkedIn / GitHub", "[ADD LINKEDIN LINK]  |  https://github.com/2023000925"],
    ]
    cov_tbl = Table(
        [[Paragraph(md_inline_to_rl(c), styles["cell_head"] if i == 0 else styles["cell"]) for c in r] for i, r in enumerate(profile_rows)],
        colWidths=[2.0 * inch, 5.0 * inch],
    )
    cov_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(cov_tbl)
    story.append(Spacer(1, 0.25 * inch))

    # Real test execution summary table (only if reports exist)
    test_summary = load_json_safe(ROOT / "Documentation" / "latest_test_summary.json")
    if test_summary:
        story.append(Paragraph("Verified Local Test Execution Summary", styles["h2"]))
        ts_rows = [["Task", "Suite Name", "Result", "Duration (s)"]]
        for item in test_summary:
            ts_rows.append([item["id"], item["name"], item["status"], str(item["duration_seconds"])])
        ts_tbl = Table(
            [[Paragraph(md_inline_to_rl(c), styles["cell_head"] if i == 0 else styles["cell"]) for c in r] for i, r in enumerate(ts_rows)],
            colWidths=[0.6 * inch, 4.3 * inch, 0.9 * inch, 1.2 * inch],
        )
        ts_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BLUE),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0FDF4")]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(ts_tbl)
        story.append(Spacer(1, 0.15 * inch))

    story.append(
        Paragraph(
            "<b>Submission Status Note:</b> All code suites (Q1, Q2, Q3) were built and executed locally. "
            "Placeholders marked <code>[CONFIRM / EDIT]</code>, <code>[ADD ...]</code>, or <code>[INSERT REAL ...]</code> "
            "must be filled by the candidate with genuine personal confirmations, links, social screenshots, "
            "and Google Drive URLs prior to final submission.",
            styles["quote"],
        )
    )
    story.append(PageBreak())

    # SECTION 0
    story.append(Paragraph("Section 0: Pre-Evaluation Disclosures & Alignment", styles["h1"]))
    story.append(
        Paragraph(
            "Mandatory disclosures from the original assignment PDF. Consent, CTC, and relocation fields are intentionally left as explicit candidate confirmation placeholders.",
            styles["quote"],
        )
    )
    disclosures = [
        ("1. Consent to sign a 30-month bond (including 12-month internship):", "[CONFIRM / EDIT: YES / NO — candidate must confirm personally before submission]"),
        ("2. Submitting assignment comfortably with this bond:", "[CONFIRM / EDIT: YES / NO — candidate must confirm personally]"),
        ("3. Stipend and CTC details received:", "[CONFIRM / EDIT: State Yes/No and insert exact stipend/CTC details received from placement cell]"),
        ("4. Willingness to relocate to Gachibowli, Hyderabad:", "[CONFIRM / EDIT: YES / NO — candidate must confirm personally]"),
        (
            "5. Motivation to pursue an AI-Native Software Engineering role:",
            "I enjoy building practical software while learning how to verify and secure AI-assisted code rigorously. In my academic projects (including OpsPulse and MERN stack applications), AI speeds up prototyping, while structured debugging, automation, and testing ensure systems behave reliably under real-world edge cases.",
        ),
        (
            "6. Why join a software testing firm like Frugal Testing:",
            "Frugal Testing bridges software development, QA automation, performance engineering, and modern AI-native workflows. Joining gives me hands-on exposure to production-grade testing practices, reliable delivery pipelines, and engineering discipline around quality, security, and scalability.",
        ),
    ]
    for q, a in disclosures:
        story.append(Paragraph(f"<b>{escape(q)}</b>", styles["body"]))
        story.append(Paragraph(md_inline_to_rl(a), styles["body"]))
        story.append(Spacer(1, 2))

    # SECTION A (Exact mandated layout from PDF page 3)
    story.append(HRFlowable(width="100%", thickness=1, color=NAVY, spaceBefore=10, spaceAfter=8))
    story.append(Paragraph("Section A: Practical Anti-AI Engineering & Automation", styles["h1"]))

    sec_a_items = [
        (
            "Q1. Dynamic HTML5 Canvas State Drifts & Asynchronous Race Interceptions",
            DRIVE_LINKS["Q1"],
            "Complete raw source code scripts for Q1 (`app/ws_server.py`, `app/index.html`, `automation/fibonacci_jitter.py`, `automation/circuit_breaker.py`, `automation/canvas_controller.py`, `tests/test_q1_canvas.py`, config, reports, screenshots) and one single, sequentially combined workflow video.",
            ROOT / "Q1_Canvas_Automation" / "reports" / "q1_execution_report.json",
        ),
        (
            "Q2. Cryptographic Replay Testing, Stateful Nonces & Hash-Chain API Chaining",
            DRIVE_LINKS["Q2"],
            "Complete raw source code scripts for Q2 (`server/server.js`, `server/package.json`, `config/q2_protocol.json`, `tests/test_q2_replay_security.py`, reports, audit log — excluding `node_modules`) and one single, sequentially combined workflow video.",
            ROOT / "Q2_API_Security" / "reports" / "q2_replay_report.json",
        ),
        (
            "Q3. Sealed Closed-Boundary Shadow DOM Pathfinding & Accessibility Tree Refactoring",
            DRIVE_LINKS["Q3"],
            "Complete engineering artifacts/scripts for Q3 (`app/index.html`, `prompts/accessibility_locator_system_prompt.md`, `tests/test_q3_shadow_dom.py`, reports, screenshots) and one single, sequentially combined workflow video.",
            ROOT / "Q3_Shadow_DOM" / "reports" / "q3_shadow_dom_report.json",
        ),
    ]

    for title, link, contents, report_path in sec_a_items:
        story.append(Paragraph(md_inline_to_rl(f"**{title}**"), styles["h2"]))
        story.append(Paragraph(f"<b>Google Drive Folder Link:</b> {escape(link)}", styles["body"]))
        story.append(Paragraph(md_inline_to_rl(f"**Folder Contents:** {contents}"), styles["body"]))
        rpt = load_json_safe(report_path)
        if rpt:
            if "transition" in rpt:
                summary_line = (
                    f"Measured Execution Evidence — Gray→Active Detected: {rpt['transition']['sawGrayLoading']} | "
                    f"Active Pixel Samples: {rpt['transition']['activePixelSamples']} | "
                    f"Drag X: {rpt['interaction']['drag_dx']}px | "
                    f"Action Latency: {rpt['action_latency_ms']} ms (30–100ms target met: {rpt['within_target_30_100_ms']}) | "
                    f"Stale Frames Rejected: {rpt['canvas_meta']['staleFramesRejected']} | "
                    f"CDP Frames Observed: {rpt['cdp_frames_observed']}"
                )
            elif "replay_put_status" in rpt:
                summary_line = (
                    f"Measured Execution Evidence — First PUT: HTTP {rpt['first_put_status']} | "
                    f"Replay PUT: HTTP {rpt['replay_put_status']} ({rpt['replay_body'].get('error')}) | "
                    f"Replay Elapsed: {rpt['replay_elapsed_ms']} ms (<=150ms: {rpt['within_150ms_window']})"
                )
            else:
                summary_line = (
                    f"Measured Execution Evidence — Open Click: {rpt['open_branch_click']['status']} | "
                    f"DOM Locator on Closed Root: {rpt['dom_locator_on_closed_result']['status']} | "
                    f"AXTree Fallback on Closed Root: {rpt['axtree_click_on_closed_result']['status']} | "
                    f"Ambiguous Fallback: {rpt['ambiguous_fallback_result']['status']} "
                    f"({rpt['ambiguous_fallback_result']['fallback']})"
                )
            story.append(Preformatted(wrap_code_block(summary_line, width=92), styles["code"]))
        story.append(Spacer(1, 3))

    # Embed verified screenshots from Q1 & Q3 (visual proof)
    for img_path, caption in [
        (ROOT / "Q1_Canvas_Automation" / "screenshots" / "q1_after_interaction.png", "Q1 Screenshot: Canvas after rAF detection & Hover → Drag 15px X → Click"),
        (ROOT / "Q1_Canvas_Automation" / "screenshots" / "q1_error_boundary_scientific.png", "Q1 Screenshot: Error boundary rejecting malformed scientific notation (1e+7)"),
        (ROOT / "Q3_Shadow_DOM" / "reports" / "q3_shadow_dom_demo.png", "Q3 Screenshot: 3-level Open/Closed Shadow DOM & semantic role resolution"),
    ]:
        if img_path.exists():
            story.append(Image(str(img_path), width=5.6 * inch, height=3.1 * inch, kind="proportional"))
            story.append(Paragraph(f"<i>{escape(caption)}</i>", styles["cell"]))
            story.append(Spacer(1, 6))

    story.append(PageBreak())

    # SECTION B: Q4–Q20
    story.append(Paragraph("Section B: Core Competencies, AI Reasoning & Scenarios (Q4–Q20)", styles["h1"]))
    render_md_to_story(story, (ROOT / "Section_B_Answers" / "Q4-Q20.md").read_text(encoding="utf-8"), styles)

    story.append(PageBreak())

    # Behavioral & Fit Evaluation
    story.append(Paragraph("Behavioral & Fit Evaluation (Psychological Alignment Profiles)", styles["h1"]))
    render_md_to_story(story, (ROOT / "Section_B_Answers" / "Behavioral_Answers.md").read_text(encoding="utf-8"), styles)

    story.append(PageBreak())

    # Q21 Technical Article
    story.append(Paragraph("Q21. Professional Technical Article", styles["h1"]))
    render_md_to_story(story, (ROOT / "Section_B_Answers" / "Technical_Article.md").read_text(encoding="utf-8"), styles, skip_first_h1=False)

    story.append(PageBreak())

    # Q22 Portfolio & Social Engagement
    story.append(Paragraph("Q22. Profile & Technical Portfolio Compilation", styles["h1"]))
    render_md_to_story(story, (ROOT / "Portfolio" / "candidate_details.md").read_text(encoding="utf-8"), styles)
    story.append(Paragraph("Social Engagement Targets & Screenshot Evidence Placeholders", styles["h2"]))
    render_md_to_story(story, (ROOT / "Portfolio" / "social_engagement_checklist.md").read_text(encoding="utf-8"), styles)

    # Automatically embed any genuine social screenshots the candidate places in Portfolio/screenshots/
    social_imgs = sorted((ROOT / "Portfolio" / "screenshots").glob("*.png")) + sorted(
        (ROOT / "Portfolio" / "screenshots").glob("*.jpg")
    )
    if social_imgs:
        story.append(Paragraph("Attached Social Engagement Screenshots", styles["h2"]))
        for img_path in social_imgs:
            story.append(Image(str(img_path), width=5.4 * inch, height=3.0 * inch, kind="proportional"))
            story.append(Paragraph(f"<i>{escape(img_path.name)}</i>", styles["cell"]))
            story.append(Spacer(1, 5))

    story.append(PageBreak())

    # Q23 Video CV Presentation
    story.append(Paragraph("Q23. Video Evaluation Presentation (Video CV)", styles["h1"]))
    story.append(Paragraph(f"<b>Google Drive Video Link:</b> {escape(DRIVE_LINKS['Q23'])}", styles["body"]))
    story.append(Paragraph("<b>Recommended Filename:</b> <code>Bojja_Sai_Megha_Varshini_GITAM_2023000925_Q23_VideoCV.mp4</code>", styles["body"]))
    render_md_to_story(story, (ROOT / "Portfolio" / "video_cv_script.md").read_text(encoding="utf-8"), styles)

    doc.build(story, onFirstPage=add_page_number_footer, onLaterPages=add_page_number_footer)
    shutil.copy2(PDF_NAMED_PATH, PDF_GENERIC_PATH)
    print(f"[OK] Generated PDF: {PDF_NAMED_PATH}")
    print(f"[OK] Copied PDF:    {PDF_GENERIC_PATH}")


def set_cell_shading(cell, hex_color: str):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def add_docx_footer(section):
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("Frugal Testing – AI-Native Software Engineer Intern  |  Bojja Sai Megha Varshini (2023000925)  |  Page ")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(100, 116, 139)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    p._p.append(fld)


def render_md_to_docx(doc: Document, md_text: str, skip_first_h1: bool = True):
    blocks = parse_md_blocks(md_text)
    skipped = False
    for blk in blocks:
        kind = blk[0]
        if kind == "h1":
            if skip_first_h1 and not skipped:
                skipped = True
                continue
            doc.add_heading(strip_md_inline(blk[1]), level=1)
        elif kind == "h2":
            doc.add_heading(strip_md_inline(blk[1]), level=2)
        elif kind == "h3":
            doc.add_heading(strip_md_inline(blk[1]), level=3)
        elif kind == "p":
            doc.add_paragraph(strip_md_inline(blk[1]))
        elif kind == "quote":
            p = doc.add_paragraph()
            r = p.add_run(strip_md_inline(blk[1]))
            r.italic = True
            r.font.color.rgb = RGBColor(146, 64, 14)
        elif kind == "hr":
            doc.add_paragraph("─" * 60).runs[0].font.color.rgb = RGBColor(203, 213, 225)
        elif kind == "code":
            p = doc.add_paragraph()
            r = p.add_run(blk[1])
            r.font.name = "Consolas"
            r.font.size = Pt(8.5)
            p_pr = p._p.get_or_add_pPr()
            p_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="F1F5F9"/>'))
        elif kind == "ul":
            for item in blk[1]:
                doc.add_paragraph(strip_md_inline(item), style="List Bullet")
        elif kind == "ol":
            for item in blk[1]:
                doc.add_paragraph(strip_md_inline(item), style="List Number")
        elif kind == "table":
            rows = blk[1]
            t = doc.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Light Grid Accent 1"
            for r_i, row in enumerate(rows):
                for c_i, val in enumerate(row):
                    cell = t.cell(r_i, c_i)
                    cell.text = strip_md_inline(val)
                    if r_i == 0:
                        set_cell_shading(cell, "0F2942")
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
                            run.font.color.rgb = RGBColor(255, 255, 255)


def generate_docx():
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.65)
        section.right_margin = Inches(0.65)
        add_docx_footer(section)

    title = doc.add_heading("Frugal Testing – AI-Native Software Engineer Intern", level=0)
    title.runs[0].font.color.rgb = RGBColor(15, 41, 66)
    doc.add_paragraph("Assignment 5 – Editable Final Submission (Bojja Sai Megha Varshini | GITAM University | 2023000925)")

    doc.add_heading("Section 0: Pre-Evaluation Disclosures & Alignment", level=1)
    for line in [
        "1. Bond Consent (30 months incl. 12-month internship): [CONFIRM / EDIT: YES / NO]",
        "2. Submitting comfortably with this bond: [CONFIRM / EDIT: YES / NO]",
        "3. Stipend & CTC details received: [CONFIRM / EDIT: YES / NO + details]",
        "4. Willingness to relocate to Gachibowli, Hyderabad: [CONFIRM / EDIT: YES / NO]",
        "5. Motivation for AI-Native Software Engineering: Combining AI-assisted velocity with rigorous verification, security checks, and structured debugging.",
        "6. Why Frugal Testing: Opportunity to learn production-grade QA automation, performance engineering, and reliable AI-native delivery.",
    ]:
        doc.add_paragraph(line)

    doc.add_heading("Section A: Practical Anti-AI Engineering & Automation", level=1)
    for heading, link in [
        ("Q1. Dynamic HTML5 Canvas State Drifts & Asynchronous Race Interceptions", DRIVE_LINKS["Q1"]),
        ("Q2. Cryptographic Replay Testing, Stateful Nonces & Hash-Chain API Chaining", DRIVE_LINKS["Q2"]),
        ("Q3. Sealed Closed-Boundary Shadow DOM Pathfinding & Accessibility Tree Refactoring", DRIVE_LINKS["Q3"]),
    ]:
        doc.add_heading(heading, level=2)
        doc.add_paragraph(f"Google Drive Folder Link: {link}")
        doc.add_paragraph("Folder Contents: Complete source code, reports/artifacts, and one combined workflow demonstration video.")

    doc.add_page_break()
    doc.add_heading("Section B: Q4 through Q20", level=1)
    render_md_to_docx(doc, (ROOT / "Section_B_Answers" / "Q4-Q20.md").read_text(encoding="utf-8"))

    doc.add_page_break()
    doc.add_heading("Behavioral & Fit Evaluation", level=1)
    render_md_to_docx(doc, (ROOT / "Section_B_Answers" / "Behavioral_Answers.md").read_text(encoding="utf-8"))

    doc.add_page_break()
    doc.add_heading("Q21. Professional Technical Article", level=1)
    render_md_to_docx(doc, (ROOT / "Section_B_Answers" / "Technical_Article.md").read_text(encoding="utf-8"), skip_first_h1=False)

    doc.add_page_break()
    doc.add_heading("Q22. Profile & Social Engagement Proof", level=1)
    render_md_to_docx(doc, (ROOT / "Portfolio" / "candidate_details.md").read_text(encoding="utf-8"))
    render_md_to_docx(doc, (ROOT / "Portfolio" / "social_engagement_checklist.md").read_text(encoding="utf-8"))
    social_imgs = sorted((ROOT / "Portfolio" / "screenshots").glob("*.png")) + sorted(
        (ROOT / "Portfolio" / "screenshots").glob("*.jpg")
    )
    if social_imgs:
        doc.add_heading("Attached Social Engagement Screenshots", level=2)
        for img_path in social_imgs:
            doc.add_picture(str(img_path), width=Inches(5.5))
            doc.add_paragraph(img_path.name)

    doc.add_page_break()
    doc.add_heading("Q23. Video CV Presentation", level=1)
    doc.add_paragraph(f"Google Drive Video Link: {DRIVE_LINKS['Q23']}")
    render_md_to_docx(doc, (ROOT / "Portfolio" / "video_cv_script.md").read_text(encoding="utf-8"))

    doc.save(str(DOCX_PATH))
    print(f"[OK] Generated DOCX: {DOCX_PATH}")


if __name__ == "__main__":
    generate_pdf()
    generate_docx()
