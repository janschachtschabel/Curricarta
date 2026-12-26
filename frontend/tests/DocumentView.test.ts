import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { RouterView } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument, type FindingsPage, type Job, type Run } from "@/api";
import { isolate } from "@/bidi";
import { t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import DocumentEdition from "@/components/DocumentEdition.vue";
import DocumentPublication from "@/components/DocumentPublication.vue";
import DocumentSource from "@/components/DocumentSource.vue";
import RevisionNotice from "@/components/RevisionNotice.vue";
import DocumentView from "@/views/DocumentView.vue";

import { assessmentsOf } from "./assessmentFixtures";
import { violations } from "./axe";
import { facetsOf } from "./coverageFixtures";
import { documentOf } from "./documentFixtures";
import { interpretationOf, noInterpretation } from "./interpretationFixtures";
import { occupationLinkOf, serveOccupations, trainedOf } from "./occupationFixtures";
import { detail } from "./registerEntries";
import { rulesOf } from "./ruleFixtures";
import { SCOPE_FORM, specificationsOf, valuedSpecification } from "./scopeFixtures";

let shown: VueWrapper | null = null;

function document_(changes: Partial<CurriculumDocument> = {}): CurriculumDocument {
  return documentOf({
    title: "Kernlehrplan Physik",
    created_at: "2026-10-24T10:00:00Z",
    extraction: { kind: "extract.run", job_id: "j1", status: "done", error_code: null },
    ...changes,
  });
}

const NO_FINDINGS: FindingsPage = { counts: { violation: 0, warning: 0, info: 0 }, findings: [], truncated: false, repairable: [] };
const REPAIRABLE: FindingsPage = {
  counts: { violation: 1, warning: 0, info: 0 },
  findings: [
    {
      rule: "x5.wording_not_found",
      severity: "violation",
      stage: "X5",
      focus: { kind: "statement", id: "s1", label: "Die Lernenden messen.", holder_kind: null, holder_id: null, placed_node_id: null },
      path: null,
      message: "the wording is not in the blocks its anchor names",
      message_lang: null,
      unit: null,
    },
  ],
  truncated: false,
  repairable: ["E1"],
};

function job(status: Job["status"], id = "j2"): Job {
  return {
    id,
    kind: "extract.run",
    status,
    progress: null,
    error_code: null,
    cancel_requested: false,
    attempts: 0,
    max_attempts: 3,
    created_at: "2026-10-24T12:00:00Z",
    started_at: null,
    finished_at: null,
  };
}

const RUNS: Run[] = [
  { stage: "X1", attempt: 1, state: "done", started_at: "2026-10-24T10:01:00Z", finished_at: "2026-10-24T10:03:00Z", failure: null },
  { stage: "X2", attempt: 1, state: "abandoned", started_at: "2026-10-24T10:03:00Z", finished_at: null, failure: null },
];

async function open(id = "d1"): Promise<VueWrapper> {
  shown = mount(DocumentView, { props: { id }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

beforeEach(() => {
  vi.restoreAllMocks();
  noInterpretation();
  vi.spyOn(api, "getDocumentFacets").mockResolvedValue([facetsOf()]);
  vi.spyOn(api, "getJob").mockResolvedValue(job("queued"));
  vi.spyOn(api, "getUnits").mockResolvedValue([]);
  vi.spyOn(api, "getFindings").mockResolvedValue(NO_FINDINGS);
  vi.spyOn(api, "getSource").mockResolvedValue(detail());
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
  vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf());
  vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf());
  vi.spyOn(api, "getForm").mockResolvedValue(SCOPE_FORM);
  vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ rules: [] }));
  serveOccupations([]);
});

/** The extraction's job running at a step it reports. */
function at(code: string, params: Record<string, number> = {}): Job {
  return { ...job("running", "j1"), progress: { code, params } };
}

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
  window.history.replaceState({ ...window.history.state, ledToRunning: undefined, copied: undefined }, "");
  clearSession();
});

function ledHere(): void {
  window.history.replaceState({ ...window.history.state, ledToRunning: true }, "");
}

describe("the occupation of a document", () => {
  it("is read again as the interpretation, which proposes it, has ended", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ sector: "vocational" }));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const step = { kind: "interpret.link", status: "running" as const, error_code: null, job_id: "j9", created_at: "2026-12-24T10:00:00Z" };
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    let done = false;
    vi.spyOn(api, "getInterpretation").mockImplementation(() =>
      Promise.resolve(interpretationOf({ step: { ...step, status: done ? "done" : "running" } })),
    );
    vi.spyOn(api, "getJob").mockImplementation(() =>
      Promise.resolve({ ...job(done ? "done" : "running", "j9"), kind: "interpret.link" }),
    );
    const held = serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    const section = () => wrapper.get("section[aria-labelledby=document-occupation]").text();
    expect(section()).toContain(t("occupations.noLink"));

    done = true;
    held.specifications[0].links = [occupationLinkOf("l1", "Musterberuf")];
    await vi.advanceTimersByTimeAsync(60_000);
    await flushPromises();

    expect(section()).not.toContain(t("occupations.noLink"));
    expect(section()).toContain("90001");
  });
});

const extraction = (wrapper: VueWrapper) => wrapper.get("section[aria-labelledby=document-extraction]");
const extractionStatus = (wrapper: VueWrapper) => extraction(wrapper).get("[data-test=extraction-status]").text();

