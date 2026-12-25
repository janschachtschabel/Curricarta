import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type * as api from "@/api";
import { capOf, heldText, itemText, priceText, rangeText, stateText, tokensText, waitsText } from "@/batchWords";
import { messages, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { REFUSAL_CODES, refusalText } from "@/refusals";

import { batchOf, countsOf, heldOf, itemOf, PRICE } from "./batchFixtures";
import { sourceFiles } from "./sources";

const APP = join(process.cwd(), "..", "backend", "app");
const read = (...path: string[]) => readFileSync(join(APP, ...path), "utf8");
const NBSP = "\u00a0";

function literal(source: string, name: string): string[] {
  const values = new RegExp(`^${name} = Literal\\[([^\\]]*)\\]`, "m").exec(source)?.[1] ?? "";
  return [...values.matchAll(/"([^"]+)"/g)].map(([, value]) => value).sort();
}

type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
const typesFollow: [
  Same<api.BatchState, keyof typeof messages.batches.states>,
  Same<api.BatchItemState, keyof typeof messages.batches.itemStates>,
  Same<api.BatchHeldCode, keyof typeof messages.batches.held>,
  Same<api.BatchWaitsFor, keyof typeof messages.batches.waits>,
  Same<api.BatchItemNote, keyof typeof messages.batches.notes>,
] = [true, true, true, true, true];

describe("the words of the batches", () => {
  it.each([
    ["BatchState", ["domain", "batches.py"], messages.batches.states],
    ["ItemState", ["domain", "batches.py"], messages.batches.itemStates],
    ["HeldCode", ["domain", "batches.py"], messages.batches.held],
    ["WaitsFor", ["db", "batch_release.py"], messages.batches.waits],
  ])("name each value of the backend's %s, and no other", (name, path, words) => {
    const values = literal(read(...path), name);
    expect(values.length).toBeGreaterThan(2);
    expect(Object.keys(words).sort()).toEqual(values);
    expect(typesFollow.every(Boolean)).toBe(true);
  });

  it("name the notes the backend sends", () => {
    const sent = /note: Literal\[([^\]]*)\]/.exec(read("api", "batch_answers.py"))?.[1] ?? "";
    expect([...sent.matchAll(/"([^"]+)"/g)].map(([, value]) => value).sort()).toEqual(Object.keys(messages.batches.notes).sort());
  });

  it("say every code a source of a batch ends or waits with of the batch's own", () => {
    const own = [...read("domain", "batches.py").matchAll(/^[A-Z_]+ = "([a-z_]+)"/gm)].map(([, code]) => code);
    expect(own).toContain("host_given_up");
    for (const code of own) {
      const words = itemText(itemOf(1, { state: "failed", code }));
      expect(words, code).not.toBe("");
      if (code !== "unexpected") expect(words, code).not.toBe(t("batches.codes.unexpected"));
    }
  });

  it("say every refusal of the batches' routes in German", () => {
    const routes = sourceFiles(join(APP, "api"), /^batch.*\.py$/).map((path) => readFileSync(path, "utf8")).join("\n");
    const codes = [...new Set([...routes.matchAll(/Refusal\(\s*\d{3},\s*"([a-z_]+)"/g)].map(([, code]) => code))];
    expect(codes).toEqual(expect.arrayContaining(["figures_changed", "not_payer", "still_reading", "unknown_region"]));
    expect(codes.filter((code) => !(REFUSAL_CODES as readonly string[]).includes(code))).toEqual([]);
  });

  // "freigegeben" is a curriculum published to every account
  it("never call the costs, or a batch, bare 'freigegeben'", () => {
    const texts = JSON.stringify([messages.batches, jobFailureText("batch_cap"), jobFailureText("price_changed")]);
    const said = [...texts.matchAll(/[^.:?!"]*(?:[Ff]reigegeben|[Ff]reigabe|[Ff]reigeben|[Ff]reigibst|gibst? sie[^."]* frei|gib sie[^."]* frei)[^.?!"]*/g)].map(([words]) => words);
    expect(said.length).toBeGreaterThan(3);
    expect(said.filter((words) => !/Kosten/.test(words))).toEqual([]);
  });
});

describe("weighted tokens", () => {
  it.each([
    [0, "0"],
    [950, "950"],
    [12_345, "12.345"],
    [999_999, "999.999"],
    [20_000_000, `20${NBSP}Mio.`],
    [20_410_000, `20,5${NBSP}Mio.`],
    [1_250_000_000, `1,3${NBSP}Mrd.`],
    [999_960_000, `1${NBSP}Mrd.`],
  ])("are said shortly, what they cost rounded up: %s", (count, words) => {
    expect(tokensText(count)).toBe(words);
  });

  it("are rounded down where they are what is left", () => {
    expect(tokensText(20_490_000, "left")).toBe(`20,4${NBSP}Mio.`);
  });

  it("as a range name their unit once, and one figure where both are the same", () => {
    expect(rangeText(9_000_000, 20_000_000)).toBe(`9 bis 20${NBSP}Mio.`);
    expect(rangeText(900_000, 2_000_000)).toBe(`900.000 bis 2${NBSP}Mio.`);
    expect(rangeText(2_000_000, 2_000_000)).toBe(`etwa 2${NBSP}Mio.`);
  });

  it.each([
    ["20.000.000", 20_000_000],
    [" 20000000 ", 20_000_000],
    ["20 000 000", 20_000_000],
    [`20${NBSP}000`, 20_000],
    ["20,5", null],
    ["20.5", null],
    ["1.00", null],
    ["-5", null],
    ["0", null],
    ["", null],
    ["2e7", null],
    ["9999999999999999", null],
  ])("are read from the field as whole numbers alone: %j", (typed, count) => {
    expect(capOf(typed)).toBe(count);
  });

  it("say what a token weighs, from the price the figures were reckoned for", () => {
    const words = priceText(PRICE);
    expect(words).toMatch(/^Token sind Wortteile/);
    expect(words).toContain("modell-x");
    expect(words).toContain("wie 6");
    expect(words).toContain("wie 0,1");
    expect(priceText("etwas anderes")).toBe("");
    // no "zählt wie 1 der Anfrage"
    const even = priceText("openai|modell-x|1|1");
    expect(even).toContain("alle gleich viel");
    expect(even).not.toContain("wie 1");
  });
});

describe("how a batch stands", () => {
  it("is a sentence for each state", () => {
    expect(stateText(batchOf())).toBe(t("batches.sentences.ready"));
    expect(stateText(heldOf())).toBe(heldText("cap_reached"));
    expect(stateText(batchOf({ state: "done", counts: countsOf({ done: 4, failed: 2 }) }))).toContain("2 Quellen sind gescheitert");
    expect(stateText(batchOf({ state: "done", counts: countsOf({ done: 4 }) }))).toBe(t("batches.sentences.done"));
  });

  it("names until when a host is not to be asked", () => {
    expect(waitsText({ code: "host_rests", rests_until: "2026-12-20T10:00:00Z" }, 1)).toContain("Bei 1 Quelle möchte der Server bis 20.12.2026");
    expect(waitsText({ code: "host_rests", rests_until: null }, 2)).toContain("Bei 2 Quellen möchte der Server gerade nicht");
    expect(waitsText({ code: "figures_pending", rests_until: null }, 0)).toBe(t("batches.waits.figures_pending"));
  });
});

describe("where a source stands", () => {
  it("says why it failed in the words the fetch, the conversion and the reading have", () => {
    const failed = (code: string) => itemText(itemOf(1, { state: "failed", code }));
    expect(failed("robots_forbidden")).toBe(jobFailureText("robots_forbidden"));
    expect(failed("too_many_pages")).toBe(jobFailureText("too_many_pages"));
    // an entry keeps its address: the fetch's words for a candidate, not those that have another address taken
    expect(failed("unsupported_type")).toBe(t("entryPage.fetch.failures.unsupported_type"));
    // a refusal at the start of a step
    expect(failed("no_form")).toBe(refusalText("no_form"));
    // said of a publication elsewhere
    expect(failed("private_entry")).toBe(t("batches.codes.private_entry"));
    expect(failed("something_new")).toBe(t("batches.codes.unexpected"));
    expect(failed("constructor")).toBe(t("batches.codes.unexpected"));
  });

  // a batch has no upload, no start of a conversion and none of a reading: what can be done is a retry, or a release
  it.each(["not_pdf", "needs_ocr", "unreadable", "crashed", "no_pages", "model_unanswered", "budget_exhausted", "run_over_budget", "batch_cap", "price_changed"])(
    "points to nothing a batch has not: %s",
    (code) => {
      const words = itemText(itemOf(1, { state: "failed", code }));
      expect(words).not.toMatch(/Starte|neuer Start|[Aa]uftrag|neu hoch|noch einmal hoch|Ohne Docling/);
      expect(words).not.toBe(t("batches.codes.unexpected"));
    },
  );

  it("says until when a source waits for its host", () => {
    const words = itemText(itemOf(1, { state: "waiting", code: "host_resting", wait_until: "2026-12-20T10:00:00Z" }));
    expect(words).toContain("20.12.2026");
    expect(words).not.toBe(itemText(itemOf(1, { state: "failed", code: "host_resting" })));
  });

  it("says nothing where there is no code", () => {
    expect(itemText(itemOf(1))).toBe("");
  });
});
