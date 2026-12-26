import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SettlingRow as Row } from "@/api";
import SettlingRow from "@/components/SettlingRow.vue";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { draftOf } from "@/settlingDraft";

import { violations } from "./axe";
import { facetsOf, pageOf, rowOf } from "./settlingFixtures";

let shown: VueWrapper | null = null;
const boundOf = (of: Row) => ({ row: of, draft: draftOf(of), chosen: false, mayChoose: true, iriBase: true, moved: null, turn: null, locked: false });
function row(of: Row, props: Record<string, unknown> = {}): VueWrapper {
  shown = mount(
    {
      // what is written goes back into the row, as the page does it
      components: { SettlingRow },
      props: ["bound"],
      data: () => ({ typed: {} }),
      template: "<ul><SettlingRow v-bind='bound' :draft='{ ...bound.draft, ...typed }' @draft='typed = { ...typed, ...$event }' @reset='typed = {}' /></ul>",
    },
    {
      props: { bound: { ...boundOf(of), ...props } },
      global: { plugins: [router] },
      attachTo: document.body,
    },
  );
  return shown;
}
const own = (wrapper: VueWrapper) => wrapper.getComponent(SettlingRow);
const button = (wrapper: VueWrapper, words: string) => {
  const found = wrapper.findAll("button").find((one) => one.text() === words);
  if (!found) throw new Error(`no button ${words}`);
  return found;
};
const labelled = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll("label").find((one) => [label, t("forms.required", { label })].includes(one.text()));
  if (!found) throw new Error(`no field ${label}`);
  const id = found.attributes("for");
  return id ? wrapper.get<HTMLInputElement>(`[id="${id}"]`) : found.get<HTMLInputElement>("input");
};

beforeEach(() => vi.restoreAllMocks());
afterEach(() => {
  shown?.unmount();
  shown = null;
});

describe("a curriculum's subject and grades", () => {
  async function open(facet = facetsOf()): Promise<VueWrapper> {
    const wrapper = row(rowOf("a", { facets: [facet] }));
    await button(wrapper, t("settling.row.facetsEdit")).trigger("click");
    await flushPromises();
    return wrapper;
  }
  const save = async (wrapper: VueWrapper) => {
    await wrapper.get("form").trigger("submit");
    await flushPromises();
  };

  it("sends what was changed alone, with the revision shown, and has the row read again", async () => {
    vi.spyOn(api, "setFacets").mockResolvedValue(facetsOf({ revision: 2 }));
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.subject")).setValue("chemie");
    await save(wrapper);

    expect(api.setFacets).toHaveBeenCalledWith("a", "spec1", { revision: 1, subject: "chemie" });
    expect(own(wrapper).emitted("refresh")).toEqual([[t("settling.facets.saved")]]);
  });

  it("sends grades, school forms and stages, and says there are none", async () => {
    vi.spyOn(api, "setFacets").mockResolvedValue(facetsOf());
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.from")).setValue("7");
    await labelled(wrapper, "Gesamtschule").setValue(true);
    await labelled(wrapper, "Gymnasium").setValue(false);
    await labelled(wrapper, "Sekundarstufe I").setValue(false);
    await save(wrapper);
    expect(api.setFacets).toHaveBeenLastCalledWith("a", "spec1", { revision: 1, grades: { grade_from: 7, grade_to: 10 }, school_forms: ["gesamtschule"], stages: [] });

    await labelled(wrapper, t("settling.facets.from")).setValue("");
    await labelled(wrapper, t("settling.facets.to")).setValue("");
    await save(wrapper);
    expect(vi.mocked(api.setFacets).mock.lastCall?.[2]).toMatchObject({ grades: "none" });
  });

  it("sends nothing for a span that is none, nor where nothing was changed", async () => {
    vi.spyOn(api, "setFacets").mockResolvedValue(facetsOf());
    const wrapper = await open();
    await save(wrapper);
    expect(wrapper.text()).toContain(t("settling.facets.nothing"));
    await labelled(wrapper, t("settling.facets.from")).setValue("12");
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(t("settling.facets.wrongSpan"));
    expect(api.setFacets).not.toHaveBeenCalled();
  });

  it("gives what was set by hand back to the rules", async () => {
    vi.spyOn(api, "setFacets").mockResolvedValue(facetsOf());
    const wrapper = await open(facetsOf({ subject_basis: "human", forms_basis: "human" }));
    expect(wrapper.text()).toContain(t("settling.facets.byHand", { facts: "Fach, Schulform" }));
    await button(wrapper, t("settling.facets.back")).trigger("click");
    await flushPromises();
    expect(api.setFacets).toHaveBeenCalledWith("a", "spec1", { revision: 1, subject: null, school_forms: null });
  });

  it("says a refusal, has the row read again, and keeps what was typed", async () => {
    vi.spyOn(api, "setFacets").mockRejectedValue(new ApiError("server", 409, "stale_revision", "Stale.", { current: 2 }));
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.subject")).setValue("chemie");
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(t("refusals.stale_revision"));
    expect(labelled(wrapper, t("settling.facets.subject")).element.value).toBe("chemie");
    expect(own(wrapper).emitted("refresh")).toEqual([[""]]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("reads the row after a lost answer and says it saved where it was", async () => {
    vi.spyOn(api, "setFacets").mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "listSettling").mockResolvedValue(pageOf([rowOf("a", { facets: [facetsOf({ subject: "chemie", subject_basis: "human", revision: 2 })] })]));
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.subject")).setValue("chemie");
    await save(wrapper);
    expect(api.setFacets).toHaveBeenCalledTimes(1);
    expect(own(wrapper).emitted("refresh")).toEqual([[t("settling.facets.saved")]]);
  });

  it("keeps of what was typed only what the editor changed, where another set the rest meanwhile", async () => {
    vi.spyOn(api, "setFacets").mockRejectedValueOnce(new ApiError("server", 409, "stale_revision", "Stale.", { current: 2 }));
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.subject")).setValue("chemie");
    await save(wrapper);
    const now = facetsOf({ revision: 2, grades: { grade_from: 7, grade_to: 9 }, grades_basis: "human" });
    await wrapper.setProps({ bound: boundOf(rowOf("a", { facets: [now] })) });
    expect(labelled(wrapper, t("settling.facets.from")).element.value).toBe("7");

    vi.mocked(api.setFacets).mockResolvedValue(facetsOf());
    await save(wrapper);
    expect(api.setFacets).toHaveBeenLastCalledWith("a", "spec1", { revision: 2, subject: "chemie" });
  });

  it("says by hand that the subject is not known, rather than give it back to the rules", async () => {
    vi.spyOn(api, "setFacets").mockRejectedValue(new ApiError("network", 0));
    const none = facetsOf({ subject: null, subject_basis: "human", revision: 2 });
    vi.spyOn(api, "listSettling").mockResolvedValue(pageOf([rowOf("a", { facets: [none] })]));
    const wrapper = await open();
    await labelled(wrapper, t("settling.facets.subject")).setValue("");
    await save(wrapper);
    expect(api.setFacets).toHaveBeenCalledWith("a", "spec1", { revision: 1, subject: "none" });
    expect(own(wrapper).emitted("refresh")).toEqual([[t("settling.facets.saved")]]);
  });
});
