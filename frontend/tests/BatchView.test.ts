import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { messages, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf, heldOf, itemOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle, wait } from "./batchPage";
import { deferred } from "./registerEntries";

const network = () => new ApiError("network", 0);
const problem = "[data-test=batch-problem]";

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("the page of a batch", () => {
  it("says at one look how it stands", async () => {
    const wrapper = await openBatch(runningOf());

    expect(wrapper.get("h1").text()).toBe("Physik der Länder");
    expect(document.title).toContain("Physik der Länder");
    expect(wrapper.get("[data-test=batch-state]").text()).toBe(messages.batches.states.running);
    expect(wrapper.text()).toContain(t("batches.sentences.running"));
    const bar = wrapper.get("progress");
    expect([bar.attributes("value"), bar.attributes("max")]).toEqual(["7", "48"]);
    expect(wrapper.get(`label[for=${bar.attributes("id")}]`).text()).toBe("7 von 48 Quellen ausgelesen");
    expect(wrapper.get("[data-test=counts]").text()).toMatch(/vorbereitet\s*40/);
    expect(wrapper.get("[data-test=counts]").text()).not.toContain(messages.batches.itemStates.failed);
    expect(wrapper.text()).toContain("Ausgegeben sind 3\u00a0Mio. gewichtete Token bei einer Obergrenze von 21\u00a0Mio. insgesamt.");
    expect(wrapper.text()).toContain(t("batches.page.largeLater"));
  });

  it("counts what is prepared while it prepares", async () => {
    const wrapper = await openBatch(batchOf({ state: "preparing", counts: countsOf({ prepared: 3, converting: 1, failed: 1 }), proposal: null }));
    expect(wrapper.get("progress").attributes("value")).toBe("3");
    expect(wrapper.text()).toContain("3 von 5 Quellen vorbereitet");
  });

  it("says where each source stands, and why one failed", async () => {
    const wrapper = await openBatch(
      runningOf({
        items: [
          itemOf(1, { state: "failed", code: "robots_forbidden" }),
          itemOf(2, { state: "waiting", code: "host_resting", wait_until: "2026-12-20T10:00:00Z" }),
          itemOf(3, { state: "done", document_id: "d3" }),
          itemOf(4, { note: "begun_before", begun_document_id: "d9" }),
          itemOf(5, { source_id: null, source_title: null, state: "failed", code: "lost" }),
          itemOf(6, { source_title: "" }),
        ],
      }),
    );
    const rows = wrapper.findAll("tbody tr");

    expect(rows[0].text()).toContain(messages.batches.itemStates.failed);
    expect(rows[0].text()).toContain(jobFailureText("robots_forbidden"));
    expect(rows[1].text()).toContain("20.12.2026");
    expect(rows[2].get("[data-test=item-document]").attributes("href")).toBe("/dokumente/d3");
    expect(rows[2].text()).not.toContain("Mio.");
    expect(rows[2].text()).not.toContain("200.000");
    expect(rows[3].text()).toContain(t("batches.notes.begun_before"));
    expect(rows[3].get("[data-test=item-begun]").attributes("href")).toBe("/dokumente/d9");
    expect(rows[3].text()).toContain("200.000 bis 400.000");
    expect(rows[4].text()).toContain(t("batches.page.sourceGone"));
    expect(rows[4].find("a").exists()).toBe(false);
    expect(rows[5].get("a").text()).toBe(t("sources.untitled"));
  });

  it("says until when a host rests, and that nothing can be released so long", async () => {
    const wrapper = await openBatch(batchOf({ proposal: null, waits_for: { code: "host_rests", rests_until: "2026-12-20T10:00:00Z" } }));
    expect(wrapper.text()).toContain("bis 20.12.2026");
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
  });

  it("shows one state of the sources alone, and turns the list's pages", async () => {
    const wrapper = await openBatch(runningOf({ total: 120 }));
    const read = vi.mocked(api.getBatch);
    const count = () => wrapper.get("[data-test=sources-count]").text();
    expect(count()).toBe("1 bis 2 von 120");
    expect(wrapper.get("[data-test=previous]").attributes("aria-disabled")).toBe("true");

    await press(wrapper, "next");
    expect(read).toHaveBeenLastCalledWith("b1", { state: undefined, offset: 50 });

    await wrapper.get("#batch-item-state").setValue("done");
    await flushPromises();
    expect(read).toHaveBeenLastCalledWith("b1", { state: "done", offset: 0 });
    // and the polling asks for what is shown
    await wait(10_000);
    expect(read).toHaveBeenLastCalledWith("b1", { state: "done", offset: 0 });
  });

  it("goes back to the list's last page where the page shown emptied", async () => {
    const wrapper = await openBatch(runningOf({ total: 60 }), runningOf({ items: [], total: 40, offset: 50 }), runningOf({ total: 40 }));
    await press(wrapper, "next");
    expect(api.getBatch).toHaveBeenLastCalledWith("b1", { state: undefined, offset: 0 });
    expect(wrapper.findAll("tbody tr")).toHaveLength(2);
  });

  it("keeps the list as it was where another page did not come", async () => {
    const wrapper = await openBatch(runningOf({ total: 120 }), network(), runningOf({ total: 120 }));
    await wrapper.get("#batch-item-state").setValue("done");
    await flushPromises();
    expect(wrapper.get<HTMLSelectElement>("#batch-item-state").element.value).toBe("");
    expect(wrapper.text()).toContain(t("batches.page.reloadFailed"));
  });

  it("says when the batch did not load, and loads it on request", async () => {
    const wrapper = await openBatch(new ApiError("server", 404, "no_batch"), runningOf());
    expect(wrapper.get("[role=alert]").text()).toContain(t("refusals.no_batch"));
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("Physik der Länder");
  });
});

