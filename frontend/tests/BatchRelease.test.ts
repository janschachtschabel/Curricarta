import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { tokensText } from "@/batchWords";
import { t } from "@/i18n/de";

import { batchOf, countsOf, heldOf, PRICE, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle, wait } from "./batchPage";
import { deferred } from "./registerEntries";

const MIO = 1_000_000;
const cap = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("#batch-cap");

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("the costs of a batch", () => {
  it("says what it will cost and starts nothing by itself", async () => {
    const release = vi.spyOn(api, "releaseBatch");
    const wrapper = await openBatch(batchOf());

    expect(wrapper.text()).toContain("Voraussichtlich 9 bis 20\u00a0Mio. gewichtete Token für 48 Quellen; dein Kontingent hat noch 60\u00a0Mio. übrig.");
    expect(cap(wrapper).element.value).toBe("21.000.000");
    await wait(60_000);
    // Enter in the field is no consent
    await cap(wrapper).trigger("keydown", { key: "Enter" });
    expect(cap(wrapper).element.form).toBeNull();
    expect(release).not.toHaveBeenCalled();
  });

  it("sends the cap with exactly what was shown, and says it is released", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(batchOf(), runningOf());

    await press(wrapper, "release");

    expect(release.mock.calls).toEqual([["b1", { cap_tokens: 21 * MIO, shown_rest_tokens: 21 * MIO, price: PRICE }]]);
    expect(said(wrapper)).toContain(t("batches.release.released"));
    expect(said(wrapper)).toContain(t("batches.sentences.running"));
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
    // the button went: the keyboard is at the heading
    expect(document.activeElement?.id).toBe("batch-standing");
  });

  it("releases once, however often it is pressed", async () => {
    const answer = deferred<api.BatchDetail>();
    const release = vi.spyOn(api, "releaseBatch").mockReturnValue(answer.promise);
    const wrapper = await openBatch(batchOf(), runningOf());

    await press(wrapper, "release");
    expect(wrapper.get("[data-test=release]").attributes("aria-disabled")).toBe("true");
    await press(wrapper, "release");
    await press(wrapper, "release", 2);
    answer.resolve(runningOf());
    await flushPromises();

    expect(release).toHaveBeenCalledTimes(1);
  });

  it("takes no press of a key held down, nor the second of a double click", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(batchOf());

    await press(wrapper, "release", 2);
    const held = new KeyboardEvent("keydown", { key: "Enter", repeat: true, bubbles: true, cancelable: true });
    wrapper.get("[data-test=release]").element.dispatchEvent(held);

    expect(held.defaultPrevented).toBe(true);
    expect(release).not.toHaveBeenCalled();
  });

  it("keeps a cap within what the account has left", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(batchOf({ account_tokens_left: 12 * MIO }));
    // the unfavourable sum, at most what is left
    expect(cap(wrapper).element.value).toBe("12.000.000");
    expect(wrapper.text()).toContain(t("batches.release.notEnough"));

    for (const [typed, words] of [
      ["12.000.001", t("batches.release.capOverBudget", { count: "12.000.000" })],
      ["20,5", t("batches.release.capNoNumber")],
      ["", t("batches.release.capNoNumber")],
    ]) {
      await cap(wrapper).setValue(typed);
      await press(wrapper, "release");
      expect(cap(wrapper).attributes("aria-invalid")).toBe("true");
      expect(wrapper.get(`#batch-cap-error`).text()).toContain(words);
      expect(document.activeElement?.id).toBe("batch-cap");
    }
    expect(release).not.toHaveBeenCalled();

    await cap(wrapper).setValue("8 000 000");
    expect(wrapper.find("#batch-cap-error").exists()).toBe(false);
    await press(wrapper, "release");
    expect(release.mock.calls[0][1].cap_tokens).toBe(8 * MIO);
  });

  it("counts what was spent into the cap: it is over the batch's whole life", async () => {
    // 14 spent, 6 still to come, 3 left in the account
    const wrapper = await openBatch(heldOf({ account_tokens_left: 3 * MIO }));
    expect(cap(wrapper).element.value).toBe("17.000.000");
    expect(wrapper.text()).toContain(t("batches.release.spentCounts", { spent: tokensText(14 * MIO) }));
  });

  it("names no limit where the account has none", async () => {
    const wrapper = await openBatch(batchOf({ account_tokens_left: null }));
    expect(wrapper.text()).toContain("dein Kontingent ist nicht begrenzt");
    expect(cap(wrapper).element.value).toBe("21.000.000");
  });

  it("says why a batch is held and lets it go on", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(heldOf());
    expect(wrapper.text()).toContain(t("batches.held.cap_reached"));
    expect(cap(wrapper).element.value).toBe("20.000.000");

    await press(wrapper, "release");

    expect(release.mock.calls[0][1]).toEqual({ cap_tokens: 20 * MIO, shown_rest_tokens: 6 * MIO, price: PRICE });
  });

  it.each([0, 100])("says how many sources are paid for once more, whatever page of the list is open: from %s", async (offset) => {
    const batch = batchOf({ total: 120, offset, estimate: { ...batchOf().estimate, sources_begun_before: 3 } });
    const wrapper = await openBatch(batch);
    const words = wrapper.get("#batch-begun");
    expect(words.text()).toContain("3 der Quellen");
    expect(words.text()).toContain("noch einmal bezahlt");
    expect(wrapper.get("[data-test=release]").attributes("aria-describedby")).toContain("batch-begun");
  });

  it("says nothing of it where there is none", async () => {
    expect((await openBatch(batchOf())).find("#batch-begun").exists()).toBe(false);
  });
});

