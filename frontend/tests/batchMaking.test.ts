import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type BatchPage, type SourceEntry } from "@/api";
import { useBatchChoice } from "@/batchChoice";
import { t } from "@/i18n/de";
import { requestKey } from "@/requestKey";
import { router } from "@/router";
import { setSession } from "@/session";
import SourcesView from "@/views/SourcesView.vue";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf } from "./batchFixtures";
import { deferred, entry, page } from "./registerEntries";

const SCHOOL = "https://example.org/sectors/school";
const whole = (id: string, title: string) => entry(id, title, { sector: SCHOOL, country: "DE-NW" });
const listed = (...ids: string[]): BatchPage => ({
  batches: ids.map((id) => batchOf({ id, counts: countsOf({ waiting: 2 }) })),
  total: ids.length,
  limit: 50,
  offset: 0,
});
const network = () => new ApiError("network", 0);
let shown: VueWrapper | null = null;
let clock = 0;

async function open(...entries: SourceEntry[]): Promise<VueWrapper> {
  if (entries.length) vi.spyOn(api, "listSources").mockResolvedValue(page(entries));
  shown = mount(SourcesView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}
const makeButton = (wrapper: VueWrapper) => wrapper.get("[data-test=batch-open]");
const failure = (wrapper: VueWrapper) => wrapper.get("[data-test=batch-failure]").text();

async function openForm(wrapper: VueWrapper): Promise<void> {
  await makeButton(wrapper).trigger("click");
  await flushPromises();
  clock += 1000;
}
async function submit(wrapper: VueWrapper): Promise<void> {
  wrapper.get<HTMLButtonElement>("[data-test=batch-make]").element.focus();
  await wrapper.get("[data-test=batch-form]").trigger("submit");
  await flushPromises();
}
/** Two sources picked, the form open and titled. */
async function filled(): Promise<VueWrapper> {
  const wrapper = await open(whole("a", "Physik"), whole("b", "Chemie"));
  await wrapper.get("[data-test=choose-all]").setValue(true);
  await openForm(wrapper);
  await wrapper.get("#batch-title").setValue("Naturwissenschaften");
  return wrapper;
}

beforeEach(() => {
  vi.restoreAllMocks();
  clock = 10_000;
  vi.spyOn(performance, "now").mockImplementation(() => clock);
  vi.spyOn(api, "getInfo").mockRejectedValue(network());
  vi.spyOn(api, "listBatches").mockResolvedValue(listed("old"));
  setSession({ id: "0190-r", name: "Redaktion", roles: ["redaktion"] });
  useBatchChoice().clear();
});
afterEach(() => {
  shown?.unmount();
  shown = null;
});

describe("the key of a batch", () => {
  const keys = () => vi.mocked(api.makeBatch).mock.calls.map(([ask]) => ask.request_key);

  it("is a UUID drawn where crypto.randomUUID is not: on plain http", () => {
    vi.spyOn(crypto, "randomUUID").mockImplementation(() => {
      throw new Error("absent");
    });
    const drawn = Array.from({ length: 50 }, requestKey);
    for (const key of drawn) expect(key).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(new Set(drawn).size).toBe(50);
  });

  it("stays over a lost answer: the second press opens the batch made by the first", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValueOnce(network()).mockResolvedValue(batchOf({ id: "b7" }));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toBe(t("batches.start.unknown"));
    expect(wrapper.get("[data-test=batch-failure-list]").attributes("href")).toBe("/stapel");
    expect(describeViolations(await violations(document.body.innerHTML))).toBe("");
    await submit(wrapper);
    expect(keys()[0]).toBe(keys()[1]);
    expect(keys()[0]).toHaveLength(36);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "b7" } });
    expect(api.listBatches).not.toHaveBeenCalled();
  });

  it("is another for another title, choice, sector or Land; for what was sent before it is that one", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    const wrapper = await open(entry("a", "Physik"), entry("b", "Chemie"));
    await wrapper.get("[data-test=choose-all]").setValue(true);
    await openForm(wrapper);
    await wrapper.get("#batch-title").setValue("Eins");
    await wrapper.get("#batch-sector").setValue("school");
    await submit(wrapper);
    await wrapper.get("#batch-title").setValue("Zwei");
    await submit(wrapper);
    await wrapper.get("#batch-sector").setValue("vocational");
    await submit(wrapper);
    await wrapper.get("[data-test=batch-regions] input[value=DE-SN]").setValue(true);
    await submit(wrapper);
    useBatchChoice().drop(["a"]);
    await flushPromises();
    await submit(wrapper);
    expect(new Set(keys()).size).toBe(5);
    // back to what may have been made: no second one of it
    useBatchChoice().drop(["b"]);
    useBatchChoice().choose([entry("a", "Physik"), entry("b", "Chemie")], true);
    await flushPromises();
    await wrapper.get("#batch-title").setValue("Eins");
    await wrapper.get("#batch-sector").setValue("school");
    await wrapper.get("[data-test=batch-regions] input[value=DE-SN]").setValue(false);
    await submit(wrapper);
    expect(keys()[5]).toBe(keys()[0]);
  });

  it("is another once the batch is made: the same again is a second one", async () => {
    vi.spyOn(api, "makeBatch").mockResolvedValue(batchOf());
    vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    await wrapper.get("[data-test=choose-all]").setValue(true);
    await openForm(wrapper);
    await submit(wrapper);
    expect(new Set(keys()).size).toBe(2);
  });

  it("that gives back a batch cancelled meanwhile is not used for another", async () => {
    const make = vi
      .spyOn(api, "makeBatch")
      .mockRejectedValueOnce(network())
      .mockResolvedValueOnce(batchOf({ id: "old", state: "cancelled" }))
      .mockResolvedValue(batchOf({ id: "new" }));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    await submit(wrapper);
    expect(make).toHaveBeenCalledTimes(3);
    expect(keys()[1]).toBe(keys()[0]);
    expect(keys()[2]).not.toBe(keys()[0]);
    expect(push.mock.calls).toEqual([[{ name: "batch", params: { id: "new" } }]]);
  });

  it("asks once for a batch that is cancelled as soon as it is made", async () => {
    const make = vi.spyOn(api, "makeBatch").mockResolvedValue(batchOf({ state: "cancelled" }));
    vi.spyOn(router, "push").mockResolvedValue(undefined);
    await submit(await filled());
    expect(make).toHaveBeenCalledTimes(1);
  });

  it("taken by other contents says to look first, and is drawn anew", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(new ApiError("server", 409, "key_taken"));
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toContain(t("refusals.key_taken"));
    expect(wrapper.find("[data-test=batch-failure-list]").exists()).toBe(true);
    await submit(wrapper);
    expect(new Set(keys()).size).toBe(2);
  });
});

