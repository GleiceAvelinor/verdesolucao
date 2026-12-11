from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Callable
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
import boto3
import reportlab
from botocore.config import Config
from botocore.exceptions import ClientError

from app.application.ports import ImageProcessor, PdfGenerator, StorageGateway
from app.domain.entities import Client, ReportPhoto, ServiceReport
from app.domain.errors import ValidationError
from app.infrastructure.config import settings

_FONT_DIR = Path(reportlab.__file__).resolve().parent / "fonts"
_FONT_REGULAR = "VerdeSans"
_FONT_BOLD = "VerdeSans-Bold"
_LOGO_PATH = Path(__file__).with_name("assets") / "logo_ji.jpg"
pdfmetrics.registerFont(TTFont(_FONT_REGULAR, str(_FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont(_FONT_BOLD, str(_FONT_DIR / "VeraBd.ttf")))


class LocalStorage(StorageGateway):
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if not key or "\\" in key or ":" in key:
            raise ValueError("Invalid storage key.")
        safe = PurePosixPath(key)
        if safe.is_absolute() or ".." in safe.parts or not safe.parts:
            raise ValueError("Invalid storage key.")
        path = (self.root / Path(*safe.parts)).resolve()
        if self.root not in path.parents:
            raise ValueError("Invalid storage key.")
        return path

    def save(self, key: str, content: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()


class S3Storage(StorageGateway):
    def __init__(
        self,
        endpoint: str,
        region: str,
        access_key: str,
        secret_key: str,
        bucket: str,
    ):
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint.strip().rstrip("/"),
            region_name=(region or "us-east-1").strip(),
            aws_access_key_id=access_key.strip(),
            aws_secret_access_key=secret_key.strip(),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        self.bucket = bucket.strip()

    def save(self, key: str, content: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentType="image/jpeg")

    def read(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in {"NoSuchKey", "404"}:
                raise FileNotFoundError(key) from error
            raise
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


class PillowImageProcessor(ImageProcessor):
    def process(self, source: BinaryIO) -> bytes:
        try:
            with Image.open(source) as image:
                if image.width * image.height > 25_000_000:
                    raise ValidationError("A imagem excede a resolução máxima suportada.")
                image = ImageOps.exif_transpose(image)
                image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
                if image.mode in ("RGBA", "LA") or (
                    image.mode == "P" and "transparency" in image.info
                ):
                    rgba = image.convert("RGBA")
                    background = Image.new("RGB", rgba.size, (255, 255, 255))
                    background.paste(rgba, mask=rgba.getchannel("A"))
                    image = background
                else:
                    image = image.convert("RGB")
                output = BytesIO()
                image.save(output, format="JPEG", quality=78, optimize=True)
                return output.getvalue()
        except (OSError, Image.DecompressionBombError, ValueError, SyntaxError, EOFError) as error:
            raise ValidationError("Arquivo de imagem inválido ou não suportado.") from error


class ReportLabPdfGenerator(PdfGenerator):
    def generate(
        self, report: ServiceReport, client: Client, read_photo: Callable[[str], bytes]
    ) -> bytes:
        output = BytesIO()
        margin = 42
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=84,
            bottomMargin=48,
            title=f"Relatório de Serviço - {report.title}",
            author="AVEROTech Soluções",
        )
        base_styles = getSampleStyleSheet()
        body_style = ParagraphStyle(
            "ReportBody",
            parent=base_styles["BodyText"],
            fontName=_FONT_REGULAR,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#26352B"),
            spaceAfter=0,
        )
        section_style = ParagraphStyle(
            "ReportSection",
            parent=base_styles["Heading2"],
            fontName=_FONT_BOLD,
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#1B5E20"),
            spaceBefore=6,
            spaceAfter=5,
        )
        caption_style = ParagraphStyle(
            "ReportCaption",
            parent=body_style,
            fontSize=7,
            leading=9,
            textColor=colors.HexColor("#68766C"),
        )
        label_style = ParagraphStyle(
            "ReportPhotoLabel",
            parent=body_style,
            fontName=_FONT_BOLD,
            fontSize=7,
            leading=8,
            alignment=1,
        )
        client_phone = _display_text(client.phone)
        client_value = (
            f'<font name="{_FONT_BOLD}" size="8" color="#526358">CLIENTE</font><br/>'
            f'<font name="{_FONT_BOLD}" size="12" color="#1B5E20">{_display_text(client.name)}</font>'
            f'<br/><font size="8" color="#68766C">Telefone: {client_phone}</font>'
        )
        location = report.location_label
        service_table = Table(
            [
                [
                    Paragraph(client_value, body_style),
                    Paragraph(
                        f'<font name="{_FONT_BOLD}" size="8" color="#526358">LOCAL / ÁREA</font>'
                        f'<br/><font size="10">{_display_text(location)}</font>',
                        body_style,
                    ),
                ],
                [
                    Paragraph(
                        f'<font name="{_FONT_BOLD}" size="8" color="#526358">'
                        "TÍTULO / REFERÊNCIA</font>"
                        f'<br/><font size="10">{_display_text(report.title)}</font>',
                        body_style,
                    ),
                    "",
                ],
                [
                    Paragraph(
                        f'<font name="{_FONT_BOLD}" size="8" color="#526358">'
                        "DESCRIÇÃO DO SERVIÇO EXECUTADO</font>"
                        f'<br/>{_display_text(report.description)}',
                        body_style,
                    ),
                    "",
                ],
            ],
            colWidths=[document.width / 2] * 2,
            hAlign="LEFT",
        )
        service_table.setStyle(
            TableStyle(
                [
                    ("SPAN", (0, 1), (1, 1)),
                    ("SPAN", (0, 2), (1, 2)),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F6FAF7")),
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#D1E2D5")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1E2D5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )

        story = [
            KeepTogether(
                [
                    Paragraph("INFORMAÇÕES DO SERVIÇO", section_style),
                    service_table,
                ]
            ),
            Paragraph("REGISTROS FOTOGRÁFICOS", section_style),
        ]
        pairs = [pair for pair in report.pairs if pair.is_complete]
        for pair in pairs:
            gap = 8
            column_width = (document.width - gap) / 2
            before, after = pair.before, pair.after
            photo_table = Table(
                [
                    [
                        Paragraph(f"ETAPA {pair.pair_index} · ANTES", label_style),
                        "",
                        Paragraph(f"ETAPA {pair.pair_index} · DEPOIS", label_style),
                    ],
                    [
                        _PhotoFrame(before, read_photo, column_width),
                        "",
                        _PhotoFrame(after, read_photo, column_width),
                    ],
                    [
                        _caption_text(before, caption_style),
                        "",
                        _caption_text(after, caption_style),
                    ],
                ],
                colWidths=[column_width, gap, column_width],
                hAlign="LEFT",
            )
            photo_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#EEF2EF")),
                        ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#E8F5E9")),
                        ("TEXTCOLOR", (0, 0), (0, 0), colors.HexColor("#526358")),
                        ("TEXTCOLOR", (2, 0), (2, 0), colors.HexColor("#2E7D32")),
                        ("BOX", (0, 0), (0, 1), 0.7, colors.HexColor("#D1E2D5")),
                        ("BOX", (2, 0), (2, 1), 0.7, colors.HexColor("#D1E2D5")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, 0), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
                        ("TOPPADDING", (0, 2), (-1, 2), 2),
                        ("BOTTOMPADDING", (0, 2), (-1, 2), 0),
                    ]
                )
            )
            story.append(
                KeepTogether(
                    [
                        photo_table,
                        Spacer(1, 6),
                    ]
                )
            )

        document.build(
            story,
            onFirstPage=lambda pdf, doc: _draw_report_page_chrome(pdf, doc, report),
            onLaterPages=lambda pdf, doc: _draw_report_page_chrome(pdf, doc, report),
            canvasmaker=_PageNumberCanvas,
        )
        return output.getvalue()


def _display_text(value: object | None) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        return "—"
    return "<br/>".join(escape(line) if line else "&nbsp;" for line in text.splitlines())


def _caption_text(photo: ReportPhoto, style: ParagraphStyle) -> Paragraph | str:
    caption = (photo.caption or "").strip()
    return Paragraph(f"Legenda: {_display_text(caption)}", style) if caption else ""


class _PhotoFrame(Flowable):
    def __init__(
        self,
        photo: ReportPhoto | None,
        read_photo: Callable[[str], bytes],
        width: float,
        height: float = 104,
    ):
        super().__init__()
        self.photo = photo
        self.read_photo = read_photo
        self.width = width
        self.height = height

    def wrap(self, available_width: float, available_height: float) -> tuple[float, float]:
        return min(self.width, available_width), self.height

    def draw(self) -> None:
        self.canv.saveState()
        self.canv.setFillColor(colors.white)
        self.canv.setStrokeColor(colors.HexColor("#D1E2D5"))
        self.canv.roundRect(0, 0, self.width, self.height, 4, fill=1, stroke=1)
        if self.photo is None:
            self.canv.setFillColor(colors.HexColor("#68766C"))
            self.canv.setFont(_FONT_REGULAR, 10)
            self.canv.drawCentredString(self.width / 2, self.height / 2, "—")
        else:
            inset = 7
            with BytesIO(self.read_photo(self.photo.storage_key)) as image_data:
                image = ImageReader(image_data)
                self.canv.drawImage(
                    image,
                    inset,
                    inset,
                    width=self.width - inset * 2,
                    height=self.height - inset * 2,
                    preserveAspectRatio=True,
                    anchor="c",
                    mask="auto",
                )
        self.canv.restoreState()


class _PageNumberCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.saveState()
            self.setFillColor(colors.HexColor("#68766C"))
            self.setFont(_FONT_REGULAR, 8)
            self.drawRightString(
                self._pagesize[0] - 42,
                24,
                f"Página {self._pageNumber} de {total_pages}",
            )
            self.restoreState()
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def _draw_report_page_chrome(pdf, document, report: ServiceReport) -> None:
    width, height = document.pagesize
    margin = document.leftMargin
    execution_date = report.completed_at or report.created_at
    pdf.saveState()
    pdf.setFillColor(colors.HexColor("#1B5E20"))
    pdf.setFont(_FONT_BOLD, 17)
    pdf.drawString(margin, height - 39, "AVEROTech Soluções")
    pdf.setFillColor(colors.HexColor("#526358"))
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.drawString(margin, height - 56, "Relatório de Serviço de Campo")
    pdf.setFillColor(colors.HexColor("#26352B"))
    pdf.setFont(_FONT_BOLD, 8)
    logo_size = 46
    logo_x = width - margin - logo_size
    metadata_right = logo_x - 8
    pdf.drawRightString(metadata_right, height - 39, f"ID: {report.id}")
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.drawRightString(
        metadata_right,
        height - 56,
        f"Data: {execution_date.strftime('%d/%m/%Y')}",
    )
    if _LOGO_PATH.is_file():
        pdf.drawImage(
            str(_LOGO_PATH),
            logo_x,
            height - 64,
            width=logo_size,
            height=logo_size,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )
    pdf.setStrokeColor(colors.HexColor("#D1E2D5"))
    pdf.setLineWidth(0.8)
    pdf.line(margin, height - 73, width - margin, height - 73)
    pdf.line(margin, 40, width - margin, 40)
    pdf.setFillColor(colors.HexColor("#68766C"))
    pdf.setFont(_FONT_REGULAR, 8)
    pdf.drawString(margin, 23, "AVEROTech Soluções • Relatório gerado digitalmente")
    pdf.restoreState()


def create_storage() -> StorageGateway:
    storage_configuration = (
        settings.storage_endpoint,
        settings.storage_access_key,
        settings.storage_secret_key,
        settings.storage_bucket,
    )
    if any(storage_configuration):
        if not all(storage_configuration):
            raise RuntimeError("S3-compatible storage configuration is incomplete.")
        return S3Storage(
            settings.storage_endpoint,
            settings.storage_region,
            settings.storage_access_key,
            settings.storage_secret_key,
            settings.storage_bucket,
        )
    if settings.environment.lower() == "production":
        raise RuntimeError("Production cannot use ephemeral local file storage.")
    return LocalStorage(settings.storage_path)


storage = create_storage()
