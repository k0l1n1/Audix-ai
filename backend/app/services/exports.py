"""Export builders: TXT, SRT, JSON, CSV, DOCX, PDF."""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from app.services.formatting import (
    build_transcript_lines,
    format_srt_timestamp,
    format_timestamp,
    language_name,
)

GOLD = "#9A7B2E"
INK = "#1C1B18"
MUTED = "#6B6A65"


@dataclass
class ExportFile:
    content: bytes
    media_type: str
    filename: str


def speakers_map(speakers: list) -> dict[str, str]:
    return {s.id: (s.display_name or s.speaker_label) for s in speakers}


def _segments_with_speakers(segments: list) -> list[dict]:
    return [
        {
            "id": s.id,
            "speaker_id": s.speaker_id,
            "start": round(s.start_time, 3),
            "end": round(s.end_time, 3),
            "text": s.original_text,
            "translated_text": s.translated_text,
            "language": s.language,
        }
        for s in segments
    ]


def build_txt(recording, segments, speakers) -> bytes:
    names = speakers_map(speakers)
    lines = [recording.title, "=" * len(recording.title), ""]
    lines.append(f"Date: {recording.created_at:%Y-%m-%d %H:%M} UTC")
    lines.append(f"Duration: {format_timestamp(recording.duration)}")
    lines.append(f"Language: {language_name(recording.language)}")
    lines.append("")
    lines.extend(build_transcript_lines(segments, names))
    return "\n".join(lines).encode("utf-8")


def build_srt(recording, segments, speakers) -> bytes:
    names = speakers_map(speakers)
    blocks: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        who = names.get(seg.speaker_id or "", "")
        text = seg.original_text.strip()
        content = f"{who}: {text}" if who else text
        blocks.append(
            f"{idx}\n{format_srt_timestamp(seg.start_time)} --> {format_srt_timestamp(seg.end_time)}\n{content}\n"
        )
    return "\n".join(blocks).encode("utf-8")


def build_json(recording, segments, speakers, summary, actions) -> bytes:
    names = speakers_map(speakers)
    payload = {
        "recording": {
            "id": recording.id,
            "title": recording.title,
            "created_at": recording.created_at.isoformat(),
            "duration": recording.duration,
            "language": recording.language,
            "target_language": recording.target_language,
            "category": recording.category,
            "tags": recording.tags,
            "status": recording.status,
        },
        "speakers": [
            {"id": s.id, "label": s.speaker_label, "display_name": s.display_name} for s in speakers
        ],
        "segments": [
            {**item, "speaker": names.get(item["speaker_id"] or "")}
            for item in _segments_with_speakers(segments)
        ],
        "summary": (
            {
                "short_summary": summary.short_summary,
                "detailed_summary": summary.detailed_summary,
                "topics": summary.topics,
                "decisions": summary.decisions,
                "key_points": summary.key_points,
                "problems": summary.problems,
                "open_questions": summary.open_questions,
                "announcements": summary.announcements,
            }
            if summary
            else None
        ),
        "action_items": [
            {
                "id": a.id,
                "title": a.title,
                "description": a.description,
                "assigned_to": a.assigned_to,
                "deadline": a.deadline,
                "priority": a.priority,
                "status": a.status,
                "source_timestamp": a.source_timestamp,
            }
            for a in actions
        ],
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def build_csv(actions) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["title", "description", "assigned_to", "deadline", "priority", "status", "source_timestamp"]
    )
    for a in actions:
        writer.writerow(
            [
                a.title,
                a.description,
                a.assigned_to or "",
                a.deadline or "",
                a.priority,
                a.status,
                format_timestamp(a.source_timestamp) if a.source_timestamp is not None else "",
            ]
        )
    return buffer.getvalue().encode("utf-8")


