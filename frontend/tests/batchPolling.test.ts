import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { messages, t } from "@/i18n/de";

import { batchOf, countsOf, heldOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle, wait } from "./batchPage";
import { deferred } from "./registerEntries";

const network = () => new ApiError("network", 0);

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("the polling", () => {
  const asked = () => vi.mocked(api.getBatch).mock.calls.length;

  it("asks every ten seconds while the batch works, and says a change of its state alone", async () => {
    const further = runningOf({ counts: countsOf({ prepared: 39, extracting: 1, done: 8 }) });
    const wrapper = await openBatch(runningOf(), further, heldOf());
    await wait(9_999);
    expect(asked()).toBe(1);
    await wait(1);
    expect(asked()).toBe(2);
    expect(wrapper.get("progress").attributes("value")).toBe("8");
    // no word per source
    expect(said(wrapper)).toBe("");
    for (const region of wrapper.findAll("[role=status]")) expect(region.text()).toBe("");

    await wait(10_000);
    expect(said(wrapper)).toBe(t("batches.held.cap_reached"));
    // held with nothing under way: nothing changes by itself
    await wait(60_000);
    expect(asked()).toBe(3);
  });

  it.each([
    ["done", batchOf({ state: "done", counts: countsOf({ done: 48 }), proposal: null })],
    ["ready with nothing under way", batchOf()],
    ["held with nothing left to read", heldOf({ counts: countsOf({ done: 48 }), proposal: null, waits_for: { code: "nothing_to_read", rests_until: null } })],
    ["cancelled and at its end", batchOf({ state: "cancelled", counts: countsOf({ skipped: 48 }), proposal: null })],
  ])("asks nothing of a batch %s", async (_what, batch) => {
    await openBatch(batch);
    await wait(60_000);
    expect(asked()).toBe(1);
  });

  it.each([
    ["preparing", batchOf({ state: "preparing", counts: countsOf({ waiting: 48 }), proposal: null })],
    ["ready, a host at rest", batchOf({ counts: countsOf({ prepared: 1, waiting: 1 }) })],
    ["held, its figures reckoned anew", heldOf({ proposal: null, waits_for: { code: "figures_missing", rests_until: null } })],
    ["cancelled, a source on its way to its end", batchOf({ state: "cancelled", counts: countsOf({ extracting: 1 }), proposal: null })],
  ])("goes on for a batch %s", async (_what, batch) => {
    await openBatch(batch);
    await wait(20_000);
    expect(asked()).toBe(3);
  });

  it("goes on after an answer that did not come, says so once, and stops with a refusal", async () => {
    const wrapper = await openBatch(runningOf(), network(), runningOf(), new ApiError("server", 404, "no_batch"));
    await wait(10_000);
    expect(wrapper.text()).toContain(t("batches.page.reloadFailed"));
    expect(wrapper.get("h1").text()).toBe("Physik der Länder");
    await wait(10_000);
    expect(wrapper.text()).not.toContain(t("batches.page.reloadFailed"));
    await wait(10_000);
    expect(wrapper.text()).toContain(t("refusals.no_batch"));
    await wait(60_000);
    expect(asked()).toBe(4);
  });

  it("does not ask while an answer is on its way, and stops with the page", async () => {
    const answer = deferred<api.BatchDetail>();
    const wrapper = await openBatch(runningOf());
    vi.mocked(api.getBatch).mockReturnValueOnce(answer.promise);
    await wait(60_000);
    expect(asked()).toBe(2);
    wrapper.unmount();
    answer.resolve(runningOf());
    await wait(60_000);
    expect(asked()).toBe(2);
  });

  it.each(["answered", "lost"])("brings the page of the list turned to while an action is on its way: %s", async (how) => {
    const action = deferred<api.BatchDetail>();
    vi.spyOn(api, "retryBatch").mockReturnValue(action.promise);
    const failed = batchOf({ state: "done", counts: countsOf({ done: 46, failed: 2 }), proposal: null, total: 120 });
    const wrapper = await openBatch(failed);
    const read = vi.mocked(api.getBatch);
    const page = deferred<api.BatchDetail>();
    const look = deferred<api.BatchDetail>();
    const last = { ...failed, state: "cancelled" as const, counts: countsOf({ done: 46, failed: 2 }), total: 2 };
    read.mockReset().mockResolvedValue({ ...last, items: [{ ...last.items[0], source_title: "Aus dem Filter" }] });
    await press(wrapper, "retry");
    if (how === "lost") {
      read.mockReturnValueOnce(look.promise);
      action.reject(new ApiError("network", 0));
      await flushPromises();
    }
    read.mockReturnValueOnce(page.promise);
    await wrapper.get("#batch-item-state").setValue("failed");
    if (how === "lost") look.resolve(structuredClone(failed));
    else action.resolve(last);
    await flushPromises();
    page.resolve(structuredClone(failed)); // overtaken
    await flushPromises();

    expect(read).toHaveBeenLastCalledWith("b1", { state: "failed", offset: 0 });
    expect(wrapper.get("tbody").text()).toContain("Aus dem Filter");
    expect(wrapper.get<HTMLSelectElement>("#batch-item-state").element.value).toBe("failed");
  });

  it("lets no older answer overtake what an action brought", async () => {
    const late = deferred<api.BatchDetail>();
    const cancelled = runningOf({ state: "cancelled", counts: countsOf({ skipped: 48 }) });
    vi.spyOn(api, "cancelBatch").mockResolvedValue(cancelled);
    const wrapper = await openBatch(runningOf());
    vi.mocked(api.getBatch).mockReturnValueOnce(late.promise);
    await wait(10_000); // asked, not yet answered
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");

    late.resolve(runningOf());
    await flushPromises();

    expect(wrapper.get("[data-test=batch-state]").text()).toBe(messages.batches.states.cancelled);
  });
});
