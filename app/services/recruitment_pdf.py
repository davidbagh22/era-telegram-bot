"""Application PDF for the chair, built in memory from the stored submission snapshot.

The layout follows the approved sample: A4, navy header with the candidate on
every page, numbered questions with full answers, consents at the end and page
numbers. Answers are never shortened; long ones continue on the next page.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from html import escape
from pathlib import Path

from app.services.goals_2027_plan import YEREVAN

NAVY = "#14213D"
BEIGE = "#B8864B"
SAND = "#F3EEE4"
INK = "#1F2430"
MUTED = "#6B7080"
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря")
FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu", "/usr/share/fonts/TTF")


class PdfUnavailable(RuntimeError):
    """No font with Cyrillic and Armenian glyphs is installed."""


def fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "EraForm" not in pdfmetrics.getRegisteredFontNames():
        for folder in FONT_DIRS:
            regular, bold = Path(folder, "DejaVuSans.ttf"), Path(folder, "DejaVuSans-Bold.ttf")
            if regular.is_file():
                pdfmetrics.registerFont(TTFont("EraForm", str(regular)))
                pdfmetrics.registerFont(TTFont("EraForm-Bold", str(bold if bold.is_file() else regular)))
                break
        else:
            raise PdfUnavailable("pdf_font_missing")
    return "EraForm", "EraForm-Bold"


def when(value: datetime) -> str:
    local = value.astimezone(YEREVAN)
    return f"{local.day} {MONTHS[local.month - 1]} {local.year}, {local:%H:%M}"


def number(application_id: int) -> str:
    return f"{application_id:03d}"


def filename(application_id: int, name: str, position: str) -> str:
    safe = re.sub(r"[^\w-]+", "_", name, flags=re.UNICODE).strip("_") or "Кандидат"
    return f"ERA_2027_{number(application_id)}_{safe}_{position}.pdf"


def _text(value: str) -> str:
    """Escape markup, keep paragraphs and line breaks."""
    return escape(value).replace("\r\n", "\n").replace("\n", "<br/>")


def render(*, application_id: int, name: str, username: str | None, position_title: str, submitted_at: datetime,
           questions: list[str], answers: list[str], terms: bool, consent: bool, reserve: bool) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle

    regular, bold = fonts()
    width, height = A4
    side, header = 18 * mm, 46 * mm
    handle = f"@{username}" if username else "Ник не указан"
    stamp = when(submitted_at) + " по Еревану"

    class Numbered(Canvas):
        """Second pass writes «page / total» once the page count is known."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.setFont(bold, 8)
                self.setFillColor(HexColor(INK))
                self.drawRightString(width - side, 10 * mm, f"{self._pageNumber} / {total}")
                super().showPage()
            super().save()

    def page(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(HexColor(NAVY))
        canvas.rect(0, height - header, width, header, stroke=0, fill=1)
        canvas.setFillColor(HexColor(BEIGE))
        canvas.setFont(bold, 7.5)
        canvas.drawString(side, height - 11 * mm, "ЭРА   /   НАБОР  2027")
        canvas.setFillColor(HexColor("#FFFFFF"))
        canvas.setFont(regular, 20)
        canvas.drawString(side, height - 23 * mm, name[:60])
        canvas.setFont(regular, 9)
        canvas.drawRightString(width - side, height - 22 * mm, handle)
        canvas.drawString(side, height - 32 * mm, position_title)
        canvas.setFillColor(HexColor(INK))
        canvas.setFont(bold, 8)
        canvas.drawString(side, height - header - 8 * mm, f"Заявка № {number(application_id)}")
        canvas.setFont(regular, 8)
        canvas.setFillColor(HexColor(MUTED))
        canvas.drawRightString(width - side, height - header - 8 * mm, stamp)
        canvas.setStrokeColor(HexColor("#D9D4CA"))
        canvas.line(side, height - header - 11 * mm, width - side, height - header - 11 * mm)
        canvas.line(side, 15 * mm, width - side, 15 * mm)
        canvas.setFont(regular, 7.5)
        canvas.drawString(side, 10 * mm, "Только для отбора")
        canvas.restoreState()

    out = io.BytesIO()
    doc = BaseDocTemplate(out, pagesize=A4, title=f"Заявка № {number(application_id)}", author="ЭРА",
                          leftMargin=side, rightMargin=side, topMargin=header + 16 * mm, bottomMargin=22 * mm)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body", leftPadding=0,
                  rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="form", frames=[frame], onPage=page)])
    num = ParagraphStyle("num", fontName=bold, fontSize=8.5, textColor=HexColor(BEIGE), leading=12)
    ask = ParagraphStyle("ask", fontName=bold, fontSize=10, textColor=HexColor(INK), leading=13.5)
    body = ParagraphStyle("body", fontName=regular, fontSize=9.5, textColor=HexColor("#3A3F4B"), leading=13.5,
                          spaceBefore=3)
    empty = ParagraphStyle("empty", parent=body, textColor=HexColor(MUTED))
    story = []
    for index, question in enumerate(questions):
        answer = (answers[index] if index < len(answers) else "").strip()
        head = Table([[Paragraph(f"{index + 1:02d}", num), Paragraph(_text(question), ask)]],
                     colWidths=[12 * mm, doc.width - 12 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        head.keepWithNext = True
        story.append(head)
        # Paragraphs of a long answer split across pages; the heading always keeps its first lines.
        parts = [p for p in answer.replace("\r\n", "\n").split("\n\n")] if answer else []
        if not parts:
            story.append(Paragraph("Без ответа", ParagraphStyle("e", parent=empty, leftIndent=12 * mm)))
        for part in parts:
            story.append(Paragraph(_text(part), ParagraphStyle("b", parent=body, leftIndent=12 * mm)))
        story.append(Spacer(1, 7 * mm))
    status = " / ".join([
        "Условия приняты" if terms else "Условия не подтверждены",
        "Обработка данных для отбора разрешена" if consent else "Согласие на обработку не дано",
        "Резерв — да" if reserve else "Резерв — нет",
    ])
    box = Table([[Paragraph(escape(status), ParagraphStyle("s", parent=body, fontSize=8.5, spaceBefore=0))]],
                colWidths=[doc.width])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor(SAND)), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                             ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.append(box)
    doc.build(story, canvasmaker=Numbered)
    return out.getvalue()
