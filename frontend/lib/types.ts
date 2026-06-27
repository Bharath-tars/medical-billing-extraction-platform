/**
 * Shared domain types, sourced directly from the backend's OpenAPI schema.
 *
 * `api-schema.ts` is generated from FastAPI's `/openapi.json` (run `pnpm gen:api`), so these
 * aliases stay in lock-step with the real API contract instead of being hand-maintained.
 */

import type { components } from "./api-schema";

/** An extraction job as returned by the API (`JobModel` in the OpenAPI schema). */
export type Job = components["schemas"]["JobModel"];
/** One extracted billing episode. */
export type BillingRecord = components["schemas"]["JobBillingRecord"];
/** An item flagged for manual review. */
export type FlaggedRecord = components["schemas"]["JobFlaggedRecord"];
/** Token counts for the extraction run. */
export type TokenUsage = components["schemas"]["TokenUsage"];
/** Job lifecycle status. */
export type JobStatus = Job["status"];

/** Envelope shape returned by the FastAPI layer (`SuccessResponse` in the schema). */
export interface ApiEnvelope<T> {
  success: boolean;
  message: string;
  data: T | null;
}