describe("a document's page", () => {
  it("names the document, what it is for, and how its stages ran", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(wrapper.get("h1").text()).toBe("Kernlehrplan Physik");
    expect(wrapper.text()).toContain(t("documents.sectors.school"));
    expect(wrapper.text()).toContain("Nordrhein-Westfalen");
    expect(wrapper.get("a[data-test=document-source]").attributes("href")).toBe("/quellen/s1");
    // its nodes and statements on a page of their own, by one way at the top: the facts' inline link it replaced is
    // gone (browser check 2, NIT 11)
    const toTree = wrapper.findAll("a").filter((link) => link.attributes("href") === "/dokumente/d1/baum");
    expect(toTree.map((link) => [link.attributes("data-test"), link.text()])).toEqual([["open-tree", t("documents.page.treeLink")]]);
    const rows = wrapper.findAll("tbody tr").map((row) => row.findAll("td").map((cell) => cell.text()));
    expect(rows.map((cells) => [cells[0], cells[1], cells[2]])).toEqual([
      [t("documents.stages.X1"), "1", t("documents.runStates.done")],
      [t("documents.stages.X2"), "1", t("documents.runStates.abandoned")],
    ]);
  });

  // the next step was an inline link among the facts, with no way back and no map of ten sections (UI review m10)
  it("offers opening its tree as its first action, the way back to its entry, and a way to each section", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const wrapper = await open();

    const tree = wrapper.get("[data-test=open-tree]");
    expect(tree.classes()).toEqual(expect.arrayContaining(["btn", "primary"]));
    expect(tree.attributes("href")).toBe("/dokumente/d1/baum");
    expect(wrapper.get("[data-test=document-back]").attributes("href")).toBe("/quellen/s1");
    const nav = wrapper.get("nav[data-test=document-sections]");
    expect(nav.attributes("aria-label")).toBe(t("documents.page.sections"));
    const targets = nav.findAll("a").map((link) => link.attributes("href") ?? "");
    expect(targets).toContain("#document-facts");
    expect(targets).toContain("#document-findings");
    for (const target of targets) expect(wrapper.find(target).exists(), target).toBe(true);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  // a fragment link is a move to the router: the tab lost the document's name (UI review 1, findings 4 and 9)
  it.each([
    ["an editor's extracted document", {}, ["document-units", "document-scope", "document-assessments", "document-freeze"], ["document-mem", "document-export"]],
    [
      "an editor's MEM import",
      { mem: { plan_iri: "https://w3id.org/p/1", attribution: "MEM-Schule", licence: null } },
      ["document-mem", "document-freeze", "document-export"],
      ["document-units"],
    ],
    ["an editor's vocational document", { sector: "vocational" as const }, ["document-interpretation", "document-occupation", "document-freeze"], ["document-mem"]],
  ])("leads to each section of %s with the keyboard, the tab and the address as they were", async (_, changes, has, hasNot) => {
    setSession({ id: "r", name: "Redaktion", roles: ["redaktion"] });
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve(document_(changes)));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    await router.push("/dokumente/d1");
    const wrapper = await open();
    const title = document.title;
    const address = window.location.href;

    const links = wrapper.get("nav[data-test=document-sections]").findAll("a");
    const targets = links.map((link) => (link.attributes("href") ?? "").slice(1));
    for (const id of has) expect(targets).toContain(id);
    for (const id of hasNot) expect(targets).not.toContain(id);
    for (const [index, link] of links.entries()) {
      await link.trigger("click");
      await flushPromises();
      expect(document.activeElement?.id).toBe(targets[index]);
    }
    expect(document.title).toBe(title);
    expect(document.title).toContain("Kernlehrplan Physik");
    expect(window.location.href).toBe(address);
  });

  it("stays named in the browser's title once the way past the header was taken", async () => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve(document_()));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    api.setToken("curricarta_token");
    try {
      await router.push("/dokumente/d1");
      await open();
      const named = `Kernlehrplan Physik · ${t("app.title")}`;
      expect(document.title).toBe(named);

      await router.push("/dokumente/d1#main");
      await flushPromises();

      expect(document.title).toBe(named);
    } finally {
      api.clearToken();
      await router.push("/");
    }
  });

  it("offers no way to an entry the account does not see: its facts say so", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("server", 404, "not_found"));
    const wrapper = await open();

    expect(wrapper.find("a[data-test=document-source]").exists()).toBe(false);
    expect(wrapper.get("[data-test=document-source]").text()).toBe(t("documents.page.sourceHidden"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("keeps the words for an entry not seen when the document is read again", async () => {
    // each reading a document of its own, as the server sends it
    const read = vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve(document_()));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const asked = vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("server", 404, "not_found"));
    const wrapper = await open();

    wrapper.findComponent(DocumentEdition).vm.$emit("changed");
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(wrapper.find("a[data-test=document-source]").exists()).toBe(false);
  });

  it("offers the way again for the next document, whose entry the account sees", async () => {
    vi.spyOn(api, "getDocument").mockImplementation((id) =>
      Promise.resolve(document_({ id, source_id: id === "d1" ? "s1" : "s2" })),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getSource").mockImplementation((id) =>
      id === "s1" ? Promise.reject(new ApiError("server", 404, "not_found")) : Promise.resolve(detail({ id })),
    );
    const wrapper = await open("d1");
    expect(wrapper.find("a[data-test=document-source]").exists()).toBe(false);

    await wrapper.setProps({ id: "d2" });
    await flushPromises();

    expect(wrapper.get("a[data-test=document-source]").attributes("href")).toBe("/quellen/s2");
  });

  it("names a document without a title as such", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ title: null, extraction: null }));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);

    const wrapper = await open();

    expect(wrapper.get("h1").text()).toBe(t("documents.untitled"));
    expect(wrapper.text()).toContain(t("documents.page.noRuns"));
  });

  it("follows the extraction waiting or running, and offers no new start beside it", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(wrapper.findComponent({ name: "JobProgress" }).props("jobId")).toBe("j1");
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(false);
  });

  it("starts the extraction again where it ended, and follows the new one", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const start = vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("documents.page.lastStatus", { status: t("jobs.status.cancelled") }));

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(start).toHaveBeenCalledWith("d1");
    expect(wrapper.findComponent({ name: "JobProgress" }).props("jobId")).toBe("j2");
  });

  it("names a repair a start gave back as one, and says that it runs already", async () => {
    // a repair started meanwhile (in another tab): the start follows it, by its own kind
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const repairing = { ...job("running", "j9"), kind: "extract.repair" };
    vi.spyOn(api, "startExtraction").mockResolvedValue(repairing);
    vi.mocked(api.getJob).mockResolvedValue(repairing);
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(extraction(wrapper).get(".job__label").text()).toBe(t("documents.page.repairLabel"));
    expect(extractionStatus(wrapper)).toBe(t("documents.page.repairRunning"));
  });

  it("says a check the start met as one, by its own kind", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const checking = { ...job("running", "j9"), kind: "extract.check" };
    vi.spyOn(api, "startExtraction").mockResolvedValue(checking);
    vi.mocked(api.getJob).mockResolvedValue(checking);
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(extraction(wrapper).get(".job__label").text()).toBe(t("documents.page.checkLabel"));
    expect(extractionStatus(wrapper)).toBe(t("documents.page.checkRunning"));
  });

  it("offers no extraction to start for a frozen document or a draft copy, saying why", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" }));
    const frozen = await open();
    expect(frozen.find("[data-test=extraction-resume]").exists()).toBe(false);
    expect(extraction(frozen).text()).toContain(t("documents.page.frozenNoExtraction"));
    frozen.unmount();

    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ copy_of: "d0", revision: 2, extraction: null }));
    const copy = await open();
    expect(copy.find("[data-test=extraction-resume]").exists()).toBe(false);
    expect(extraction(copy).text()).toContain(t("documents.page.copyNoExtraction"));
  });

  it("says a start refused in its own words", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockRejectedValue(new ApiError("server", 429, "too_many_starts"));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("refusals.too_many_starts"));
  });

  it("does not say the extraction failed to start where no answer came", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toBe(t("states.startUnknown"));
  });

  it("shows the extraction that runs where the answer to its start was lost, and says no more of that once it ended", async () => {
    const ran = (status: "cancelled" | "running" | "failed") => document_({ extraction: { kind: "extract.run", job_id: "j9", status, error_code: null } });
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(ran("cancelled"))
      .mockResolvedValueOnce(ran("running"))
      .mockResolvedValue(ran("failed"));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    const progress = wrapper.findComponent({ name: "JobProgress" });
    expect(progress.props("jobId")).toBe("j9");
    expect(extraction(wrapper).find("[role=alert]").exists()).toBe(false);
    expect(extractionStatus(wrapper)).toContain(t("jobs.status.running"));

    progress.vm.$emit("ended", job("failed", "j9"));
    await flushPromises();

    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
    expect(extraction(wrapper).find("[role=alert]").exists()).toBe(false);
  });

  it("keeps what it said of a lost start where the document cannot be read again either", async () => {
    const read = vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_()).mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(extraction(wrapper).get("[role=alert]").text()).toBe(t("states.startUnknown"));
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
  });

  it("has the origin read again where the publication found the entry's rights changed", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const wrapper = await open();
    const origin = wrapper.getComponent(DocumentSource);
    const before = origin.props("refresh");

    wrapper.getComponent(DocumentPublication).vm.$emit("rights");
    await flushPromises();

    expect(origin.props("refresh")).toBe((before ?? 0) + 1);
  });

  it("shows the document's work packages and its findings between its extraction and its runs", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getUnits).mockResolvedValue([
      { key: "E1", path: ["Kompetenzen"], pages: [2, 3], state: "done", statements: 3 },
    ]);

    const wrapper = await open();

    const headings = wrapper.findAll("h2").map((heading) => heading.attributes("id"));
    expect(headings).toEqual([
      "document-facts",
      "document-counted",
      "document-source",
      "document-scope",
      "document-rules",
      "document-assessments",
      "document-extraction",
      "document-units",
      "document-findings",
      "document-interpretation",
      // after what is about the curriculum
      "document-edition",
      "document-runs",
    ]);
    expect(wrapper.get("section[aria-labelledby=document-units]").text()).toContain("Kompetenzen");
  });

  it("reads the work packages and the findings again as the extraction moves on", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getJob)
      .mockResolvedValueOnce(at("extract_statements", { done: 0, total: 2 }))
      .mockResolvedValue(at("extract_statements", { done: 1, total: 2 }));
    await open();
    expect(api.getUnits).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(1000);
    await vi.advanceTimersByTimeAsync(2000);
    await flushPromises();

    expect(api.getUnits).toHaveBeenCalledTimes(3); // once a step reported: the first, then the next
    expect(api.getFindings).toHaveBeenCalledTimes(3);
  });

  it("says each step the extraction moves to, once, and not each package it counts", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getJob)
      .mockResolvedValueOnce(at("extract_frame"))
      .mockResolvedValueOnce(at("extract_statements", { done: 0, total: 2 }))
      .mockResolvedValue(at("extract_statements", { done: 1, total: 2 }));
    const wrapper = await open();

    await vi.advanceTimersByTimeAsync(1000);
    expect(extractionStatus(wrapper)).toBe(t("jobs.progress.extract_frame"));
    await vi.advanceTimersByTimeAsync(2000);
    const statements = t("jobs.progress.extract_statements", { done: 0, total: 2 });
    expect(extractionStatus(wrapper)).toBe(statements);
    await vi.advanceTimersByTimeAsync(4000);

    expect(extractionStatus(wrapper)).toBe(statements); // the count shows in the job, not said
  });

  it("says the first step of a job started again, though the one before ended on that step", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }))
      .mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "failed", error_code: "budget_exhausted" } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const statements = at("extract_statements", { done: 1, total: 2 });
    let asked = 0;
    vi.mocked(api.getJob).mockImplementation((id) =>
      Promise.resolve(
        id === "j2"
          ? { ...statements, id: "j2" }
          : asked++ === 0
            ? statements
            : { ...statements, status: "failed" as const, error_code: "budget_exhausted" },
      ),
    );
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await vi.advanceTimersByTimeAsync(2000);
    await flushPromises();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);

    expect(extractionStatus(wrapper)).toBe(t("jobs.progress.extract_statements", { done: 1, total: 2 }));
  });

  it("says why the last extraction failed, to an editor too", async () => {
    const failed = { kind: "extract.run", job_id: null, status: "failed" as const, error_code: "budget_exhausted" };
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ own: false, extraction: failed }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    const note = extraction(wrapper).get("[data-test=extraction-last]").text();
    expect(note).toBe(
      `${t("documents.page.lastStatus", { status: t("jobs.status.failed") })}. ${jobFailureText("budget_exhausted")}`,
    );
  });

  it("says no reason for an extraction that did not fail", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(extraction(wrapper).get("[data-test=extraction-last]").text()).toBe(
      t("documents.page.lastStatus", { status: t("jobs.status.done") }),
    );
  });

  it("offers another's document no start", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ own: false }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(false);
    expect(wrapper.text()).toContain(t("documents.page.notOwn"));
  });

  it("says a document it does not find, and one that did not load with a retry", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const get = vi.spyOn(api, "getDocument").mockRejectedValueOnce(new ApiError("server", 404, "no_document"));
    const missing = await open();
    // the state of no document, not a failure: nothing to try again
    expect(missing.get("h2").text()).toBe(t("documents.page.notFoundTitle"));
    expect(missing.find("[role=alert]").exists()).toBe(false);
    shown?.unmount();

    get.mockRejectedValueOnce(new ApiError("server", 503, "service_unavailable")).mockResolvedValue(document_());
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("documents.page.loadFailed"));
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("Kernlehrplan Physik");
  });

  it("keeps the document shown where a later reading fails, and offers to read it again", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_())
      .mockRejectedValueOnce(new ApiError("network", 0))
      .mockResolvedValue(document_({ title: "Kernlehrplan Chemie" }));
    const wrapper = await open();

    wrapper.findComponent(RevisionNotice).vm.$emit("changed");
    await flushPromises();

    // what is shown stays - its forms and the job followed with it -, the failure said beside it
    expect(wrapper.get("h1").text()).toBe("Kernlehrplan Physik");
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    const said = wrapper.get(".page-notice");
    expect(said.text()).toContain(t("documents.page.loadFailed"));

    await said.get("button").trigger("click");
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("Kernlehrplan Chemie");
    expect(wrapper.find(".page-notice").exists()).toBe(false);
  });

  it("shows a document gone at a later reading as one it does not find", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_())
      .mockRejectedValue(new ApiError("server", 404, "no_document"));
    const wrapper = await open();

    wrapper.findComponent(RevisionNotice).vm.$emit("changed");
    await flushPromises();

    expect(wrapper.get("h2").text()).toBe(t("documents.page.notFoundTitle"));
  });

  it("has nothing axe finds", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(await violations(wrapper.html())).toEqual([]);
  });
});

