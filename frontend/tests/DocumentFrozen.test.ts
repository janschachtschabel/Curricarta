import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import DocumentView from "@/views/DocumentView.vue";

import { ASSESSMENT_FORM, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { noInterpretation } from "./interpretationFixtures";
import { detail } from "./registerEntries";
import { rulesOf } from "./ruleFixtures";
import { specificationsOf, valuedSpecification } from "./scopeFixtures";

// The page's editor sections where the document is frozen on it (plan M3a L): read only at once, and asked about
// first where a draft is open in them.
const WORK = { id: "w1", title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik", iri: null };
const DRAFT = documentOf({ work: WORK, issuer: "MSB", edition: "2019" });
const FROZEN = { ...DRAFT, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" };
const SECTIONS = ["document-scope", "document-rules", "document-assessments"] as const;

let shown: VueWrapper | null = null;

async function open(): Promise<VueWrapper> {
  shown = mount(DocumentView, { props: { id: "d1" }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const section = (wrapper: VueWrapper, id: string) => wrapper.get(`section[aria-labelledby=${id}]`);
const dialog = (wrapper: VueWrapper) => wrapper.get("[role=dialog]");

async function press(wrapper: VueWrapper, test: "confirm" | "cancel" | "freeze"): Promise<void> {
  await wrapper.get(`[data-test=${test}]`).trigger("click");
  await flushPromises();
}

/** A draft of the specification's title. */
async function draftTitle(wrapper: VueWrapper): Promise<void> {
  await section(wrapper, "document-scope").get(".specification-form input").setValue("Chemie");
}

beforeEach(() => {
  vi.restoreAllMocks();
  noInterpretation();
  setSession({ id: "a2", name: "Redakteurin", roles: ["redaktion"] });
  vi.spyOn(api, "getDocument").mockResolvedValueOnce(DRAFT).mockResolvedValue(FROZEN);
  vi.spyOn(api, "getRuns").mockResolvedValue([]);
  vi.spyOn(api, "getUnits").mockResolvedValue([]);
  vi.spyOn(api, "getFindings").mockResolvedValue({ counts: { violation: 0, warning: 0, info: 0 }, findings: [], truncated: false, repairable: [] });
  vi.spyOn(api, "getSource").mockResolvedValue(detail());
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
  vi.spyOn(api, "getForm").mockResolvedValue(ASSESSMENT_FORM);
  vi.spyOn(api, "getSpecifications").mockImplementation(() => Promise.resolve(specificationsOf({ specifications: [valuedSpecification()] })));
  vi.spyOn(api, "getRules").mockImplementation(() => Promise.resolve(rulesOf()));
  vi.spyOn(api, "getAssessments").mockImplementation(() => Promise.resolve(assessmentsOf({ assessments: examWithPart() })));
  vi.spyOn(api, "freezeDocument").mockResolvedValue(FROZEN);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
  clearSession();
});

function expectReadOnly(wrapper: VueWrapper): void {
  for (const id of SECTIONS) {
    expect(section(wrapper, id).findAll("form, button, input"), id).toHaveLength(0);
  }
  for (const name of ["scope", "rules", "assessments"] as const) {
    expect(wrapper.text()).toContain(t(`documents.page.${name}.closed.frozen`));
  }
}

describe("the sections of a document frozen on its page", () => {
  it("are read only at once, without waiting for a reading, and are read again", async () => {
    const wrapper = await open();
    for (const id of SECTIONS) expect(section(wrapper, id).findAll("button").length, id).toBeGreaterThan(0);
    const readings = [api.getSpecifications, api.getRules, api.getAssessments].map((read) => {
      vi.mocked<() => Promise<unknown>>(read as never).mockReturnValue(new Promise(() => {}));
      return vi.mocked(read as () => Promise<unknown>).mock.calls.length;
    });

    await press(wrapper, "freeze");
    await press(wrapper, "confirm");

    expectReadOnly(wrapper);
    expect([api.getSpecifications, api.getRules, api.getAssessments].map((read) => vi.mocked(read).mock.calls.length)).toEqual(
      readings.map((count) => count + 1),
    );
    expect(await violations(section(wrapper, "document-assessments").html())).toEqual([]);
  });

  it("are read only where a reading of the document finds it frozen", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(new ApiError("server", 409, "frozen"));
    const wrapper = await open();
    await wrapper.get(".meta-form input").setValue("Ministerium");

    await wrapper.get(".meta-form").trigger("submit");
    await flushPromises();

    expectReadOnly(wrapper);
  });
});

describe("a draft open in a section as the document is to be frozen", () => {
  it("is asked about first, by the sections that hold one; kept, nothing is frozen", async () => {
    const wrapper = await open();
    await draftTitle(wrapper);

    await press(wrapper, "freeze");
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.draftsMessage", { sections: t("documents.page.scope.heading") }));
    expect(await violations(dialog(wrapper).html())).toEqual([]);
    await press(wrapper, "cancel");

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(section(wrapper, "document-scope").get<HTMLInputElement>(".specification-form input").element.value).toBe("Chemie");
  });

  it("goes on to the freeze's own question once the answer is to go on without it", async () => {
    const wrapper = await open();
    await draftTitle(wrapper);

    await press(wrapper, "freeze");
    await press(wrapper, "confirm");
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.title"));
    expect(api.freezeDocument).not.toHaveBeenCalled();
    await press(wrapper, "confirm");

    expect(api.freezeDocument).toHaveBeenCalledTimes(1);
    // frozen, the draft stays to copy
    const kept = section(wrapper, "document-scope").get(".closed-draft");
    expect(kept.text()).toContain("Chemie");
    expect(kept.text()).toContain(t("refusals.frozen"));
    expect(section(wrapper, "document-scope").find("form").exists()).toBe(false);
    expect(await violations(section(wrapper, "document-scope").html())).toEqual([]);
  });

  it("is not asked about where none is open any more", async () => {
    const wrapper = await open();
    await draftTitle(wrapper);
    await section(wrapper, "document-scope").get(".specification-form input").setValue("Physik");

    await press(wrapper, "freeze");

    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.title"));
  });
});
