"""Helpers for rendering PDFs and normalizing uploaded images."""

import io
from pathlib import Path
import pymupdf
from PIL import Image, ImageOps


def render_file_to_images(
    file_bytes: bytes,
    filename: str,
    max_pages: int = 5,
    dpi: int = 180,
) -> tuple[list[bytes], str]:
    """Convert an uploaded PDF or image into PNG page bytes and extract any embedded text.

    Returns:
        (list_of_png_bytes, embedded_text_if_any)
    """
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        png_pages: list[bytes] = []
        text_chunks: list[str] = []
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)

        for idx, page in enumerate(doc):
            if idx >= max_pages:
                break
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            png_pages.append(pix.tobytes("png"))
            page_text = page.get_text("text").strip()
            if page_text:
                text_chunks.append(f"--- Page {idx + 1} ---\n{page_text}")

        doc.close()
        return png_pages, "\n\n".join(text_chunks)

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}:
        img = Image.open(io.BytesIO(file_bytes))
        img = ImageOps.exif_transpose(img).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return [buf.getvalue()], ""

    raise ValueError(f"Unsupported file format '{ext}'. Upload a PDF, PNG, or JPG/JPEG.")