describe("a document's extraction followed on its page", () => {
  it("is read by an editor from the document while it runs, the job not theirs to follow", async () => {
    vi.useFakeTimers();
    const running = document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "running", error_code: null } });
    const get = vi
      .spyOn(api, "getDocument")
      .mockResolvedValueOnce(running)
      .mockResolvedValueOnce(running)
      .mockResolvedValue(document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "done", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const getJob = vi.spyOn(api, "getJob");

    const wrapper = await open();

    expect(wrapper.findComponent({ name: "JobProgress" }).exists()).toBe(false);
    expect(extraction(wrapper).text()).toContain(t("documents.page.lastStatus", { status: t("jobs.status.running") }));
    expect(extraction(wrapper).text()).toContain(t("documents.page.following"));
    await vi.advanceTimersByTimeAsync(1000); // still running
    await vi.advanceTimersByTimeAsync(2000); // done: the page is read again
    await flushPromises();
    expect(get.mock.calls.length).toBeGreaterThanOrEqual(3);
    expect(extraction(wrapper).text()).toContain(t("documents.page.lastStatus", { status: t("jobs.status.done") }));
    expect(getJob).not.toHaveBeenCalled();
    expect(extraction(wrapper).text()).not.toContain(t("jobs.goneReasons.not_found"));
  });

  it("goes on asking after the document when its job is gone from the reader", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getJob").mockRejectedValue(new ApiError("server", 404, "no_job"));

    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(wrapper.findComponent({ name: "JobProgress" }).exists()).toBe(false);
    expect(extraction(wrapper).text()).toContain(t("documents.page.following"));
  });

  it("shows how the extraction ended, the new runs and the way to go on, and says so", async () => {
    vi.useFakeTimers();
    const get = vi
      .spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }))
      .mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "failed", error_code: null } }));
    const later: Run[] = [...RUNS, { ...RUNS[1], attempt: 2, state: "failed", failure: "LeaseLost" }];
    vi.spyOn(api, "getRuns").mockResolvedValueOnce(RUNS).mockResolvedValue(later);
    vi.spyOn(api, "getJob").mockResolvedValue({ ...job("failed", "j1"), error_code: "model_not_configured" });
    const wrapper = await open();
    (wrapper.get(".job__line").element as HTMLElement).focus(); // the keyboard rests in the job

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(get).toHaveBeenCalledTimes(2);
    expect(wrapper.findAll("tbody tr")).toHaveLength(3);
    expect(extraction(wrapper).text()).toContain(t("documents.page.lastStatus", { status: t("jobs.status.failed") }));
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
    const said = t("jobs.announce", { label: isolate(t("documents.page.jobLabel")), status: t("jobs.status.failed") });
    expect(extractionStatus(wrapper)).toBe(`${said}. ${jobFailureText("model_not_configured")}`);
    expect(document.activeElement).toBe(wrapper.get("#document-extraction").element);
  });

  it("takes the keyboard to the extraction's heading once the start's button has gone, and says it started", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    const wrapper = await open();
    const button = wrapper.get("[data-test=extraction-resume]");
    (button.element as HTMLButtonElement).focus();

    await button.trigger("click");
    await flushPromises();

    expect(document.activeElement).toBe(wrapper.get("#document-extraction").element);
    expect(extractionStatus(wrapper)).toBe(t("documents.page.started"));
  });

  it("offers the start again once the extraction it started has ended", async () => {
    vi.useFakeTimers();
    const ended = document_({ extraction: { kind: "extract.run", job_id: "j2", status: "done", error_code: null } });
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }))
      .mockResolvedValue(ended);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    vi.spyOn(api, "getJob").mockResolvedValue(job("done"));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(wrapper.findComponent({ name: "JobProgress" }).exists()).toBe(false);
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
  });

  it("starts once however often its button is pressed while the start is on its way", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const start = vi.spyOn(api, "startExtraction").mockReturnValue(new Promise<Job>(() => undefined));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await wrapper.get("[data-test=extraction-resume]").trigger("click");

    expect(start).toHaveBeenCalledTimes(1);
  });

  it("does not follow on another document the job a start of the one before gave back late", async () => {
    let late: (value: Job) => void = () => undefined;
    vi.spyOn(api, "getDocument").mockImplementation((id) =>
      Promise.resolve(document_({ id, title: id, extraction: { kind: "extract.run", job_id: `job-of-${id}`, status: "cancelled", error_code: null } })),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockReturnValue(new Promise<Job>((resolve) => (late = resolve)));
    const wrapper = await open("d1");
    await wrapper.get("[data-test=extraction-resume]").trigger("click");

    await wrapper.setProps({ id: "d2" });
    await flushPromises();
    late(job("queued", "new-of-d1"));
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("d2");
    expect(wrapper.findComponent({ name: "JobProgress" }).exists()).toBe(false);
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
  });

  it("drops a document that came after the page moved on to another", async () => {
    let late: (value: CurriculumDocument) => void = () => undefined;
    vi.spyOn(api, "getDocument")
      .mockReturnValueOnce(new Promise<CurriculumDocument>((resolve) => (late = resolve)))
      .mockResolvedValue(document_({ id: "d2", title: "Zweites" }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const wrapper = await open("d1");

    await wrapper.setProps({ id: "d2" });
    await flushPromises();
    late(document_({ title: "Erstes" }));
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("Zweites");
  });

  it("takes an address that is no document's for one it does not find", async () => {
    vi.spyOn(api, "getDocument").mockRejectedValue(new ApiError("server", 422, "validation"));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);

    const wrapper = await open("kein-dokument");

    expect(wrapper.get("h2").text()).toBe(t("documents.page.notFoundTitle"));
  });
});

