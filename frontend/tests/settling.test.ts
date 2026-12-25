import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import * as api from "@/api";
import { ApiError, type SettlingRow } from "@/api";
import type { Pass } from "@/settlingChoice";
import { draftOf } from "@/settlingDraft";
import { useSettlingList, type SettlingList } from "@/settlingList";
import { useSettlingPass, type SettlingPassState } from "@/settlingPass";

import { documentOf } from "./documentFixtures";
import { deferred } from "./registerEntries";
import { gapsOf, NEW_WORK, pageOf, rowOf } from "./settlingFixtures";

// The passes over chosen rows, one after the other (settlingPass.ts), against a server that keeps what it is sent.
let held: SettlingRow[] = [];
const change = (id: string, changes: Partial<SettlingRow>) => (held = held.map((row) => (row.id === id ? { ...row, ...changes } : row)));

let list: SettlingList;
let pass: SettlingPassState;
let leave = () => {};
async function open(): Promise<void> {
  const page = mount(defineComponent({
    setup() {
      list = useSettlingList(() => ({ region: "", sector: "" }));
      pass = useSettlingPass(list);
      return () => h("div");
    },
  }));
  leave = () => page.unmount();
  await list.read();
}
const start = (kind: Pass, ...ids: string[]) => {
  for (const id of ids) list.choose(id, true);
  return pass.run(kind, list.chosenOf(kind));
};
const refusal = (code: string, details = {}) => new ApiError("server", 409, code, "Refused.", details);
const frozenIds = () => vi.mocked(api.freezeDocument).mock.calls.map(([id]) => id);

beforeEach(() => {
  vi.restoreAllMocks();
  held = [rowOf("r1"), rowOf("r2"), rowOf("r3")];
  vi.spyOn(api, "listSettling").mockImplementation(({ state, documents } = {}) =>
    Promise.resolve(pageOf(held.filter((row) => (!state || row.state === state) && (!documents?.length || documents.includes(row.id))))),
  );
  vi.spyOn(api, "freezeDocument").mockImplementation((id) => {
    change(id, { state: "frozen" });
    return Promise.resolve(documentOf({ id }));
  });
  vi.spyOn(api, "publishDocument").mockImplementation((id) => {
    held = held.filter((row) => row.id !== id);
    return Promise.resolve(documentOf({ id }));
  });
  vi.spyOn(api, "setWork").mockImplementation((id) => {
    const work = { id: `made-${id}`, title: "Physik", region: "DE-NW", short_title: NEW_WORK.short_title, iri: null };
    change(id, { work });
    return Promise.resolve(documentOf({ id, work }));
  });
  vi.spyOn(api, "editDocument").mockResolvedValue(documentOf());
  vi.spyOn(api, "startDocumentCheck").mockImplementation((id) => {
    change(id, { state: "checking", missing: [], proposal: null });
    return Promise.resolve({} as api.Job);
  });
});
afterEach(() => leave());

