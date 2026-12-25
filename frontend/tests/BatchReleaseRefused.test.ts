import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";

import { batchOf, countsOf, heldOf, PRICE, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle, wait } from "./batchPage";
import { deferred } from "./registerEntries";

const MIO = 1_000_000;
const network = () => new ApiError("network", 0);
const cap = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("#batch-cap");
const problem = (wrapper: VueWrapper) => wrapper.get("[data-test=batch-problem]").text();
/** A refusal as the server sends it. */
function refused(code: string, status = 409, details?: Record<string, unknown>): ApiError {
  return new ApiError("server", status, code, undefined, details);
}

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("a release refused", () => {
  const dearer = { tokens: 30 * MIO, rest_tokens: 30 * MIO, price: PRICE };

  it("for figures that changed shows the new ones and needs a new press", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockRejectedValueOnce(refused("figures_changed", 409, dearer)).mockResolvedValue(runningOf());
    const now = batchOf({ proposal: dearer, estimate: { ...batchOf().estimate, unfavourable_tokens: 29 * MIO } });
    const wrapper = await openBatch(batchOf(), now);

    await press(wrapper, "release");

    expect(problem(wrapper)).toContain(t("batches.release.failed"));
    expect(problem(wrapper)).toContain(t("refusals.figures_changed"));
    expect(wrapper.text()).toContain("9 bis 29\u00a0Mio.");
    expect(cap(wrapper).element.value).toBe("30.000.000");
    // the press after it was meant for the old figures
    await press(wrapper, "release");
    expect(release).toHaveBeenCalledTimes(1);
    settle();
    await press(wrapper, "release");
    expect(release.mock.calls[1][1]).toEqual({ cap_tokens: 30 * MIO, shown_rest_tokens: 30 * MIO, price: PRICE });
  });

  it("shows the refusal's own figures where the batch cannot be read", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("figures_changed", 409, dearer));
    const wrapper = await openBatch(batchOf(), network());

    await press(wrapper, "release");

    expect(cap(wrapper).element.value).toBe("30.000.000");
  });

  it("for a cap no source fits under says the least at the field", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("cap_too_low", 422, { least_tokens: 1_234_567 }));
    const wrapper = await openBatch(batchOf());
    await cap(wrapper).setValue("1000");

    await press(wrapper, "release");

    expect(wrapper.get("#batch-cap-error").text()).toContain("1.234.567");
    expect(cap(wrapper).element.value).toBe("1000");
    expect(document.activeElement?.id).toBe("batch-cap");
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("is said to be done where the first of a repeated request had been", async () => {
    // the browser sent it again: the first went through
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready", 409, { state: "running" }));
    const wrapper = await openBatch(batchOf(), runningOf());

    await press(wrapper, "release");

    expect(said(wrapper)).toContain(t("batches.release.released"));
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("is not said to be done where another cap was released meanwhile", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready", 409, { state: "running" }));
    const other = runningOf({ spending: { ...runningOf().spending, cap_tokens: 5 * MIO } });
    const wrapper = await openBatch(batchOf(), other);

    await press(wrapper, "release");

    expect(said(wrapper)).not.toContain(t("batches.release.released"));
    expect(problem(wrapper)).toBe(t("batches.release.elsewhere", { cap: "5.000.000" }));
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
  });
});

describe("a refusal", () => {
  const tooLow = () => refused("cap_too_low", 422, { least_tokens: 165_848 });
  const short = batchOf({ account_tokens_left: 67_308 });

  it("of the cap goes once the budget is another, and with it the red field", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(tooLow());
    const wrapper = await openBatch(short, short, batchOf());
    await press(wrapper, "release");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(true);
    await press(wrapper, "reload");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
    expect(cap(wrapper).attributes("aria-invalid")).toBeUndefined();
  });

  it("of the cap that brings another budget along is said by that one, and goes with the next reading", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(tooLow());
    const wrapper = await openBatch(short, batchOf());
    await press(wrapper, "release");
    // what was sent is not what stands in the field now
    expect(cap(wrapper).element.value).toBe("21.000.000");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
    expect(problem(wrapper)).toBe(t("batches.release.budgetMoved"));
  });

  it("found by the page itself goes the same way", async () => {
    const wrapper = await openBatch(batchOf(), batchOf());
    await cap(wrapper).setValue("x");
    await press(wrapper, "release");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(true);
    settle(2000);
    window.dispatchEvent(new Event("focus"));
    await wait(0);
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
  });

  it("beside the form goes too, though the batch stands as before", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("figures_changed"));
    const wrapper = await openBatch(batchOf());
    await press(wrapper, "release");
    expect(problem(wrapper)).toContain(t("refusals.figures_changed"));
    settle(2000);
    window.dispatchEvent(new Event("focus"));
    await wait(0);
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("of a retry stays: no figure is meant", async () => {
    vi.spyOn(api, "retryBatch").mockRejectedValue(refused("still_reading"));
    const wrapper = await openBatch(batchOf({ counts: countsOf({ prepared: 4, failed: 2 }) }));
    await press(wrapper, "retry");
    settle(2000);
    window.dispatchEvent(new Event("focus"));
    await wait(0);
    expect(problem(wrapper)).toContain(t("refusals.still_reading"));
  });

  it("is no refusal where the costs were released elsewhere: that stays while the batch runs", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready"));
    const wrapper = await openBatch(batchOf(), runningOf({ spending: { ...runningOf().spending, cap_tokens: 5 * MIO } }));
    await press(wrapper, "release");
    await wait(10_000);
    expect(problem(wrapper)).toBe(t("batches.release.elsewhere", { cap: "5.000.000" }));
  });
});