describe("a document's extraction asked after on its page", () => {
  it("says to an editor that the extraction ended", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "running", error_code: null } }))
      .mockResolvedValue(document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "done", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const wrapper = await open();

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    const said = t("jobs.announce", { label: isolate(t("documents.page.jobLabel")), status: t("jobs.status.done") });
    expect(extractionStatus(wrapper)).toBe(said);
  });

  it("asks after the document again when a job it started is gone from the reader", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }))
      .mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j2", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    vi.spyOn(api, "getJob").mockRejectedValue(new ApiError("server", 404, "no_job"));
    const wrapper = await open();

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000); // the job answers 404
    await flushPromises();

    expect(api.getDocument).toHaveBeenCalledTimes(2);
    expect(extraction(wrapper).text()).toContain(t("documents.page.following"));
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(false);
  });

  it("goes on asking after an editor's document whose state came back as it was", async () => {
    vi.useFakeTimers();
    const running = document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "running", error_code: null } });
    const queued = document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "queued", error_code: null } });
    const get = vi
      .spyOn(api, "getDocument")
      .mockResolvedValueOnce({ ...running }) // the page
      .mockResolvedValueOnce({ ...queued }) // the question: it moved, the page reads it again
      .mockResolvedValueOnce({ ...running }) // and gets it as it was, running again
      .mockImplementation(() => Promise.resolve({ ...running }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    await open();

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    const asked = get.mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);

    expect(get.mock.calls.length).toBeGreaterThan(asked);
  });

  it.each([
    ["the server is away a moment", new ApiError("server", 503, "service_unavailable")],
    ["no answer came", new ApiError("network", 0)],
    ["the server asks to wait", new ApiError("server", 429, "rate_limited")],
  ])("goes on asking when %s, and stops once the page is left", async (_case, error) => {
    vi.useFakeTimers();
    const running = document_({ own: false, extraction: { kind: "extract.run", job_id: null, status: "running", error_code: null } });
    const get = vi
      .spyOn(api, "getDocument")
      .mockResolvedValueOnce(running)
      .mockRejectedValueOnce(error)
      .mockResolvedValue(running);
    const ran = vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const wrapper = await open();

    await vi.advanceTimersByTimeAsync(1000); // the question that failed
    await vi.advanceTimersByTimeAsync(2000); // asked again
    expect(get).toHaveBeenCalledTimes(3);
    expect(ran).toHaveBeenCalledTimes(1); // the page is not read again for a question that only failed
    wrapper.unmount();
    shown = null;
    await vi.advanceTimersByTimeAsync(30_000);

    expect(get).toHaveBeenCalledTimes(3);
  });

  it("leaves the keyboard where the reader took it while the start was on its way", async () => {
    let reply: (value: Job) => void = () => undefined;
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockReturnValue(new Promise<Job>((resolve) => (reply = resolve)));
    const wrapper = await open();
    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    const elsewhere = wrapper.get("[data-test=document-source]").element as HTMLElement;
    elsewhere.focus();

    reply(job("queued"));
    await flushPromises();

    expect(document.activeElement).toBe(elsewhere);
  });

  it("leaves the keyboard where the reader took it once the extraction ended", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }))
      .mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "done", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "getJob").mockResolvedValue(job("done", "j1"));
    const wrapper = await open();
    (wrapper.get(".job__line").element as HTMLElement).focus();
    const elsewhere = wrapper.get("[data-test=document-source]").element as HTMLElement;
    vi.mocked(api.getDocument).mockImplementation(() => {
      elsewhere.focus(); // the reader goes on while the page reads the document again
      return Promise.resolve(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "done", error_code: null } }));
    });

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(document.activeElement).toBe(elsewhere);
  });

  it("shows the job it started as ended until the page has read the document again", async () => {
    vi.useFakeTimers();
    let reread: (value: CurriculumDocument) => void = () => undefined;
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }))
      .mockReturnValue(new Promise<CurriculumDocument>((resolve) => (reread = resolve)));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    vi.spyOn(api, "getJob").mockResolvedValue(job("done"));
    const wrapper = await open();
    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    await vi.advanceTimersByTimeAsync(1000); // ended; the document is on its way

    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(false);
    expect(wrapper.get(".status-badge").text()).toBe(t("jobs.status.done"));
    reread(document_({ extraction: { kind: "extract.run", job_id: "j2", status: "done", error_code: null } }));
    await flushPromises();
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(true);
  });

  it("says, where a start led to an extraction that ran already, that it is that one, and says it once", async () => {
    ledHere();
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(extraction(wrapper).text()).toContain(t("documents.page.ledToRunning"));
    expect(extractionStatus(wrapper)).toBe(t("documents.page.ledToRunning"));
    wrapper.unmount();
    shown = null;
    const again = await open(); // the page read again later, or come back to: no longer so
    expect(extraction(again).text()).not.toContain(t("documents.page.ledToRunning"));
  });

  it("reads anew for each document it moves to whether a start led there", async () => {
    vi.spyOn(api, "getDocument").mockImplementation((id) =>
      Promise.resolve(document_({ id, title: id, extraction: { kind: "extract.run", job_id: `job-of-${id}`, status: "running", error_code: null } })),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const wrapper = await open("d1");
    expect(extraction(wrapper).text()).not.toContain(t("documents.page.ledToRunning"));

    ledHere();
    await wrapper.setProps({ id: "d2" });
    await flushPromises();

    expect(extraction(wrapper).text()).toContain(t("documents.page.ledToRunning"));
  });
});

