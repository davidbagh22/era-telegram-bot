"""Participation certificate PDF: transparent assets + cream layout."""

import gc
from datetime import date, datetime, timezone
from io import BytesIO

from PIL import Image
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader

from app.services import certificate_pdf_service as service
from app.services.certificate_pdf_service import (
    BRAND_LOGO_PATH,
    SEAL_BELOW_TEXT_CLEARANCE_MM,
    SEAL_BOTTOM_MM,
    SEAL_PATH,
    SEAL_SIZE_MM,
    build_certificate_pdf,
    format_event_date_ru,
    seal_placement,
)


def _v2_snapshot(**overrides):
    data = {
        "full_name": "Анна Петрова",
        "event_title": "Весенний форум волонтёров",
        "event_date": "2026-03-15",
        "signatory": "Багдасарян Д.С.",
        "template_version": "era-event-v2",
    }
    data.update(overrides)
    return data


def test_seal_and_logo_assets_are_rgba_pngs_with_real_alpha():
    assert SEAL_PATH.exists() and SEAL_PATH.suffix.lower() == ".png"
    assert BRAND_LOGO_PATH.exists() and BRAND_LOGO_PATH.suffix.lower() == ".png"

    seal = Image.open(SEAL_PATH)
    logo = Image.open(BRAND_LOGO_PATH)
    assert seal.mode == "RGBA", "seal must keep an alpha channel"
    assert logo.mode == "RGBA", "logo must keep an alpha channel"

    seal_alpha = seal.getchannel("A")
    logo_alpha = logo.getchannel("A")
    assert min(seal_alpha.getextrema()) == 0, "seal must have fully transparent pixels"
    assert max(seal_alpha.getextrema()) == 255, "seal must have fully opaque ink"
    assert min(logo_alpha.getextrema()) == 0, "logo must have fully transparent pixels"
    assert max(logo_alpha.getextrema()) == 255, "logo must have fully opaque brand pixels"

    for image in (seal, logo):
        w, h = image.size
        for point in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert image.getpixel(point)[3] == 0, f"corner {point} must be transparent"

    assert min(seal.size) >= 1600, "seal raster is too small and will look smeared when scaled"


def test_build_certificate_pdf_embeds_rgba_logo_and_seal():
    pdf = build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-TEST-1")
    assert pdf.startswith(b"%PDF")

    page = PdfReader(BytesIO(pdf)).pages[0]
    images = list(page.images)
    assert len(images) >= 2, "certificate must embed both logo and seal"

    modes = []
    for image in images:
        pil = image.image
        assert pil is not None
        modes.append(pil.mode)
        if pil.mode == "RGBA":
            alpha = pil.getchannel("A")
            assert min(alpha.getextrema()) == 0
            assert max(alpha.getextrema()) == 255
        elif pil.mode == "RGB":
            # Paper texture is an opaque JPEG; brand/seal must still be RGBA.
            continue
        else:
            pass

    sizes = [image.image.size for image in images if image.image is not None]
    assert any(min(size) >= 1600 for size in sizes), "high-res seal must be embedded, not a downscaled copy"
    assert "RGBA" in modes


def test_cream_layout_uses_dynamic_fields_not_hardcoded_owner_name():
    """Liked cream layout: dynamic recipient/event, Russian date, split footer, seal present."""
    pdf = build_certificate_pdf(
        _v2_snapshot(
            full_name="Мария Ковалёва",
            event_title="Лаборатория городских инициатив",
            event_date="2026-11-28",
        ),
        number="ERA-CERT-LAYOUT-9",
        issued_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )
    # Extract text without depending on a PDF renderer binary.
    reader = PdfReader(BytesIO(pdf))
    # Letter-spaced org line extracts with gaps between glyphs; normalize both ways.
    raw = reader.pages[0].extract_text() or ""
    text = " ".join(raw.split())
    compact = raw.replace(" ", "").replace("\n", "")
    assert "Сертификат участника" in text
    assert "ОБЪЕДИНЕНИЕЛИДЕРОВИКУЛЬТУРНЫХИНИЦИАТИВ" in compact
    assert "Мария Ковалёва" in text
    assert "Лаборатория городских инициатив" in text
    assert "принял участие в мероприятии" in text
    assert "28 ноября 2026 года" in text
    assert "Подписант · Багдасарян Д. С." in text
    assert "ERA-CERT-LAYOUT-9" in text
    assert "Выдан 02.12.2026" in text
    # Must not bake David's live-certificate identity into the template.
    assert "Багдасарян Давид Саргисович" not in text
    assert "Давид Багдасарян" not in text

    # Swapping the recipient changes the PDF payload.
    other = build_certificate_pdf(
        _v2_snapshot(full_name="Игорь Смирнов", event_title="Лаборатория городских инициатив"),
        number="ERA-CERT-LAYOUT-9",
        issued_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )
    other_text = " ".join((PdfReader(BytesIO(other)).pages[0].extract_text() or "").split())
    assert "Игорь Смирнов" in other_text
    assert "Мария Ковалёва" not in other_text

    images = list(reader.pages[0].images)
    assert any(
        image.image is not None and image.image.mode == "RGBA" and min(image.image.size) >= 1600
        for image in images
    ), "crisp seal must ship with this layout"


