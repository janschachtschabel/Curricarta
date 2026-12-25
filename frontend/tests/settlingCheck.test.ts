import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { fillAndCheck } from "@/settlingCheck";
import { draftOf } from "@/settlingDraft";

import { documentOf } from "./documentFixtures";
import { gapsOf, NEW_WORK, pageOf, rowOf } from "./settlingFixtures";

const refusal = (code: string, details = {}, status = 409) => new ApiError("server", status, code, "Refused.", details);
const LOST = new ApiError("network", 0);
const MADE = { id: "w1", title: NEW_WORK.title, region: "DE-NW", short_title: NEW_WORK.short_title!, iri: null };

const ROW = gapsOf("a");
const DRAFT = { ...draftOf(ROW), issuer: "MSB" };
const run = (row = ROW, draft = DRAFT, sameWork?: string) => fillAndCheck(row, draft, sameWork);
/** How the list gives the row when it is read again. */
const reads = (...rows: (api.SettlingRow | null)[]) => {
  const spy = vi.spyOn(api, "listSettling");
  for (const row of rows) spy.mockResolvedValueOnce(pageOf(row ? [row] : []));
  return spy;
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "setWork").mockResolvedValue(documentOf({ work: MADE }));
  vi.spyOn(api, "editDocument").mockResolvedValue(documentOf());
  vi.spyOn(api, "startDocumentCheck").mockResolvedValue({} as api.Job);
  vi.spyOn(api, "listSettling").mockRejectedValue(new Error("not to be read"));
});