describe("who releases", () => {
  it("is the account that pays: an admin reads another's figures and may cancel", async () => {
    beginBatchPage(["admin"]);
    const wrapper = await openBatch(batchOf({ mine: false, counts: countsOf({ prepared: 4, failed: 2 }) }));

    expect(wrapper.text()).toContain("9 bis 20\u00a0Mio.");
    expect(wrapper.text()).toContain(t("batches.release.anothers"));
    expect(wrapper.text()).not.toContain("dein Kontingent");
    expect(wrapper.find("#batch-cap").exists()).toBe(false);
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
    expect(wrapper.find("[data-test=retry]").exists()).toBe(false);
    expect(wrapper.find("[data-test=cancel-batch]").exists()).toBe(true);
  });
});

describe("figures that change while they are read", () => {
  // of the sources of a host at rest, say: the figures come anew without a press
  const waiting = batchOf({ counts: countsOf({ prepared: 47, waiting: 1 }), proposal: null, waits_for: { code: "figures_pending", rests_until: null } });

  it("are asked for while something is still being prepared, with no release offered meanwhile", async () => {
    const wrapper = await openBatch(waiting, batchOf());
    expect(wrapper.text()).toContain(t("batches.waits.figures_pending"));
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);

    await wait(10_000);
    expect(wrapper.find("[data-test=release]").exists()).toBe(true);
  });

  it("take no press meant for those before, and are said to have changed", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const moving = { counts: countsOf({ prepared: 47, reckoning: 1 }) };
    const dearer = { tokens: 25 * MIO, rest_tokens: 25 * MIO, price: PRICE };
    const wrapper = await openBatch(batchOf(moving), batchOf({ ...moving, proposal: dearer }));

    await wait(10_000);
    expect(said(wrapper)).toBe(t("batches.release.figuresMoved"));
    await press(wrapper, "release");
    expect(release).not.toHaveBeenCalled();
    settle();
    await press(wrapper, "release");
    expect(release.mock.calls[0][1].shown_rest_tokens).toBe(25 * MIO);
  });

  it("leave a cap that was typed", async () => {
    const moving = { counts: countsOf({ prepared: 47, reckoning: 1 }) };
    const dearer = { tokens: 25 * MIO, rest_tokens: 25 * MIO, price: PRICE };
    const wrapper = await openBatch(batchOf(moving), batchOf({ ...moving, proposal: dearer }));
    await cap(wrapper).setValue("7000000");

    await wait(10_000);

    expect(cap(wrapper).element.value).toBe("7000000");
  });
});
