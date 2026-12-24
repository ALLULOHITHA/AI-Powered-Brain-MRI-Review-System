"""PDF report generator using ReportLab.

Generates an educational, simulated AI-assisted review report strictly from
stored database analysis records. Contains no real personal information.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _safe(text: Any) -> str:
    if text is None:
        return "—"
    s = str(text)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def generate_analysis_pdf(analysis_data: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=1.6 * cm,
        leftMargin=1.6 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title=f"Brain MRI Review Report - {analysis_data.get('id', '')[:8]}",
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0f2544")
    blue = colors.HexColor("#0272c4")
    light_bg = colors.HexColor("#f0f7ff")
    amber_bg = colors.HexColor("#fffbeb")
    amber_border = colors.HexColor("#d97706")

    title_style = ParagraphStyle("Title", parent=styles["Heading1"], textColor=navy, fontSize=18, spaceAfter=4)
    subtitle_style = ParagraphStyle("Subtitle", parent=styles["Normal"], textColor=blue, fontSize=10, spaceAfter=10)
    h2_style = ParagraphStyle("H2", parent=styles["Heading2"], textColor=navy, fontSize=12, spaceBefore=12, spaceAfter=6)
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9, leading=13, textColor=colors.HexColor("#1e3a5f"))
    small_style = ParagraphStyle("Small", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#486581"))

    story = []

    story.append(Paragraph("Brain MRI Review Assistant", title_style))
    story.append(
        Paragraph(
            "Educational &amp; Simulated AI-Assisted Review Report — NOT a Clinical Report",
            subtitle_style,
        )
    )

    # Disclaimer Box
    disc = Table(
        [
            [
                Paragraph(
                    "<b>SAFETY DISCLAIMER:</b> This document is generated from a hackathon research "
                    "prototype trained on the public Mars-Shot-X dataset. It does <b>not</b> constitute "
                    "a medical diagnosis, does not confirm disease, and must not replace qualified "
                    "radiologist verification. A 'Not Flagged' result does not prove medical normality. "
                    "All human reviews recorded herein are simulated.",
                    small_style,
                )
            ]
        ],
        colWidths=[17.8 * cm],
    )
    disc.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), amber_bg),
                ("BOX", (0, 0), (-1, -1), 0.75, amber_border),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(disc)
    story.append(Spacer(1, 10))

    # Metadata Summary Table
    images = analysis_data.get("images", [])
    abnormal_nums = [str(i["image_number"]) for i in images if i.get("prediction_status") == "Potentially Abnormal"]
    uncertain_nums = [str(i["image_number"]) for i in images if i.get("prediction_status") == "Uncertain"]
    requires_review = len(abnormal_nums) + len(uncertain_nums)

    meta_rows = [
        ["Analysis Session ID", _safe(analysis_data.get("id")), "Collection Type", _safe(analysis_data.get("collection_type"))],
        ["Session Name", _safe(analysis_data.get("session_name")), "Analysis Date (UTC)", _safe((analysis_data.get("analyzed_at") or analysis_data.get("created_at") or "")[:19].replace("T", " "))],
        ["MRI Images Analyzed", str(analysis_data.get("analyzed_count", 0)), "Total Uploaded", str(analysis_data.get("total_images", 0))],
        ["Potentially Abnormal", str(analysis_data.get("abnormal_count", 0)), "Uncertain", str(analysis_data.get("uncertain_count", 0))],
        ["Not Flagged", str(analysis_data.get("not_flagged_count", 0)), "Requires Human Review", str(requires_review)],
        ["Failed Images", str(analysis_data.get("failed_count", 0)), "Model Architecture", _safe(analysis_data.get("model_architecture"))],
    ]
    meta_table = Table(meta_rows, colWidths=[3.8 * cm, 5.1 * cm, 4.1 * cm, 4.8 * cm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), light_bg),
                ("BACKGROUND", (2, 0), (2, -1), light_bg),
                ("TEXTCOLOR", (0, 0), (-1, -1), navy),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bcccdc")),
                ("PADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            f"<b>Potentially Abnormal Image #(s):</b> {', '.join(abnormal_nums) if abnormal_nums else 'None'} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Uncertain Image #(s):</b> {', '.join(uncertain_nums) if uncertain_nums else 'None'}",
            small_style,
        )
    )

    # AI Summary Section
    summary = analysis_data.get("latest_summary")
    story.append(Paragraph("AI-Generated Structured Review Summary", h2_style))
    if summary and summary.get("generated_summary"):
        story.append(
            Paragraph(
                f"<i>Source: {_safe(summary.get('summary_source'))} ({_safe(summary.get('llm_model_name'))})</i>",
                small_style,
            )
        )
        story.append(Spacer(1, 4))
        for para in summary["generated_summary"].splitlines():
            clean = para.strip().replace("**", "").replace("##", "").replace("#", "").strip()
            if clean:
                story.append(Paragraph(_safe(clean), body_style))
            else:
                story.append(Spacer(1, 3))
    else:
        story.append(Paragraph("No AI review summary has been generated for this analysis session yet.", body_style))

    # Human Verification Section
    story.append(Paragraph("Simulated Human Review Decision", h2_style))
    overall_review = analysis_data.get("overall_review")
    if overall_review:
        rev_rows = [
            ["Decision", _safe(overall_review.get("decision"))],
            ["Reviewer Name", _safe(overall_review.get("reviewer_full_name") or overall_review.get("reviewer_username"))],
            ["Reviewer Username / Email", _safe(f"{overall_review.get('reviewer_username') or '—'} ({overall_review.get('reviewer_email') or '—'})")],
            ["Reviewer ID", _safe(overall_review.get("reviewer_id"))],
            ["Updated (UTC)", _safe((overall_review.get("updated_at") or "")[:19].replace("T", " "))],
            ["Notes", _safe(overall_review.get("notes") or "None")],
        ]
        rev_table = Table(rev_rows, colWidths=[4.0 * cm, 13.8 * cm])
        rev_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), light_bg),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bcccdc")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(rev_table)
    else:
        story.append(Paragraph("Pending simulated human review.", body_style))

    # Image-level predictions table
    story.append(Paragraph("Image-Level AI Predictions", h2_style))
    img_rows = [["#", "Filename", "Predicted Class", "Confidence*", "Status", "Review"]]
    for im in images[:100]:
        conf = f"{float(im['confidence_score']) * 100:.1f}%" if im.get("confidence_score") is not None else "—"
        img_rev = im.get("human_review", {}).get("decision") if im.get("human_review") else "Pending"
        img_rows.append(
            [
                str(im["image_number"]),
                Paragraph(_safe(im["original_filename"][:40]), small_style),
                _safe(im.get("predicted_class") or "—"),
                conf,
                _safe(im.get("prediction_status")),
                _safe(img_rev),
            ]
        )
    img_table = Table(img_rows, colWidths=[1.0 * cm, 5.2 * cm, 2.8 * cm, 2.2 * cm, 3.3 * cm, 3.3 * cm], repeatRows=1)
    img_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("PADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(img_table)
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "*Confidence scores are uncalibrated softmax outputs from a research CNN model, "
            "not calibrated clinical probabilities.",
            small_style,
        )
    )
    story.append(Spacer(1, 6))
    story.append(Paragraph("Model Limitations &amp; Report Footer", h2_style))
    story.append(
        Paragraph(
            _safe(
                analysis_data.get("capability_note")
                or "Model trained exclusively on the public Mars-Shot-X 2D JPG dataset without patient IDs or 3D volume supervision."
            ),
            small_style,
        )
    )
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            f"Generated at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · "
            "Educational &amp; Simulated Hackathon Report · No Real Patient Data Included.",
            small_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
