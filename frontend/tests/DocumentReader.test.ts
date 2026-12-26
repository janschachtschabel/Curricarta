// A document's page as an account reads it that may not edit it (plan M4v A5): what it shows, what it leaves out, and
// that it asks for nothing it would be refused.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument } from "@/api";
import { keepCurricula } from "@/curriculaPlace";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import DocumentView from "@/views/DocumentView.vue";

import { assessmentOf, assessmentsOf } from "./assessmentFixtures";
import { violations } from "./axe";
import { facetsOf } from "./coverageFixtures";
import { documentOf } from "./documentFixtures";
import { occupationLinkOf, serveOccupations, trainedOf } from "./occupationFixtures";
import { detail } from "./registerEntries";
import { ruleOf, rulesOf } from "./ruleFixtures";
import { SCOPE_FORM, specificationOf, specificationsOf } from "./scopeFixtures";

const WITHHELD = "Wortlaut hier nicht gezeigt";
const ORIGINAL = "https://example.org/lehrplan.pdf";
let shown: VueWrapper | null = null;
let asked: string[] = [];

const read = (changes: Partial<CurriculumDocument> = {}) =>
  documentOf({
    title: "Lehrplan Physik",
    own: false,
    may_edit: false,
    wording: "full",
    extraction: null,
    frozen_at: "2026-11-03T10:00:00Z",
    published_at: "2026-11-04T10:00:00Z",
    iri: "https://example.org/kk/doc/x",
    origin_url: ORIGINAL,
    ...changes,
  });

async function open(document_: CurriculumDocument): Promise<VueWrapper> {
  vi.spyOn(api, "getDocument").mockResolvedValue(document_);
  shown = mount(DocumentView, { props: { id: "d1" }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

beforeEach(() => {
  vi.restoreAllMocks();
  asked = [];
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
  // whatever is not answered below is refused, as the server refuses a reader the working state
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) => {
      asked.push(address);
      return Promise.resolve(new Response(JSON.stringify({ code: "not_yours_to_edit", detail: "" }), { status: 403 }));
    }),
  );
  vi.spyOn(api, "getSource").mockResolvedValue(detail({ mine: false }));
  vi.spyOn(api, "getDocumentFacets").mockResolvedValue([facetsOf()]);
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
  vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf({ editable: false, closed: "frozen" }));
  vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ editable: false, closed: "frozen" }));
  vi.spyOn(api, "getForm").mockResolvedValue(SCOPE_FORM);
  vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ editable: false, closed: "frozen", rules: [] }));
  serveOccupations([]);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

const sections = (wrapper: VueWrapper) => wrapper.findAll("section h2").map((one) => one.attributes("id"));

