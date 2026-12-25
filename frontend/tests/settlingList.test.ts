import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import * as api from "@/api";
import { ApiError, type SettlingAsked, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import { useSettlingList, type SettlingList } from "@/settlingList";

import { gapsOf, pageOf, proposalOf, rowOf } from "./settlingFixtures";

// what the server holds, answered as it answers: by state, by ids, by its filters, without proposals where not asked
let held: SettlingRow[] = [];
let base = true;
function answer({ state, documents, region, sector, proposals = true, limit = 50, offset = 0 }: SettlingAsked = {}) {
  const all = held.filter(
    (row) =>
      (!state || row.state === state) &&
      (!documents?.length || documents.includes(row.id)) &&
      (!region || row.regions.includes(region)) &&
      (!sector || row.sector === sector),
  );
  const entries = all.slice(offset, offset + limit).map((row) => (proposals ? row : { ...row, proposal: null }));
  return Promise.resolve(pageOf(entries, { total: all.length, limit, offset, iri_base: base }));
}

let list: SettlingList;
let filters = { region: "", sector: "" };
let unmount = () => {};
async function open(): Promise<void> {
  const page = mount(defineComponent({ setup() { list = useSettlingList(() => filters); return () => h("div"); } }));
  unmount = () => page.unmount();
  await list.read();
}
const ids = (rows: SettlingRow[]) => rows.map((row) => row.id);
const tick = (ms: number) => vi.advanceTimersByTimeAsync(ms);

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers();
  held = [gapsOf("g1"), rowOf("r1"), rowOf("r2"), rowOf("v1", { state: "violations", violations: 3 })];
  base = true;
  filters = { region: "", sector: "" };
  vi.spyOn(api, "listSettling").mockImplementation(answer);
});
afterEach(() => {
  unmount();
  vi.useRealTimers();
});

describe("the editors' list as it is read", () => {
  it("holds each state's rows with their number, proposals asked for gaps alone", async () => {
    await open();

    expect(ids(list.group("ready"))).toEqual(["r1", "r2"]);
    expect(list.totals.value).toMatchObject({ gaps: 1, ready: 2, violations: 1, frozen: 0 });
    expect(list.iriBase.value).toBe(true);
    const asked = vi.mocked(api.listSettling).mock.calls.map(([one]) => [one?.state, one?.proposals]);
    expect(asked).toContainEqual(["gaps", true]);
    expect(asked.filter(([, proposals]) => proposals)).toHaveLength(1);
  });

  it("has nothing chosen", async () => {
    await open();
    expect(list.chosen.value.size).toBe(0);
  });

  it("brings more of a state, and keeps as many when it is read again", async () => {
    held = Array.from({ length: 70 }, (_, at) => rowOf(`r${at}`));
    await open();
    expect(list.group("ready")).toHaveLength(50);

    await list.more("ready");
    expect(list.group("ready")).toHaveLength(70);
    await list.read();
    expect(list.group("ready")).toHaveLength(70);
  });

  it("says a failure: none loaded, or older ones shown", async () => {
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("network", 0));
    await open();
    expect(list.failure.value?.text).toBe(t("settling.loadFailed"));

    vi.mocked(api.listSettling).mockImplementation(answer);
    await list.read();
    expect(list.failure.value).toBeNull();
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("network", 0));
    await list.read();
    expect(list.failure.value?.text).toBe(t("settling.reloadFailed"));
    expect(ids(list.group("ready"))).toEqual(["r1", "r2"]);
  });

  it("lets an answer go that a later reading overtook", async () => {
    await open();
    let late: (page: api.SettlingPage) => void = () => {};
    vi.mocked(api.listSettling).mockImplementationOnce(() => new Promise((resolve) => (late = resolve)));
    const first = list.read();
    held = [rowOf("n1")];
    await list.read();
    late(pageOf([gapsOf("old")]));
    await first;

    expect(list.group("gaps")).toEqual([]);
    expect(ids(list.group("ready"))).toEqual(["n1"]);
  });
});

