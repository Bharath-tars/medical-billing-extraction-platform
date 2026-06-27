---
name: extraction-agent
description: 'AI agent/tool/prompt design and the medical-billing extraction domain rules for this repo. USE WHEN building the extraction pipeline, agent executors, tools, Jinja prompt templates, the orchestrator/RunContext, output schema (BillingRecord/FlaggedRecord), token/cost metrics, choosing an OpenAI model, or deciding what to extract vs. flag. Enforces: gpt-5.4 family only (no -pro), hand-written orchestration (no LangChain/LlamaIndex/CrewAI/AutoGen), one record per provider episode, prefer summary pages, never merge insurer vs third-party, flag genuine ambiguity. Do NOT use for RLS/auth (use rls-isolation) or generic layering (use backend-architecture).'
---

# Extraction Agent & Domain Rules

Build the extraction pipeline by hand on the OpenAI Agents SDK. The `echo` agent under
[backend/app/ai](../../../backend/app/ai) is the **pattern, not the solution**.

## Model & budget rules

- Use the **`gpt-5.4` family**: `gpt-5.4` (hardest reasoning), `gpt-5.4-mini` (default
  workhorse), `gpt-5.4-nano` (cheap/simple). Match model to the job.
- **Never `gpt-5.4-pro` or any `-pro` variant.**
- Keep calls **modest**: do parsing, layout work, and fixtures offline; reserve LLM calls for
  judgment. Cache aggressively (see rls-isolation cache rules).
- **No orchestration frameworks** (LangChain, LlamaIndex, CrewAI, AutoGen). State, handoffs,
  and control flow are your own code. Be able to describe exactly what enters the context
  window each turn: system prompt, tools, messages, retrieval.

## Pipeline pattern (mirror the echo example)

| Piece | File | Role |
|---|---|---|
| Orchestrator | [ai/orchestrator.py](../../../backend/app/ai/orchestrator.py) | runs stages for one document, aggregates outputs + metrics, returns `OrchestratorResult`. |
| RunContext | [ai/context.py](../../../backend/app/ai/context.py) | shared state across executors for one run; **attach stage outputs as new fields**, do not pass them as args. |
| Executor | [ai/agents/echo/executor.py](../../../backend/app/ai/agents/echo/executor.py) | renders prompt → `Runner.run(agent, …, context=ctx)` → returns `(output, usage)`. |
| Agent factory | [ai/agents/factory.py](../../../backend/app/ai/agents/factory.py) | builds `Agent` with model + tools + instructions. |
| Tools | [ai/tools.py](../../../backend/app/ai/tools.py) | `@function_tool` async fns taking `ToolContext[RunContext]`. |
| Prompts | [ai/prompts/templates](../../../backend/app/ai/prompts/templates) | Jinja `system.j2` / `user.j2`, rendered via `PromptLoader`. |
| Types | [ai/types.py](../../../backend/app/ai/types.py) | `Document`/`Page`, `RunMetrics`. |

To add a stage: create a new agent dir (templates + executor + factory entry), wire it into
the orchestrator, and attach its output onto `RunContext` for downstream stages.

## Output schema (authoritative in code)

[app/models/extraction.py](../../../backend/app/models/extraction.py) defines `BillingRecord`
and `FlaggedRecord`; field meanings are the Pydantic `Field(description=…)`. The job result
envelope is in [docs/schema.md](../../../docs/schema.md). Conform exactly — non-conforming
records score zero. Null/blank rules: real value, `0.0` only when explicitly zero, `null`
when absent/ambiguous, `[]` when N/A (e.g. pharmacy `cpt_codes`). Never emit `"N/A"`,
`"Unknown"`, or `""`.

## Domain extraction rules (from docs/domain.md)

- **One output row per provider episode** — a high-level financial summary, **not** every
  itemized line.
- **Prefer the summary page**; only re-sum itemized rows when no summary exists.
- **Insurer vs. third party are never merged.** `ins_paid` = combined insurer-side amount;
  PBMs/workers'-comp/discount programs/law firms are `third_parties` (names only). Insurers
  are names only; per-insurer dollar splits are not emitted.
- **Provider = facility/practice/pharmacy name**, never an individual clinician; never the
  custodian.
- **Pharmacy:** no CPT codes (`[]`), provider = pharmacy, date = fill date, PBM = third party.
- **TP/PT columns:** `TP Paid` → third party, `PT Paid` → patient `payments`; if no summary,
  `total_charges = TP + PT` (an assumption — flag it).
- **Unknown payer:** label a generic `"Payment"`, leave insurer blank, show resulting balance,
  flag it. Never guess a payer.
- **Dates:** treatment/service/fill date, not payment/posted date; preserve the document's
  format, don't normalize.
- **`page` is required** — source page(s) as a string (`"12"` or `"12-14"`).

## Flagging rubric

Surface uncertainty as either correct values in `records` or an honest `FlaggedRecord` — never
a confident-but-wrong row. Flag (with `severity` low/medium/high, affected `fields`, and `row`
when it maps to a record) when: ≥4 of the 5 core money fields (total_charges, ins_paid,
adjustment, payments, balance) are unresolvable; a payment exists but the payer is genuinely
undeterminable; total charges can't be found at all; or column→value mapping is ambiguous.
Balance: do not penalize flagged uncertain rows, but **flagging almost everything reads as
avoiding extraction** — most rows should land in `records` with defensible values.

## Metrics (required, M2+)

Bridge the raw Agents SDK `Usage` into `RunMetrics`
([ai/types.py](../../../backend/app/ai/types.py)) and persist per job: `token_usage`
(`input`/`output`/`total`), `cost_usd` (from documented `gpt-5.4`-family pricing assumptions),
`processing_duration_seconds` (wall clock from worker start to terminal state). Capture what
you can even on `failed` jobs.

## Do the homework

Before coding extraction, work each sample PDF in [data/](../../../data) against its
`doc_0NN_gt.json`. Ground truth is camelCase (`treatmentDate`, `cptCodes`, `insPaid`); the
models are snake_case — map between them when comparing. The LLM only amplifies a spec you
already understand.