describe("a row's gaps filled and its check started", () => {
  it("sends the work, then issuer and edition, each with what was shown, then the check", async () => {
    expect(await run()).toEqual({ end: "done", workId: "w1" });

    expect(api.setWork).toHaveBeenCalledWith("a", { title: NEW_WORK.title, region: "DE-NW", short_title: NEW_WORK.short_title }, null);
    expect(api.editDocument).toHaveBeenCalledWith("a", { issuer: "MSB", edition: "2019" }, { issuer: null, edition: null });
    expect(api.startDocumentCheck).toHaveBeenCalledWith("a");
  });

  it("sends only what is lacking, and nothing but the check where nothing is", async () => {
    const row = gapsOf("a", { missing: ["edition"], issuer: "MSB", work: MADE });
    await run(row, { ...DRAFT, edition: " 2020 " });
    await run(rowOf("b", { state: "check_owed" }));

    expect(api.setWork).not.toHaveBeenCalled();
    expect(vi.mocked(api.editDocument).mock.calls).toEqual([["a", { edition: "2020" }, { issuer: "MSB", edition: null }]]);
    expect(api.startDocumentCheck).toHaveBeenCalledTimes(2);
  });

  it("says which work it was shown where that names nothing", async () => {
    const work = { ...MADE, id: "w0", short_title: null };
    await run(gapsOf("a", { missing: ["short_title"], work }));
    expect(api.setWork).toHaveBeenCalledWith("a", expect.objectContaining({ title: NEW_WORK.title }), "w0");
  });

  it("takes the work another row of the pass has made", async () => {
    await run(ROW, DRAFT, "w7");
    expect(api.setWork).toHaveBeenCalledWith("a", { work_id: "w7" }, null);
  });

  it("stops at a refusal, and sends nothing after it", async () => {
    vi.mocked(api.setWork).mockRejectedValue(refusal("work_changed", { work: { ...MADE, short_title: "chemie" } }));

    expect(await run()).toMatchObject({ end: "stopped", notice: { explanation: refusalText("work_changed"), failed: true } });
    expect(api.editDocument).not.toHaveBeenCalled();
    expect(api.startDocumentCheck).not.toHaveBeenCalled();
  });

  it("says what of the row was sent before it stopped", async () => {
    expect(await run()).not.toHaveProperty("saved");
    vi.mocked(api.editDocument).mockRejectedValue(refusal("frozen"));
    expect(await run()).toMatchObject({ end: "stopped", saved: ["work"] });
    vi.mocked(api.editDocument).mockResolvedValue(documentOf());
    vi.mocked(api.startDocumentCheck).mockRejectedValue(refusal("job_open"));
    expect(await run()).toMatchObject({ end: "stopped", saved: ["work", "issuer", "edition"] });
  });

  it("stops where the new work is there already, and names it where the server does, but does not take it", async () => {
    vi.mocked(api.setWork).mockRejectedValue(refusal("work_exists", { work: MADE }));
    expect(await run()).toMatchObject({ end: "stopped", exists: MADE, notice: { explanation: refusalText("work_exists") } });
    vi.mocked(api.setWork).mockRejectedValue(refusal("work_exists"));
    expect(await run()).not.toHaveProperty("exists");
    expect(api.setWork).toHaveBeenCalledTimes(2);
    expect(api.startDocumentCheck).not.toHaveBeenCalled();
  });

  // the browser's own repeat of a request that went through
  it("goes on where a refusal shows what was sent is there already", async () => {
    vi.mocked(api.setWork).mockRejectedValue(refusal("work_changed", { work: MADE }));
    vi.mocked(api.editDocument).mockRejectedValue(refusal("metadata_changed", { now: { issuer: "MSB", edition: "2019" } }));

    expect(await run()).toEqual({ end: "done", workId: "w1" });
    expect(api.startDocumentCheck).toHaveBeenCalledTimes(1);
  });

  it("stops where somebody made a work of another title under that short title", async () => {
    vi.mocked(api.setWork).mockRejectedValue(refusal("work_changed", { work: { ...MADE, title: "Etwas anderes" } }));
    expect(await run()).toMatchObject({ end: "stopped" });
    expect(api.startDocumentCheck).not.toHaveBeenCalled();
  });

  it("stops where one of issuer and edition is another", async () => {
    vi.mocked(api.editDocument).mockRejectedValue(refusal("metadata_changed", { now: { issuer: "MSB", edition: "2020" } }));

    expect(await run()).toMatchObject({ end: "stopped", workId: "w1" });
    expect(api.startDocumentCheck).not.toHaveBeenCalled();
  });

  it("reads the row after a lost answer, and goes on where it was done", async () => {
    vi.mocked(api.setWork).mockRejectedValue(LOST);
    vi.mocked(api.editDocument).mockRejectedValue(LOST);
    vi.mocked(api.startDocumentCheck).mockRejectedValue(LOST);
    const filled = { ...ROW, work: MADE, issuer: "MSB", edition: "2019" };
    const read = reads({ ...ROW, work: MADE }, filled, { ...filled, state: "checking" });

    expect(await run()).toEqual({ end: "done", workId: "w1" });
    expect(read).toHaveBeenCalledWith({ documents: ["a"], proposals: false });
    expect(api.setWork).toHaveBeenCalledTimes(1);
    expect(api.editDocument).toHaveBeenCalledTimes(1);
    expect(api.startDocumentCheck).toHaveBeenCalledTimes(1);
  });

  it("sends once more what the row shows was not done, and not a third time", async () => {
    vi.mocked(api.setWork).mockRejectedValue(LOST);
    reads(ROW, ROW);

    expect(await run()).toMatchObject({ end: "stopped", notice: { failed: true } });
    expect(api.setWork).toHaveBeenCalledTimes(2);
  });

  it("stops where the row, read again, is another", async () => {
    vi.mocked(api.setWork).mockRejectedValue(LOST);
    reads({ ...ROW, work: { ...MADE, short_title: "chemie" } });

    expect(await run()).toMatchObject({ end: "stopped", notice: { text: t("settling.pass.changed") } });
    expect(api.setWork).toHaveBeenCalledTimes(1);
  });

  it("takes a check found done, or running, for the one it asked for", async () => {
    vi.mocked(api.startDocumentCheck).mockRejectedValue(LOST);
    const owed = rowOf("a", { state: "check_owed" });
    reads({ ...owed, state: "ready", checked_run: "x5-new" });
    expect(await run(owed)).toEqual({ end: "done", workId: undefined });

    reads(owed);
    vi.mocked(api.startDocumentCheck).mockRejectedValueOnce(LOST).mockRejectedValueOnce(refusal("job_open"));
    reads({ ...owed, state: "checking" });
    expect(await run(owed)).toEqual({ end: "done", workId: undefined });
  });

  it("does not know where the row cannot be read either", async () => {
    vi.mocked(api.setWork).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockRejectedValue(LOST);

    expect(await run()).toMatchObject({ end: "unknown" });
    expect(api.setWork).toHaveBeenCalledTimes(1);
  });

  it("ends signed out where the token is taken no more, in a request or in the reading after one", async () => {
    vi.mocked(api.editDocument).mockRejectedValue(new ApiError("unauthorized", 401));
    expect(await run()).toMatchObject({ end: "signedOut" });

    vi.mocked(api.editDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("unauthorized", 401));
    expect(await run()).toMatchObject({ end: "signedOut" });
  });
});
