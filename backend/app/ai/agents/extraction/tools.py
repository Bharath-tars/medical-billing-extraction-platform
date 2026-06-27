"""Tools the extraction agent uses to navigate a document.

Kept deliberately small: the agent receives a compact page index in its prompt and pulls full
page text on demand with ``read_page``. This keeps the context window lean and lets the agent
follow tables that span multiple pages.
"""
from __future__ import annotations

from agents import function_tool
from agents.tool_context import ToolContext

from app.ai.context import RunContext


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
            return page.page_content or "(no extractable text on this page)"
    return f"(page {page_num} not found; document has {document.num_pages} pages)"