describe("a chosen row", () => {
  it("is taken only where it may be, and let go again", async () => {
    await open();
    list.choose("r1", true);
    list.choose("v1", true);
    list.choose("g1", true);
    expect([...list.chosen.value]).toEqual(["r1"]);

    list.choose("r1", false);
    expect(list.chosen.value.size).toBe(0);
  });

  it("is chosen no more once a reading finds it another, and says what changed", async () => {
    await open();
    list.choose("r1", true);
    list.choose("r2", true);
    held = held.map((row) => (row.id === "r1" ? { ...row, checked_run: "x5-new", rights_status: "unklar" as const } : row));

    await list.read();

    expect([...list.chosen.value]).toEqual(["r2"]);
    expect(list.moved.value.get("r1")).toEqual(["checked", "rights"]);
    expect(list.status.value).toContain(t("settling.movedSaid", { count: 1 }));
    list.choose("r1", true);
    expect(list.moved.value.has("r1")).toBe(false);
  });

  it("stays chosen where nothing changed", async () => {
    await open();
    list.choose("r1", true);
    await list.read();
    expect([...list.chosen.value]).toEqual(["r1"]);
  });

  it("is asked for by its id where the reading does not bring it, and gone it is said", async () => {
    await open();
    list.choose("r1", true);
    list.choose("r2", true);
    held = held.filter((row) => row.id !== "r1");
    await list.read();

    expect(vi.mocked(api.listSettling)).toHaveBeenLastCalledWith(expect.objectContaining({ documents: ["r1"] }));
    expect([...list.chosen.value]).toEqual(["r2"]);
    expect(list.status.value).toContain(t("settling.goneSaid", { count: 1 }));
  });

  it("is chosen no more under a filter that hides it", async () => {
    await open();
    list.choose("r1", true);
    filters = { region: "DE-HE", sector: "" };
    await list.read();
    expect(list.chosen.value.size).toBe(0);
  });

  it("of a pass is all without a doubt, never one with", async () => {
    held = [rowOf("r1"), rowOf("r2", { withdrawn_at: "2026-12-01T00:00:00Z" }), rowOf("r3", { disagrees: ["grades"] }), rowOf("r4", { later_revision: 2 })];
    await open();
    list.chooseAll("freeze");
    expect([...list.chosen.value]).toEqual(["r1"]);
    list.choose("r2", true);
    expect([...list.chosen.value]).toEqual(["r1", "r2"]);
    list.chooseNone("freeze");
    expect(list.chosen.value.size).toBe(0);
  });
});

describe("a draft", () => {
  it("makes its row one to be chosen, and lets it go where it leaves a gap again", async () => {
    await open();
    const row = list.group("gaps")[0];
    list.setDraft(row, { ...list.draftFor(row), issuer: "MSB" });
    list.choose("g1", true);
    expect(list.chosen.value.has("g1")).toBe(true);

    list.setDraft(row, { ...list.draftFor(row), issuer: " " });
    expect(list.chosen.value.has("g1")).toBe(false);
  });

  it("follows a new proposal until the editor wrote in it, and is kept over a reading then", async () => {
    await open();
    const again = (edition: string) => (held = [gapsOf("g1", { proposal: proposalOf({ edition }) })]);
    again("2020");
    await list.read();
    expect(list.draftFor(list.group("gaps")[0]).edition).toBe("2020");

    list.setDraft(list.group("gaps")[0], { ...list.draftFor(list.group("gaps")[0]), issuer: "MSB" });
    again("2021");
    await list.read();
    expect(list.draftFor(list.group("gaps")[0])).toMatchObject({ issuer: "MSB", edition: "2020" });
    expect(list.written.value).toBe(1);
    list.dropDraft("g1");
    expect(list.written.value).toBe(0);
  });
});

describe("rows being checked", () => {
  const checking = rowOf("c1", { state: "checking", checked_run: null });

  it("are asked for every five seconds by their ids alone, without proposals", async () => {
    held = [checking, rowOf("r1")];
    await open();
    vi.mocked(api.listSettling).mockClear();
    await tick(4900);
    expect(api.listSettling).not.toHaveBeenCalled();
    await tick(200);
    expect(vi.mocked(api.listSettling).mock.calls).toEqual([[{ documents: ["c1"], proposals: false }]]);
  });

  it("are read in full once none is left, and what came of them is said", async () => {
    held = [checking, gapsOf("g1")];
    await open();
    held = [rowOf("c1"), gapsOf("g1")];
    vi.mocked(api.listSettling).mockClear();
    await tick(5000);

    expect(ids(list.group("ready"))).toEqual(["c1"]);
    expect(list.group("gaps")[0].proposal).not.toBeNull();
    expect(list.totals.value).toMatchObject({ checking: 0, ready: 1 });
    expect(list.status.value).toContain(t("settling.checksDone", { ready: 1, violations: 0, other: 0 }));
    expect(list.chosen.value.size).toBe(0);
    vi.mocked(api.listSettling).mockClear();
    await tick(20_000);
    expect(api.listSettling).not.toHaveBeenCalled();
  });

  it("are asked for again after a lost answer, not after a refusal", async () => {
    held = [checking];
    await open();
    vi.mocked(api.listSettling).mockClear().mockRejectedValueOnce(new ApiError("network", 0));
    await tick(5000);
    expect(list.failure.value?.text).toBe(t("settling.followFailed"));
    await tick(5000);
    expect(list.failure.value).toBeNull();

    vi.mocked(api.listSettling).mockClear().mockRejectedValue(new ApiError("unauthorized", 401));
    await tick(30_000);
    expect(api.listSettling).toHaveBeenCalledTimes(1);
  });

  it("are not followed while the list is held, nor once the page is left", async () => {
    held = [checking];
    await open();
    vi.mocked(api.listSettling).mockClear();
    list.hold(true);
    await tick(20_000);
    expect(api.listSettling).not.toHaveBeenCalled();
    list.hold(false);
    await tick(5000);
    expect(api.listSettling).toHaveBeenCalledTimes(1);

    unmount();
    await tick(20_000);
    expect(api.listSettling).toHaveBeenCalledTimes(1);
  });
});
