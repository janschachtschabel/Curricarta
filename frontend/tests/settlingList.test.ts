import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import type { SettlingList } from "@/settlingList";

import { elsewhereOf, gapsOf, pageOf, proposalOf, rowOf } from "./settlingFixtures";
import { answer, kept, openList } from "./settlingListPage";

let list: SettlingList;
let unmount = () => {};
async function open(): Promise<void> {
  ({ list, unmount } = await openList());
}
const ids = (rows: SettlingRow[]) => rows.map((row) => row.id);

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

describe("the editors' list as it is read", () => {
  it("holds each state's rows with their number, proposals asked for what lacks something, is ready or has violations", async () => {
    await open();

    expect(ids(list.group("ready"))).toEqual(["r1", "r2"]);
    expect(list.totals.value).toMatchObject({ gaps: 1, ready: 2, violations: 1, frozen: 0 });
    expect(list.iriBase.value).toBe(true);
    const asked = vi.mocked(api.listSettling).mock.calls.map(([one]) => [one?.state, one?.proposals]);
    expect(asked).toContainEqual(["gaps", true]);
    // with them comes which other editions of its work would count beside a row
    expect(asked.filter(([, proposals]) => proposals).map(([state]) => state).sort()).toEqual(["gaps", "ready", "violations"]);
  });

  it("has nothing chosen", async () => {
    await open();
    expect(list.chosen.value.size).toBe(0);
  });

  it("brings more of a state, and keeps as many when it is read again", async () => {
    kept.rows = Array.from({ length: 70 }, (_, at) => rowOf(`r${at}`));
    await open();
    expect(list.group("ready")).toHaveLength(50);

    await list.more("ready");
    expect(list.group("ready")).toHaveLength(70);
    await list.read();
    expect(list.group("ready")).toHaveLength(70);
  });

  // seen by a reviewer: 64 of 65, and a button without effect
  it("brings every row though a chosen one from further down is shown already", async () => {
    kept.rows = Array.from({ length: 65 }, (_, at) => rowOf(`r${at}`));
    await open();
    await list.more("ready");
    list.choose("r60", true);
    kept.rows = [...Array.from({ length: 30 }, (_, at) => rowOf(`n${at}`)), ...kept.rows];
    await list.read();
    await list.more("ready");
    expect(list.group("ready")).toHaveLength(95);
  });

  it("leaves no row out where one shown has gone on", async () => {
    kept.rows = Array.from({ length: 70 }, (_, at) => rowOf(`r${at}`));
    await open();
    kept.rows = kept.rows.map((row) => (row.id === "r0" ? { ...row, state: "frozen" as const } : row));
    await list.refresh(["r0"]);
    await list.more("ready");
    expect(list.group("ready")).toHaveLength(69);
  });

  it("asks for the gaps first, and then for the states that have rows alone", async () => {
    await open();
    expect(vi.mocked(api.listSettling).mock.calls.map(([asked]) => asked?.state)).toEqual(["gaps", "violations", "ready"]);
    expect(list.totals.value).toEqual({ gaps: 1, check_owed: 0, checking: 0, violations: 1, ready: 2, frozen: 0 });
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
    kept.rows = [rowOf("n1")];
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
    kept.rows = kept.rows.map((row) => (row.id === "r1" ? { ...row, checked_run: "x5-new", rights_status: "unklar" as const } : row));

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
    kept.rows = kept.rows.filter((row) => row.id !== "r1");
    await list.read();

    expect(vi.mocked(api.listSettling)).toHaveBeenLastCalledWith(expect.objectContaining({ documents: ["r1"] }));
    expect([...list.chosen.value]).toEqual(["r2"]);
    expect(list.status.value).toContain(t("settling.goneSaid", { count: 1 }));
  });

  it("is chosen no more under a filter that hides it", async () => {
    await open();
    list.choose("r1", true);
    kept.filters = { region: "DE-HE", sector: "" };
    await list.read();
    expect(list.chosen.value.size).toBe(0);
  });

  it("of a pass is all without a doubt, never one with", async () => {
    kept.rows = [rowOf("r1"), rowOf("r2", { withdrawn_at: "2026-12-01T00:00:00Z" }), rowOf("r3", { disagrees: ["grades"] }), rowOf("r4", { later_revision: 2 })];
    await open();
    list.chooseAll("freeze");
    expect([...list.chosen.value]).toEqual(["r1"]);
    list.choose("r2", true);
    expect([...list.chosen.value]).toEqual(["r1", "r2"]);
    list.chooseNone("freeze");
    expect(list.chosen.value.size).toBe(0);
  });
});

