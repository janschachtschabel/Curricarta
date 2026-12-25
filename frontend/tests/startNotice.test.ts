import { describe, expect, it } from "vitest";

import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { failureNotice } from "@/notice";
import { startNotice } from "@/startNotice";

const FAILED = "Der Lauf wurde nicht gestartet.";
const LOST = "Sieh erst nach.";

describe("a start's failure", () => {
  it.each([
    ["no answer came", new ApiError("network", 0)],
    ["the server failed on the way", new ApiError("server", 503, "service_unavailable", "Try again shortly.")],
    ["a proxy gave up waiting", new ApiError("server", 504)],
    ["the answer was cut off", new SyntaxError("Unexpected end of JSON input")],
  ])("says a start may have begun where no answer came: %s", (_, error) => {
    // no "try again" of the general reasons beside it: the words say what to do first
    expect(startNotice(error, FAILED, LOST)).toEqual({ text: LOST, failed: true });
  });

  it.each([
    ["a refusal the page knows", new ApiError("server", 429, "too_many_starts")],
    ["one it does not", new ApiError("server", 409, "conflict", "It is taken.")],
    ["one with a wait", new ApiError("server", 429, "too_many_requests", "Slow down.", {}, 30)],
  ])("says it did not begin where the server refused: %s", (_, error) => {
    expect(startNotice(error, FAILED, LOST)).toEqual(failureNotice(error, FAILED));
  });

  it("says it in the same words of every start, the alignment run's too: a server that failed did answer", () => {
    for (const key of ["states.startUnknown", "alignments.run.startUnknown", "alignments.run.foundRunning"]) {
      expect(t(key)).toMatch(/^Auf den Start kam keine brauchbare Antwort/);
    }
  });

  it("promises that nothing runs twice only where a second start costs nothing", () => {
    expect(t("states.startUnknown")).toContain("Doppelt läuft er nicht");
    for (const key of ["sources.import.startUnknown", "documents.start.startUnknown", "documents.findings.repair.startUnknown"]) {
      expect(t(key)).toContain("Lade die Seite neu und sieh zuerst");
      expect(t(key)).not.toContain("Doppelt");
    }
  });
});