describe("a published curriculum's page, for who only reads it", () => {
  it("asks for no runs, findings or units where the reader may not edit", async () => {
    const wrapper = await open(read());

    expect(asked).toEqual([]);
    expect(api.getDocument).toHaveBeenCalledTimes(1);
    for (const id of ["extraction", "units", "findings", "interpretation", "freeze", "publication", "runs"]) {
      expect(sections(wrapper), id).not.toContain(`document-${id}`);
    }
    expect(wrapper.findAll("form")).toHaveLength(0);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("names a way to each section it shows, and to no other", async () => {
    const wrapper = await open(read({ sector: "vocational" }));

    const ways = wrapper.findAll("[data-test=document-sections] a").map((one) => one.attributes("href")?.slice(1));
    expect(ways).toContain("document-scope");
    // the rules have no way of their own, as before
    expect(ways).toEqual(sections(wrapper).filter((id) => id !== "document-rules"));
  });

  it("leads back to the curricula as they were filtered, and to the original", async () => {
    keepCurricula("/dokumente?suche=Physik");
    const wrapper = await open(read());

    expect(wrapper.get("[data-test=document-back]").attributes("href")).toBe("/dokumente?suche=Physik");
    const original = wrapper.findAll("a").filter((one) => one.attributes("href") === ORIGINAL);
    expect(original.map((one) => one.attributes("rel"))).toEqual(["noopener noreferrer"]);
    expect(wrapper.text()).not.toContain("Entwurfskopie"); // theirs to make is none
  });

  it("says once that the wording is not released, and at each place it would stand", async () => {
    const context = { id: "c1", review_status: "https://w3id.org/curriculum/vocab#rev_confirmed", sector: null, formality: null,
      institution_text: null, target_group_text: null, level_assignments: [], time_spans: [] };
    vi.spyOn(api, "getSpecifications").mockResolvedValue(
      specificationsOf({ editable: false, closed: "frozen", wording: "hidden",
        specifications: [specificationOf({ field_text: null, contexts: [context as unknown as api.ApplicabilityContext] })] }),
    );
    vi.spyOn(api, "getRules").mockResolvedValue(
      rulesOf({ editable: false, closed: "frozen", wording: "hidden",
        rules: [ruleOf({ verbatim: null, option_texts: [], applies_to: [{ kind: "statement", id: "s1", label: null }] as api.RuleLink[] })] }),
    );
    vi.spyOn(api, "getAssessments").mockResolvedValue(
      assessmentsOf({ editable: false, closed: "frozen", wording: "hidden", assessments: [assessmentOf({ label: null })] }),
    );
    const occupation = { id: "k1", name: null, code: "90001", version: "2026" };
    serveOccupations([trainedOf("s1", [occupationLinkOf("o1", "", { mention_text: null, occupation })], { field_text: null })], "2026", "hidden");
    const wrapper = await open(read({ wording: "hidden", sector: "vocational" }));

    expect(wrapper.findAll("[data-test=withheld]")).toHaveLength(1);
    // an occupation is told by its code, and by what else is told of it: no wording stands there
    const trained = wrapper.get("[data-test=occupation]");
    expect(trained.get(".trained__name").text()).toBe("Beruf nach KldB 90001, Fassung 2026");
    expect(trained.text().match(/90001/g)).toHaveLength(1);
    for (const at of [".scope", ".rules", ".assessments"]) expect(wrapper.get(at).text(), at).toContain(WITHHELD);
    expect(wrapper.get(".scope").text()).not.toContain(t("documents.page.scope.emptyContext"));
    expect(wrapper.get(".rules").text()).not.toContain(t("documents.page.rules.unnamed", { kind: "Aussage" }));
    expect(wrapper.get(".assessments").text()).not.toContain(t("documents.page.assessments.unnamed"));
    expect(wrapper.text()).not.toContain(t("occupations.unnamed"));
    // the graph holds the wording: no file of it
    expect(sections(wrapper)).not.toContain("document-kern-export");
    expect(asked).toEqual([]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("offers the graph where the wording is told", async () => {
    expect(sections(await open(read()))).toContain("document-kern-export");
  });

  it("lets the owner whose entry was closed change its data and see its runs, asking for no content", async () => {
    const runs = vi.spyOn(api, "getRuns").mockResolvedValue([]);
    for (const name of ["getSpecifications", "getRules", "getAssessments"] as const) vi.mocked(api[name]).mockClear();
    const wrapper = await open(read({ own: true, frozen_at: null, published_at: null, iri: null }));

    expect(runs).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[aria-labelledby=document-edition] form").exists()).toBe(true);
    expect(api.getSpecifications).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain(t("refusals.file_hidden"));
    expect(wrapper.find("[data-test=open-tree]").exists()).toBe(false);
    expect(asked).toEqual([]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says of an entry the account does not see that it is not theirs, nothing to try again", async () => {
    vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("server", 404, "no_source"));
    const wrapper = await open(read());

    expect(wrapper.get("[aria-labelledby=document-source]").text()).toContain(t("documents.page.source.hidden"));
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.findAll("a").map((one) => one.attributes("href"))).not.toContain("/quellen/s1");
  });

  // "freigegeben" means one thing: that the curriculum may be read (browser trial, the words)
  it("says of withheld wording where the original is, and no reason it cannot know", async () => {
    const wrapper = await open(read({ wording: "quote" }));

    const note = wrapper.get("[data-test=withheld]").text();
    expect(note).toContain("Den Wortlaut zeigen wir hier nicht. Du siehst Gliederung und Angaben; den Text findest du im Original.");
    expect(note).not.toContain("freigegeben");
    shown?.unmount();

    const nowhere = await open(read({ wording: "quote", origin_url: null }));
    expect(nowhere.get("[data-test=withheld]").text()).toBe("Den Wortlaut zeigen wir hier nicht. Du siehst Gliederung und Angaben.");
  });

  it("puts what is about the curriculum first, its revision and IRI after it", async () => {
    const wrapper = await open(read({ issuer: "Ministerium", edition: "2024", sector: "vocational" }));

    const order = sections(wrapper);
    expect(order[0]).toBe("document-facts");
    for (const id of ["document-scope", "document-rules", "document-assessments", "document-occupation"]) {
      expect(order.indexOf(id), id).toBeLessThan(order.indexOf("document-edition"));
    }
    const facts = wrapper.get("[aria-labelledby=document-facts]").text();
    for (const words of ["Ministerium", "2024"]) expect(facts).toContain(words);
    // the notice of the revision is for who goes on editing
    expect(wrapper.find(".revision-notice").exists()).toBe(false);
    expect(wrapper.get("[aria-labelledby=document-edition]").text()).toContain("03.11.2026");
    expect(wrapper.get("[data-test=open-tree]").text()).toBe("Lehrplan lesen");
  });

  it("tells who only reads nothing of editing, nor that the extraction will bring what a frozen document lacks", async () => {
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf({ editable: false, closed: "frozen", specifications: [] }));
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ editable: false, closed: "frozen", assessments: [] }));
    serveOccupations([]);
    const words = (await open(read({ sector: "vocational" }))).text();

    for (const no of ["Extraktion", "festgeschrieben: ", "nur zu lesen", "Spezifikation", "noch ke", "Noch ke"]) expect(words, no).not.toContain(no);
    for (const said of [
      "Keine Angaben zur Geltung",
      "Zu diesem Lehrplan sind keine Regeln erfasst.",
      "Zu diesem Lehrplan sind keine Prüfungen erfasst.",
      "Zu diesem Lehrplan ist kein Beruf erfasst.",
    ]) expect(words).toContain(said);
  });

  it("promises no wording of the rules", async () => {
    expect((await open(read({ wording: "hidden" }))).get(".rules").text()).not.toContain("im Wortlaut");
  });

  it("says of a section with nothing in it that alone, not what would stand there", async () => {
    vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf({ editable: false, closed: "frozen", specifications: [] }));
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ editable: false, closed: "frozen", assessments: [] }));
    const wrapper = await open(read());

    for (const section of ["scope", "rules", "assessments"] as const) {
      expect(wrapper.get(`.${section}`).text()).not.toContain(t(`documents.page.${section}.intro`));
    }
    expect(wrapper.text()).toContain("Zu diesem Lehrplan sind keine Regeln erfasst.");
  });

  it("points who finds no document to the curricula", async () => {
    vi.spyOn(api, "getDocument").mockRejectedValue(new ApiError("server", 404, "no_document"));
    shown = mount(DocumentView, { props: { id: "d1" }, global: { plugins: [router] }, attachTo: document.body });
    await flushPromises();

    expect(shown.text()).toContain("Dieser Lehrplan ist nicht zu sehen");
    expect(shown.text()).toContain("Es gibt ihn nicht mehr, oder er ist für dein Konto nicht freigegeben. Welche du lesen kannst, steht unter „Lehrpläne“.");
    expect(shown.findAll("a").map((one) => one.attributes("href"))).toContain("/dokumente");
  });
});
