"""Runs the extraction agent over one document and returns structured output + usage.

Mirrors the ``EchoAgentExecutor`` pattern: render the user prompt, run the agent loop, return
``(output, usage)``. The user prompt carries a compact page index; the agent reads full pages
on demand via the ``read_page`` tool.
"""
from __future__ import annotations

from agents import Agent, Runner, Usage

from app.ai.agents.extraction.schema import ExtractionAgentOutput
from app.ai.agents.factory import AgentFactory
from app.ai.config import EXTRACTION_AGENT_CONFIG
from app.ai.context import RunContext
from app.core.common.logger import get_logger

_PREVIEW_CHARS = 240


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

    async def run(self, ctx: RunContext) -> tuple[ExtractionAgentOutput, Usage]:
        """Run the agent and return its structured output and token usage."""
        user_text = await self._render_user(ctx)
        self.logger.info(
            "extraction_agent_started",
            doc_id=ctx.document.doc_id,
            pages=ctx.document.num_pages,
        )
        result = await Runner.run(
            self.agent, user_text, context=ctx, max_turns=self.max_turns
        )
        output = result.final_output
        if not isinstance(output, ExtractionAgentOutput):
            output = ExtractionAgentOutput()
        self.logger.info(
            "extraction_agent_completed",
            doc_id=ctx.document.doc_id,
            records=len(output.records),
            flagged=len(output.flagged),
        )
        return output, result.context_wrapper.usage
