import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { type SettlingRow as Row } from "@/api";
import SettlingRow from "@/components/SettlingRow.vue";
import { messages, t } from "@/i18n/de";
import { router } from "@/router";
import { draftOf, type SettlingDraft } from "@/settlingDraft";
import { doubtTexts, missingText, movedText } from "@/settlingWords";

import { violations } from "./axe";
import { gapsOf, KNOWN_WORK, proposalOf, rowOf } from "./settlingFixtures";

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
const box = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("[data-test=choose]");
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

describe("a row of the editors' list", () => {
  it("names the curriculum, leads to it, and can be chosen by a box named for it", async () => {
    const wrapper = row(rowOf("a"));

    // in a new tab, signed in there: what was chosen and written goes with this page
    expect(wrapper.get("a").attributes()).toMatchObject({ target: "_blank", rel: "opener", href: expect.stringContaining("/dokumente/a") });
    expect(wrapper.get("a").text()).toContain(t("settling.newTab"));
    expect(box(wrapper).attributes("aria-label")).toContain("Lehrplan a");
    await box(wrapper).trigger("click");
    expect(own(wrapper).emitted("choose")).toEqual([[true]]);
    // the browser's own tick stands: one held back is put back after the page has drawn the row as chosen
    expect(box(wrapper).element.checked).toBe(true);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("shows what is sent with a freeze: work, issuer, edition, rights, and how much was looked at", () => {
    const text = row(rowOf("a", { rights_status: "unklar", statements: { looked_at: 3, all: 40 } })).text();
    for (const words of ["Werk a", "Ministerium für Beispiele", "2019", "ungeklärt", "3 von 40 Aussagen", "Physik, Klassen 5 bis 10, Gymnasium"]) expect(text).toContain(words);
  });

  it("keeps the box to be reached where it cannot be chosen, and says why", async () => {
    const of = gapsOf("a");
    const wrapper = row(of, { mayChoose: false });

    expect(box(wrapper).attributes("aria-disabled")).toBe("true");
    expect(box(wrapper).attributes("disabled")).toBeUndefined();
    const why = wrapper.get(`[id="${box(wrapper).attributes("aria-describedby")}"]`);
    expect(why.text()).toBe(t("settling.choose.open", { parts: "der Herausgeber" }));
    await box(wrapper).trigger("click");
    expect(own(wrapper).emitted("choose")).toBeUndefined();
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says that a ready row waits for the IRI base", () => {
    expect(row(rowOf("a"), { mayChoose: false, iriBase: false }).text()).toContain(t("settling.choose.noBase"));
  });

  it.each(["violations", "checking", "frozen"] as const)("has no box in the state %s", (state) => {
    expect(row(rowOf("a", { state })).find("[data-test=choose]").exists()).toBe(false);
  });

  it("tells the doubts, what is missing and what changed", () => {
    const of = gapsOf("a", { withdrawn_at: "2026-12-01T10:00:00Z", proposal: proposalOf({ unsure: ["variant"] }) });
    const text = row(of, { moved: ["checked"] }).text();
    for (const words of [...doubtTexts(of), missingText(of.missing), movedText(["checked"])]) expect(text).toContain(words);
  });

  it("shows what is going to be sent for a gap, as proposed until the editor wrote it", async () => {
    const of = gapsOf("a");
    const wrapper = row(of);
    expect(wrapper.text()).toContain("Physik Gymnasium 5-10");
    expect(wrapper.text()).toContain(t("settling.row.proposed", { value: "2019" }));
    expect(wrapper.text()).toContain(t("settling.row.openValue"));

    await wrapper.setProps({ bound: { ...boundOf(of), draft: { ...draftOf(of), edition: "2021", issuer: "MSB" }, written: { edition: "2021", issuer: "MSB" } } });
    expect(wrapper.text()).toContain("2021");
    expect(wrapper.text()).not.toContain(t("settling.row.proposed", { value: "2021" }));

    const known = gapsOf("a", { proposal: proposalOf({ work: KNOWN_WORK }) });
    await wrapper.setProps({ bound: { ...boundOf(known), written: { issuer: "MSB" } } });
    expect(wrapper.text()).toContain(t("settling.row.proposed", { value: "Physik (Nordrhein-Westfalen, physik-gymnasium-7-10)" }));
  });

  it("lets nothing be changed while a pass runs, and says when its turn is", async () => {
    const wrapper = row(gapsOf("a"), { chosen: true, locked: true, turn: "queued" });
    expect(wrapper.text()).toContain(t("settling.row.queued"));
    await box(wrapper).trigger("click");
    await button(wrapper, t("settling.row.edit")).trigger("click");
    expect(own(wrapper).emitted("choose")).toBeUndefined();
    expect(wrapper.find("form").exists()).toBe(false);
  });

  it("is published by its own button where it is frozen", async () => {
    const wrapper = row(rowOf("a", { state: "frozen" }));
    await button(wrapper, t("settling.publish.button")).trigger("click");
    expect(own(wrapper).emitted("publish")).toHaveLength(1);
    expect(button(wrapper, t("settling.publish.button")).attributes("aria-label")).toContain("Lehrplan a");
  });
});

describe("the form of a row's gaps", () => {
  const drafts = (wrapper: VueWrapper) => (own(wrapper).emitted("draft") ?? []).map(([draft]) => draft as SettlingDraft);
  async function open(of: Row): Promise<VueWrapper> {
    const wrapper = row(of);
    await button(wrapper, t("settling.row.edit")).trigger("click");
    await flushPromises();
    return wrapper;
  }

  it("asks for what is lacking alone, and hands on every word", async () => {
    const wrapper = await open(gapsOf("a", { missing: ["issuer"] }));
    expect(wrapper.text()).not.toContain(t("settling.form.work"));
    await labelled(wrapper, t("settling.row.issuer")).setValue("MSB");
    expect(drafts(wrapper).at(-1)).toMatchObject({ issuer: "MSB" });
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("offers the work proposed and those like it, another, and a new one", async () => {
    const like = { ...KNOWN_WORK, id: "w8", title: "Physik alt" };
    const wrapper = await open(gapsOf("a", { proposal: proposalOf({ work: KNOWN_WORK, similar_works: [like, KNOWN_WORK] }) }));
    const radios = wrapper.findAll<HTMLInputElement>("input[type=radio]");
    expect(radios).toHaveLength(4);
    expect(radios[0].element.checked).toBe(true);

    await radios[1].setValue();
    expect(drafts(wrapper).at(-1)?.work).toEqual({ kind: "known", work: like });
    await radios[2].setValue();
    expect(drafts(wrapper).at(-1)?.work).toEqual({ kind: "none" });
    expect(wrapper.find("[role=combobox]").exists()).toBe(true);
    await radios[3].setValue();
    expect(drafts(wrapper).at(-1)?.work).toEqual({ kind: "new", title: "Lehrplan a", region: "DE-NW", short_title: "" });
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("shows the work that would be sent once another is proposed while it is open", async () => {
    const wrapper = await open(gapsOf("a"));
    const ticked = () => wrapper.findAll<HTMLInputElement>("input[type=radio]").filter(({ element }) => element.checked).map(({ element }) => element.closest("label")?.textContent?.trim());
    expect(ticked()).toEqual([t("settling.form.fresh")]);
    await wrapper.setProps({ bound: boundOf(gapsOf("a", { proposal: proposalOf({ work: KNOWN_WORK }) })) });
    expect(ticked()).toEqual(["Physik (Nordrhein-Westfalen, physik-gymnasium-7-10)"]);
  });

  it("names the way back by what there is to go back to", async () => {
    const wrapper = await open(gapsOf("a"));
    expect(button(wrapper, t("settling.form.reset")).exists()).toBe(true);
    await wrapper.setProps({ bound: boundOf(gapsOf("a", { proposal: proposalOf({ work: null, edition: null, unsure: ["region"] }) })) });
    expect(wrapper.text()).not.toContain(t("settling.form.reset"));
    expect(button(wrapper, t("settling.form.discard")).exists()).toBe(true);
  });

  it("says what a new work lacks, not that there is none", () => {
    const wrapper = row(gapsOf("a", { missing: ["work"], proposal: proposalOf({ work: { id: null, title: "Lernen", region: null, short_title: "lernen" } }) }), { mayChoose: false });
    expect(wrapper.text()).toContain(t("settling.choose.open", { parts: "das Land des Werks" }));
  });

  it("tells its place, and its revision where it is a draft copy", () => {
    expect(row(rowOf("a"), { place: 7 }).text()).toContain("Nr. 7");
    expect(row(rowOf("a")).text()).not.toContain(t("settling.row.revision"));
    expect(row(rowOf("a", { revision: 2 })).text()).toContain(`${t("settling.row.revision")}2`);
  });

  it("asks no more why no work is proposed once one is written for it", () => {
    const of = gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["region"] }) });
    const work = { kind: "known" as const, work: KNOWN_WORK };
    expect(row(of).text()).toContain(messages.settling.unsure.region);
    expect(row(of, { draft: { ...draftOf(of), work }, written: { work } }).text()).not.toContain(messages.settling.unsure.region);
  });

  it("offers the work the server named as there, chosen by the editor alone", async () => {
    const wrapper = row(gapsOf("a"), { offered: KNOWN_WORK });
    await button(wrapper, t("settling.row.edit")).trigger("click");
    const first = wrapper.findAll<HTMLInputElement>("input[type=radio]")[0];
    expect(first.element.checked).toBe(false);
    await first.setValue();
    expect(drafts(wrapper).at(-1)?.work).toEqual({ kind: "known", work: KNOWN_WORK });
  });

  it("takes a work found by its title", async () => {
    vi.useFakeTimers();
    const found = { id: "w5", title: "Physik Oberstufe", region: "DE-NW", short_title: "physik-oberstufe", iri: null };
    vi.spyOn(api, "findWorks").mockResolvedValue({ works: [found], truncated: false });
    const wrapper = await open(gapsOf("a", { proposal: proposalOf({ work: null }) }));
    await wrapper.findAll("input[type=radio]")[0].setValue();
    await wrapper.get("[role=combobox]").setValue("Physik");
    await vi.advanceTimersByTimeAsync(300);
    await wrapper.get("[role=combobox]").trigger("keydown", { key: "ArrowDown" });
    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Enter" });
    await flushPromises();
    vi.useRealTimers();
    expect(drafts(wrapper).at(-1)?.work).toMatchObject({ kind: "known", work: { id: "w5" } });
  });

  it("says at its field what cannot be sent, once it was left", async () => {
    const wrapper = await open(gapsOf("a"));
    const short = labelled(wrapper, t("documents.page.edition.workShortTitle"));
    expect(short.attributes("aria-invalid")).toBeUndefined();
    await wrapper.setProps({ bound: { ...boundOf(gapsOf("a")), draft: { ...draftOf(gapsOf("a")), work: { kind: "new", title: "Physik", region: "DE-NW", short_title: "Physik 5" } } } });
    await short.trigger("blur");
    expect(short.attributes("aria-invalid")).toBe("true");
    expect(wrapper.text()).toContain(t("documents.page.edition.workShortTitleBad"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("begins a new work from the name the server began, and says at once that it needs more", async () => {
    const begun = { title: "Religion Gymnasium 5-10", short_title: "religion-gymnasium-5-10" };
    const of = gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["variant"], unfinished_work: begun }) });
    const wrapper = await open(of);
    await wrapper.findAll("input[type=radio]").at(-1)!.setValue();
    const work = { kind: "new" as const, region: "DE-NW", ...begun };
    expect(drafts(wrapper).at(-1)?.work).toEqual(work);

    await wrapper.setProps({ bound: { ...boundOf(of), draft: { ...draftOf(of), work } } });
    for (const label of [t("documents.page.edition.workTitle"), t("documents.page.edition.workShortTitle")]) {
      const field = labelled(wrapper, label);
      expect(field.attributes("aria-invalid")).toBe("true");
      expect(wrapper.get(`[id="${field.attributes("id")}-error"]`).text()).toBe(t("settling.form.unfinished"));
    }
    expect(await violations(wrapper.html())).toEqual([]);

    // the editor may say that the name is complete as it stands
    await labelled(wrapper, t("settling.form.complete")).setValue(true);
    expect(drafts(wrapper).at(-1)?.work).toEqual({ ...work, complete: true });
    await wrapper.setProps({ bound: { ...boundOf(of), draft: { ...draftOf(of), work: { ...work, complete: true } } } });
    expect(wrapper.text()).not.toContain(t("settling.form.unfinished"));
    expect(labelled(wrapper, t("settling.form.complete")).element).toMatchObject({ checked: true });
  });

  it("gives the keyboard to the form, and back to its button", async () => {
    const wrapper = await open(gapsOf("a"));
    expect(wrapper.text()).not.toContain(t("settling.form.complete")); // asked of a begun name alone
    expect(wrapper.get("[data-test=row-form]").element.contains(document.activeElement)).toBe(true);
    await button(wrapper, t("settling.form.close")).trigger("click");
    await flushPromises();
    expect(document.activeElement?.textContent?.trim()).toBe(t("settling.row.edit"));
  });

  it("goes back to the proposal", async () => {
    const wrapper = await open(gapsOf("a"));
    await button(wrapper, t("settling.form.reset")).trigger("click");
    expect(own(wrapper).emitted("reset")).toHaveLength(1);
  });
});