describe("a document's repair on its page", () => {
  const repairing = (status: Job["status"]): CurriculumDocument["extraction"] => ({
    kind: "extract.repair",
    job_id: "j9",
    status,
    error_code: status === "failed" ? "budget_exhausted" : null,
  });

  it("is named as such under the extraction, and how the last one ended", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ extraction: repairing("failed") }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);

    const wrapper = await open();

    expect(extraction(wrapper).get("[data-test=extraction-last]").text()).toBe(
      `${t("documents.page.lastRepairStatus", { status: t("jobs.status.failed") })}. ${jobFailureText("budget_exhausted")}`,
    );
  });

  it("is started from the findings and followed under the extraction, named as a repair", async () => {
    let reread: (value: CurriculumDocument) => void = () => undefined;
    const read = vi
      .spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_())
      .mockReturnValueOnce(new Promise<CurriculumDocument>((resolve) => (reread = resolve)));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);
    vi.mocked(api.getJob).mockResolvedValue({ ...job("queued", "j9"), kind: "extract.repair" });
    const start = vi.spyOn(api, "startRepair").mockResolvedValue({ ...job("queued", "j9"), kind: "extract.repair" });
    const wrapper = await open();

    await wrapper.get("[data-test=repair-start]").trigger("click");
    await flushPromises();
    // the document not read again yet: no second start is offered meanwhile
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
    reread(document_({ extraction: repairing("queued") }));
    await flushPromises();

    expect(start).toHaveBeenCalledWith("d1");
    expect(read).toHaveBeenCalledTimes(2); // the page reads the document again, and follows its job
    expect(extraction(wrapper).get(".job__label").text()).toBe(t("documents.page.repairLabel"));
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
  });

  it("is offered again once the document says the repair started has ended", async () => {
    // a package repaired once, its findings still asking: a second repair is the owner's to start
    vi.spyOn(api, "getDocument")
      .mockResolvedValueOnce(document_())
      .mockResolvedValue(document_({ extraction: repairing("done") }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);
    vi.spyOn(api, "startRepair").mockResolvedValue({ ...job("queued", "j9"), kind: "extract.repair" });
    const wrapper = await open();

    await wrapper.get("[data-test=repair-start]").trigger("click");
    await flushPromises();

    expect(extraction(wrapper).get("[data-test=extraction-last]").text()).toBe(
      t("documents.page.lastRepairStatus", { status: t("jobs.status.done") }),
    );
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(true);
  });

  it("is not offered while the extraction runs", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(
      document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);

    const wrapper = await open();

    expect(wrapper.get("section[aria-labelledby=document-findings]").text()).toContain(
      t("documents.findings.rules.wording_not_found"),
    );
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
  });

  it("is not offered while the job runs though it is no longer the reader's to follow", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getDocument").mockResolvedValue(
      document_({ extraction: { kind: "extract.run", job_id: "j1", status: "running", error_code: null } }),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);
    vi.spyOn(api, "getJob").mockRejectedValue(new ApiError("server", 404, "no_job"));

    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(extraction(wrapper).text()).toContain(t("documents.page.following")); // asked after, not followed
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
  });

  it("is not offered to another who reads the document", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ own: false }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);

    const wrapper = await open();

    expect(wrapper.get("section[aria-labelledby=document-findings]").text()).toContain(
      t("documents.findings.rules.wording_not_found"),
    );
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
  });

  it("is not offered while an extraction started here runs, the document not read again yet", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(
      document_({ extraction: { kind: "extract.run", job_id: "j1", status: "cancelled", error_code: null } }),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.mocked(api.getFindings).mockResolvedValue(REPAIRABLE);
    vi.spyOn(api, "startExtraction").mockResolvedValue(job("queued"));
    const wrapper = await open();
    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(true);

    await wrapper.get("[data-test=extraction-resume]").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-test=repair-start]").exists()).toBe(false);
  });
});

