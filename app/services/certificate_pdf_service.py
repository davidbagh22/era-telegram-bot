"""Landscape participation certificate PDF.

Layout matches the owner-approved cream certificate: textured paper, thin dark
double border, transparent ERA mark, centered body copy, seal in the lower
middle of the page, footer with signatory on the left and certificate id /
issue date on the right.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from app.services.career_pdf_service import LOGO_PATH, _register_font

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SEAL_PATH = ASSETS / "era_seal_signature.png"
BRAND_LOGO_PATH = ASSETS / "era_logo_brand.png"
_LEGACY_BRAND_JPEG = ASSETS / "era_logo_brand.jpg"

CREAM = "#F4EFE4"
INK = "#1A1520"
MUTED = "#5A534A"
ORG = "#6B3A1F"
BORDER = "#2A241C"

# Seal sits in the lower-middle band (horizontally centered), not bottom-left.
# David: enlarge печать (~38mm → ~50mm) while keeping center + date clearance.
SEAL_SIZE_MM = 50.0
SEAL_BOTTOM_MM = 42.0
# Gap between the date baseline and the top of the seal (avoids overlap on wrapped titles).
SEAL_BELOW_TEXT_CLEARANCE_MM = 8.0

# Owner-approved cream copy. Keep these short and formal; name/event stay dynamic.
ORG_LINE = "ОБЪЕДИНЕНИЕ ЛИДЕРОВ И КУЛЬТУРНЫХ ИНИЦИАТИВ"
CERTIFICATE_TITLE = "Сертификат участника"
PARTICIPATION_PHRASE = "принял участие в мероприятии"
SIGNATORY_PREFIX = "Подписант"
ISSUED_PREFIX = "Выдан"
PLACEHOLDER_SIGN = "Место для подписи"
PREVIEW_BANNER = "ПРЕДПРОСМОТР — сертификат ещё не выдан"
REVOKED_BANNER = "ОТОЗВАН — сертификат недействителен"
CHAIR_SIGNATORY = "Багдасарян Д.С."

_MONTHS_RU = (
    "",
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def _logo_path() -> Path | None:
    for candidate in (BRAND_LOGO_PATH, _LEGACY_BRAND_JPEG, LOGO_PATH):
        if candidate.exists():
            return candidate
    return None


def format_event_date_ru(value: date | str) -> str:
    """Render an event day as «28 ноября 2026 года»."""
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{day.day} {_MONTHS_RU[day.month]} {day.year} года"


def format_signatory_display(value: str) -> str:
    """Normalize initials for the footer: «Д.С.» → «Д. С.»."""
    text = " ".join(str(value or "").split())
    return re.sub(r"\.(?=\S)", ". ", text)


def _is_chair_signatory(value: str) -> bool:
    compact = "".join(str(value or "").split())
    return compact == "".join(CHAIR_SIGNATORY.split())


def _register_certificate_fonts() -> tuple[str, str, str]:
    """Body uses the shared ERA Unicode sans; headings prefer DejaVu Serif when present."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    _register_font()
    serif = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
    serif_bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")
    if serif.exists() and "ERASerif" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ERASerif", str(serif)))
    if serif_bold.exists() and "ERASerif-Bold" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ERASerif-Bold", str(serif_bold)))
    body = "ERAUnicode"
    heading = "ERASerif-Bold" if "ERASerif-Bold" in pdfmetrics.getRegisteredFontNames() else "ERAUnicode"
    org = "ERASerif" if "ERASerif" in pdfmetrics.getRegisteredFontNames() else "ERAUnicode"
    return body, heading, org


