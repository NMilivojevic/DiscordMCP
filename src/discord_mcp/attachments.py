"""Convierte los bytes de un adjunto en algo que el modelo pueda leer."""

from __future__ import annotations

import io

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_IMAGE_SIDE = 2000
MAX_PDF_PAGES = 5  # páginas por llamada


def _to_jpeg(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85)
    return out.getvalue()


def render(data: bytes, first_page: int = 1) -> list[str | bytes]:
    """Devuelve una lista de textos (str) e imágenes JPEG (bytes).

    El tipo se detecta por el contenido, no por el nombre del archivo.
    Lanza ValueError si el formato no se puede leer o la página no existe.
    """
    if data[:5] == b"%PDF-":
        return _render_pdf(data, first_page)
    try:
        with Image.open(io.BytesIO(data)) as image:
            return [_to_jpeg(image)]
    except (UnidentifiedImageError, Image.DecompressionBombError):
        pass
    try:
        return [data.decode("utf-8")]
    except UnicodeDecodeError:
        raise ValueError("Formato no soportado (sólo imágenes, PDF y texto UTF-8).") from None


def _render_pdf(data: bytes, first_page: int) -> list[str | bytes]:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise ValueError(f"No se pudo abrir el PDF: {exc}") from exc
    try:
        total = len(pdf)
        if not 1 <= first_page <= total:
            raise ValueError(f"El PDF tiene {total} páginas; first_page={first_page} no existe.")
        last = min(total, first_page + MAX_PDF_PAGES - 1)
        parts: list[str | bytes] = [f"PDF: páginas {first_page}-{last} de {total}."]
        for number in range(first_page, last + 1):
            page = pdf[number - 1]
            text = page.get_textpage().get_text_bounded().strip()
            parts.append(f"--- Página {number} ---\n{text}")
            # Siempre se renderiza: los escaneos no tienen texto y las tablas lo desordenan.
            scale = min(2.0, MAX_IMAGE_SIDE / max(page.get_size()))
            parts.append(_to_jpeg(page.render(scale=scale).to_pil()))
        return parts
    finally:
        pdf.close()