def test_seal_size_is_clearly_larger_than_prior_38mm():
    """David: печать must read larger on the cream PDF (~48–52mm)."""
    assert 48.0 <= SEAL_SIZE_MM <= 52.0
    assert SEAL_SIZE_MM > 38.0


def test_seal_placement_is_horizontally_centered_lower_middle():
    """David: seal belongs toward the middle of the page, not bottom-left only."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm

    width, height = landscape(A4)
    x, y, size = seal_placement(width, height)

    assert abs(size - SEAL_SIZE_MM * mm) < 0.01
    assert abs(size - 50.0 * mm) < 0.01
    # Center of the seal must sit near the page horizontal midpoint.
    seal_center_x = x + size / 2
    assert abs(seal_center_x - width / 2) < 0.5
    # Not pinned to the former bottom-left corner (24mm / ~28mm).
    assert x > width * 0.35
    assert y >= 30 * mm
    assert abs(y - SEAL_BOTTOM_MM * mm) < 0.5
    # Stay in the lower half so body copy stays readable.
    assert y + size < height * 0.55


def test_seal_placement_drops_below_wrapped_title_date():
    """Three-line event titles push the date down; seal must stay under it."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm

    width, height = landscape(A4)
    # Codex finding: ~74.5 mm date baseline for a max-wrap title.
    date_baseline = 74.5 * mm
    x, y, size = seal_placement(width, height, below_y=date_baseline)
    assert abs(size - SEAL_SIZE_MM * mm) < 0.01
    assert abs(x + size / 2 - width / 2) < 0.5
    # No overlap: seal top stays under date baseline with clearance (Codex P2).
    assert y + size <= date_baseline - SEAL_BELOW_TEXT_CLEARANCE_MM * mm + 0.01
    # Still not bottom-left; stay centered even when shifted down.
    assert x > width * 0.35
    # Signatory (left) / id+issued (right) stay clear of the centered seal band.
    assert x > 90 * mm
    assert x + size < width - 90 * mm


def test_build_certificate_pdf_keeps_seal_under_long_event_title():
    long_title = (
        "Международный образовательный форум молодых лидеров и организаторов "
        "культурных инициатив в рамках программы развития добровольчества"
    )
    pdf = build_certificate_pdf(
        _v2_snapshot(event_title=long_title),
        number="ERA-CERT-WRAP-1",
    )
    assert pdf.startswith(b"%PDF")
    text = " ".join((PdfReader(BytesIO(pdf)).pages[0].extract_text() or "").split())
    assert "15 марта 2026 года" in text
    assert "молодых лидеров" in text

    # Placement used by the builder must keep clearance under the date baseline.
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm

    width, height = landscape(A4)
    # Recreate the wrapped-title date baseline used in build_certificate_pdf.
    date_baseline = 74.5 * mm
    _x, y, size = seal_placement(width, height, below_y=date_baseline)
    assert size == SEAL_SIZE_MM * mm
    assert y + size <= date_baseline - SEAL_BELOW_TEXT_CLEARANCE_MM * mm + 0.01


def test_format_event_date_ru():
    assert format_event_date_ru("2026-11-28") == "28 ноября 2026 года"
    assert format_event_date_ru(date(2026, 3, 1)) == "1 марта 2026 года"


def test_signatory_initials_get_thin_spaces_in_footer():
    from app.services.certificate_pdf_service import format_signatory_display

    assert format_signatory_display("Багдасарян Д.С.") == "Багдасарян Д. С."
    assert format_signatory_display("Багдасарян Д. С.") == "Багдасарян Д. С."


def test_build_certificate_pdf_returns_pdf_bytes():
    pdf = build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-TEST-1")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000


def test_paper_texture_helper_is_deterministic():
    first = service._paper_texture_jpeg()
    second = service._paper_texture_jpeg()
    assert first == second and first.startswith(b"\xff\xd8")


def test_certificate_images_are_embedded_as_binary_streams():
    """ASCII85 is encoded in pure Python: it froze the bot for seconds per certificate."""
    pdf = build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-BINARY-1")
    assert b"ASCII85Decode" not in pdf


def test_certificate_batch_leaves_no_image_readers_behind():
    """Leaked readers added ~3 MB per certificate, so a batch could exhaust 512 MB."""
    build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-WARM")
    gc.collect()
    gc.disable()
    try:
        before = sum(isinstance(item, ImageReader) for item in gc.get_objects())
        for index in range(3):
            build_certificate_pdf(_v2_snapshot(), number=f"ERA-CERT-{index}")
        after = sum(isinstance(item, ImageReader) for item in gc.get_objects())
    finally:
        gc.enable()
    assert after == before