# --------------------------------------------------------------------------- #
# DOCX
# --------------------------------------------------------------------------- #
def build_docx(recording, segments, speakers, summary, actions) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    names = speakers_map(speakers)
    doc = Document()
    doc.core_properties.title = recording.title

    doc.add_heading(recording.title, level=0)
    meta = doc.add_paragraph()
    run = meta.add_run(
        f"{recording.created_at:%d %b %Y, %H:%M} UTC  ·  {format_timestamp(recording.duration)}  ·  "
        f"Language: {language_name(recording.language)}"
    )
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x6B, 0x6A, 0x65)

    if names:
        doc.add_paragraph("Participants: " + ", ".join(dict.fromkeys(names.values())))

    if summary:
        doc.add_heading("Summary", level=1)
        doc.add_paragraph(summary.short_summary)
        doc.add_heading("Detailed Summary", level=2)
        for para in summary.detailed_summary.split("\n"):
            if para.strip():
                doc.add_paragraph(para.strip())
        for title, items in (
            ("Discussion Topics", summary.topics),
            ("Key Points", summary.key_points),
            ("Decisions", summary.decisions),
            ("Problems & Concerns", summary.problems),
            ("Unresolved Questions", summary.open_questions),
            ("Announcements", summary.announcements),
        ):
            if items:
                doc.add_heading(title, level=2)
                for item in items:
                    doc.add_paragraph(str(item), style="List Bullet")

    if actions:
        doc.add_heading("Action Items", level=1)
        table = doc.add_table(rows=1, cols=5)
        table.style = "Light Grid Accent 1"
        headers = ["Task", "Owner", "Deadline", "Priority", "Status"]
        for cell, header in zip(table.rows[0].cells, headers):
            cell.text = header
        for a in actions:
            row = table.add_row().cells
            row[0].text = a.title
            row[1].text = a.assigned_to or "—"
            row[2].text = a.deadline or "—"
            row[3].text = a.priority
            row[4].text = a.status

    doc.add_heading("Transcript", level=1)
    for seg in segments:
        who = names.get(seg.speaker_id or "", "Speaker")
        para = doc.add_paragraph()
        stamp = para.add_run(f"[{format_timestamp(seg.start_time)}] {who}: ")
        stamp.bold = True
        para.add_run(seg.original_text)
        if seg.translated_text and seg.translated_text != seg.original_text:
            trans = doc.add_paragraph()
            trun = trans.add_run(seg.translated_text)
            trun.italic = True

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def build_pdf(recording, segments, speakers, summary, actions) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    names = speakers_map(speakers)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=recording.title,
        author="VoxAI",
    )
    base = getSampleStyleSheet()
    styles = {
        "brand": ParagraphStyle("brand", parent=base["Normal"], fontSize=8, textColor=colors.HexColor(GOLD), spaceAfter=4, fontName="Helvetica-Bold"),
        "title": ParagraphStyle("title", parent=base["Title"], fontSize=22, textColor=colors.HexColor(INK), alignment=0, spaceAfter=4, fontName="Helvetica-Bold"),
        "meta": ParagraphStyle("meta", parent=base["Normal"], fontSize=8.5, textColor=colors.HexColor(MUTED), spaceAfter=10),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=12.5, textColor=colors.HexColor(INK), spaceBefore=12, spaceAfter=5, fontName="Helvetica-Bold"),
        "body": ParagraphStyle("body", parent=base["Normal"], fontSize=9.5, leading=14, textColor=colors.HexColor(INK)),
        "small": ParagraphStyle("small", parent=base["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor(MUTED)),
        "bullet": ParagraphStyle("bullet", parent=base["Normal"], fontSize=9.5, leading=13.5, leftIndent=10, bulletIndent=0, textColor=colors.HexColor(INK)),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=8, leading=10.5, textColor=colors.HexColor(INK)),
    }

    def p(text: str, style: str = "body") -> Paragraph:
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles[style])

    story: list = [
        p("VOXAI · MEETING REPORT", "brand"),
        p(recording.title, "title"),
        p(
            f"{recording.created_at:%d %B %Y, %H:%M} UTC  ·  Duration {format_timestamp(recording.duration)}  ·  "
            f"Language {language_name(recording.language)}"
            + (f"  ·  Category {recording.category}" if recording.category else ""),
            "meta",
        ),
    ]

    participants = list(dict.fromkeys(names.values()))
    if participants:
        story += [p("Participants", "h2"), p(", ".join(escape(n) for n in participants))]

    if summary:
        story += [p("At a Glance", "h2"), p(summary.short_summary), p("Detailed Summary", "h2")]
        for para in summary.detailed_summary.split("\n"):
            if para.strip():
                story += [p(para.strip()), Spacer(1, 3)]
        for heading, items in (
            ("Discussion Topics", summary.topics),
            ("Key Points", summary.key_points),
            ("Decisions", summary.decisions),
            ("Problems and Concerns", summary.problems),
            ("Unresolved Questions", summary.open_questions),
            ("Announcements", summary.announcements),
        ):
            if items:
                story.append(p(heading, "h2"))
                for item in items:
                    story.append(Paragraph(escape(str(item)), styles["bullet"], bulletText="•"))
    else:
        story += [p("AI Summary", "h2"), p("No summary is available for this recording yet.", "small")]

    story.append(p("Action Items", "h2"))
    if actions:
        data = [[p("Task", "cell"), p("Owner", "cell"), p("Deadline", "cell"), p("Priority", "cell"), p("Status", "cell"), p("Time", "cell")]]
        for a in actions:
            data.append(
                [
                    p(a.title, "cell"),
                    p(a.assigned_to or "—", "cell"),
                    p(a.deadline or "—", "cell"),
                    p(a.priority, "cell"),
                    p(a.status, "cell"),
                    p(format_timestamp(a.source_timestamp) if a.source_timestamp is not None else "—", "cell"),
                ]
            )
        table = Table(data, colWidths=[52 * mm, 25 * mm, 25 * mm, 16 * mm, 20 * mm, 20 * mm], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F4F1E8")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(GOLD)),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2DFD6")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)
    else:
        story.append(p("No action items were extracted from this recording.", "small"))

    story += [p("Transcript", "h2")]
    for seg in segments:
        who = names.get(seg.speaker_id or "", "Speaker")
        line = f'<font color="{GOLD}">[{format_timestamp(seg.start_time)}]</font> <b>{escape(who)}</b>  {escape(seg.original_text)}'
        story.append(Paragraph(line, ParagraphStyle("seg", parent=styles["body"], spaceAfter=5)))
        if seg.translated_text and seg.translated_text != seg.original_text:
            story.append(
                Paragraph(
                    escape(seg.translated_text),
                    ParagraphStyle("trans", parent=styles["small"], leftIndent=10, spaceAfter=6),
                )
            )

    def _footer(canvas, doc_obj):  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(20 * mm, 10 * mm, "Generated by VoxAI · Every Conversation. Intelligently Understood.")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


