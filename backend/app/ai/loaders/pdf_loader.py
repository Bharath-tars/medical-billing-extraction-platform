"""Turn a PDF file on disk into the pipeline's ``Document`` / ``Page`` structure.

``DocumentLoader`` is the abstraction (Strategy) so the pipeline does not depend on a concrete
PDF library; ``PdfDocumentLoader`` is the pypdf-backed implementation. Swapping in an
OCR-capable loader later is a drop-in replacement.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

from pypdf import PdfReader

from app.ai.types import Document, Page
from app.core.common.logger import get_logger

# (pdf_path, 0-based page index) -> transcribed text. See ``vision_ocr.VisionOcr.ocr_page``.
OcrFn = Callable[[str | Path, int], str]


class DocumentLoader(ABC):
    """Loads a source file into a ``Document``."""

    @abstractmethod
    def load(self, path: str | Path, doc_id: str) -> Document:
        """Read ``path`` and return a ``Document`` identified by ``doc_id``."""
        raise NotImplementedError


class PdfDocumentLoader(DocumentLoader):
    """Loads a PDF into ``Document``/``Page`` using pypdf text extraction, with an OCR fallback.

    Most billing PDFs are text-based, so pypdf's ``extract_text`` is used first. When a page
    yields (almost) no text it is treated as a scan/image: if an ``ocr`` backend is configured,
    the page is rendered and transcribed so a scanned document still becomes usable text. Without
    an OCR backend, empty pages stay empty (the historical behaviour, used by tests/fixtures).
    """

    def __init__(
        self,
        *,
        ocr: OcrFn | None = None,
        min_chars: int = 12,
        max_ocr_pages: int = 50,
    ) -> None:
        self._ocr = ocr
        self._min_chars = min_chars
        self._max_ocr_pages = max_ocr_pages
        self.logger = get_logger(__name__)

    def load(self, path: str | Path, doc_id: str) -> Document:
        reader = PdfReader(str(path))
        pages: list[Page] = []
        ocr_used = 0
        for index, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if len(text) < self._min_chars and self._ocr is not None:
                if ocr_used < self._max_ocr_pages:
                    ocr_text = self._ocr(path, index - 1)
                    if ocr_text:
                        text = ocr_text
                        ocr_used += 1
                elif ocr_used == self._max_ocr_pages:
                    self.logger.warning(
                        "ocr_page_cap_reached", doc_id=doc_id, cap=self._max_ocr_pages
                    )
                    ocr_used += 1  # log once
            pages.append(Page(page_num=index, page_content=text))
        if ocr_used:
            self.logger.info("pdf_loaded_with_ocr", doc_id=doc_id, ocr_pages=min(ocr_used, self._max_ocr_pages))
        return Document(doc_id=doc_id, num_pages=len(pages), pages=pages)
