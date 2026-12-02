"""Participation certificate PDF carries brand assets with real transparency."""

from datetime import date
from io import BytesIO

from PIL import Image
from pypdf import PdfReader

from app.services.certificate_pdf_service import (
    BRAND_LOGO_PATH,
    SEAL_PATH,
    build_certificate_pdf,
)


def _v2_snapshot(**overrides):
    data = {
        "full_name": "Давид Багдасарян",
        "event_title": "Тестовое мероприятие ЭРА",
        "event_date": date.today().isoformat(),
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

    # Corners of both assets must be empty — no white paper rectangle.
    for image in (seal, logo):
        w, h = image.size
        for point in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert image.getpixel(point)[3] == 0, f"corner {point} must be transparent"

    # Seal is high-res enough for ~50 mm at print DPI (300 dpi ≈ 590 px).
    assert min(seal.size) >= 1600, "seal raster is too small and will look smeared when scaled"


def test_build_certificate_pdf_embeds_rgba_logo_and_seal():
    pdf = build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-TEST-1")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000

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
            # Legacy JPEG fallback must not be used when the PNG brand mark exists.
            raise AssertionError(f"opaque RGB asset embedded while transparent PNG is available: {pil.size}")
        else:
            # ReportLab may store soft-mask separately; accept gray+mask pairs via size check below.
            pass

    sizes = [image.image.size for image in images if image.image is not None]
    assert any(min(size) >= 1600 for size in sizes), "high-res seal must be embedded, not a downscaled copy"
    assert "RGBA" in modes or any(
        image.image is not None and image.image.mode in {"RGBA", "LA"} for image in images
    )


def test_build_certificate_pdf_returns_pdf_bytes():
    pdf = build_certificate_pdf(_v2_snapshot(), number="ERA-CERT-TEST-1")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000
