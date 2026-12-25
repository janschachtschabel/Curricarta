import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { REFUSAL_CODES, refusalText } from "@/refusals";

const APP = join(process.cwd(), "..", "backend", "app");
const API = join(APP, "api");
// what a route and the beat of the batches start alike: refused by a code the route passes on
const STARTS = ["sources/convert_start.py", "sources/fetch_start.py", "pipeline/start.py"];

/**
 * The codes the backend answers with: the table of app/api/errors.py and its own
 * one, every route's own - a Refusal's, and a rate limit's (within_limit, too_many, app/api/limits.py) -,
 * and those of the starts a route calls.
 */
function backendCodes(): Set<string> {
  const source = readFileSync(join(API, "errors.py"), "utf8");
  const table = /CODES = \{([\s\S]*?)\}/.exec(source)?.[1] ?? "";
  const own = [...source.matchAll(/^[A-Z_]+ = "([a-z_]+)"$/gm)].map(([, code]) => code);
  const routes = readdirSync(API)
    .filter((name) => name.endsWith(".py"))
    .map((name) => readFileSync(join(API, name), "utf8"))
    .join("\n");
  const refused = [...routes.matchAll(/Refusal\(\s*\d{3},\s*"([a-z_]+)"/g)].map(([, code]) => code);
  const limited = [...routes.matchAll(/\bwithin_limit\([^)]*?"([a-z_]+)"\s*\)/g)].map(([, code]) => code);
  const passed = [...routes.matchAll(/\btoo_many\("([a-z_]+)"/g)].map(([, code]) => code);
  const starts = STARTS.map((name) => readFileSync(join(APP, name), "utf8")).join("\n");
  const begun = [...starts.matchAll(/Refused\(\s*"([a-z_]+)"/g)].map(([, code]) => code);
  const tabled = [...table.matchAll(/:\s*"([a-z_]+)"/g)].map(([, code]) => code);
  return new Set([...tabled, ...own, ...refused, ...limited, ...passed, ...begun]);
}

describe("the refusals the page says in its own words", () => {
  it("read the backend's codes", () => {
    const codes = backendCodes();
    expect(codes).toContain("service_unavailable");
    expect(codes).toContain("validation_failed");
    // a route's own, and a rate limit's
    expect(codes).toContain("file_too_large");
    expect(codes).toContain("too_many_imports");
    expect(codes).toContain("too_many_conversions");
  });

  it.each(REFUSAL_CODES)("%s is a code the backend sends", (code) => {
    // A text for a code nobody sends is wording nobody reads.
    expect(backendCodes()).toContain(code);
  });

  it.each(REFUSAL_CODES)("%s has German words", (code) => {
    const text = refusalText(code);

    expect(text).not.toBeNull();
    expect(text).not.toContain("refusals.");
  });

  it("say why a document is not extracted, a draft copy's and an import's", () => {
    const text = refusalText("not_extractable");

    expect(text).toContain("Entwurfskopie");
    expect(text).toContain("MEM-Schule");
  });

  it.each(["not_checked", "not_extracted"] as const)("%s points an import to its restart", (code) => {
    expect(refusalText(code)).toMatch(/Import aus MEM-Schule: Starte den Import erneut/);
  });

  it("tell an import that broke off before its tree to start it again", () => {
    expect(refusalText("not_extractable")).toMatch(/Starte den Import erneut/);
  });

  // a missing text shows nowhere else: the page would say the server's English
  it.each([
    ["not_yours_to_edit", /nur lesen/],
    ["private_entry", /gehört einem anderen Konto/],
    ["rights_changed", /Rechtestatus der Quelle hat sich geändert/],
    ["mem_not_published", /MEM-Schule/],
    ["wording_hidden", /Wortlaut.*zeigen wir hier nicht/],
  ])("%s, of a published document or one to publish, is worded", (code, words) => {
    expect(backendCodes()).toContain(code);
    expect(refusalText(code)).toMatch(words);
  });

  it("tell an upload the replica has no room for to come back in a few seconds", () => {
    expect(backendCodes()).toContain("uploads_busy");
    expect(refusalText("uploads_busy")).toMatch(/in ein paar Sekunden/);
  });

  it("tell an upload that arrived too slowly to try a faster connection or a smaller file", () => {
    expect(backendCodes()).toContain("upload_too_slow");
    expect(refusalText("upload_too_slow")).toMatch(/schnelleren Verbindung/);
    expect(refusalText("upload_too_slow")).toMatch(/kleineren Datei/);
  });

  it("send a lasting failure of the export to the administration", () => {
    expect(refusalText("export_unavailable")).toMatch(/Administration/);
    expect(refusalText("export_invalid")).toMatch(/nicht nachtragen/);
  });

  it("are none for a code the page does not know, or for no code", () => {
    expect(refusalText("internal_server_error")).toBeNull();
    expect(refusalText(undefined)).toBeNull();
    expect(refusalText(42)).toBeNull();
  });
});
