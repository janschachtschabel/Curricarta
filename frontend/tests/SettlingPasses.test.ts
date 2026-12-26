import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { messages, t } from "@/i18n/de";
import SettlingGroup from "@/components/SettlingGroup.vue";
import { router } from "@/router";

import { documentOf } from "./documentFixtures";
import { deferred } from "./registerEntries";
import { elsewhereOf, gapsOf, rowOf } from "./settlingFixtures";
import { beginSettling, checkAxe, choose, endSettling, fakeTimers, openSettling, press, rowBox, said, server, settle } from "./settlingPage";

const frozenIds = () => vi.mocked(api.freezeDocument).mock.calls.map(([id]) => id);

beforeEach(() => beginSettling([gapsOf("g1"), rowOf("o1", { state: "check_owed" }), rowOf("v1", { state: "violations", violations: 2 }), rowOf("r1"), rowOf("r2"), rowOf("f1", { state: "frozen", withdrawn_at: "2026-12-01T10:00:00Z" })]));
afterEach(endSettling);

describe("a frozen row", () => {
  it("is asked about by itself, with its past and its rights, and then published alone", async () => {
    const wrapper = await openSettling();
    await press(wrapper, "publish");
    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain("Lehrplan f1");
    expect(dialog.text()).toContain("01.12.2026");
    expect(dialog.text()).toContain("amtliches Werk");
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "confirm");
    expect(vi.mocked(api.publishDocument).mock.calls).toEqual([["f1", "amtlich"]]);
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(wrapper.text()).not.toContain(messages.settling.groups.frozen);
  });
});

describe("a row whose work is of another country", () => {
  it("is named before anything is frozen, with what its IRI will say", async () => {
    server.rows = [rowOf("r1"), elsewhereOf("r2"), elsewhereOf("r3")];
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1", "Lehrplan r2");
    await press(wrapper, "start-freeze");
    const dialog = wrapper.get("[role=dialog]");
    const asked = document.getElementById("settling-asked")!;
    expect(dialog.element.contains(asked)).toBe(true);
    expect(asked.textContent).toContain("Lehrplan r2");
    expect(asked.querySelectorAll("[data-test=elsewhere] li")).toHaveLength(1);
    expect(asked.querySelector("[data-test=elsewhere]")!.textContent).toContain("Der Lehrplan nennt Bayern, sein Werk Nordrhein-Westfalen.");
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "confirm");
    expect(frozenIds()).toEqual(["r1", "r2"]);
  });

  it("is not spoken of where none is", async () => {
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1");
    await press(wrapper, "start-freeze");
    expect(wrapper.find("[role=dialog] [data-test=elsewhere]").exists()).toBe(false);
  });
});

describe("a pass under way", () => {
  async function running() {
    const answer = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(answer.promise);
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1", "Lehrplan r2");
    await press(wrapper, "start-freeze");
    await press(wrapper, "confirm");
    return { wrapper, answer };
  }

  it("shows how far it is, locks the list, and ends after the row when told to", async () => {
    const { wrapper, answer } = await running();
    expect(wrapper.get("progress").attributes("max")).toBe("2");
    expect(said(wrapper)).toContain(t("settling.pass.freeze", { done: 0, total: 2 }));
    expect(wrapper.text()).toContain(t("settling.row.working"));
    expect(rowBox(wrapper, "Lehrplan o1").attributes("aria-disabled")).toBe("true");
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "stop");
    answer.resolve(documentOf());
    await settle();
    expect(frozenIds()).toEqual(["r1"]);
    expect(wrapper.get("[data-test=results]").text()).toContain(t("settling.results.left", { count: 1 }));
    expect(wrapper.get("[data-test=results]").text()).toContain(t("settling.results.stayed"));
  });

  it("keeps the address of the list shown when the way back is taken", async () => {
    const { answer } = await running();
    await router.push("/freigabe?land=DE-BY");
    await settle();
    expect(router.currentRoute.value.query).toEqual({});
    answer.resolve(documentOf());
    await settle();
  });

  it("is asked about before the page is left: staying goes on, leaving begins nothing more", async () => {
    const { wrapper, answer } = await running();
    void router.push("/dokumente");
    await settle();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.leave.running", { done: 0, total: 2 }));
    answer.resolve(documentOf());
    await settle();
    expect(frozenIds()).toEqual(["r1"]);
    await press(wrapper, "cancel");
    await settle();
    expect(frozenIds()).toEqual(["r1", "r2"]);
    expect(router.currentRoute.value.name).toBe("settling");
  });

  it("is left on yes, the row under way ended and no other begun", async () => {
    const { wrapper, answer } = await running();
    vi.spyOn(api, "pageDocuments").mockResolvedValue({ entries: [], total: 0, limit: 50, offset: 0 });
    const left = router.push("/dokumente");
    await settle();
    await press(wrapper, "confirm");
    await left;
    answer.resolve(documentOf());
    await settle();
    expect(router.currentRoute.value.name).toBe("documents");
    expect(frozenIds()).toEqual(["r1"]);
  });
});

describe("words not sent yet", () => {
  async function typed() {
    const wrapper = await openSettling();
    await wrapper.findAll("button").find((one) => one.text() === t("settling.row.edit"))!.trigger("click");
    await wrapper.get("[data-test=row-form] input[type=text]").setValue("Physik neu");
    return wrapper;
  }

  it("are asked about under a filter that hides their row", async () => {
    const wrapper = await typed();
    await wrapper.get("[data-test=filter-region]").setValue("DE-BY");
    await settle();
    expect(wrapper.text()).not.toContain("Lehrplan g1");
    void router.push("/dokumente");
    await settle();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.leave.drafts", { count: 1 }));
    await press(wrapper, "cancel");
  });

  it("are no question once their row lacks nothing or is gone, whatever is shown then", async () => {
    for (const now of [[rowOf("g1")], []]) {
      server.rows = [gapsOf("g1"), rowOf("r9")];
      const wrapper = await typed();
      server.rows = [...now, rowOf("r9")];
      // read by itself, as a pass or a saved fact does it
      wrapper.getComponent(SettlingGroup).vm.$emit("refresh", gapsOf("g1"), "");
      await settle();
      await wrapper.get("[data-test=filter-region]").setValue("DE-BY");
      await settle();
      await router.push("/dokumente");
      expect(router.currentRoute.value.name).toBe("documents");
    }
  });

  it("are asked about before the page is left", async () => {
    const wrapper = await openSettling();
    await wrapper.findAll("button").find((one) => one.text() === t("settling.row.edit"))!.trigger("click");
    await wrapper.get("[data-test=row-form] input[type=text]").setValue("Physik neu");
    void router.push("/dokumente");
    await settle();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.leave.drafts", { count: 1 }));
    await press(wrapper, "cancel");
    expect(router.currentRoute.value.name).toBe("settling");
    await wrapper.findAll("button").find((one) => one.text() === t("settling.form.reset"))?.trigger("click");
  });
});