@lru_cache(maxsize=1)
def _paper_texture_jpeg() -> bytes:
    """Soft cream parchment noise, cached so each certificate reuses one tile."""
    from PIL import Image
    import random

    width, height = 1200, 850
    base = (244, 239, 228)
    img = Image.new("RGB", (width, height), base)
    pixels = img.load()
    rng = random.Random(20261202)
    for _ in range(width * height // 12):
        x = rng.randrange(width)
        y = rng.randrange(height)
        delta = rng.randint(-10, 8)
        r = max(0, min(255, base[0] + delta))
        g = max(0, min(255, base[1] + delta - 1))
        b = max(0, min(255, base[2] + delta - 2))
        pixels[x, y] = (r, g, b)
    # Mild blur keeps the grain printable without looking speckled.
    img = img.resize((width // 2, height // 2), Image.Resampling.BILINEAR)
    img = img.resize((width, height), Image.Resampling.BILINEAR)
    out = BytesIO()
    img.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()


def _draw_tracked_string(canvas, text: str, x: float, y: float, *, font: str, size: float, tracking: float):
    """Draw centered text with extra letter spacing (org line in the liked layout)."""
    canvas.setFont(font, size)
    width = sum(canvas.stringWidth(ch, font, size) + tracking for ch in text) - tracking
    cursor = x - width / 2
    for ch in text:
        canvas.drawString(cursor, y, ch)
        cursor += canvas.stringWidth(ch, font, size) + tracking


def seal_placement(
    page_width: float,
    page_height: float,
    *,
    below_y: float | None = None,
) -> tuple[float, float, float]:
    """Return (x, y, size) for the seal: horizontally centered, lower-middle band.

    Coordinates are PDF points with origin at the bottom-left. Size is the
    drawn square edge. When ``below_y`` is the body-text baseline (event date),
    the seal top stays under that line so wrapped titles cannot collide with it.
    """
    from reportlab.lib.units import mm

    size = SEAL_SIZE_MM * mm
    x = (page_width - size) / 2
    preferred_y = SEAL_BOTTOM_MM * mm
    # Soft floor for the designed band; date clearance may push lower for a larger seal.
    min_y = 18 * mm
    absolute_min_y = 10 * mm  # stay above the inner border (13mm) with a little air
    # Prefer the designed lower-middle band; never climb into the upper half.
    max_y = page_height / 2 - size / 2
    if below_y is not None:
        # seal top = y + size; keep clearance under the date baseline (Codex P2).
        max_from_text = below_y - SEAL_BELOW_TEXT_CLEARANCE_MM * mm - size
        preferred_y = min(preferred_y, max_from_text)
        # Larger печать (~50mm) can need y below the soft 18mm floor to avoid overlap.
        min_y = min(min_y, max(absolute_min_y, max_from_text))
    y = max(min_y, min(preferred_y, max_y))
    return x, y, size


def build_certificate_pdf(snapshot, *, number=None, issued_at=None, revoked=False):
    """Landscape cream certificate with transparent brand mark and crisp seal."""
    from reportlab import rl_config
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as pdfcanvas

    # ASCII85 only re-encodes image bytes as text, and it was most of the render
    # time. Without it the pixels are identical and the file is ~20% smaller.
    rl_config.useA85 = 0

    body_font, heading_font, org_font = _register_certificate_fonts()
    output = BytesIO()
    width, height = landscape(A4)
    c = pdfcanvas.Canvas(output, pagesize=(width, height))
    c.setTitle("Сертификат участника ЭРА")
    c.setAuthor("ЭРА")

    # Cream textured paper.
    paper = ImageReader(BytesIO(_paper_texture_jpeg()))
    c.drawImage(paper, 0, 0, width=width, height=height, mask="auto")
    # ReportLab stores a bound method on JPEG readers. That cycle kept ~3 MB per
    # certificate alive until a full garbage collection.
    del paper.jpeg_fh

    # Thin dark double border.
    c.setStrokeColor(colors.HexColor(BORDER))
    c.setLineWidth(1.1)
    c.rect(11 * mm, 11 * mm, width - 22 * mm, height - 22 * mm)
    c.setLineWidth(0.45)
    c.rect(13 * mm, 13 * mm, width - 26 * mm, height - 26 * mm)

    cx = width / 2
    y = height - 28 * mm

    logo_file = _logo_path()
    if logo_file is not None:
        # Transparent PNG mark — never the opaque JPEG box.
        logo_w, logo_h = 48 * mm, 22 * mm
        c.drawImage(
            ImageReader(str(logo_file)),
            cx - logo_w / 2,
            y - logo_h,
            width=logo_w,
            height=logo_h,
            mask="auto",
            preserveAspectRatio=True,
            anchor="c",
        )
        y -= logo_h + 6 * mm

    c.setFillColor(colors.HexColor(ORG))
    _draw_tracked_string(
        c,
        ORG_LINE,
        cx,
        y,
        font=org_font,
        size=8.5,
        tracking=1.15,
    )
    y -= 14 * mm

    c.setFillColor(colors.HexColor(INK))
    c.setFont(heading_font, 28)
    c.drawCentredString(cx, y, CERTIFICATE_TITLE)
    y -= 18 * mm

    # Dynamic recipient — must come from snapshot, never a hardcoded name.
    full_name = str(snapshot.get("full_name") or "").strip() or "участник"
    c.setFont(heading_font, 26)
    c.drawCentredString(cx, y, full_name)
    y -= 12 * mm

    c.setFillColor(colors.HexColor(MUTED))
    c.setFont(body_font, 12)
    c.drawCentredString(cx, y, str(snapshot.get("phrase") or PARTICIPATION_PHRASE))
    y -= 11 * mm

    event_title = str(snapshot.get("event_title") or "").strip() or "мероприятие ЭРА"
    c.setFillColor(colors.HexColor(INK))
    c.setFont(heading_font, 16)
    # Wrap long titles manually around the center band.
    max_title_width = width - 60 * mm
    if c.stringWidth(event_title, heading_font, 16) <= max_title_width:
        c.drawCentredString(cx, y, event_title)
        y -= 10 * mm
    else:
        words = event_title.split()
        line = ""
        lines = []
        for word in words:
            trial = f"{line} {word}".strip()
            if c.stringWidth(trial, heading_font, 16) <= max_title_width:
                line = trial
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
        for row in lines[:3]:
            c.drawCentredString(cx, y, row)
            y -= 7.5 * mm
        y -= 2 * mm

    c.setFillColor(colors.HexColor(MUTED))
    c.setFont(body_font, 12)
    c.drawCentredString(cx, y, format_event_date_ru(snapshot["event_date"]))
    date_baseline_y = y

    # Seal in the lower-middle (page center horizontally); footer text stays split.
    footer_y = 22 * mm
    signatory = str(snapshot.get("signatory") or "").strip()
    use_seal = (
        SEAL_PATH.exists()
        and str(snapshot.get("template_version") or "") == "era-event-v2"
        and _is_chair_signatory(signatory)
    )
    left_x = 24 * mm
    if use_seal:
        seal_x, seal_y, seal_size = seal_placement(width, height, below_y=date_baseline_y)
        c.drawImage(
            ImageReader(str(SEAL_PATH)),
            seal_x,
            seal_y,
            width=seal_size,
            height=seal_size,
            mask="auto",
            preserveAspectRatio=True,
            anchor="sw",
        )

    c.setFillColor(colors.HexColor(MUTED))
    c.setFont(body_font, 9)
    if signatory:
        c.drawString(left_x, footer_y + 14 * mm, f"{SIGNATORY_PREFIX} · {format_signatory_display(signatory)}")
    else:
        c.drawString(left_x, footer_y + 14 * mm, PLACEHOLDER_SIGN)

    right_x = width - 24 * mm
    c.setFont(body_font, 9)
    id_line = number or "ПРЕДПРОСМОТР — номер не присвоен"
    c.drawRightString(right_x, footer_y + 18 * mm, id_line)
    if issued_at is not None:
        issued = issued_at if isinstance(issued_at, datetime) else datetime.combine(issued_at, datetime.min.time())
        c.drawRightString(right_x, footer_y + 10 * mm, f"{ISSUED_PREFIX} {issued:%d.%m.%Y}")

    if revoked or not number:
        c.saveState()
        c.setFont(body_font, 11)
        c.setFillColor(colors.HexColor("#B12222"))
        c.drawCentredString(cx, height - 18 * mm, REVOKED_BANNER if revoked else PREVIEW_BANNER)
        c.restoreState()

    c.showPage()
    c.save()
    return output.getvalue()