describe("a document's revision on its page", () => {
  const EDITOR = { id: "a2", name: "Redakteurin", roles: ["redaktion" as const] };
  const WORK = { id: "w1", title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik", iri: null };

  it("says its work and edition to everyone, and offers freezing to an editor alone", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ work: WORK, issuer: "MSB", edition: "2019" }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    const owner = await open();
    expect(owner.find("section[aria-labelledby=document-edition]").exists()).toBe(true);
    expect(owner.find("[data-test=freeze]").exists()).toBe(false);
    owner.unmount();

    setSession(EDITOR);
    const editor = await open();
    expect(editor.find("[data-test=freeze]").exists()).toBe(true);
  });

  it("freezes the document, the keyboard taken to the notice that says so, its start no longer offered", async () => {
    setSession(EDITOR);
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_({ work: WORK, issuer: "MSB", edition: "2019" })).mockResolvedValue(frozen);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "freezeDocument").mockResolvedValue(frozen);
    const wrapper = await open();

    await wrapper.get("[data-test=freeze]").trigger("click");
    await flushPromises();
    await wrapper.get("[data-test=confirm]").trigger("click");
    await flushPromises();

    const notice = wrapper.get(".revision-notice");
    expect(notice.text()).toContain(t("documents.page.revision.frozenText"));
    expect(document.activeElement).toBe(notice.element);
    expect(wrapper.find("[data-test=freeze]").exists()).toBe(false);
    expect(extraction(wrapper).text()).toContain(t("documents.page.frozenNoExtraction"));
  });

  it("says a document frozen where the keyboard went elsewhere meanwhile, leaving it there", async () => {
    setSession(EDITOR);
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_({ work: WORK, issuer: "MSB", edition: "2019" })).mockResolvedValue(frozen);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    let answer: (document: typeof frozen) => void = () => undefined;
    vi.spyOn(api, "freezeDocument").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    const wrapper = await open();
    await wrapper.get("[data-test=freeze]").trigger("click");
    await flushPromises();
    await wrapper.get("[data-test=confirm]").trigger("click");

    const elsewhere = wrapper.get("[data-test=open-tree]").element as HTMLElement;
    elsewhere.focus();
    answer(frozen);
    await flushPromises();

    expect(document.activeElement).toBe(elsewhere);
    expect(wrapper.get("[data-test=document-status]").text()).toBe(t("documents.page.revision.frozenSaid"));
  });

  it("takes the keyboard to the notice where a reading finds the document frozen under a form", async () => {
    setSession(EDITOR);
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_({ work: WORK, issuer: "MSB", edition: "2019" })).mockResolvedValue(frozen);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "editDocument").mockRejectedValue(new ApiError("server", 409, "frozen"));
    const wrapper = await open();
    const issuer = wrapper.findAll("label").find((one) => one.text() === t("documents.page.edition.issuer"));
    await wrapper.get(`#${issuer?.attributes("for")}`).setValue("Ministerium");
    const save = wrapper.get(".meta-form button[type=submit]");
    (save.element as HTMLElement).focus();

    await wrapper.get(".meta-form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".meta-form").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get(".revision-notice").element);
  });

  it("leaves the keyboard where it is on a page opened frozen, and on a frozen document read again", async () => {
    setSession(EDITOR);
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    // each reading a document of its own, as the server's answers are
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...frozen }));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "copyDocument").mockRejectedValue(new ApiError("server", 409, "not_frozen"));
    const wrapper = await open();
    expect(document.activeElement).not.toBe(wrapper.get(".revision-notice").element);

    const copy = wrapper.get("[data-test=copy]");
    (copy.element as HTMLElement).focus();
    await copy.trigger("click"); // refused: the page reads the document again, still frozen
    await flushPromises();

    expect(api.getDocument).toHaveBeenCalledTimes(2);
    expect(document.activeElement).toBe(wrapper.get("[data-test=copy]").element);
    expect(wrapper.get("[data-test=document-status]").text()).toBe("");
  });

  it("shows the document frozen as the freeze answers, before it is read again", async () => {
    setSession(EDITOR);
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_({ work: WORK, issuer: "MSB", edition: "2019" })).mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "freezeDocument").mockResolvedValue(frozen);
    const wrapper = await open();

    await wrapper.get("[data-test=freeze]").trigger("click");
    await flushPromises();
    await wrapper.get("[data-test=confirm]").trigger("click");
    await flushPromises();

    expect(wrapper.find(".revision-notice").exists()).toBe(true);
    expect(wrapper.find("[data-test=freeze]").exists()).toBe(false);
  });

  it("keeps the keyboard on the notice where a reading finds the document frozen and its work set at once", async () => {
    setSession(EDITOR);
    vi.spyOn(api, "findWorks").mockResolvedValue({ works: [WORK], truncated: false });
    const frozen = document_({ work: WORK, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    vi.spyOn(api, "getDocument").mockResolvedValueOnce(document_()).mockResolvedValue(frozen);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "setWork").mockRejectedValue(new ApiError("server", 409, "frozen"));
    const wrapper = await open();
    await wrapper.get(".work-form [role=combobox]").setValue("Physik");
    await vi.waitFor(() => expect(wrapper.find(".work-form [role=option]").exists()).toBe(true), { timeout: 3000 });
    await wrapper.get(".work-form [role=option]").trigger("click");
    const button = wrapper.get(".work-form button[type=submit]");
    (button.element as HTMLElement).focus();

    await wrapper.get(".work-form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".work-form").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get(".revision-notice").element);
  });

  it("shows a curriculum published and taken back at once, and reads it again, the keyboard at the section", async () => {
    setSession(EDITOR);
    const frozen = document_({ iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" });
    const published = { ...frozen, published_at: "2026-11-04T10:00:00Z", may_withdraw: true };
    const read = vi.spyOn(api, "getDocument").mockResolvedValueOnce(frozen).mockResolvedValue(published);
    vi.spyOn(api, "getRuns").mockResolvedValue(RUNS);
    vi.spyOn(api, "publishDocument").mockResolvedValue(published);
    const wrapper = await open();
    const button = wrapper.get("[data-test=publish]");
    (button.element as HTMLElement).focus();

    await button.trigger("click");
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-test=withdraw]").exists()).toBe(true);
    expect(wrapper.find("[data-test=publish]").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get("#document-publication").element);
  });

  it("says a draft copy made where the page moves on to it from the frozen one", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.spyOn(api, "getDocument").mockImplementation((id) =>
      Promise.resolve(
        id === "d3"
          ? document_({ id: "d3", copy_of: "d1", revision: 2, extraction: null })
          : document_({ iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" }),
      ),
    );
    const wrapper = await open();

    window.history.replaceState({ ...window.history.state, copied: true }, "");
    await wrapper.setProps({ id: "d3" });
    await flushPromises();

    expect(wrapper.get(".revision-notice [role=status]").text()).toBe(t("documents.page.revision.copied"));
    expect(window.history.state.copied).toBeUndefined();
  });

  it("says a draft copy made, once, where its page was opened for that", async () => {
    window.history.replaceState({ ...window.history.state, copied: true }, "");
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ id: "d3", copy_of: "d1", revision: 2, extraction: null }));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);

    const wrapper = await open("d3");

    expect(wrapper.get(".revision-notice [role=status]").text()).toBe(t("documents.page.revision.copied"));
    expect(window.history.state.copied).toBeUndefined();
  });
});

