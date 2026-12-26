// Whether a document's check still holds is said before the question that cannot be taken back (DocumentFreeze.vue,
// checkOwed.ts): the editors' list tells it.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import type { CurriculumDocument, SettlingState } from "@/api";
import DocumentFreeze from "@/components/DocumentFreeze.vue";
import { refusalText } from "@/refusals";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { pageOf, rowOf } from "./settlingFixtures";

const WORK = { id: "w1", title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik", iri: null };
const DOCUMENT = documentOf({ work: WORK, issuer: "Ministerium", edition: "2019" });
const OWED = "Prüfung: steht aus";
const HOLDS = "Prüfung: kennt den letzten Stand";
let shown: VueWrapper | null = null;

const stands = (state: SettlingState) => vi.mocked(api.listSettling).mockResolvedValue(pageOf([rowOf("d1", { state })]));

async function section(document: CurriculumDocument = DOCUMENT): Promise<VueWrapper> {
  shown = mount(DocumentFreeze, { props: { document }, global: { plugins: [router] }, attachTo: globalThis.document.body });
  await flushPromises();
  return shown;
}
async function press(wrapper: VueWrapper): Promise<void> {
  await wrapper.get("[data-test=freeze]").trigger("click");
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "listSettling").mockResolvedValue(pageOf([]));
  setSession({ id: "a2", name: "Redaktion", roles: ["redaktion"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
});

describe("the check before a freeze", () => {
  it("is said to be owed with the ticks, and no question is asked", async () => {
    stands("check_owed");
    const wrapper = await section();
    expect(api.listSettling).toHaveBeenCalledExactlyOnceWith({ documents: ["d1"], proposals: false });
    expect(wrapper.text()).toContain(OWED);
    expect(await violations(wrapper.html())).toEqual([]);

    await press(wrapper);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("check_owed"));
    expect(wrapper.find("[data-test=freeze-tree]").exists()).toBe(true);
  });

  it.each(["ready", "violations"] as const)("is said to hold in the state %s, and the question is asked", async (state) => {
    stands(state);
    const wrapper = await section();
    expect(wrapper.text()).toContain(HOLDS);
    await press(wrapper);
    expect(wrapper.find("[role=dialog]").exists()).toBe(true);
  });

  it("is owed where there was none, without asking the list", async () => {
    const wrapper = await section({ ...DOCUMENT, checked_run: null });
    expect(wrapper.text()).toContain(OWED);
    expect(api.listSettling).not.toHaveBeenCalled();
  });

  it("is not spoken of where the list does not tell it: the server still refuses", async () => {
    vi.mocked(api.listSettling).mockRejectedValue(new Error("weg"));
    const wrapper = await section();
    expect(wrapper.findAll("[data-test=freeze-check]")).toHaveLength(5);
    await press(wrapper);
    expect(wrapper.find("[role=dialog]").exists()).toBe(true);
  });

  it("is read again with the document, and as it is pressed: checked meanwhile, the page reads it anew", async () => {
    stands("ready");
    const wrapper = await section();
    stands("check_owed");
    await wrapper.setProps({ document: { ...DOCUMENT, work: { ...WORK, id: "w2" } } });
    await flushPromises();
    expect(wrapper.text()).toContain(OWED);

    stands("ready");
    await press(wrapper);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("changed_since"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("is told as not known where the list cannot be read at the press, and not as another's change", async () => {
    stands("check_owed");
    const wrapper = await section();
    vi.mocked(api.listSettling).mockRejectedValue(new Error("weg"));
    await press(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain("Ob die Prüfung noch gilt, war gerade nicht zu erfahren.");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.emitted("changed")).toBeUndefined();
  });

  it("is asked for by nobody but an editor, and of no frozen document", async () => {
    await section({ ...DOCUMENT, frozen_at: "2026-10-31T10:00:00Z" });
    shown?.unmount();
    setSession({ id: "a1", name: "Lehrkraft", roles: ["nutzer"] });
    await section();
    expect(api.listSettling).not.toHaveBeenCalled();
  });
});
