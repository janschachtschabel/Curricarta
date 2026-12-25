import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type Batch, type BatchDetail, type BatchPage } from "@/api";
import { messages, t } from "@/i18n/de";
import { router } from "@/router";
import { setSession } from "@/session";
import BatchesView from "@/views/BatchesView.vue";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf, runningOf } from "./batchFixtures";

const listed = (batches: Batch[], total = batches.length, offset = 0): BatchPage => ({ batches, total, limit: 50, offset });
let shown: VueWrapper | null = null;

async function open(): Promise<VueWrapper> {
  shown = mount(BatchesView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

beforeEach(() => {
  vi.restoreAllMocks();
  setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
});
afterEach(() => {
  shown?.unmount();
  shown = null;
});

describe("the batches", () => {
  it("stand in a list, each with its state and how far it is", async () => {
    vi.spyOn(api, "listBatches").mockResolvedValue(
      listed([runningOf({ id: "b2", counts: countsOf({ prepared: 38, done: 7, failed: 2, skipped: 1 }) }), batchOf({ id: "b1", title: "Chemie", state: "preparing", counts: countsOf({ prepared: 1, waiting: 3 }), mine: false })]),
    );
    const wrapper = await open();
    const rows = wrapper.findAll("[data-test=batches] > li");

    expect(rows[0].get("a").attributes("href")).toBe("/stapel/b2");
    expect(rows[0].get("a").text()).toBe("Physik der Länder");
    expect(rows[0].text()).toContain(messages.batches.states.running);
    expect(rows[0].text()).toContain("7 von 48 Quellen ausgelesen; 2 gescheitert, 1 übersprungen");
    expect(rows[0].text()).toMatch(/angelegt am 20\.12\.2026, \d\d:\d\d/);
    expect(rows[0].text()).not.toContain(t("batches.anothers"));
    expect(rows[1].text()).toContain("1 von 4 Quellen vorbereitet");
    // an admin's list has every account's
    expect(rows[1].text()).toContain(t("batches.anothers"));
    expect(describeViolations(await violations(wrapper.html()))).toBe("");
  });

  it("are not said to wait for a release that is not possible yet", async () => {
    // the list's batches have no proposal of their own
    const asListed = (batch: BatchDetail): Batch => {
      const { id, title, account_id, mine, state, held_code, created_at, counts, spending } = batch;
      return { id, title, account_id, mine, state, held_code, created_at, counts, spending };
    };
    vi.spyOn(api, "listBatches").mockResolvedValue(listed([batchOf({ counts: countsOf({ prepared: 3, waiting: 1 }) }), batchOf()].map(asListed)));
    const badges = (await open()).findAll(".status-badge").map((badge) => badge.text());
    expect(badges).toEqual([messages.batches.notReadyYet, messages.batches.states.ready]);
  });

  it("say how to make the first", async () => {
    vi.spyOn(api, "listBatches").mockResolvedValue(listed([]));
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("batches.emptyTitle"));
    expect(wrapper.get("[data-test=to-register]").attributes("href")).toBe("/quellen");
    expect(describeViolations(await violations(wrapper.html()))).toBe("");
  });

  it("not loaded say so, and load on request", async () => {
    vi.spyOn(api, "listBatches").mockRejectedValueOnce(new ApiError("network", 0)).mockResolvedValue(listed([batchOf()]));
    const wrapper = await open();
    expect(wrapper.get("[role=alert]").text()).toContain(t("batches.loadFailed"));
    expect(describeViolations(await violations(wrapper.html()))).toBe("");
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-test=batches] > li")).toHaveLength(1);
  });

  it("come a page at a time, the keyboard at the first new one", async () => {
    const first = Array.from({ length: 50 }, (_, index) => batchOf({ id: `b${index}` }));
    const list = vi
      .spyOn(api, "listBatches")
      .mockResolvedValueOnce(listed(first, 51))
      .mockResolvedValue(listed([batchOf({ id: "z" })], 51, 50));
    const wrapper = await open();
    const more = wrapper.get<HTMLButtonElement>("[data-test=more]");
    more.element.focus();
    await more.trigger("click");
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith({ offset: 50 });
    const rows = wrapper.findAll("[data-test=batches] > li");
    expect(rows).toHaveLength(51);
    expect(document.activeElement).toBe(rows[50].element);
    expect(wrapper.get("[data-test=batches-count]").text()).toBe("51 von 51 Stapeln");
  });
});
