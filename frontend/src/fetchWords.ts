// Why the file of a listed entry was not fetched, in an entry's own words where a job's general ones have the reader
// take another address: this one stays (CandidateFetch.vue; a source of a batch, batchWords.ts).
import { t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";

export function fetchFailureText(code: string): string {
  switch (code) {
    case "url_not_allowed":
    case "unsupported_type":
    case "too_many_redirects":
      return t(`entryPage.fetch.failures.${code}`);
    default:
      return jobFailureText(code);
  }
}
