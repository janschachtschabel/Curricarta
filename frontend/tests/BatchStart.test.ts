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
const boxes = (wrapper: VueWrapper) => wrapper.findAll<HTMLInputElement>("tbody input[type=checkbox]");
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

describe("the choice of sources for a batch", () => {
  it("is the editors' alone", async () => {
    setSession({ id: "0190-n", name: "Lehrkraft", roles: ["nutzer"] });
    const wrapper = await open(whole("a", "Physik"));
    expect(wrapper.findAll("tbody input[type=checkbox]")).toHaveLength(0);
    expect(wrapper.find("[data-test=batch-start]").exists()).toBe(false);
  });

  it("names each box by its source, and counts what is chosen", async () => {
    const wrapper = await open(whole("a", "Physik"), whole("b", "Chemie"));
    expect(boxes(wrapper).map((box) => box.attributes("aria-label"))).toEqual(["Physik auswählen", "Chemie auswählen"]);
    expect(wrapper.find("[data-test=batch-open]").exists()).toBe(false);

    await boxes(wrapper)[1].setValue(true);

    expect(makeButton(wrapper).text()).toBe("Stapel anlegen (1)");
    expect(wrapper.get("[data-test=chosen]").text()).toBe("1 Quelle ausgewählt");
    // some of the page, not all
    expect(wrapper.get<HTMLInputElement>("[data-test=choose-all]").element.indeterminate).toBe(true);
    await boxes(wrapper)[1].setValue(false);
    expect(wrapper.find("[data-test=batch-open]").exists()).toBe(false);
  });

  it("makes a batch of the sources picked over two pages", async () => {
    const first = Array.from({ length: 50 }, (_, index) => whole(`a${index}`, `Plan ${index}`));
    vi.spyOn(api, "listSources").mockResolvedValueOnce(page(first, 51)).mockResolvedValueOnce(page([whole("z", "Letzter")], 51, 50)).mockResolvedValue(page([]));
    const make = vi.spyOn(api, "makeBatch").mockResolvedValue(batchOf({ id: "b7" }));
    const push = vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await open();
    await boxes(wrapper)[0].setValue(true);
    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();
    await boxes(wrapper)[50].setValue(true);
    // another filter's list has neither; both stay chosen
    await wrapper.get("#register-country").setValue("DE-BY");
    await flushPromises();
    expect(makeButton(wrapper).text()).toBe("Stapel anlegen (2)");

    await openForm(wrapper);
    expect(document.activeElement?.id).toBe("batch-title");
    await wrapper.get("#batch-title").setValue("  Zwei Pläne ");
    // each has its own sector and Land
    expect(wrapper.find("#batch-sector").exists()).toBe(false);
    expect(wrapper.find("[data-test=batch-regions]").exists()).toBe(false);
    await submit(wrapper);

    expect(make.mock.calls).toEqual([[{ title: "Zwei Pläne", source_ids: ["a0", "z"], sector: undefined, regions: [] }]]);
    expect(push).toHaveBeenCalledWith({ name: "batch", params: { id: "b7" } });
    expect(wrapper.find("[data-test=batch-open]").exists()).toBe(false);
  });

  it("takes and leaves all of the page at once, and those of no other", async () => {
    const wrapper = await open(whole("a", "Physik"), whole("b", "Chemie"));
    useBatchChoice().choose([whole("elsewhere", "Woanders")], true);
    await wrapper.get("[data-test=choose-all]").setValue(true);
    expect(makeButton(wrapper).text()).toBe("Stapel anlegen (3)");
    await wrapper.get("[data-test=choose-all]").setValue(false);
    expect(makeButton(wrapper).text()).toBe("Stapel anlegen (1)");
  });

  it("holds while an entry is looked at, and is another account's no longer", async () => {
    const wrapper = await open(whole("a", "Physik"));
    await boxes(wrapper)[0].setValue(true);
    wrapper.unmount();
    expect(makeButton(await open(whole("a", "Physik"))).text()).toBe("Stapel anlegen (1)");
    shown?.unmount();
    setSession({ id: "0190-x", name: "Andere", roles: ["redaktion"] });
    expect((await open(whole("a", "Physik"))).find("[data-test=batch-open]").exists()).toBe(false);
  });

  it("can be given up, the keyboard staying in the page", async () => {
    const wrapper = await open(whole("a", "Physik"));
    await boxes(wrapper)[0].setValue(true);
    wrapper.get<HTMLButtonElement>("[data-test=choice-clear]").element.focus();
    await wrapper.get("[data-test=choice-clear]").trigger("click");
    await flushPromises();
    expect(boxes(wrapper)[0].element.checked).toBe(false);
    expect(document.activeElement).toBe(wrapper.get("[data-test=chosen]").element);
  });

  it("of more than a batch takes says so and makes none", async () => {
    const wrapper = await open(whole("a", "Physik"));
    useBatchChoice().choose(Array.from({ length: 201 }, (_, index) => whole(`x${index}`, `Plan ${index}`)), true);
    await flushPromises();
    expect(wrapper.get("[data-test=batch-start]").text()).toContain(t("batches.start.tooMany", { most: 200 }));
    await makeButton(wrapper).trigger("click");
    expect(wrapper.find("[data-test=batch-form]").exists()).toBe(false);
  });
});