describe("the end of a batch before its time", () => {
  const cancelled = runningOf({ state: "cancelled", counts: countsOf({ skipped: 48 }) });

  it("is asked about, with what is still paid for", async () => {
    const cancel = vi.spyOn(api, "cancelBatch").mockResolvedValue(cancelled);
    const wrapper = await openBatch(runningOf());
    expect(wrapper.text()).toContain("Laufende Anfragen werden mit bis zu 1\u00a0Mio. gewichteten Token angerechnet.");

    await press(wrapper, "cancel-batch");
    expect(wrapper.get("[role=dialog]").text()).toContain("Laufende Anfragen werden mit bis zu 1\u00a0Mio. gewichteten Token angerechnet.");
    // the dialog came over the button: the second click of a double click answers nothing
    await press(wrapper, "confirm", 2);
    await press(wrapper, "confirm");
    expect(cancel).not.toHaveBeenCalled();
    settle();
    await press(wrapper, "confirm");

    expect(cancel).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain(t("batches.sentences.cancelled"));
    expect(wrapper.find("[data-test=cancel-batch]").exists()).toBe(false);
    expect(document.activeElement?.id).toBe("batch-standing");
  });

  it("is not asked about by a double click, nor while something else is on its way", async () => {
    vi.spyOn(api, "releaseBatch").mockReturnValue(deferred<api.BatchDetail>().promise);
    const wrapper = await openBatch(batchOf());
    await press(wrapper, "cancel-batch", 2);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    await press(wrapper, "release");
    await press(wrapper, "cancel-batch");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });

  it("is asked about no longer once the batch is done by itself", async () => {
    const wrapper = await openBatch(runningOf(), batchOf({ state: "done", counts: countsOf({ done: 48 }), proposal: null }));
    await press(wrapper, "cancel-batch");
    await wait(10_000);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });

  it("leaves the page of the list that is shown, and reads it anew", async () => {
    vi.spyOn(api, "cancelBatch").mockResolvedValue({ ...cancelled, items: [itemOf(1)] });
    const second = { offset: 50, total: 120, items: [itemOf(51), itemOf(52)] };
    const wrapper = await openBatch(runningOf({ total: 120 }), runningOf(second), { ...cancelled, ...second });
    await press(wrapper, "next");
    const anew = deferred<api.BatchDetail>();
    vi.mocked(api.getBatch).mockReset().mockReturnValue(anew.promise);
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");
    expect(wrapper.text()).toContain("Quelle 51");
    expect(api.getBatch).toHaveBeenLastCalledWith("b1", { state: undefined, offset: 50 });
  });

  it("answered with no, stays", async () => {
    const cancel = vi.spyOn(api, "cancelBatch");
    const wrapper = await openBatch(runningOf());
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "cancel");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(cancel).not.toHaveBeenCalled();
  });

  it("whose answer was lost is read before anything is said", async () => {
    vi.spyOn(api, "cancelBatch").mockRejectedValue(network());
    const wrapper = await openBatch(runningOf(), cancelled);
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");
    expect(said(wrapper)).toContain(t("batches.sentences.cancelled"));
    expect(wrapper.find(problem).exists()).toBe(false);
  });

  it("whose answer was lost while the batch still runs is not said to be refused", async () => {
    vi.spyOn(api, "cancelBatch").mockRejectedValue(network());
    const wrapper = await openBatch(runningOf());
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");
    expect(wrapper.get(problem).text()).toBe("Es kam keine Antwort. Bisher ist der Stapel nicht abgebrochen.");
  });

  it("that came too late says so", async () => {
    vi.spyOn(api, "cancelBatch").mockRejectedValue(new ApiError("server", 409, "batch_done"));
    const wrapper = await openBatch(runningOf(), batchOf({ state: "done", counts: countsOf({ done: 48 }), proposal: null }));
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");
    expect(wrapper.get(problem).text()).toContain(t("refusals.batch_done"));
    expect(wrapper.find("[data-test=cancel-batch]").exists()).toBe(false);
  });
});

