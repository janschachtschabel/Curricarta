// Why a job failed, in German: the job names it by a code (its `error_code`),
// the page says it in its own words. tests/jobMessages.test.ts checks that
// every code listed is one a job ends with.
import { t } from "@/i18n/de";

export const JOB_FAILURE_CODES = [
  // source.fetch (backend app/sources/fetch_job.py)
  "url_not_allowed",
  "download_refused",
  "unsupported_type",
  "archive_too_large",
  "source_missing",
  "file_too_large",
  "too_many_redirects",
  "bad_answer",
  "download_throttled",
  // source.fetch_listed (the same file, and app/sources/polite.py)
  "robots_forbidden",
  "host_resting",
  // source.convert (backend app/conversion/job.py, FailureCode in app/db/conversions.py)
  "conversion_gone",
  "unreadable",
  "too_many_pages",
  "too_dense",
  "needs_ocr",
  "empty",
  "timed_out",
  "died",
  "crashed",
  "not_pdf",
  "file_gone",
  "no_pages",
  "too_many_ocr_pages",
  // extract.run (backend app/pipeline/run.py, asking.py, unit_question.py, side_by_side.py, watch.py)
  "budget_exhausted",
  "run_over_budget",
  // batch.extract (backend app/pipeline/asking.py, watch.py): the cap of the batch, not the account's budget
  "batch_cap",
  "price_changed",
  "model_unanswered",
  "answer_cut",
  "model_not_configured",
  "model_refused",
  "prefix_too_long",
  "document_gone",
  "document_has_tree",
  // extract.repair, extract.check and interpret.run (backend app/pipeline/x6_repair.py, x5_check.py, n1_decompose.py)
  "document_not_checked",
  // extract.run and extract.repair, a node an editor took away (backend app/pipeline/x4_unit.py, x6_unit.py)
  "node_gone",
  // interpret.run, embed.run, interpret.link, align.run and align.choose (backend app/pipeline/interpretation.py)
  "interpretation_locked",
  // interpret.run and interpret.link (backend app/pipeline/n1_decompose.py, n1_link.py)
  "not_interpretable",
  // align.run and align.choose (backend app/pipeline/alignment.py, n2_batches.py)
  "authority_not_loaded",
  // align.choose (backend app/pipeline/n2_choose.py)
  "other_model",
  // source.mem_catalog and extract.mem_import (backend app/sources/mem/catalog.py, import_job.py)
  "mem_refused",
  "mem_unknown_plan",
  "mem_unwritable",
  "mem_unavailable",
  // any job (app/jobs/outcome.py, app/jobs/queue.py)
  "handler_error",
  "result_not_storable",
  "lease_lost",
] as const;

type JobFailureCode = (typeof JOB_FAILURE_CODES)[number];

export function isJobFailureCode(code: unknown): code is JobFailureCode {
  return (JOB_FAILURE_CODES as readonly unknown[]).includes(code);
}

/** The page's words for why a job failed; the general ones for a code it does not know. */
export function jobFailureText(code: string | null): string {
  return isJobFailureCode(code) ? t(`jobs.failures.${code}`) : t("jobs.failedUnknown");
}
