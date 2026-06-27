"""Vision-model OCR for image-only (scanned) PDF pages.

When ``pypdf`` extracts no text from a page, the page is almost certainly a scan. Rather than
take a hard dependency on a system OCR binary (Tesseract), we render the page to a PNG with
PyMuPDF and ask the same OpenAI vision model to transcribe it. The transcribed text flows back
into the normal ``Document``/``Page`` structure, so the extraction agent works unchanged — a
scanned document becomes a text document a step earlier in the pipeline.

Trade-off: OCR pages cost extra vision calls (sequential, synchronous) that are not counted in
the job's ``token_usage``/``cost_usd`` today; OCR quality is the model's, not Tesseract's.
"""
from __future__ import annotations

import base64
from pathlib import Path

import pymupdf  # PyMuPDF (also importable as ``fitz``)
from openai import OpenAI

from app.core.common.logger import get_logger

_OCR_PROMPT = (
    "This is one page of a scanned medical-billing document. Transcribe ALL text exactly as it "
    "appears, preserving line breaks and table/column structure as best you can. Output only the "
    "transcribed text — no commentary, no markdown fences."
)


class VisionOcr:
    """Transcribe a scanned PDF page with the OpenAI vision model (no system OCR binary)."""

    def __init__(self, *, model: str, dpi: int = 200) -> None:
        self._model = model
        self._dpi = dpi
        self._client = OpenAI()
        self.logger = get_logger(__name__)

    def _render(self, path: str | Path, page_index: int) -> bytes:
        with pymupdf.open(path) as doc:
            return doc[page_index].get_pixmap(dpi=self._dpi).tobytes("png")

    def _transcribe(self, png_bytes: bytes) -> str:
        b64 = base64.b64encode(png_bytes).decode()
        resp = self._client.responses.create(
            model=self._model,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": _OCR_PROMPT},
                        {"type": "input_image", "image_url": f"data:image/png;base64,{b64}"},
                    ],
                }
            ],
        )
        return (resp.output_text or "").strip()

    def ocr_page(self, path: str | Path, page_index: int) -> str:
        """Render + transcribe one page. Returns "" on any failure (never raises)."""
        try:
            text = self._transcribe(self._render(path, page_index))
            self.logger.info("ocr_page", page=page_index + 1, chars=len(text))
            return text
        except Exception:  # noqa: BLE001 — OCR is best-effort; a failure just leaves the page blank
            self.logger.exception("ocr_page_failed", page=page_index + 1)
            return ""
