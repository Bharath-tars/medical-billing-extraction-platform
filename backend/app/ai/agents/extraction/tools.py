"""Tools the extraction agent uses to navigate a document.

Kept deliberately small: the agent receives a compact page index in its prompt and pulls full
page text on demand with ``read_page``. This keeps the context window lean and lets the agent
follow tables that span multiple pages.
"""
from __future__ import annotations

from agents import function_tool
from agents.tool_context import ToolContext

from app.ai.context import RunContext


def _page_text(content: str | None) -> str:
    return content or "(no extractable text on this page)"


@function_tool
async def read_page(ctx: ToolContext[RunContext], page_num: int) -> str:
    """Return the full extracted text of a single page.

    Args:
        page_num: 1-based page number to read.

    Returns:
        The page's text, or a short notice if the page does not exist.
    """
    document = ctx.context.document
    for page in document.pages:
        if page.page_num == page_num:
            return _page_text(page.page_content)
    return f"(page {page_num} not found; document has {document.num_pages} pages)"


@function_tool
async def read_pages(ctx: ToolContext[RunContext], page_nums: list[int]) -> str:
    """Return the full text of several pages at once, each under a ``=== Page N ===`` header.

    Prefer this over many ``read_page`` calls: batch a whole range (or the entire document) in
    one step so large, multi-record documents fit within the agent's turn budget. Reading one
    page per turn is the main cause of incomplete extraction on long documents.

    Args:
        page_nums: 1-based page numbers to read (e.g. ``[1, 2, 3, ... ]`` or a full range).

    Returns:
        Each requested page's text, separated by page headers.
    """
    document = ctx.context.document
    by_num = {page.page_num: page for page in document.pages}
    chunks: list[str] = []
    for n in page_nums:
        page = by_num.get(n)
        if page is None:
            chunks.append(
                f"=== Page {n} ===\n(page not found; document has {document.num_pages} pages)"
            )
        else:
            chunks.append(f"=== Page {n} ===\n{_page_text(page.page_content)}")
    return "\n\n".join(chunks) or "(no pages requested)"
