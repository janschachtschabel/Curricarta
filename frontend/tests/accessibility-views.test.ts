/**
 * axe over the pages as they are shown: the shell with its routed page, mounted
 * in the document as the app is, for a visitor and for an account, and the
 * sign-in with a refusal on screen. The whole document is checked, so the rules
 * about the page itself fire too (tests/axe.ts, pageViolations).
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import App from "@/App.vue";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { ASSESSMENT_FORM, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { BROAD, EXACT, alignmentOf, caseOf, conceptWith, introductionOf, placeKey, proposalOf, serve as serveAlignments } from "./alignmentFixtures";
import { describeViolations, pageViolations } from "./axe";
import { block, blockPage, conversion, table } from "./conversions";
import { TERM, competencyOf, conceptRead, groupOf, serve } from "./conceptReviewFixtures";
import { conceptOf, noInterpretation } from "./interpretationFixtures";
import { CV, LABELS, REGION, cueDecision, newTerm, nodeType, reviewCue, termDecision } from "./lexiconFixtures";
import { documentOf } from "./documentFixtures";
import { detail } from "./registerEntries";
import { ruleOf, rulesOf } from "./ruleFixtures";
import { foundDocument, searchPage } from "./searchFixtures";
import { SCOPE_FORM, specificationsOf, valuedSpecification } from "./scopeFixtures";
import { CV as TREE_CV, LVL, NO_VALUES_FORM, form_, node_, noValues, tree_ } from "./treeFixtures";

let shown: VueWrapper | null = null;

const ENTRY: api.SourceEntry = {
  id: "s1",
  title: "Lehrplan Physik",
  provenance: "url",
  rights_status: "unklar",
  source_type: null,
  register_status: "acquired",
  country: "DE-BY",
  sector: null,
  url: "https://example.org/lehrplan.pdf",
  file: { name: "lehrplan.pdf", mime: "application/pdf", size: 8, sha256: "ab" },
  mine: true,
  created_at: "2026-10-22T10:00:00Z",
  updated_at: "2026-10-22T10:00:00Z",
};

const FAILED_JOB: api.Job = {
  id: "j1",
  kind: "source.fetch",
  status: "failed",
  progress: null,
  error_code: "download_refused",
  cancel_requested: false,
  attempts: 1,
  max_attempts: 3,
  created_at: "2026-10-22T10:00:00Z",
  started_at: null,
  finished_at: null,
};

async function show(path: string): Promise<VueWrapper> {
  document.body.innerHTML = '<div id="app"></div>';
  await router.push(path);
  shown = mount(App, { global: { plugins: [router] }, attachTo: "#app" });
  await flushPromises();
  return shown;
}

beforeEach(() => {
  vi.restoreAllMocks();
  noInterpretation();
  api.clearToken();
  clearSession();
  // as index.html says it
  document.documentElement.lang = "de";
  vi.spyOn(api, "getInfo").mockResolvedValue({ name: "Curricarta", version: "0.1.0", public_access: "lookup", max_upload_mb: 50 });
});

afterEach(() => {
  // a test that faked the clock and failed early must not leave it to the next one's axe
  vi.useRealTimers();
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe("the page harness", () => {
  it("reports a page whose content is in no landmark", async () => {
    // the guard on the checks below: inside a div these rules never fire
    document.body.innerHTML = '<div id="app"><p>Nur ein Absatz.</p></div>';

    const found = describeViolations(await pageViolations());

    expect(found).toMatch(/landmark-one-main|region/);
  });
});

describe("accessibility of the pages", () => {
  it("the start page for a visitor has none", async () => {
    const wrapper = await show("/");
    expect(wrapper.html().length).toBeGreaterThan(300);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the start page for an account has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Erste Admin", roles: ["admin"] });
    await show("/");

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the start page for an account whose load failed has none", async () => {
    api.setToken("curricarta_token");
    vi.spyOn(api, "getMe").mockRejectedValue(new api.ApiError("server", 503, "service_unavailable"));
    const wrapper = await show("/");
    expect(wrapper.find("[role=alert]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the register with its entries, a failed fetch and a page that did not load has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "listSources")
      .mockResolvedValueOnce({ entries: [ENTRY], total: 2, limit: 50, offset: 0 })
      .mockResolvedValueOnce({ entries: [ENTRY], total: 2, limit: 50, offset: 0 })
      .mockRejectedValue(new api.ApiError("network", 0));
    vi.spyOn(api, "importSource").mockResolvedValue({ source: { ...ENTRY, file: null }, job_id: "j1" });
    vi.spyOn(api, "getJob").mockResolvedValue(FAILED_JOB);
    // the job's first question is a second away; flushPromises runs on setImmediate, left real
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const wrapper = await show("/quellen");
    await wrapper.get("#import-url").setValue("https://example.org/lehrplan.pdf");
    await wrapper.get("#import-url").trigger("submit");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    vi.useRealTimers(); // axe keeps its own time
    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();
    expect(wrapper.find("tbody tr").exists()).toBe(true);
    expect(wrapper.text()).toContain(t("jobs.failures.download_refused"));
    expect(wrapper.get(".sources__partial").text()).toContain(t("sources.register.moreFailed"));

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the register with refusals in both forms and no entries has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "listSources").mockResolvedValue({ entries: [], total: 0, limit: 50, offset: 0 });
    const wrapper = await show("/quellen");
    await wrapper.get("#upload-file").trigger("submit");
    await wrapper.get("#import-url").trigger("submit");
    await flushPromises();
    expect(wrapper.find("#upload-error").exists()).toBe(true);
    expect(wrapper.find("#import-error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the register that did not load has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "listSources").mockRejectedValue(new api.ApiError("server", 503, "service_unavailable"));
    const wrapper = await show("/quellen");
    expect(wrapper.find("[role=alert]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the lexicon's review for the editors, a form of each section open, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getReview").mockResolvedValue({
      strata: [{ sector: "school", regions: [REGION + "DE-NW"], cues: 10, sampled: 1, decided: 1 }],
      items: [reviewCue({ decision: cueDecision() }), reviewCue({ iri: "https://example.org/re-2", surface_form: null, pattern: "^Lernfeld\\s+\\d+" })],
      retired: [cueDecision({ cue: "https://example.org/re-3", retired: true, decision: "rejected", strength: null })],
      labels: LABELS,
    });
    vi.spyOn(api, "getTerms").mockResolvedValue({
      terms: [newTerm(), newTerm({ term: "LF", decision: termDecision({ term: "LF", decision: "error", maps_to: null, role: null }) })],
      gone: [termDecision({ term: "Probebereich" })],
      labels: LABELS,
    });
    vi.spyOn(api, "getForm").mockResolvedValue({
      sector: "school",
      profile: "https://w3id.org/wlo/curriculum/profile/school#Terminology",
      node: [{ key: "node_type", kind: "concept", required: false, many: false, most: null, values: [nodeType("Inhaltsbereich", [CV + "fn_area"])] }],
      statement: [],
    ...NO_VALUES_FORM,
    });
    const wrapper = await show("/lexikon");
    const [sample, terms] = wrapper.findAll("section");
    await sample.get("[data-test=decide]").trigger("click");
    await sample.get("input[value=confirmed]").setValue(true);
    await terms.get("[data-test=decide]").trigger("click");
    await terms.get("input[value=cue]").setValue(true);
    await flushPromises();
    expect(wrapper.findAll("form")).toHaveLength(2);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the editors' review of concepts, its forms and a refusal open and a decision made, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    const confirmed = conceptOf("k1", "Spannung", { state: "confirmed" });
    serve([
      groupOf("Strom", [1]),
      groupOf("Spannung", [2, 3, 4, 5], { confirmed, count: 9 }),
      competencyOf("Spannung messen", 6, conceptOf("k2", "Kraft")),
      groupOf("Kraft", [7]),
    ]);
    vi.spyOn(api, "getConcept").mockImplementation((id) =>
      Promise.resolve(conceptRead(id, "Spannung", { granularity: TERM, names: [{ label: "voltage", role: "alt", language: "en" }] })),
    );
    const wrapper = await show("/konzepte");
    const press = async (part: Pick<VueWrapper, "findAll">, words: string) => {
      await part.findAll("button").find((one) => one.text() === words)?.trigger("click");
      await flushPromises();
    };
    await press(wrapper.findAll("article")[0], "Bestätigen");
    await press(wrapper.findAll("article")[0], "Mit einem anderen zusammenführen");
    await press(wrapper.findAll("article")[0], "Einzeln ändern");
    vi.mocked(api.confirmProposals).mockRejectedValue(new api.ApiError("server", 409, "concept_exists", "English.", { concept_id: "k1" }));
    await press(wrapper.findAll("article")[2], "Bestätigen");
    await press(wrapper.get("section[aria-labelledby=concept-decisions]"), "Ansehen und ändern");
    expect(wrapper.findAll("[data-test=concept-editor]")).toHaveLength(2);
    expect(wrapper.findAll("[role=combobox]")).toHaveLength(1);
    expect(wrapper.text()).toContain("Zusatz eingeben");

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the editors' review of alignments, with a search, a refusal, a question and a decision open, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    serveAlignments([
      proposalOf("1", "Strom", { description: "Erfundene Beschreibung", introduction: introductionOf("Strom") }),
      proposalOf("2", "Kraft", { introduction: introductionOf("Kraft") }),
      proposalOf("3", "Arbeit", { introduction: introductionOf("Arbeit") }),
      proposalOf("4", "Masse", { alignment: alignmentOf("4", "Masse (alt)", { review_status: TREE_CV + "rev_confirmed" }), target_gone: true }),
      caseOf("5", "Folge"),
    ]);
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) =>
      Promise.resolve(conceptWith(id, "Kraft", [alignmentOf("9", "Kraft (alt)", { relation: EXACT, review_status: TREE_CV + "rev_confirmed" })])),
    );
    const wrapper = await show("/verknuepfungen");
    const press = async (part: Pick<VueWrapper, "findAll">, words: string) => {
      await part.findAll("button").find((one) => one.text() === words)?.trigger("click");
      await flushPromises();
    };
    await press(wrapper.findAll("article")[0], "Bestätigen");
    vi.mocked(api.reviewAlignment).mockRejectedValue(
      new api.ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k2" }),
    );
    await press(wrapper.findAll("article")[0], "Bestätigen");
    await press(wrapper.findAll("article")[1], "Anderen Eintrag wählen");
    expect(wrapper.findAll("[data-test=alignment-rival] a")).toHaveLength(1);
    expect(wrapper.findAll("[role=combobox]")).toHaveLength(1);
    expect(wrapper.find("section[aria-labelledby=alignment-decisions]").exists()).toBe(true);
    let found = await pageViolations();
    expect(found, describeViolations(found)).toEqual([]);

    await press(wrapper.findAll("article")[3], "Kein Eintrag passt");
    expect(document.querySelectorAll("[aria-modal=true]")).toHaveLength(1);
    found = await pageViolations();
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("a concept's page for a reader, merged and linked, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getConcept").mockResolvedValue(
      conceptRead("k1", "Spannung", {
        state: "merged",
        merged_into: conceptOf("k2", "Elektrische Spannung"),
        broader: [conceptOf("k3", "Elektrizität")],
        alignments: [alignmentOf("1", "Spannung (Eintrag)"), alignmentOf("2", "Spannung (Zweiter)", { relation: BROAD })],
        introductions: { "1": introductionOf("Spannung"), "2": introductionOf("Zweiter") },
      }),
    );
    const wrapper = await show("/konzepte/k1");
    expect(wrapper.find("[data-test=concept-alignments]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("a concept's page for an editor, with a decision made, an entry searched and one refused, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    serveAlignments([]);
    const proposed = [alignmentOf("1", "Spannung (Eintrag)"), alignmentOf("2", "Spannung (Zweiter)")];
    vi.spyOn(api, "getConcept").mockImplementation(() => Promise.resolve(conceptRead("k1", "Spannung", { alignments: proposed })));
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) =>
      Promise.resolve(conceptWith(id, "Spannung", [alignmentOf("9", "Spannung (alt)", { relation: EXACT, review_status: TREE_CV + "rev_confirmed" })])),
    );
    const wrapper = await show("/konzepte/k1");
    const press = async (part: Pick<VueWrapper, "findAll">, words: string) => {
      await part.findAll("button").find((one) => one.text() === words)?.trigger("click");
      await flushPromises();
    };
    await press(wrapper.findAll("article")[1], "Bestätigen");
    vi.mocked(api.reviewAlignment).mockRejectedValue(
      new api.ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k1" }),
    );
    await press(wrapper.findAll("article")[0], "Bestätigen");
    await press(wrapper.findAll("article")[2], "Eintrag wählen");
    expect(wrapper.findAll("[data-test=alignment-rival] a")).toHaveLength(1);
    expect(wrapper.findAll("[role=combobox]")).toHaveLength(1);
    expect(wrapper.find("section[aria-labelledby=alignment-decisions]").exists()).toBe(true);
    const found = await pageViolations();
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the editors' review of alignments begun at a place, its filter open, has none, nor where nothing waits in a system", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    serveAlignments([proposalOf("1", "Strom"), proposalOf("2", "Kraft")]);
    const wrapper = await show(`/verknuepfungen?ab=${placeKey("1")}`);
    expect(wrapper.text()).toContain("Die Liste beginnt dort, wo du zuletzt warst.");
    expect(wrapper.get("#alignment-system").attributes("disabled")).toBeUndefined();
    let found = await pageViolations();
    expect(found, describeViolations(found)).toEqual([]);

    await wrapper.get("#alignment-system").setValue("gnd");
    await flushPromises();
    expect(wrapper.text()).toContain("Für GND wartet zurzeit nichts.");
    found = await pageViolations();
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the register of an admin, filtered to nothing, with the check's question open, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Erste Admin", roles: ["admin"] });
    vi.spyOn(api, "listSources")
      .mockResolvedValueOnce({ entries: [ENTRY], total: 1, limit: 50, offset: 0 })
      .mockResolvedValue({ entries: [], total: 0, limit: 50, offset: 0 });
    const wrapper = await show("/quellen");
    await wrapper.get("#register-candidates").setValue(true);
    await flushPromises();
    await wrapper.get("[data-test=check-start]").trigger("click");
    expect(wrapper.text()).toContain(t("sources.filter.emptyTitle"));
    expect(wrapper.find("[role=dialog]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page with its rights, its file's fetch, what the seed said, the check found and the notes tell has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    const chain = ["https://lehrplaene.bildung-rp.de/physik", "https://lehrplaene.bildung-rp.de/dateien/physik.pdf"];
    vi.spyOn(api, "getSource").mockResolvedValue(
      detail({
        license: "CC BY 4.0",
        rights_evidence: "Lizenzhinweis auf der Portalseite",
        acquisitions: [{ method: "url", acquired_at: "2026-10-22T11:00:00Z", chain, received_name: "physik.pdf" }],
      }),
    );
    const wrapper = await show("/quellen/s1");
    expect(wrapper.find("#source-notes").exists()).toBe(true);
    expect(wrapper.find("#source-acquisitions").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an editor's page of a candidate whose host asked to wait has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    const fetch = { job_id: null, error_code: "host_resting", rests_until: "2026-12-25T18:30:00Z" };
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ fetch }));
    const wrapper = await show("/quellen/s1");
    expect(wrapper.find("[data-test=fetch-rests]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the question before a candidate's file is taken off has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    const file = { name: "physik.pdf", mime: "application/pdf", size: 8, sha256: "ab" };
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ fetch: null, file, file_removable: true }));
    vi.spyOn(api, "getConversion").mockRejectedValue(new api.ApiError("server", 404, "no_conversion"));
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    const wrapper = await show("/quellen/s1");
    await wrapper.get("[data-test=file-remove]").trigger("click");
    expect(wrapper.find("[role=dialog]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page for an entry that is not there has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockRejectedValue(new api.ApiError("server", 404, "not_found"));
    const wrapper = await show("/quellen/s1");
    expect(wrapper.text()).toContain(t("entryPage.notFoundTitle"));

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page with its conversion done and what it found has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, mine: true }));
    const findings = [
      { code: "unmapped_symbol", params: { codepoint: "U+F0B7", count: 3, pages: [1, 2] } },
      { code: "encoding_suspect", params: { share: 0.034, count: 41, examples: ["Ã¤"] } },
    ];
    vi.spyOn(api, "getConversion").mockResolvedValue(conversion({ findings }));
    const wrapper = await show("/quellen/s1");
    expect(wrapper.find("[data-test=findings]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page for the redaktion, with the import of a MEM plan and a plan chosen, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, country: "DE-SN" }));
    vi.spyOn(api, "getConversion").mockResolvedValue(conversion());
    vi.spyOn(api, "findMemPlans").mockResolvedValue({
      plans: [
        {
          iri: "https://w3id.org/p/1", graph: "https://w3id.org/lehrplan/sn", land_iri: null, title: "Informatik",
          class_iri: "https://w3id.org/lehrplan/ontology/LP_0000438", subjects: [], school_types: [], licence: null,
          attribution: "MEM-Schule", read_at: "2026-11-10T10:00:00Z", region: "DE-SN",
        },
      ],
      total: 1,
      catalog_read_at: "2026-11-10T10:00:00Z",
    });
    const wrapper = await show("/quellen/s1");
    await wrapper.get("input[name=mem-import-plan]").setValue(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page while its conversion runs has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, mine: true }));
    vi.spyOn(api, "getConversion").mockResolvedValue(conversion({ status: "pending", pages: null, printed_pages: null }));
    vi.spyOn(api, "getJob").mockResolvedValue({ ...FAILED_JOB, kind: "source.convert", status: "running", error_code: null, progress: { code: "converting", params: {} } });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const wrapper = await show("/quellen/s1");
    await vi.advanceTimersByTimeAsync(1000);
    vi.useRealTimers(); // axe keeps its own time
    expect(wrapper.text()).toContain(t("jobs.progress.converting"));

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's page whose conversion failed, its start again refused, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, mine: true }));
    vi.spyOn(api, "getConversion").mockResolvedValue(conversion({ status: "failed", error_code: "needs_ocr", pages: null }));
    vi.spyOn(api, "askConversion").mockRejectedValue(new api.ApiError("server", 503, "service_unavailable"));
    const wrapper = await show("/quellen/s1");
    await wrapper.get("[data-test=conversion-start]").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain(t("jobs.failures.needs_ocr"));
    expect(wrapper.find("[aria-labelledby=source-conversion] [role=alert]").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's blocks with a table, a running head and foot, and a page number refused has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, mine: true }));
    vi.spyOn(api, "getConversion").mockResolvedValue(conversion());
    vi.spyOn(api, "getBlocks").mockResolvedValue(
      blockPage(2, [
        block("p2-b1", "Kerncurriculum Physik", { kind: "page_header" }),
        block("p2-b2", "Kompetenzen", { bold: true }),
        table(),
        block("p2-b4", "2", { kind: "page_footer" }),
      ], "1"),
    );
    const wrapper = await show("/quellen/s1/bloecke?seite=2");
    await wrapper.get("#pager-page").setValue("12");
    await wrapper.get("form.pager__jump").trigger("submit");
    expect(wrapper.find("table").exists()).toBe(true);
    expect(wrapper.find("#pager-error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("an entry's blocks before its file is converted has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail({ file: ENTRY.file, mine: true }));
    vi.spyOn(api, "getConversion").mockRejectedValue(new api.ApiError("server", 404, "no_conversion"));
    const wrapper = await show("/quellen/s1/bloecke");
    expect(wrapper.text()).toContain(t("conversionPage.notConvertedTitle"));

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the tree's page with a node's values in their form, an entry added and a problem at its field, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    const stated = { origin: TREE_CV + "orig_human", review_status: TREE_CV + "rev_proposed", revision: 1 };
    const values = {
      ...noValues(),
      level_assignments: [{ id: "l1", ...stated, level: LVL + "B1", level_to: null, relation: null, dimension: null, competence_dimension: null }],
      time_spans: [{ id: "t1", ...stated, time_kind: TREE_CV + "time_gradeLevel", span_from: 7, span_to: 8, time_relation: null }],
    };
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getTree").mockResolvedValue(tree_([node_("a", { values })]));
    vi.spyOn(api, "getForm").mockResolvedValue(form_());
    vi.spyOn(api, "getDocumentBlocks").mockRejectedValue(new api.ApiError("server", 404, "no_such_page"));
    const wrapper = await show("/dokumente/d1/baum?zeile=node:a");
    const add = wrapper.findAll(".value-section__add").find((button) => button.text() === "Umfang hinzufügen");
    await add?.trigger("click");
    await wrapper.get(".value-section form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".value-section .field__error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it.each([
    ["full", () => Promise.resolve({ entries: [documentOf({ published_at: "2026-11-04T10:00:00Z" })], total: 3, limit: 50, offset: 0 })],
    ["empty", () => Promise.resolve({ entries: [], total: 0, limit: 50, offset: 0 })],
    ["failed", () => Promise.reject(new api.ApiError("network", 0))],
    ["loading", () => new Promise<api.DocumentList>(() => undefined)],
  ])("the page of curricula, for an account, has none: %s", async (_state, answer) => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "pageDocuments").mockImplementation(answer);
    const wrapper = await show("/dokumente");
    expect(wrapper.get("[aria-current=page]").text()).toBe(t("app.nav.documents"));

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it.each([
    ["full", () => Promise.resolve(searchPage([foundDocument("d1"), foundDocument("d2", null, { state: "draft", superseded: true })], { total_documents: 9 }))],
    ["empty", () => Promise.resolve(searchPage())],
    ["failed", () => Promise.reject(new api.ApiError("network", 0))],
    ["refused", () => Promise.reject(new api.ApiError("server", 422, "only_stop_words"))],
    ["loading", () => new Promise<api.SearchPage>(() => undefined)],
  ])("the search in the wording has none: %s", async (_state, answer) => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "searchWording").mockImplementation(answer);
    const wrapper = await show("/suche");
    expect(wrapper.get("[aria-current=page]").text()).toBe(t("app.nav.search"));
    await wrapper.get("main input[type=search]").setValue("Optik");
    await wrapper.get("main form").trigger("submit");
    await flushPromises();

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("a published curriculum's page and its tree, for who only reads them without the wording, have none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    const told = { editable: false, closed: "frozen", wording: "hidden" } as const;
    vi.spyOn(api, "getDocument").mockResolvedValue(
      documentOf({ own: false, may_edit: false, wording: "hidden", frozen_at: "2026-11-03T10:00:00Z", published_at: "2026-11-04T10:00:00Z", origin_url: "https://example.org/lehrplan.pdf" }),
    );
    vi.spyOn(api, "getSource").mockRejectedValue(new api.ApiError("server", 404, "no_source"));
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf(told));
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf(told));
    vi.spyOn(api, "getForm").mockResolvedValue(SCOPE_FORM);
    vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ ...told, rules: [ruleOf({ verbatim: null })] }));
    await show("/dokumente/d1");
    const page = await pageViolations();
    expect(page, describeViolations(page)).toEqual([]);
    shown?.unmount();

    vi.spyOn(api, "getForm").mockResolvedValue(form_());
    vi.spyOn(api, "getTree").mockResolvedValue(tree_([node_("a", { findings: null })], { ...told, reviewable: false, counts: null }));
    await show("/dokumente/d1/baum?zeile=node:a");
    const tree = await pageViolations();
    expect(tree, describeViolations(tree)).toEqual([]);
  });

  it("the document's page with a specification's values and contexts in their form and a problem at a context's field, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.spyOn(api, "getUnits").mockResolvedValue([]);
    vi.spyOn(api, "getFindings").mockResolvedValue({ counts: { violation: 0, warning: 0, info: 0 }, findings: [], truncated: false, repairable: [] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail());
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf({ specifications: [valuedSpecification()] }));
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf());
    vi.spyOn(api, "getForm").mockResolvedValue(SCOPE_FORM);
    vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ rules: [] }));
    vi.spyOn(api, "setSpecificationValues").mockRejectedValue(
      new api.ApiError("server", 422, "invalid_field", "No.", { field: "contexts[0].sector", problem: "not_offered" }),
    );
    const wrapper = await show("/dokumente/d1");
    const add = wrapper.findAll(".value-section__add").find((button) => button.text() === "Geltungskontext hinzufügen");
    await add?.trigger("click");
    await wrapper.get(".value-section form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".context-item .field__error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the document's page with a rule's form open, a new one's problems at its fields, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.spyOn(api, "getUnits").mockResolvedValue([]);
    vi.spyOn(api, "getFindings").mockResolvedValue({ counts: { violation: 0, warning: 0, info: 0 }, findings: [], truncated: false, repairable: [] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail());
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf({ specifications: [] }));
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf());
    vi.spyOn(api, "getForm").mockResolvedValue(SCOPE_FORM);
    vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ rules: [ruleOf(), ruleOf({ id: "r2", kind: "prerequisite" })] }));
    const wrapper = await show("/dokumente/d1");
    await wrapper.findAll(".rules__edit")[1]?.trigger("click");
    await wrapper.get(".rules__add").trigger("click");
    await wrapper.get("form.rule-new").trigger("submit");
    await flushPromises();
    expect(wrapper.find("form.rule-new .field__error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the document's page with its assessments, one's form open with a problem at its parent, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.spyOn(api, "getUnits").mockResolvedValue([]);
    vi.spyOn(api, "getFindings").mockResolvedValue({ counts: { violation: 0, warning: 0, info: 0 }, findings: [], truncated: false, repairable: [] });
    vi.spyOn(api, "getSource").mockResolvedValue(detail());
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf());
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ assessments: examWithPart() }));
    vi.spyOn(api, "getForm").mockResolvedValue(ASSESSMENT_FORM);
    vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ rules: [] }));
    vi.spyOn(api, "editAssessment").mockRejectedValue(
      new api.ApiError("server", 422, "invalid_field", "No.", { field: "parent_id", problem: "cycle" }),
    );
    const wrapper = await show("/dokumente/d1");
    const edit = wrapper.findAll("button").find((button) => button.attributes("aria-label") === "Bearbeiten: Teil 1");
    await edit?.trigger("click");
    await wrapper.get(".assessment-form input[type=text]").setValue("Teil 1a");
    await wrapper.get(".assessment-form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".assessment-form .field__error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the tree's page with a node's placements in their form, one with its values, a new one's problem at its field, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    const stated = { origin: TREE_CV + "orig_human", review_status: TREE_CV + "rev_proposed", revision: 1 };
    const placement: api.Placement = {
      id: "p1", node_id: "a", position: 1, specification_id: "ba", variant_id: null, in_node_id: "b", obligation: TREE_CV + "obl_binding",
      grade_weight: 1.5, iri: null, ...stated,
      values: { ...noValues(), time_spans: [{ id: "t1", ...stated, time_kind: TREE_CV + "time_semester", span_from: 3, span_to: null, time_relation: null }] },
    };
    const form = form_();
    form.node.push({ key: "obligation", kind: "concept", required: false, many: false, most: null,
      values: [{ iri: TREE_CV + "obl_binding", notation: null, label: "verbindlich", alt_labels: [], definition: null, note: null,
                 delimitation: null, examples: [], broader: [], group: null, dimension: null }] });
    const specifications = [{ id: "ba", title: "Bachelor Mathematik", variants: [{ id: "v1", label: "Schwerpunkt Statistik" }] }];
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getTree").mockResolvedValue(tree_([node_("a", { placements: [placement] }), node_("b", { position: 2 })], { specifications }));
    vi.spyOn(api, "getForm").mockResolvedValue(form);
    vi.spyOn(api, "getDocumentBlocks").mockRejectedValue(new api.ApiError("server", 404, "no_such_page"));
    const wrapper = await show("/dokumente/d1/baum?zeile=node:a");
    const add = wrapper.findAll(".node-placements__add").find((button) => button.text() === "Verwendung hinzufügen");
    await add?.trigger("click");
    await wrapper.get(".node-placements form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".node-placements .field__error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the tree's page of a frozen document, a node's values read in words, has none", async () => {
    api.setToken("curricarta_token");
    setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    const values = {
      ...noValues(),
      workloads: [
        { id: "w1", origin: TREE_CV + "orig_human", review_status: TREE_CV + "rev_confirmed", revision: 1, amount: 80, amount_to: null,
          unit: TREE_CV + "unit_lesson", workload_kind: null, is_recommendation: true, minutes_per_unit: null, total: false, periods: [] },
      ],
    };
    vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
    vi.spyOn(api, "getTree").mockResolvedValue(tree_([node_("a", { values })], { editable: false, reviewable: false, closed: "frozen" }));
    vi.spyOn(api, "getForm").mockResolvedValue(form_());
    vi.spyOn(api, "getDocumentBlocks").mockRejectedValue(new api.ApiError("server", 404, "no_such_page"));
    const wrapper = await show("/dokumente/d1/baum?zeile=node:a");
    expect(wrapper.get(".value-list__words").text()).toBe("80 Unterrichtsstunden, Richtwert");

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });

  it("the sign-in with a refused token on screen has none", async () => {
    vi.spyOn(api, "checkToken").mockResolvedValue(null);
    const wrapper = await show("/anmelden");
    await wrapper.get("form input").setValue("curricarta_" + "t".repeat(43));
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find("#login-error").exists()).toBe(true);

    const found = await pageViolations();

    expect(found, describeViolations(found)).toEqual([]);
  });
});