describe("a row whose work is of another country", () => {
  const bare = () => elsewhereOf("r3", { proposal: null });

  it("is left out by choose all, and chosen by its own box alone", async () => {
    kept.rows = [rowOf("r1"), elsewhereOf("r3")];
    await open();
    expect(list.chooseAll("freeze")).toEqual({ chosen: 1, doubted: 1, lacking: 0 });
    expect([...list.chosen.value]).toEqual(["r1"]);
    list.choose("r3", true);
    expect([...list.chosen.value]).toEqual(["r1", "r3"]);
  });

  it("stays chosen no more once it is found to be one", async () => {
    kept.rows = [rowOf("r3")];
    await open();
    list.choose("r3", true);
    kept.rows = [bare()];
    await list.read();
    expect(list.chosen.value.size).toBe(0);
  });

  it("brings the work proposed anew, asked for by itself", async () => {
    kept.rows = [rowOf("r1", { state: "check_owed" }), elsewhereOf("r3", { state: "check_owed" })];
    vi.mocked(api.listSettling).mockImplementation(async (asked) => {
      const page = await answer(asked);
      return asked?.proposals ? page : { ...page, entries: page.entries.map((row) => ({ ...row, proposal: null })) };
    });
    await open();
    expect(list.group("check_owed").map((row) => row.proposal?.work?.region)).toEqual([undefined, "DE-BY"]);
    expect(vi.mocked(api.listSettling)).toHaveBeenCalledWith({ documents: ["r3"], proposals: true });
    // what is proposed is no part of what it is sent with: it has a work
    expect(list.draftFor(list.group("check_owed")[1]).work).toEqual({ kind: "none" });
  });
});

describe("a row beside another edition of its work", () => {
  const beside = (id: string, frozen = false) => ({ id, title: "Lehrplan alt", edition: "2009", frozen });

  it("is left out by choose all, and chosen by its own box alone", async () => {
    kept.rows = [rowOf("r1"), rowOf("r2", { other_editions: [beside("x", true)] })];
    await open();
    expect(list.chooseAll("freeze")).toEqual({ chosen: 1, doubted: 1, lacking: 0 });
    list.choose("r2", true);
    await list.refresh(["r2"], false);
    expect(list.chosen.value.has("r2")).toBe(true);
    // read without, it keeps what is known
    expect(list.group("ready")[1].other_editions).toHaveLength(1);
  });

  it("is chosen no more once one more is found, but not for one frozen meanwhile", async () => {
    kept.rows = [rowOf("r1", { other_editions: [beside("x")] })];
    await open();
    list.choose("r1", true);
    kept.rows = [rowOf("r1", { other_editions: [beside("x", true)] })];
    await list.read();
    expect(list.chosen.value.has("r1")).toBe(true);
    kept.rows = [rowOf("r1", { other_editions: [beside("x", true), beside("y")] })];
    await list.read();
    expect(list.chosen.value.size).toBe(0);
    expect(list.moved.value.get("r1")).toEqual(["editions"]);
  });

  it("is told so with violations too: it is frozen on its own page, which does not say it", async () => {
    kept.rows = [rowOf("v1", { state: "violations", violations: 2, other_editions: [beside("x", true)] })];
    await open();
    expect(list.group("violations")[0].other_editions).toHaveLength(1);
  });

  it("is told so as soon as its check is through, though others are still checked", async () => {
    kept.rows = [rowOf("r1", { state: "checking" }), rowOf("r2", { state: "checking" }), rowOf("r3", { state: "checking" })];
    await open();
    const other_editions = [beside("x")];
    kept.rows = [rowOf("r1", { other_editions }), kept.rows[1], rowOf("r3", { state: "violations", violations: 1, other_editions })];
    await vi.advanceTimersByTimeAsync(5000);
    expect(list.group("ready")[0].other_editions).toHaveLength(1);
    expect(list.group("violations")[0].other_editions).toHaveLength(1);
  });
});

describe("a draft", () => {
  it("of a work stays overtaken though something else is written since", async () => {
    kept.rows = [gapsOf("g1")];
    await open();
    list.setDraft(list.group("gaps")[0], { work: { kind: "new", title: "Physik neu", region: "DE-NW", short_title: "physik-neu" } });
    kept.rows = [gapsOf("g1", { proposal: proposalOf({ work: null }) })];
    await list.read();
    list.setDraft(list.group("gaps")[0], { issuer: "MSB" });
    expect(list.notesOf(list.group("gaps")[0])).toEqual([{ kind: "overtaken" }]);
  });

  it("makes its row one to be chosen, and lets it go where it leaves a gap again", async () => {
    await open();
    const row = list.group("gaps")[0];
    list.setDraft(row, { issuer: "MSB" });
    list.choose("g1", true);
    expect(list.chosen.value.has("g1")).toBe(true);

    list.setDraft(row, { issuer: " " });
    expect(list.chosen.value.has("g1")).toBe(false);
  });

  it("follows a new proposal in all the editor did not write, over every reading", async () => {
    await open();
    const again = (edition: string) => (kept.rows = [gapsOf("g1", { proposal: proposalOf({ edition }) })]);
    again("2020");
    await list.read();
    expect(list.draftFor(list.group("gaps")[0]).edition).toBe("2020");

    list.setDraft(list.group("gaps")[0], { issuer: "MSB" });
    again("2021");
    await list.read();
    expect(list.draftFor(list.group("gaps")[0])).toMatchObject({ issuer: "MSB", edition: "2021" });
    expect(list.written.value).toBe(1);
    list.dropDraft("g1");
    expect(list.written.value).toBe(0);
  });
});
