import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { messages, t } from "@/i18n/de";

import { batchOf, countsOf, heldOf, itemOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch } from "./batchPage";

const state = "[data-test=batch-state]";
beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("how far a batch is", () => {
  it.each([
    ["preparing", { prepared: 1, failed: 4, converting: 7 }, "1", "1 von 12 Quellen vorbereitet; 4 gescheitert"],
    ["ready", { prepared: 5, failed: 6, skipped: 1 }, "0", "0 von 12 Quellen ausgelesen; 6 gescheitert, 1 übersprungen"],
    ["done", { done: 6, failed: 6 }, "6", "6 von 12 Quellen ausgelesen; 6 gescheitert"],
    ["cancelled", { done: 2, skipped: 10 }, "2", "2 von 12 Quellen ausgelesen; 10 übersprungen"],
  ] as const)("counts what was read, and names the others beside it: %s", async (at, counts, value, words) => {
    const wrapper = await openBatch(batchOf({ state: at, counts: countsOf(counts), proposal: at === "ready" ? batchOf().proposal : null }));
    const bar = wrapper.get("progress");
    expect([bar.attributes("value"), bar.attributes("max")]).toEqual([value, "12"]);
    expect(wrapper.get(`label[for=${bar.attributes("id")}]`).text()).toBe(words);
  });

  it("says at the consent what is not in it", async () => {
    const wrapper = await openBatch(batchOf({ counts: countsOf({ prepared: 5, failed: 6, skipped: 1 }) }));
    expect(wrapper.get(".standing").text()).toContain("Nicht dabei: 6 gescheitert, 1 übersprungen.");
  });
});

describe("a batch whose costs cannot be released yet", () => {
  const resting = { counts: countsOf({ prepared: 3, waiting: 2 }), proposal: null, waits_for: { code: "host_rests" as const, rests_until: "2026-12-20T10:00:00Z" } };

  it("is not said to wait for that, names how many sources wait, and the way on without them", async () => {
    const wrapper = await openBatch(batchOf(resting));
    expect(wrapper.get(state).text()).toBe(messages.batches.notReadyYet);
    expect(wrapper.text()).toContain("Bei 2 Quellen möchte der Server bis 20.12.2026");
    expect(wrapper.text()).toContain(t("batches.withoutResting"));
  });

  it("tells an admin who releases, and nothing of a new batch", async () => {
    beginBatchPage(["admin"]);
    const wrapper = await openBatch(batchOf({ ...resting, mine: false }));
    expect(wrapper.text()).toContain(t("batches.release.anothers"));
    expect(wrapper.text()).not.toContain(t("batches.withoutResting"));
  });

  it.each([
    ["ready", batchOf],
    ["held", heldOf],
  ])("with nothing left to read says that it ends by itself, and nothing of a release: %s", async (_state, made) => {
    const wrapper = await openBatch(made({ proposal: null, waits_for: { code: "nothing_to_read", rests_until: null } }));
    const words = wrapper.get(".standing").text();
    expect(wrapper.get(state).text()).toBe("wird abgeschlossen");
    expect(words.split(t("batches.waits.nothing_to_read"))).toHaveLength(2);
    expect(words).not.toMatch(/freigegeben|Obergrenze/);
  });

  it("waits for the release once there is a cap to release", async () => {
    expect((await openBatch(batchOf())).get(state).text()).toBe(messages.batches.states.ready);
  });
});

it("held for the language model says what stays, what to do and the way out where it holds again", async () => {
  const wrapper = await openBatch(heldOf({ held_code: "model_failing" }));
  expect(wrapper.get(state).text()).toBe("angehalten, Sprachmodell gestört");
  const words = wrapper.get(".standing").text();
  for (const part of ["bei einer oder mehreren Quellen", "was ausgelesen ist, bleibt", "können trotzdem angerechnet", "Administration", "brich den Stapel ab"]) {
    expect(words).toContain(part);
  }
  expect(wrapper.find("[data-test=release]").exists()).toBe(true);
});

it("leads from a source read already to its curriculum", async () => {
  const wrapper = await openBatch(batchOf({ items: [itemOf(1, { state: "skipped", code: "has_document", document_id: "d7" })] }));
  expect(wrapper.get("[data-test=item-document]").attributes("href")).toBe("/dokumente/d7");
});
