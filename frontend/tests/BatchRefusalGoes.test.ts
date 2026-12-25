import { type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";

import { batchOf, countsOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, settle, wait } from "./batchPage";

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

  /** The window comes to the front: the batch is read without a press. */
  async function readBeside(): Promise<void> {
    settle(2000);
    window.dispatchEvent(new Event("focus"));
    await wait(0);
  }
  const richer = batchOf({ account_tokens_left: 70 * MIO });

  it("of the cap goes with a reading that brings another budget, unasked", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(tooLow());
    const wrapper = await openBatch(batchOf(), batchOf(), batchOf(), richer);
    await cap(wrapper).setValue("1000");
    await press(wrapper, "release");
    await readBeside();
    expect(wrapper.find("#batch-cap-error").exists()).toBe(true);
    await readBeside();
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
  });

  it("of what was typed stays while it stands there, whatever is read, and goes with typing", async () => {
    const wrapper = await openBatch(batchOf(), richer);
    await cap(wrapper).setValue("abc");
    await press(wrapper, "release");
    await readBeside();
    expect(wrapper.get("#batch-cap-error").text()).toContain(t("batches.release.capNoNumber"));
    await cap(wrapper).setValue("abcd");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
  });

  it("of what was typed goes with a press on reading anew", async () => {
    const wrapper = await openBatch(short);
    await cap(wrapper).setValue("abc");
    await press(wrapper, "release");
    await press(wrapper, "reload");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
  });

  it("of more than the budget goes once the budget is another", async () => {
    const wrapper = await openBatch(batchOf(), batchOf(), richer);
    await cap(wrapper).setValue("65.000.000");
    await press(wrapper, "release");
    await readBeside();
    expect(wrapper.find("#batch-cap-error").exists()).toBe(true);
    await readBeside();
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
  });

  it("beside the form goes once the figures are others", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(refused("figures_changed"));
    const wrapper = await openBatch(batchOf(), batchOf(), batchOf(), richer);
    await press(wrapper, "release");
    await readBeside();
    expect(problem(wrapper)).toContain(t("refusals.figures_changed"));
    await readBeside();
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it.each(["typing", "reload"])("that is none, but a lost answer, stays over readings until the reader does something: %s", async (what) => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(network());
    const poor = batchOf({ account_tokens_left: 12 * MIO });
    const wrapper = await openBatch(poor, poor, batchOf({ account_tokens_left: 13 * MIO }));
    await press(wrapper, "release");
    await wait(10_000);
    expect(problem(wrapper)).toBe(t("batches.release.notYet"));
    if (what === "typing") await cap(wrapper).setValue("9000000");
    else await press(wrapper, "reload");
    expect(wrapper.find("[data-test=batch-problem]").exists()).toBe(false);
  });

  it("of a retry stays: no figure is meant", async () => {
    vi.spyOn(api, "retryBatch").mockRejectedValue(refused("still_reading"));
    const wrapper = await openBatch(batchOf({ counts: countsOf({ prepared: 4, failed: 2 }) }));
    await press(wrapper, "retry");
    await readBeside();
    await cap(wrapper).setValue("9000000");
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
