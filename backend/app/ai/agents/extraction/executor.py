"""Runs the extraction agent over one document and returns structured output + usage.

Mirrors the ``EchoAgentExecutor`` pattern: render the user prompt, run the agent loop, return
``(output, usage)``. The user prompt carries a compact page index; the agent reads full pages
on demand via the ``read_page`` tool.
"""
from __future__ import annotations

import json
from typing import Awaitable, Callable

from agents import Agent, Runner, Usage

from app.ai.agents.extraction.schema import ExtractionAgentOutput
from app.ai.agents.factory import AgentFactory
from app.ai.config import EXTRACTION_AGENT_CONFIG
from app.ai.context import RunContext
from app.core.common.logger import get_logger

_PREVIEW_CHARS = 240

# Async sink the worker injects so the agent can stream live progress (percent, message) to the
# job row. None when running outside the worker (e.g. the accuracy harness or tests).
ProgressFn = Callable[[int, str], Awaitable[None]]


def _parse_page_args(arguments: object) -> list[int]:
    """Best-effort extract the page numbers from a read_page/read_pages tool call's arguments."""
    if not arguments:
        return []
    try:
        data = json.loads(arguments) if isinstance(arguments, str) else arguments
    except (ValueError, TypeError):
        return []
    if not isinstance(data, dict):
        return []
    raw = data.get("page_nums")
    if isinstance(raw, list):
        out: list[int] = []
        for n in raw:
            try:
                out.append(int(n))
            except (ValueError, TypeError):
                continue
        return out
    if "page_num" in data:
        try:
            return [int(data["page_num"])]
        except (ValueError, TypeError):
            return []
    return []


class ExtractionAgentExecutor:
    """Executes the extraction agent for a single document run."""

    def __init__(
        self,
        *,
        agent: Agent[RunContext] | None = None,
        model: str | None = None,
        max_turns: int = 12,
    ) -> None:
        self.agent = agent or AgentFactory.build_extraction_agent(model=model)
        self.max_turns = max(1, max_turns)
        self.logger = get_logger(__name__)

    def _page_index(self, ctx: RunContext) -> str:
        """A compact, scannable index of pages for the prompt."""
        lines: list[str] = []
        for page in ctx.document.pages:
            preview = " ".join((page.page_content or "").split())[:_PREVIEW_CHARS]
            char_count = len(page.page_content or "")
            lines.append(f"- Page {page.page_num} ({char_count} chars): {preview}")
        return "\n".join(lines) or "(no pages)"

    async def _render_user(self, ctx: RunContext) -> str:
        return await ctx.prompt_loader.render(
            EXTRACTION_AGENT_CONFIG.input_key,
            {
                "doc_id": ctx.document.doc_id,
                "total_pages": ctx.document.num_pages,
                "page_index": self._page_index(ctx),
            },
        )

    async def run(
        self, ctx: RunContext, *, progress: ProgressFn | None = None
    ) -> tuple[ExtractionAgentOutput, Usage]:
        """Run the agent and return its structured output and token usage.

        When ``progress`` is given, streams real, step-by-step activity to it as the agent reads
        pages and produces output — driven by the agent's actual tool calls via
        ``Runner.run_streamed`` (loading -> reading pages X-Y -> extracting -> done). The
        structured output itself is not token-streamed, so progress is step/page-level.
        """
        user_text = await self._render_user(ctx)
        total_pages = max(1, ctx.document.num_pages)
        self.logger.info(
            "extraction_agent_started", doc_id=ctx.document.doc_id, pages=total_pages
        )

        async def emit(percent: int, message: str) -> None:
            if progress is None:
                return
            try:
                await progress(percent, message)
            except Exception:  # noqa: BLE001 — progress is best-effort; never break extraction
                self.logger.debug("progress_emit_failed", exc_info=True)

        await emit(12, f"Reading a {total_pages}-page document")

        result = Runner.run_streamed(
            self.agent, user_text, context=ctx, max_turns=self.max_turns
        )
        pages_seen = 0
        announced_extracting = False
        async for event in result.stream_events():
            if getattr(event, "type", None) != "run_item_stream_event":
                continue
            if event.name == "tool_called":
                raw = getattr(event.item, "raw_item", None)
                tool_name = getattr(raw, "name", None)
                if tool_name in ("read_page", "read_pages"):
                    nums = _parse_page_args(getattr(raw, "arguments", None))
                    pages_seen = min(total_pages, pages_seen + (len(nums) or 1))
                    pct = 15 + int(53 * pages_seen / total_pages)
                    if nums:
                        lo, hi = min(nums), max(nums)
                        label = f"Reading page {lo}" if lo == hi else f"Reading pages {lo}–{hi}"
                    else:
                        label = "Reading document pages"
                    await emit(min(70, pct), label)
            elif event.name == "message_output_created" and not announced_extracting:
                announced_extracting = True
                await emit(82, "Extracting structured records")

        output = result.final_output
        if not isinstance(output, ExtractionAgentOutput):
            output = ExtractionAgentOutput()
        await emit(
            94, f"Extracted {len(output.records)} records, {len(output.flagged)} flagged"
        )
        self.logger.info(
            "extraction_agent_completed",
            doc_id=ctx.document.doc_id,
            records=len(output.records),
            flagged=len(output.flagged),
        )
        return output, result.context_wrapper.usage
