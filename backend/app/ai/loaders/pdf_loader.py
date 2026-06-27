"""Turn a PDF file on disk into the pipeline's ``Document`` / ``Page`` structure.

``DocumentLoader`` is the abstraction (Strategy) so the pipeline does not depend on a concrete
PDF library; ``PdfDocumentLoader`` is the pypdf-backed implementation. Swapping in an
OCR-capable loader later is a drop-in replacement.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from pypdf import PdfReader

from app.ai.types import Document, Page


class DocumentLoader(ABC):
    """Loads a source file into a ``Document``."""

    @abstractmethod
    def load(self, path: str | Path, doc_id: str) -> Document:
        """Read ``path`` and return a ``Document`` identified by ``doc_id``."""
        raise NotImplementedError


class PdfDocumentLoader(DocumentLoader):
    """Loads a PDF into ``Document``/``Page`` using pypdf text extraction.

    Pages with no extractable text (e.g. scanned images) yield empty content; deciding how to
    handle that is the agent's responsibility, not the loader's.
    """

    def load(self, path: str | Path, doc_id: str) -> Document:
        reader = PdfReader(str(path))
        pages: list[Page] = [
            Page(page_num=index, page_content=(page.extract_text() or "").strip())
            for index, page in enumerate(reader.pages, start=1)
        ]
        return Document(doc_id=doc_id, num_pages=len(pages), pages=pages)
