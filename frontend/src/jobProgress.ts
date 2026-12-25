// How far a job has come: the progress codes the page has words for (jobs.progress),
// each with the numbers its words need. tests/jobProgressCodes.test.ts holds them to
// the codes the backend's jobs report.
import type { JobProgressNote } from "@/api";
import { t, type MessageParams } from "@/i18n/de";

export const JOB_PROGRESS: Readonly<Record<string, readonly string[]>> = {
  // source.check (backend app/sources/check_job.py)
  checking: ["done", "total"],
  // source.fetch_listed (backend app/sources/fetch_job.py), as it ends
  host_resting: ["host"],
  // source.convert (backend app/conversion/job.py)
  converting: [],
  // extract.run (backend app/pipeline/progress.py, ProgressCode)
  extract_profile: [],
  extract_outline: ["headings"],
  extract_segments: ["units"],
  extract_frame: [],
  extract_statements: ["done", "total"],
  check_document: [], // extract.check too (backend app/pipeline/x5_check.py)
  // extract.repair (backend app/pipeline/x6_repair.py)
  repair_units: ["done", "total"],
  // extract.mem_import (backend app/sources/mem/import_job.py)
  mem_read: [],
  mem_anchor: [],
  // interpret.run, embed.run and interpret.link (backend app/pipeline/interpretation.py)
  interpret_decompose: ["done", "total"],
  interpret_embed: ["done", "total"],
  interpret_link: ["done", "total"],
  // align.run (backend app/pipeline/alignment.py)
  align_concepts: ["done"],
  // align.choose (backend app/pipeline/n2_write.py)
  align_choose: ["done", "total"],
};

/** The parameters that are words; every other one is a number. */
const WORDS: ReadonlySet<string> = new Set(["host"]);

/** The progress in the page's words; none for a code it has no words for, or numbers missing. */
export function progressText(progress: JobProgressNote | null | undefined): string {
  // its own codes only: "constructor" is every object's
  const needed = progress && Object.hasOwn(JOB_PROGRESS, progress.code) ? JOB_PROGRESS[progress.code] : undefined;
  if (!progress || !needed) return "";
  const params: MessageParams = {};
  for (const name of needed) {
    const value = progress.params[name];
    if (typeof value !== "number" && !(WORDS.has(name) && typeof value === "string")) return "";
    params[name] = value;
  }
  return t(`jobs.progress.${progress.code}`, params);
}