describe("why a run failed", () => {
  it("is said in the page's words where it knows them, else quoted as the server wrote it", async () => {
    const sentence = "X1 of the document was written by another run meanwhile";
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([
      { ...RUNS[1], state: "failed", failure: "LeaseLost" },
      { ...RUNS[1], state: "failed", failure: "model_not_configured" },
      { ...RUNS[1], state: "failed", failure: sentence },
      { ...RUNS[1], state: "failed", failure: "x".repeat(400) },
    ]);

    const wrapper = await open();

    const reasons = wrapper.findAll("tbody tr").map((row) => row.findAll("td")[5]);
    expect(reasons[0].text()).toBe(t("documents.runFailures.LeaseLost"));
    expect(reasons[1].text()).toBe(jobFailureText("model_not_configured"));
    expect(reasons[2].get("q").attributes("lang")).toBe("en");
    expect(reasons[2].get("q").text()).toBe(sentence);
    expect(reasons[3].get("q").text().length).toBeLessThanOrEqual(201);
  });

  it("names the import's run and says in German why it failed", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([
      { ...RUNS[1], stage: "IM", state: "failed", failure: "MemUnavailable" },
      { ...RUNS[1], stage: "IM", state: "failed", failure: "mem_unavailable" },
    ]);

    const wrapper = await open();

    const cells = wrapper.findAll("tbody tr").map((row) => row.findAll("td"));
    expect(cells.map((row) => row[0].text())).toEqual(["Import", "Import"]);
    expect(cells[0][5].text()).toBe(t("documents.runFailures.MemUnavailable"));
    expect(cells[1][5].text()).toBe(t("documents.runFailures.mem_unavailable"));
    expect(cells.every((row) => !row[5].find("q").exists())).toBe(true);
  });

  it("cuts a long sentence at a word and no sign in two, and quotes a name every object has", async () => {
    const words = `${"Wort ".repeat(39)}Wortende${"x".repeat(30)}`;
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([
      { ...RUNS[1], state: "failed", failure: words },
      { ...RUNS[1], state: "failed", failure: `a${"\u{1F600}".repeat(150)}` },
      { ...RUNS[1], state: "failed", failure: "constructor" },
    ]);

    const wrapper = await open();

    const reasons = wrapper.findAll("tbody tr").map((row) => row.findAll("td")[5]);
    expect(reasons[0].get("q").text()).toBe(`${"Wort ".repeat(38)}Wort…`);
    expect([...reasons[1].get("q").text()].every((sign) => sign === "a" || sign === "\u{1F600}" || sign === "…")).toBe(true);
    expect(reasons[2].get("q").text()).toBe("constructor");
  });

describe("the page of a document imported from a MEM plan", () => {
  const MEM = { plan_iri: "https://w3id.org/p/1", attribution: "MEM-Schule", licence: null };
  const IM_FAILED: Run[] = [
    { stage: "IM", attempt: 3, state: "failed", started_at: "2026-11-13T10:00:00Z", finished_at: "2026-11-13T10:01:00Z", failure: "mem_unavailable" },
  ];
  const IM_DONE: Run[] = [
    { stage: "IM", attempt: 1, state: "done", started_at: "2026-11-13T10:00:00Z", finished_at: "2026-11-13T10:01:00Z", failure: null },
  ];
  const failedImport = { kind: "extract.mem_import", job_id: "j1", status: "failed" as const, error_code: "mem_unavailable" };

  beforeEach(() => {
    setSession({ id: "r", name: "Redaktion", roles: ["redaktion"] });
  });

  it("offers the redaktion to start a failed import again, never the extraction", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport, own: false }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_FAILED);
    const resumed = vi.spyOn(api, "startExtraction");
    const restarted = vi
      .spyOn(api, "startMemImport")
      .mockResolvedValue({ document: document_({ mem: MEM }), job: { ...job("queued", "j7"), kind: "extract.mem_import" } });
    const wrapper = await open();

    expect(extraction(wrapper).get("h2").text()).toBe(t("mem.job.heading"));
    expect(extraction(wrapper).text()).toContain(jobFailureText("mem_unavailable"));
    expect(wrapper.find("[data-test=extraction-resume]").exists()).toBe(false);
    await wrapper.get("[data-test=import-restart]").trigger("click");
    await flushPromises();

    expect(resumed).not.toHaveBeenCalled();
    expect(restarted).toHaveBeenCalledWith("s1", { plan_iri: MEM.plan_iri, conversion_id: "c1" });
    expect(wrapper.findComponent({ name: "JobProgress" }).props("jobId")).toBe("j7");
    expect(extractionStatus(wrapper)).toBe(t("documents.page.importStarted"));
  });

  it("says it asks after the import, not the extraction, where its job is not the reader's", async () => {
    const running = { kind: "extract.mem_import", job_id: null, status: "running" as const, error_code: null };
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: running }));
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const wrapper = await open();

    expect(extraction(wrapper).text()).toContain(t("mem.job.following"));
    expect(extraction(wrapper).text()).not.toContain(t("documents.page.following"));
  });

  it("offers no new start of a frozen import or of its draft copy", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_FAILED);
    vi.spyOn(api, "getDocument").mockResolvedValue(
      document_({ mem: MEM, extraction: failedImport, iri: "https://example.org/kk/doc/x", frozen_at: "2026-11-13T10:00:00Z" }),
    );
    const frozen = await open();
    expect(frozen.find("[data-test=import-restart]").exists()).toBe(false);
    frozen.unmount();

    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, copy_of: "d0", revision: 2, extraction: null }));
    const copy = await open();
    expect(copy.find("[data-test=import-restart]").exists()).toBe(false);
  });

  it("offers no new start once the import has written the tree", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_DONE);
    const wrapper = await open();

    expect(wrapper.find("[data-test=import-restart]").exists()).toBe(false);
    expect(extraction(wrapper).text()).toContain(t("mem.job.imported"));
  });

  // "Noch keine Extraktion." stood above "Der Import hat den Baum geschrieben" (UI review m10)
  it("says no missing extraction of an import that wrote its tree", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: null }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_DONE);
    const wrapper = await open();

    expect(extraction(wrapper).text()).not.toContain(t("documents.page.none"));
    expect(extraction(wrapper).text()).toContain(t("mem.job.imported"));
  });

  it("offers a user no new start of an import", async () => {
    setSession({ id: "u", name: "Lehrkraft", roles: ["nutzer"] });
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_FAILED);
    const wrapper = await open();

    expect(wrapper.find("[data-test=import-restart]").exists()).toBe(false);
    expect(extraction(wrapper).text()).toContain(t("mem.job.notEditor"));
  });

  it("does not say the import failed to start again where no answer came", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_FAILED);
    vi.spyOn(api, "startMemImport").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await wrapper.get("[data-test=import-restart]").trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toBe(t("states.startUnknown"));
  });

  it("reads the document again where the import was taken meanwhile, and says why", async () => {
    const read = vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_FAILED);
    vi.spyOn(api, "startMemImport").mockRejectedValue(new ApiError("server", 409, "mem_plan_taken", "taken", { document_id: "d1" }));
    const wrapper = await open();

    await wrapper.get("[data-test=import-restart]").trigger("click");
    await flushPromises();

    expect(read.mock.calls.length).toBeGreaterThan(1);
    expect(wrapper.get("[role=alert]").text()).toContain(t("refusals.mem_plan_taken"));
  });

  it("offers an import its export and names where it came from; an extracted document neither", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_DONE);
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    const imported = await open();
    expect(imported.find("#document-export").exists()).toBe(true);
    expect(imported.find("#document-mem").exists()).toBe(true);
    imported.unmount();

    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    const extracted = await open();
    expect(extracted.find("#document-export").exists()).toBe(false);
    expect(extracted.find("#document-mem").exists()).toBe(false);
  });

  it("offers a frozen document its Kern export, extracted or imported, with a way to it; a draft none", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    const frozen = { frozen_at: "2026-11-13T10:00:00Z", iri: "https://example.org/kk/doc/x" };
    for (const changes of [frozen, { ...frozen, mem: MEM }]) {
      vi.spyOn(api, "getDocument").mockResolvedValue(document_(changes));
      const shown = await open();
      expect(shown.find("#document-kern-export").exists()).toBe(true);
      const ways = shown.get("nav[data-test=document-sections]").findAll("a").map((link) => link.attributes("href"));
      expect(ways).toContain("#document-kern-export");
      shown.unmount();
    }

    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    const draft = await open();
    expect(draft.find("#document-kern-export").exists()).toBe(false);
    expect(draft.get("nav[data-test=document-sections]").text()).not.toContain(t("documents.page.kernExport.heading"));
  });

  it("shows no work packages: an import has none", async () => {
    vi.spyOn(api, "getDocument").mockResolvedValue(document_({ mem: MEM, extraction: failedImport }));
    vi.spyOn(api, "getRuns").mockResolvedValue(IM_DONE);
    const wrapper = await open();

    expect(wrapper.find("[aria-labelledby=document-units]").exists()).toBe(false);
    expect(api.getUnits).not.toHaveBeenCalled();
    expect(await violations(wrapper.html())).toEqual([]);
  });
});
});