describe("the form of a batch", () => {
  it("asks for the sector and the Länder of those that name none", async () => {
    const make = vi.spyOn(api, "makeBatch").mockResolvedValue(batchOf());
    vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await open(whole("a", "Physik"), entry("b", "Chemie"), entry("c", "Bio", { sector: SCHOOL }));
    await wrapper.get("[data-test=choose-all]").setValue(true);
    await openForm(wrapper);
    expect(wrapper.get("#batch-sector-hint").text()).toBe("Gilt für 1 Quelle ohne eigenen Bildungsbereich.");
    expect(wrapper.get("[data-test=batch-regions]").text()).toContain("Gilt für 2 Quellen ohne eigenes Land.");

    await submit(wrapper);
    expect(make).not.toHaveBeenCalled();
    expect(wrapper.get("#batch-title-error").text()).toContain(t("batches.start.titleMissing"));
    expect(wrapper.get("#batch-sector-error").text()).toContain(t("documents.start.sectorMissing"));
    expect(document.activeElement?.id).toBe("batch-title");
    for (const field of ["title", "sector"]) {
      expect(wrapper.get(`#batch-${field}`).attributes("aria-required")).toBe("true");
      expect(wrapper.get(`label[for=batch-${field}]`).text()).toMatch(/\(Pflichtfeld\)$/);
    }
    expect(describeViolations(await violations(document.body.innerHTML))).toBe("");

    await wrapper.get("#batch-title").setValue("Drei");
    await wrapper.get("#batch-sector").setValue("vocational");
    await wrapper.get("[data-test=batch-regions] input[value=DE-SN]").setValue(true);
    await submit(wrapper);
    expect(make.mock.calls[0][0]).toEqual({ title: "Drei", source_ids: ["a", "b", "c"], sector: "vocational", regions: ["DE-SN"] });
  });

  it("asks for the sector where the server misses one the register had", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(new ApiError("server", 422, "sector_missing", undefined, { source_ids: ["b"] }));
    const wrapper = await filled();
    await submit(wrapper);
    expect(wrapper.get("#batch-sector-error").text()).toContain(t("documents.start.sectorMissing"));
    expect(document.activeElement?.id).toBe("batch-sector");
  });

  it("names the sources refused, and takes them out of the choice", async () => {
    vi.spyOn(api, "makeBatch").mockRejectedValue(new ApiError("server", 422, "no_way_to_fetch", undefined, { source_ids: ["b"] }));
    const wrapper = await filled();
    await submit(wrapper);
    expect(failure(wrapper)).toContain(t("batches.start.failed"));
    expect(failure(wrapper)).toContain(t("refusals.no_way_to_fetch"));
    expect(wrapper.findAll("[data-test=batch-refused] li").map((one) => one.text())).toEqual(["Chemie"]);
    expect(wrapper.get<HTMLInputElement>("#batch-title").element.value).toBe("Naturwissenschaften");
    expect(describeViolations(await violations(document.body.innerHTML))).toBe("");

    await wrapper.get("[data-test=batch-drop]").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-test=chosen]").text()).toBe("1 Quelle ausgewählt");
    expect(wrapper.find("[data-test=batch-failure]").exists()).toBe(false);
    expect(wrapper.get("[data-test=batch-start]").element.contains(document.activeElement)).toBe(true);
  });

  it("sends once, however often it is pressed", async () => {
    const answer = deferred<api.BatchDetail>();
    const make = vi.spyOn(api, "makeBatch").mockReturnValue(answer.promise);
    vi.spyOn(router, "push").mockResolvedValue(undefined);
    const wrapper = await filled();
    await submit(wrapper);
    await submit(wrapper);
    answer.resolve(batchOf());
    await flushPromises();
    expect(make).toHaveBeenCalledTimes(1);
  });

  it("closes on request, what is chosen kept", async () => {
    const wrapper = await filled();
    await wrapper.get("[data-test=batch-close]").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-test=batch-form]").exists()).toBe(false);
    expect(document.activeElement).toBe(makeButton(wrapper).element);
  });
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