describe("a pass over the chosen rows", () => {
  it("a_failed_row_does_not_stop_the_next", async () => {
    await open();
    vi.mocked(api.freezeDocument).mockRejectedValueOnce(refusal("changed_since", { checked_run: "x5-new" }));

    await start("freeze", "r1", "r2", "r3");

    expect(frozenIds()).toEqual(["r1", "r2", "r3"]);
    expect(pass.result.value).toMatchObject({ pass: "freeze", done: 2, total: 3, left: 0, why: null });
    expect(pass.result.value?.stopped).toMatchObject([{ row: { id: "r1" }, end: { end: "stopped" } }]);
    expect(list.chosen.value.size).toBe(0);
  });

  it("violations_cannot_be_chosen", async () => {
    held = [rowOf("v", { state: "violations", violations: 2 }), rowOf("c", { state: "checking" }), rowOf("f", { state: "frozen" })];
    await open();

    await start("freeze", "v", "c", "f");
    await start("check", "v", "c", "f");

    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(api.startDocumentCheck).not.toHaveBeenCalled();
    expect(pass.result.value).toBeNull();
  });

  it("nothing_is_frozen_that_was_not_chosen_after_its_check", async () => {
    held = [rowOf("o", { state: "check_owed", checked_run: "x5-old" })];
    await open();
    await start("check", "o");
    change("o", { state: "ready", checked_run: "x5-new" });
    await list.read();

    expect(list.chosen.value.size).toBe(0);
    await pass.run("freeze", list.chosenOf("freeze"));
    expect(api.freezeDocument).not.toHaveBeenCalled();

    await start("freeze", "o");
    expect(vi.mocked(api.freezeDocument).mock.calls).toEqual([["o", false, "x5-new"]]);
  });

  it("goes one row after the other, and freezes no row found another meanwhile", async () => {
    await open();
    const first = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(first.promise);
    const running = start("freeze", "r1", "r2", "r3");
    await flushPromises();
    expect(frozenIds()).toEqual(["r1"]);
    expect(pass.running.value).toMatchObject({ pass: "freeze", done: 0, total: 3, now: { id: "r1" } });

    list.choose("r2", false);
    first.resolve(documentOf({ id: "r1" }));
    await running;

    expect(frozenIds()).toEqual(["r1", "r3"]);
    expect(pass.result.value).toMatchObject({ done: 2, left: 1 });
  });

  it("ends signed out, and sends nothing more", async () => {
    await open();
    vi.mocked(api.publishDocument).mockRejectedValue(new ApiError("unauthorized", 401));
    await start("freeze", "r1", "r2");

    expect(frozenIds()).toEqual(["r1"]);
    expect(pass.result.value).toMatchObject({ done: 0, left: 1, why: "signedOut" });
  });

  it("ends where the account is no editor any more", async () => {
    await open();
    vi.mocked(api.freezeDocument).mockRejectedValue(new ApiError("forbidden", 403, "not_editor"));
    await start("freeze", "r1", "r2");
    expect(frozenIds()).toEqual(["r1"]);
    expect(pass.result.value).toMatchObject({ done: 0, left: 1, why: "notEditor" });
  });

  it("ends where the connection went and nobody knows how the row stands", async () => {
    await open();
    vi.mocked(api.freezeDocument).mockRejectedValue(new ApiError("network", 0));
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("network", 0));
    await start("freeze", "r1", "r2");

    expect(frozenIds()).toEqual(["r1"]);
    expect(pass.result.value).toMatchObject({ done: 0, left: 1, why: "unknown", stopped: [{ end: { end: "unknown" } }] });
  });

  // seen in a browser: an answer of a shape nobody expected left the page locked for good
  it("ends where a row ended as nobody foresaw, rather than stay locked", async () => {
    await open();
    vi.mocked(api.freezeDocument).mockRejectedValue(refusal("iri_taken", { iri: "https://example.org/x" }));
    vi.spyOn(api, "listWorkDocuments").mockResolvedValue({ entries: [] } as never);
    await start("freeze", "r1", "r2");
    expect(pass.running.value).toBeNull();
    expect(pass.result.value).toMatchObject({ done: 0, left: 1, why: "unknown", stopped: [{ end: { end: "unknown" } }] });
    expect(frozenIds()).toEqual(["r1"]);
  });

  it("does not begin the next row while the page asks whether to leave", async () => {
    await open();
    const first = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(first.promise);
    const running = start("freeze", "r1", "r2", "r3");
    await flushPromises();
    pass.pause(true);
    first.resolve(documentOf({ id: "r1" }));
    await flushPromises();
    expect(frozenIds()).toEqual(["r1"]);

    pass.pause(false);
    await running;
    expect(frozenIds()).toEqual(["r1", "r2", "r3"]);
  });

  it("stops after the row under way", async () => {
    await open();
    const first = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(first.promise);
    const running = start("freeze", "r1", "r2", "r3");
    await flushPromises();
    pass.stop();
    first.resolve(documentOf({ id: "r1" }));
    await running;

    expect(frozenIds()).toEqual(["r1"]);
    expect(api.publishDocument).toHaveBeenCalledTimes(1);
    expect(pass.result.value).toMatchObject({ done: 1, left: 2, why: "stopped" });
    expect([...list.chosen.value]).toEqual(["r2", "r3"]);
  });

  it("begins nothing more once the page is left, even while it waited for the answer", async () => {
    await open();
    const first = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(first.promise);
    const running = start("freeze", "r1", "r2");
    await flushPromises();
    pass.pause(true);
    leave();
    first.resolve(documentOf({ id: "r1" }));
    await running;
    expect(frozenIds()).toEqual(["r1"]);
  });

  it("runs once at a time", async () => {
    await open();
    vi.mocked(api.freezeDocument).mockReturnValue(new Promise(() => {}));
    void start("freeze", "r1");
    void pass.run("freeze", [held[1]]);
    void pass.publish(held[2]);
    await flushPromises();
    expect(frozenIds()).toEqual(["r1"]);
    expect(api.publishDocument).not.toHaveBeenCalled();
  });
});

describe("the first pass", () => {
  const filled = async (...ids: string[]) => {
    held = ids.map((id) => gapsOf(id));
    await open();
    for (const row of list.group("gaps")) list.setDraft(row, { ...draftOf(row), issuer: "MSB" });
  };

  it("gives a second row of the same new work the one made for the first", async () => {
    await filled("a", "b");
    await start("check", "a", "b");

    expect(vi.mocked(api.setWork).mock.calls[0][1]).toMatchObject({ short_title: NEW_WORK.short_title });
    expect(vi.mocked(api.setWork).mock.calls[1]).toEqual(["b", { work_id: "made-a" }, null]);
    expect(pass.result.value).toMatchObject({ done: 2 });
  });

  it("lets the draft of a row go that went through, and keeps the one of a row that did not", async () => {
    await filled("a", "b");
    vi.mocked(api.editDocument).mockRejectedValueOnce(refusal("job_open"));
    await start("check", "a", "b");

    expect(list.isWritten("a")).toBe(true);
    expect(list.isWritten("b")).toBe(false);
    expect(list.chosen.value.size).toBe(0);
  });
});

describe("a frozen row", () => {
  it("is published by itself", async () => {
    held = [rowOf("f", { state: "frozen", rights_status: "unklar" })];
    await open();
    await pass.publish(list.group("frozen")[0]);

    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(vi.mocked(api.publishDocument).mock.calls).toEqual([["f", "unklar"]]);
    expect(pass.result.value).toMatchObject({ pass: "publish", done: 1, total: 1 });
    expect(list.group("frozen")).toEqual([]);
  });
});