describe("a batch that ended by itself as the costs were released", () => {
  const ended = heldOf({ state: "done", held_code: null, proposal: null });

  it.each(["20.000.000", "15.000.000"])("is not said to be released, by nobody: %s typed", async (typed) => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready"));
    const wrapper = await openBatch(heldOf(), ended);
    await cap(wrapper).setValue(typed);
    await press(wrapper, "release");
    expect(said(wrapper)).not.toContain(t("batches.release.released"));
    expect(problem(wrapper)).toBe(t("batches.release.endedItself"));
  });

  it("is not said to be released for what was still to be booked", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready"));
    const before = heldOf({ spending: { ...heldOf().spending, reserved_tokens: 1000 } });
    const wrapper = await openBatch(before, { ...ended, spending: { ...ended.spending, spent_tokens: 14 * MIO + 1000 } });
    await press(wrapper, "release");
    expect(problem(wrapper)).toBe(t("batches.release.endedItself"));
  });

  it("is said to be released where it was read to its end meanwhile", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("not_ready"));
    const read = { ...ended, spending: { ...ended.spending, spent_tokens: 15 * MIO - 1 } };
    const wrapper = await openBatch(heldOf(), read);
    await cap(wrapper).setValue("15.000.000");
    await press(wrapper, "release");
    expect(said(wrapper)).toContain(t("batches.release.released"));
  });
});

describe("a release whose answer was lost", () => {
  it("is not said to be done where the batch is held with the cap it had", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const same = heldOf({ spending: { ...heldOf().spending, cap_tokens: 20 * MIO } });
    const wrapper = await openBatch(same);

    await press(wrapper, "release");

    expect(said(wrapper)).not.toContain(t("batches.release.released"));
    expect(problem(wrapper)).toContain(t("batches.release.notYet"));
  });

  it("says that the batch stands otherwise where another cap was released meanwhile", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const wrapper = await openBatch(batchOf(), runningOf({ spending: { ...runningOf().spending, cap_tokens: 5 * MIO } }));
    await press(wrapper, "release");
    expect(problem(wrapper)).toBe(t("batches.release.elsewhere", { cap: "5.000.000" }));
  });

  it("asks nothing more once the page is left", async () => {
    const answer = deferred<api.BatchDetail>();
    vi.spyOn(api, "releaseBatch").mockReturnValue(answer.promise);
    const wrapper = await openBatch(batchOf());
    await press(wrapper, "release");
    wrapper.unmount();
    answer.reject(network());
    await flushPromises();
    const asked = vi.mocked(api.getBatch).mock.calls.length;
    await wait(60_000);
    expect(api.getBatch).toHaveBeenCalledTimes(asked);
  });

  it("reads the batch again and says it is released where it is", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const wrapper = await openBatch(batchOf(), runningOf());

    await press(wrapper, "release");

    expect(release).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain(t("batches.release.released"));
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("released and held again at once, counts as released", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(new ApiError("server", 502));
    const again = heldOf({ spending: { ...heldOf().spending, cap_tokens: 20 * MIO } });
    const wrapper = await openBatch(heldOf(), again);

    await press(wrapper, "release");

    expect(said(wrapper)).toContain(t("batches.release.released"));
  });

  it("says it is not released where it is not, looks once more, and takes that back where it came late", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const wrapper = await openBatch(batchOf(), batchOf(), runningOf());

    await press(wrapper, "release");
    // it may be under way still
    expect(problem(wrapper)).toBe("Es kam keine Antwort. Bisher sind die Kosten nicht freigegeben.");
    expect(wrapper.find("[data-test=release]").exists()).toBe(true);

    await wait(10_000);
    expect(said(wrapper)).toContain(t("batches.sentences.running"));
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("says it does not know where the batch cannot be read, and offers no second press until it can", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const wrapper = await openBatch(batchOf(), network(), batchOf());

    await press(wrapper, "release");

    expect(problem(wrapper)).toBe(t("batches.release.unknown"));
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
    expect(document.activeElement?.id).toBe("batch-standing");

    await press(wrapper, "read-again");
    expect(wrapper.find("[data-test=release]").exists()).toBe(true);
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });
});
