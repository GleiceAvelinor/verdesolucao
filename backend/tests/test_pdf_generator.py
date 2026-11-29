from io import BytesIO
from uuid import uuid4

from PIL import Image

from app.domain.entities import Client, PhotoStage, ReportPhoto, ServiceReport
from app.infrastructure.media import ReportLabPdfGenerator, _display_text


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
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg"),
        user_id,
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"),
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
