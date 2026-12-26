import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import type { SettlingList } from "@/settlingList";

import { gapsOf, proposalOf, rowOf } from "./settlingFixtures";
import { answer, kept, openList } from "./settlingListPage";

let list: SettlingList;
let unmount = () => {};
async function open(): Promise<void> {
  ({ list, unmount } = await openList());
}
const ids = (rows: SettlingRow[]) => rows.map((row) => row.id);
const tick = (ms: number) => vi.advanceTimersByTimeAsync(ms);

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers();
  Object.assign(kept, { rows: [gapsOf("g1"), rowOf("r1"), rowOf("r2"), rowOf("v1", { state: "violations", violations: 3 })], base: true, filters: { region: "", sector: "" } });
  vi.spyOn(api, "listSettling").mockImplementation(answer);
  vi.spyOn(api, "listWorkDocuments").mockResolvedValue([]);
});
afterEach(() => {
  unmount();
  vi.useRealTimers();
});

describe("two readings at once", () => {
  const late = (then?: () => void) => {
    const real = vi.mocked(api.listSettling).getMockImplementation()!;
    let go = () => {};
    const gate = new Promise<void>((resolve) => (go = resolve));
    vi.mocked(api.listSettling).mockImplementationOnce(async (asked) => {
      const page = await real(asked);
      await gate;
      then?.();
      return page;
    });
    return () => go();
  };

  it("under a new filter are both taken: some rows read again wait for the whole list", async () => {
    kept.rows = [rowOf("n1"), rowOf("b1", { regions: ["DE-BY"] })];
    await open();
    kept.filters = { region: "DE-BY", sector: "" };
    const arrive = late();
    const whole = list.read();
    const some = list.refresh(["n1"]);
    await tick(0);
    arrive();
    await Promise.all([whole, some]);
    expect(ids(list.group("ready"))).toEqual(["b1"]);
    expect(list.loading.value).toBe(false);
  });

  it("of the whole list and of a row after it leave the row as it was read last", async () => {
    await open();
    const arrive = late();
    const whole = list.read();
    await tick(0);
    kept.rows = [gapsOf("g1", { title: "g1 neu" })];
    const some = list.refresh(["g1"]);
    await tick(0);
    arrive();
    await Promise.all([whole, some]);
    expect(list.group("gaps")[0].title).toBe("g1 neu");
  });

  it("of single rows are both taken", async () => {
    await open();
    kept.rows = kept.rows.map((row) => ({ ...row, title: `${row.id} neu` }));
    const arrive = late();
    const both = [list.refresh(["r1"]), list.refresh(["r2"])];
    await tick(0);
    arrive();
    await Promise.all(both);
    expect(list.group("ready").map((row) => row.title)).toEqual(["r1 neu", "r2 neu"]);
  });

  it("do not leave more rows of a state undone, nor locked", async () => {
    kept.rows = Array.from({ length: 70 }, (_, at) => rowOf(`r${at}`));
    await open();
    const arrive = late();
    const more = list.more("ready");
    const some = list.refresh(["r1"]);
    await tick(0);
    arrive();
    await Promise.all([more, some]);
    expect(list.group("ready")).toHaveLength(70);
    expect(list.loading.value).toBe(false);
  });
});

describe("rows being checked", () => {
  const checking = rowOf("c1", { state: "checking", checked_run: null });

  it("are asked for every five seconds by their ids alone, without proposals", async () => {
    kept.rows = [checking, rowOf("r1")];
    await open();
    vi.mocked(api.listSettling).mockClear();
    await tick(4900);
    expect(api.listSettling).not.toHaveBeenCalled();
    await tick(200);
    expect(vi.mocked(api.listSettling).mock.calls).toEqual([[{ documents: ["c1"], proposals: false }]]);
  });

  it("are read in full once none is left, and what came of them is said", async () => {
    kept.rows = [checking, gapsOf("g1")];
    await open();
    kept.rows = [rowOf("c1"), gapsOf("g1")];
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

  it("come with their proposal where they lack something then, though others are still checked", async () => {
    kept.rows = [checking, rowOf("c2", { state: "checking" })];
    await open();
    kept.rows = [gapsOf("c1", { proposal: proposalOf({ unsure: ["variant"] }) }), kept.rows[1]];
    await tick(5000);
    expect(list.group("gaps")[0].proposal?.unsure).toEqual(["variant"]);
    expect(list.group("checking")).toHaveLength(1);
  });

  it("are asked for again after a lost answer, not after a refusal", async () => {
    kept.rows = [checking];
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
    kept.rows = [checking];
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

  it("are counted once, whichever reading finds them through", async () => {
    kept.rows = [checking, rowOf("c2", { state: "checking" })];
    await open();
    kept.rows = [rowOf("c1"), kept.rows[1]];
    await tick(5000);
    kept.rows = [rowOf("c1"), rowOf("c2", { state: "violations", violations: 1 })];
    await list.read("Eben."); // of a pass that ended just then
    expect(list.status.value).toContain(`Eben. ${t("settling.checksDone", { ready: 1, violations: 1, other: 0 })}`);

    kept.rows = [rowOf("c1", { state: "checking" })];
    await list.read();
    kept.rows = [rowOf("c1")];
    await tick(5000);
    expect(list.status.value).toContain(t("settling.checksDone", { ready: 1, violations: 0, other: 0 }));
  });
});