describe("the failed sources", () => {
  const failed = batchOf({ state: "done", counts: countsOf({ done: 46, failed: 2 }), proposal: null });
  const again = batchOf({ state: "preparing", counts: countsOf({ done: 46, waiting: 2 }), proposal: null });

  it("are tried again, with word that the costs are to be released anew", async () => {
    const retry = vi.spyOn(api, "retryBatch").mockResolvedValue(again);
    const wrapper = await openBatch(failed);
    expect(wrapper.get("[data-test=retry]").text()).toContain("2");
    expect(wrapper.text()).toContain(t("batches.page.retryHint"));

    await press(wrapper, "retry");

    expect(retry).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain(t("batches.page.retried"));
    expect(wrapper.find("[data-test=retry]").exists()).toBe(false);
  });

  it("are tried again once, by one press of the button", async () => {
    const retry = vi.spyOn(api, "retryBatch").mockReturnValue(deferred<api.BatchDetail>().promise);
    const wrapper = await openBatch(failed);
    await press(wrapper, "retry", 2);
    expect(retry).not.toHaveBeenCalled();
    await press(wrapper, "retry");
    await press(wrapper, "retry");
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("are not offered where none failed, or while the batch runs", async () => {
    const wrapper = await openBatch(runningOf({ counts: countsOf({ prepared: 3, failed: 2 }) }));
    expect(wrapper.find("[data-test=retry]").exists()).toBe(false);
  });

  it("refused say why; a repeat of what was done is done", async () => {
    vi.spyOn(api, "retryBatch")
      .mockRejectedValueOnce(new ApiError("server", 409, "still_reading"))
      .mockRejectedValueOnce(new ApiError("server", 409, "not_ready"));
    const wrapper = await openBatch(failed, failed, again);
    await press(wrapper, "retry");
    expect(wrapper.get(problem).text()).toContain(t("refusals.still_reading"));
    settle();
    await press(wrapper, "retry");
    expect(said(wrapper)).toContain(t("batches.page.retried"));
    expect(wrapper.find(problem).exists()).toBe(false);
  });
});

describe("what axe finds", () => {
  it.each([
    ["preparing", batchOf({ state: "preparing", counts: countsOf({ converting: 48 }), proposal: null, waits_for: { code: "figures_pending", rests_until: null } })],
    ["ready", batchOf({ estimate: { ...batchOf().estimate, sources_begun_before: 2, sources_without: 1 } })],
    ["running", runningOf({ total: 120, items: [itemOf(1, { state: "failed", code: "timeout" }), itemOf(2, { state: "done", document_id: "d2" })] })],
    ["held", heldOf()],
    ["done", batchOf({ state: "done", counts: countsOf({ done: 40, failed: 8 }), proposal: null })],
    ["cancelled", batchOf({ state: "cancelled", counts: countsOf({ skipped: 48 }), proposal: null })],
  ])("is nothing in a batch %s", async (_state, batch) => {
    const wrapper = await openBatch(batch);
    const html = wrapper.html();
    vi.useRealTimers();
    const found = await violations(html);
    expect(describeViolations(found)).toBe("");
  });

  it("is nothing with a problem at the field, nor in the question", async () => {
    const wrapper = await openBatch(batchOf());
    await wrapper.get("#batch-cap").setValue("x");
    await press(wrapper, "release");
    await press(wrapper, "cancel-batch");
    const html = document.body.innerHTML;
    vi.useRealTimers();
    wrapper.unmount();
    expect(describeViolations(await violations(html))).toBe("");
  });
});