describe("a batch too many", () => {
  it("leads to those open, one of which may wait for the reader", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(new ApiError("server", 409, "too_many_batches"));
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toContain("gib bei einem wartenden die Kosten frei");
    expect(wrapper.get("[data-test=batch-failure-list]").attributes("href")).toBe("/stapel");
  });
});

describe("a batch whose making takes long", () => {
  it("asks nobody to choose sources while its page opens", async () => {
    vi.spyOn(api, "makeBatch").mockResolvedValue(batchOf());
    const opening = deferred<undefined>();
    vi.spyOn(router, "push").mockReturnValue(opening.promise);
    const wrapper = await filled();
    await submit(wrapper);
    expect(wrapper.get("[data-test=chosen]").text()).toBe("2 Quellen ausgewählt");
    opening.resolve(undefined);
    await flushPromises();
    expect(useBatchChoice().chosen.value.size).toBe(0);
  });

  it("does not pull back who left the page meanwhile; its sources are chosen no longer", async () => {
    const answer = deferred<api.BatchDetail>();
    vi.spyOn(api, "makeBatch").mockReturnValue(answer.promise);
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    wrapper.unmount();
    useBatchChoice().choose([whole("c", "Bio")], true);
    answer.resolve(batchOf());
    await flushPromises();
    expect(push).not.toHaveBeenCalled();
    expect([...useBatchChoice().chosen.value.keys()]).toEqual(["c"]);
  });
});