describe("a document's page with a draft of its applicability", () => {
  /** The page as the app shows it, at its address: its guard asks before the address leaves it. */
  async function routed(): Promise<VueWrapper> {
    api.setToken("curricarta_token");
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.mocked(api.getSpecifications).mockResolvedValue(specificationsOf({ specifications: [valuedSpecification()] }));
    await router.push("/dokumente/d1");
    shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
    await flushPromises();
    return shown;
  }

  const choose = async (wrapper: VueWrapper, label: string) => {
    await wrapper.get("[role=dialog]").findAll("button").find((one) => one.text() === label)?.trigger("click");
    await flushPromises();
  };

  afterEach(() => api.clearToken());

  it.each([
    ["values", ".value-section input[type=text]"],
    ["title and field", ".specification-form input"],
  ])("asks before a draft of its %s goes with the page, and stays on the reader's word", async (_what, input) => {
    const wrapper = await routed();
    await wrapper.get(input).setValue("Noch nicht gespeichert");

    void router.push("/quellen");
    await flushPromises();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("documents.page.scope.leave.message"));
    await choose(wrapper, t("documents.page.scope.leave.cancel"));
    expect(router.currentRoute.value.name).toBe("document");

    void router.push("/quellen");
    await flushPromises();
    await choose(wrapper, t("documents.page.scope.leave.confirm"));
    expect(router.currentRoute.value.name).toBe("sources");
  });

  it("lets the page go without asking once the draft is saved", async () => {
    vi.spyOn(api, "setSpecificationValues").mockResolvedValue({ ...valuedSpecification(), revision: 2 });
    const wrapper = await routed();
    await wrapper.get(".context-item input[type=text]").setValue("Gespeichert");
    await wrapper.get(".value-section form").trigger("submit");
    await flushPromises();
    expect(api.setSpecificationValues).toHaveBeenCalledTimes(1);

    void router.push("/quellen");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(router.currentRoute.value.name).toBe("sources");
  });
});

/** The page as the app shows it, at its address, its first specification holding values. */
async function routedPage(): Promise<VueWrapper> {
  api.setToken("curricarta_token");
  vi.spyOn(api, "getDocument").mockResolvedValue(document_());
  vi.spyOn(api, "getRuns").mockResolvedValue([]);
  vi.mocked(api.getSpecifications).mockResolvedValue(specificationsOf({ specifications: [valuedSpecification()] }));
  await router.push("/dokumente/d1");
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const button = (wrapper: VueWrapper, label: string) => wrapper.findAll("button").find((one) => one.text() === label);

// a draft opened in each editor section of the page: a specification's values, a new rule, a new assessment
const DRAFTS: Record<"scope" | "rules" | "assessments", (wrapper: VueWrapper) => Promise<void>> = {
  scope: async (wrapper) => {
    await wrapper.get(".value-section input[type=text]").setValue("Noch nicht gespeichert");
  },
  rules: async (wrapper) => {
    await button(wrapper, t("documents.page.rules.add"))?.trigger("click");
    await wrapper.get("form.rule-new input[inputmode=numeric]").setValue("3");
  },
  assessments: async (wrapper) => {
    await button(wrapper, t("documents.page.assessments.add"))?.trigger("click");
    await wrapper.get(".assessment-form input[type=text]").setValue("Noch nicht gespeichert");
  },
};

describe("a document's page with a draft in one of its editor sections", () => {
  afterEach(() => api.clearToken());

  it.each([
    ["scope", "documents.page.scope.leave.message"],
    ["rules", "documents.page.rules.leave"],
    ["assessments", "documents.page.assessments.leave"],
  ] as const)("asks once before a draft of its %s goes with the page, in that section's words", async (section, words) => {
    const wrapper = await routedPage();
    await DRAFTS[section](wrapper);

    void router.push("/quellen");
    await flushPromises();

    expect(wrapper.findAll("[role=dialog]")).toHaveLength(1);
    expect(wrapper.get("[role=dialog]").text()).toContain(t(words));
    await wrapper.get("[role=dialog]").findAll("button").find((one) => one.text() === t("documents.page.scope.leave.cancel"))?.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("document");
  });
});

describe("a document's page with drafts in several of its sections", () => {
  afterEach(() => api.clearToken());

  /** The page with a draft of a specification's values and of a new rule. */
  async function twoDrafts(): Promise<VueWrapper> {
    const wrapper = await routedPage();
    await DRAFTS.scope(wrapper);
    await DRAFTS.rules(wrapper);
    return wrapper;
  }

  it("asks once, in words of the page's changes rather than one section's", async () => {
    const wrapper = await twoDrafts();

    void router.push("/quellen");
    await flushPromises();

    expect(wrapper.findAll("[role=dialog]")).toHaveLength(1);
    const asked = wrapper.get("[role=dialog]").text();
    expect(asked).toContain(t("documents.page.leaveSeveral"));
    expect(asked).not.toContain(t("documents.page.scope.leave.message"));
    expect(asked).not.toContain(t("documents.page.rules.leave"));
    await wrapper.get("[role=dialog]").findAll("button").find((one) => one.text() === t("documents.page.scope.leave.confirm"))?.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("sources");
  });

  it("asks in the words of the section still holding a draft once the other's is given up", async () => {
    const wrapper = await twoDrafts();
    await wrapper.get("form.rule-new").findAll("button").find((one) => one.text() === t("documents.page.rules.cancel"))?.trigger("click");
    await flushPromises();
    document.querySelector<HTMLElement>("[role=dialog] [data-test=confirm]")?.click();
    await flushPromises();

    void router.push("/quellen");
    await flushPromises();

    expect(wrapper.get("[role=dialog]").text()).toContain(t("documents.page.scope.leave.message"));
    await wrapper.get("[role=dialog]").findAll("button").find((one) => one.text() === t("documents.page.scope.leave.cancel"))?.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("document");
  });
});

describe("what the map counts a document by", () => {
  it("stands on a school's document, with a way to it from the top, and on no other", async () => {
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.spyOn(api, "getDocument").mockResolvedValue(document_());
    const school = await open();
    expect(school.get("[aria-labelledby=document-counted]").text()).toContain("Physik");
    expect(school.find("[data-test=document-sections] a[href='#document-counted']").exists()).toBe(true);
    school.unmount();

    vi.mocked(api.getDocumentFacets).mockClear();
    vi.mocked(api.getDocument).mockResolvedValue(document_({ sector: "vocational" }));
    const vocational = await open("d2");
    expect(vocational.find("#document-counted").exists()).toBe(false);
    expect(api.getDocumentFacets).not.toHaveBeenCalled();
  });
});
