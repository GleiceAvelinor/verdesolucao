from collections import Counter
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle

from app.domain.entities import Client, PhotoStage, ReportPhoto, ServiceReport
from app.infrastructure import media
from app.infrastructure.media import ReportLabPdfGenerator, _caption_text, _display_text


def _jpeg_bytes(color: str, size: tuple[int, int]) -> bytes:
    output = BytesIO()
    Image.new("RGB", size, color).save(output, format="JPEG")
    return output.getvalue()


def test_report_pdf_renders_complete_photo_pairs_and_handles_empty_optional_text():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente de teste")
    report = ServiceReport.create(
        user_id,
        client.id,
        "Manutenção preventiva",
        "Poda realizada.\nRetirada de resíduos.",
        "Jardim frontal",
    )
    report.add_photo(
        ReportPhoto(
            uuid4(),
            report.id,
            1,
            PhotoStage.BEFORE,
            "before.jpg",
            caption="Antes da poda",
        ),
        user_id,
    )
    report.add_photo(
        ReportPhoto(
            uuid4(),
            report.id,
            1,
            PhotoStage.AFTER,
            "after.jpg",
            caption="Após a poda",
        ),
        user_id,
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 2, PhotoStage.BEFORE, "incomplete.jpg"),
        user_id,
    )
    report.complete(user_id)

    photos = {
        "before.jpg": _jpeg_bytes("red", (320, 240)),
        "after.jpg": _jpeg_bytes("green", (240, 320)),
        "incomplete.jpg": _jpeg_bytes("blue", (320, 240)),
    }
    read_keys: list[str] = []

    def read_photo(key: str) -> bytes:
        read_keys.append(key)
        return photos[key]

    pdf = ReportLabPdfGenerator().generate(report, client, read_photo)

    assert pdf.startswith(b"%PDF-")
    assert read_keys == ["before.jpg", "after.jpg"]
    assert _display_text(None) == "—"
    assert _display_text("  ") == "—"
    assert _display_text("linha 1\nlinha <2>") == "linha 1<br/>linha &lt;2&gt;"
    caption_style = ParagraphStyle("TestCaption")
    assert _caption_text(report.photos[0], caption_style).getPlainText() == (
        "Legenda: Antes da poda"
    )
    assert _caption_text(report.photos[2], caption_style) == ""


def test_pdf_generates_without_logo_when_optional_asset_is_missing(monkeypatch):
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente de teste")
    report = ServiceReport.create(user_id, client.id, "Serviço", "")

    monkeypatch.setattr(media, "_LOGO_PATH", Path("missing-logo.jpg"))
    pdf = ReportLabPdfGenerator().generate(report, client, lambda _: b"")

    assert pdf.startswith(b"%PDF-")
    assert b"/Subtype /Image" not in pdf


def test_pdf_embeds_official_logo_when_asset_is_available():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente de teste")
    report = ServiceReport.create(user_id, client.id, "Serviço", "")

    assert media._LOGO_PATH.is_file()
    pdf = ReportLabPdfGenerator().generate(report, client, lambda _: b"")

    assert pdf.count(b"/Subtype /Image") == 1


def test_pdf_header_and_footer_use_averotech_brand(monkeypatch):
    user_id = uuid4()
    report = ServiceReport.create(user_id, uuid4(), "Serviço", "")
    pdf_canvas = MagicMock()
    document = SimpleNamespace(pagesize=A4, leftMargin=42)
    monkeypatch.setattr(media, "_LOGO_PATH", Path("missing-logo.jpg"))

    media._draw_report_page_chrome(pdf_canvas, document, report)

    drawn_texts = [call.args[2] for call in pdf_canvas.drawString.call_args_list]
    assert drawn_texts == [
        "AVEROTech Soluções",
        "Relatório de Serviço de Campo",
        "AVEROTech Soluções • Relatório gerado digitalmente",
    ]


def test_pdf_fits_at_least_six_photos_on_each_page(monkeypatch):
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente de teste")
    report = ServiceReport.create(user_id, client.id, "Manutenção", "Poda e limpeza")
    photos = {}
    image = _jpeg_bytes("green", (320, 240))
    for pair_index in range(1, 7):
        for stage in (PhotoStage.BEFORE, PhotoStage.AFTER):
            key = f"{pair_index}-{stage.value}.jpg"
            photos[key] = image
            report.add_photo(
                ReportPhoto(
                    uuid4(),
                    report.id,
                    pair_index,
                    stage,
                    key,
                    caption=(
                        f"Canteiro da entrada {stage.value} da poda, "
                        f"registro comparativo da etapa {pair_index}"
                    ),
                ),
                user_id,
            )
    report.complete(user_id)

    page_numbers = []
    draw_photo = media._PhotoFrame.draw

    def track_photo_page(photo_frame):
        page_numbers.append(photo_frame.canv.getPageNumber())
        draw_photo(photo_frame)

    monkeypatch.setattr(media._PhotoFrame, "draw", track_photo_page)
    pdf = ReportLabPdfGenerator().generate(report, client, photos.__getitem__)

    assert pdf.startswith(b"%PDF-")
    photo_counts_by_page = Counter(page_numbers)
    assert photo_counts_by_page
    assert all(count >= 6 for count in photo_counts_by_page.values())


def test_pdf_renders_gallery_portrait_and_landscape_photos_inserted_out_of_order():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente Galeria")
    report = ServiceReport.create(user_id, client.id, "Poda e limpeza", "")

    photos = {
        "2-after.jpg": _jpeg_bytes("blue", (1600, 900)),
        "1-before.jpg": _jpeg_bytes("red", (600, 1200)),
        "1-after.jpg": _jpeg_bytes("green", (900, 900)),
        "2-before.jpg": _jpeg_bytes("yellow", (1200, 600)),
    }
    report.add_photo(ReportPhoto(uuid4(), report.id, 2, PhotoStage.AFTER, "2-after.jpg"), user_id)
    report.add_photo(ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "1-before.jpg"), user_id)
    report.add_photo(ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "1-after.jpg"), user_id)
    report.add_photo(ReportPhoto(uuid4(), report.id, 2, PhotoStage.BEFORE, "2-before.jpg"), user_id)
    report.complete(user_id)

    read_keys: list[str] = []

    def read_photo(key: str) -> bytes:
        read_keys.append(key)
        return photos[key]

    pdf = ReportLabPdfGenerator().generate(report, client, read_photo)

    assert pdf.startswith(b"%PDF-")
    assert read_keys == ["1-before.jpg", "1-after.jpg", "2-before.jpg", "2-after.jpg"]
