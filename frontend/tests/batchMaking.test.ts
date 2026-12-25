import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type BatchPage, type SourceEntry } from "@/api";
import { useBatchChoice } from "@/batchChoice";
import { t } from "@/i18n/de";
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

describe("a batch whose answer was lost", () => {
  it("is looked for in the list before anything is said, and opened where it stands there", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    vi.mocked(api.listBatches).mockResolvedValueOnce(listed("old")).mockResolvedValue(listed("new", "old"));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "new" } });
  });

  // the browser repeats the request: the first took the last place there was
  it("is looked for as well where the repeat finds too many open", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(new ApiError("server", 409, "too_many_batches"));
    vi.mocked(api.listBatches).mockResolvedValueOnce(listed("old")).mockResolvedValue(listed("new", "old"));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "new" } });
  });

  it("not in the list is said not to be made; tried again, one come late is opened and no second made", async () => {
    const make = vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toContain(t("batches.start.failed"));
    vi.mocked(api.listBatches).mockResolvedValue(listed("late", "old"));

    await submit(wrapper);

    expect(make).toHaveBeenCalledTimes(1);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "late" } });
  });

  it("come late is named and no more, where the title or the sources are others by now", async () => {
    const make = vi.spyOn(api, "makeBatch").mockRejectedValueOnce(network()).mockResolvedValue(batchOf({ id: "second" }));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    vi.mocked(api.listBatches).mockResolvedValue(listed("late", "old"));
    await wrapper.get("#batch-title").setValue("Etwas anderes");

    await submit(wrapper);

    expect(make).toHaveBeenCalledTimes(1);
    expect(push).not.toHaveBeenCalled();
    expect(failure(wrapper)).toContain(t("batches.start.late"));
    const link = wrapper.get("[data-test=batch-late]");
    expect([link.attributes("href"), link.text()]).toEqual(["/stapel/late", "Physik der Länder"]);
    expect(describeViolations(await violations(document.body.innerHTML))).toBe("");
    // a press meant for the first try makes no second batch
    await submit(wrapper);
    expect(make).toHaveBeenCalledTimes(1);
    clock += 1000;
    await submit(wrapper);
    expect(make).toHaveBeenCalledTimes(2);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "second" } });
  });

  it("with the same number of other sources is not opened for them", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    vi.mocked(api.listBatches).mockResolvedValue(listed("late", "old"));
    useBatchChoice().drop(["a"]);
    useBatchChoice().choose([whole("c", "Bio")], true);
    await flushPromises();
    await submit(wrapper);
    expect(push).not.toHaveBeenCalled();
    expect(wrapper.find("[data-test=batch-late]").exists()).toBe(true);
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

  it("is not known to be made where the list cannot be read", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    vi.mocked(api.listBatches).mockResolvedValueOnce(listed("old")).mockRejectedValue(network());
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toBe(t("batches.start.unknown"));
    expect(wrapper.get("[data-test=batch-failure-list]").attributes("href")).toBe("/stapel");
  });

  it("is not sent where the list cannot be read before", async () => {
    const make = vi.spyOn(api, "makeBatch");
    vi.mocked(api.listBatches).mockRejectedValue(network());
    const wrapper = await filled();
    await submit(wrapper);
    expect(make).not.toHaveBeenCalled();
    expect(failure(wrapper)).toContain(t("batches.start.failed"));
  });

  it("of another's or of the same time ago is not taken for it", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(network());
    const others = listed("old");
    others.batches.unshift(batchOf({ id: "x", mine: false, counts: countsOf({ waiting: 2 }) }), batchOf({ id: "y", counts: countsOf({ waiting: 9 }) }));
    vi.mocked(api.listBatches).mockResolvedValueOnce(listed("old")).mockResolvedValue(others);
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    expect(push).not.toHaveBeenCalled();
  });
});
