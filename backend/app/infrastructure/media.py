from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Callable

from PIL import Image, ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
import boto3
from botocore.config import Config

from app.application.ports import ImageProcessor, PdfGenerator, StorageGateway
from app.domain.entities import ServiceReport
from app.domain.errors import ValidationError
from app.infrastructure.config import settings


class LocalStorage(StorageGateway):
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = PurePosixPath(key)
        if safe.is_absolute() or ".." in safe.parts:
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
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(s3={"addressing_style": "path"}),
        )
        self.bucket = bucket

    def save(self, key: str, content: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentType="image/jpeg")

    def read(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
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
                image = image.convert("RGB")
                output = BytesIO()
                image.save(output, format="JPEG", quality=78, optimize=True)
                return output.getvalue()
        except (OSError, Image.DecompressionBombError) as error:
            raise ValidationError("Arquivo de imagem inválido ou não suportado.") from error


class ReportLabPdfGenerator(PdfGenerator):
    def generate(self, report, client, read_photo: Callable[[str], bytes]) -> bytes:
        output = BytesIO()
        pdf = canvas.Canvas(output, pagesize=A4)
        width, height = A4
        margin = 42

        def header() -> float:
            pdf.setFillColor(colors.HexColor("#1f6b45"))
            pdf.rect(0, height - 90, width, 90, fill=1, stroke=0)
            pdf.setFillColor(colors.white)
            pdf.setFont("Helvetica-Bold", 18)
            pdf.drawString(margin, height - 40, "Verde Soluções")
            pdf.setFont("Helvetica", 10)
            pdf.drawString(margin, height - 60, "Relatório de serviço de campo")
            pdf.setFillColor(colors.HexColor("#18251e"))
            pdf.setFont("Helvetica-Bold", 15)
            pdf.drawString(margin, height - 122, report.title)
            pdf.setFont("Helvetica", 10)
            pdf.drawString(margin, height - 142, f"Cliente: {client.name}")
            pdf.drawString(margin, height - 158, report.created_at.strftime("%d/%m/%Y"))
            return height - 185

        y = header()
        if report.description:
            pdf.setFont("Helvetica", 9)
            for line in _wrap(report.description, 95):
                if y < 70:
                    pdf.showPage()
                    y = header()
                pdf.drawString(margin, y, line)
                y -= 13
            y -= 8

        pairs = [pair for pair in report.pairs if pair.is_complete]
        for pair in pairs:
            if y < 205:
                pdf.showPage()
                y = header()
            pdf.setFont("Helvetica-Bold", 10)
            pdf.drawString(margin, y, f"Etapa {pair.pair_index}")
            y -= 12
            box_width = (width - 2 * margin - 12) / 2
            box_height = 142
            for index, (photo, label) in enumerate(((pair.before, "ANTES"), (pair.after, "DEPOIS"))):
                x = margin + index * (box_width + 12)
                pdf.setFillColor(colors.HexColor("#eaf3ed"))
                pdf.roundRect(x, y - box_height, box_width, box_height, 6, fill=1, stroke=0)
                pdf.setFillColor(colors.HexColor("#1f6b45"))
                pdf.setFont("Helvetica-Bold", 8)
                pdf.drawString(x + 8, y - 14, label)
                if photo:
                    image = ImageReader(BytesIO(read_photo(photo.storage_key)))
                    pdf.drawImage(
                        image,
                        x + 7,
                        y - box_height + 7,
                        width=box_width - 14,
                        height=box_height - 27,
                        preserveAspectRatio=True,
                        anchor="c",
                        mask="auto",
                    )
            y -= box_height + 20
        pdf.setFont("Helvetica", 8)
        pdf.setFillColor(colors.HexColor("#66736b"))
        pdf.drawString(margin, 28, "Verde Soluções • Relatório gerado digitalmente")
        pdf.save()
        return output.getvalue()


def _wrap(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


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