EXPORTERS = {
    "txt": ("text/plain; charset=utf-8", "txt"),
    "srt": ("application/x-subrip; charset=utf-8", "srt"),
    "json": ("application/json; charset=utf-8", "json"),
    "csv": ("text/csv; charset=utf-8", "csv"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "pdf": ("application/pdf", "pdf"),
}


def build_export(fmt: str, recording, segments, speakers, summary, actions) -> ExportFile:
    fmt = fmt.lower()
    if fmt not in EXPORTERS:
        raise ValueError(f"Unsupported export format '{fmt}'. Choose one of: {', '.join(EXPORTERS)}.")
    media_type, ext = EXPORTERS[fmt]
    if fmt == "txt":
        content = build_txt(recording, segments, speakers)
    elif fmt == "srt":
        content = build_srt(recording, segments, speakers)
    elif fmt == "json":
        content = build_json(recording, segments, speakers, summary, actions)
    elif fmt == "csv":
        content = build_csv(actions)
    elif fmt == "docx":
        content = build_docx(recording, segments, speakers, summary, actions)
    else:
        content = build_pdf(recording, segments, speakers, summary, actions)
    safe_title = "".join(ch if ch.isalnum() or ch in "-_ " else "" for ch in recording.title).strip().replace(" ", "-") or "voxai"
    return ExportFile(content=content, media_type=media_type, filename=f"{safe_title[:60]}.{ext}")
