import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { freezeAndPublish, publishRow } from "@/settlingFreeze";

import { documentOf } from "./documentFixtures";
import { pageOf, rowOf } from "./settlingFixtures";

const IRI = "https://example.org/kk/doc/de-nw/physik/msb/2019";
const refusal = (code: string, details = {}, status = 409) => new ApiError("server", status, code, "Refused.", details);
const LOST = new ApiError("network", 0);
const ROW = rowOf("a", { rights_status: "geschuetzt" });
const FROZEN = documentOf({ id: "a", iri: IRI, frozen_at: "2026-12-20T10:00:00Z" });
const PUBLISHED = { ...FROZEN, published_at: "2026-12-20T10:01:00Z" };

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "freezeDocument").mockResolvedValue(FROZEN);
  vi.spyOn(api, "publishDocument").mockResolvedValue(PUBLISHED);
  vi.spyOn(api, "listSettling").mockRejectedValue(new Error("not to be read"));
  vi.spyOn(api, "getDocument").mockRejectedValue(new Error("not to be read"));
  vi.spyOn(api, "listWorkDocuments").mockResolvedValue([]);
});

describe("a row frozen and published", () => {
  it("sends the check and the rights it was shown with, and takes no violations", async () => {
    expect(await freezeAndPublish(ROW)).toEqual({ end: "done", frozen: true });

    expect(api.freezeDocument).toHaveBeenCalledWith("a", false, "x5-a");
    expect(api.publishDocument).toHaveBeenCalledWith("a", "geschuetzt");
  });

  it("asks nothing of a row without a check to send", async () => {
    expect(await freezeAndPublish(rowOf("a", { checked_run: null }))).toMatchObject({ end: "stopped", frozen: false });
    expect(api.freezeDocument).not.toHaveBeenCalled();
  });

  it.each(["changed_since", "check_owed", "has_violations", "incomplete", "job_open", "no_iri_base"])(
    "stops at %s, publishes nothing and does not send again",
    async (code) => {
      vi.mocked(api.freezeDocument).mockRejectedValue(refusal(code, { checked_run: "x5-b" }));

      expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { explanation: refusalText(code) } });
      expect(api.freezeDocument).toHaveBeenCalledTimes(1);
      expect(api.publishDocument).not.toHaveBeenCalled();
    },
  );

  // two editors at the same rows: the refusal alone read as if nobody had frozen it
  it("says that another froze it meanwhile, and whether it is published by now", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(refusal("frozen"));
    vi.mocked(api.getDocument).mockResolvedValue(PUBLISHED);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { text: t("settling.pass.otherPublished") } });
    vi.mocked(api.getDocument).mockResolvedValue(FROZEN);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { text: t("settling.pass.otherFrozen") } });
    vi.mocked(api.getDocument).mockRejectedValue(LOST);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { text: t("settling.pass.otherFrozen") } });
    expect(api.publishDocument).not.toHaveBeenCalled();
  });

  it("leads to the edition that has its IRI, and gives the IRI where it finds none", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(refusal("iri_taken", { iri: IRI }));
    vi.mocked(api.listWorkDocuments).mockResolvedValue([documentOf({ id: "z", iri: IRI, title: "Physik 2019" })]);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", taken: { iri: IRI, id: "z", title: "Physik 2019" } });
    expect(api.listWorkDocuments).toHaveBeenCalledWith("w-a");

    // read, and none of its work's: another work has the short title
    vi.mocked(api.listWorkDocuments).mockResolvedValue([]);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", taken: { iri: IRI, id: null, otherWork: true } });
    vi.mocked(api.listWorkDocuments).mockRejectedValue(LOST);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", taken: { iri: IRI, id: null, otherWork: false } });
  });

  it("reads the row after a lost answer: frozen with its own check, it goes on", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockResolvedValue(pageOf([{ ...ROW, state: "frozen" }]));

    expect(await freezeAndPublish(ROW)).toEqual({ end: "done", frozen: true });
    expect(api.freezeDocument).toHaveBeenCalledTimes(1);
  });

  it("stops where it was frozen with another check, and publishes nothing", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockResolvedValue(pageOf([{ ...ROW, state: "frozen", checked_run: "x5-b" }]));

    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { text: t("settling.pass.changed") } });
    expect(api.publishDocument).not.toHaveBeenCalled();
  });

  it("does not send again where the row stands otherwise by now, with the same check", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockResolvedValue(pageOf([{ ...ROW, state: "check_owed" }]));

    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false, notice: { text: t("settling.pass.changed") } });
    expect(api.freezeDocument).toHaveBeenCalledTimes(1);
  });

  it("stops where the row is on the list no more", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockResolvedValue(pageOf([]));

    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: false });
    expect(api.publishDocument).not.toHaveBeenCalled();
  });

  it("sends once more where it was not frozen, and takes a frozen of the second for the first's", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValueOnce(LOST).mockRejectedValueOnce(refusal("frozen"));
    vi.mocked(api.listSettling)
      .mockResolvedValueOnce(pageOf([ROW]))
      .mockResolvedValueOnce(pageOf([{ ...ROW, state: "frozen" }]));

    expect(await freezeAndPublish(ROW)).toEqual({ end: "done", frozen: true });
    expect(vi.mocked(api.freezeDocument).mock.calls).toEqual([["a", false, "x5-a"], ["a", false, "x5-a"]]);
  });

  it("does not know where the row cannot be read, and publishes nothing", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValue(LOST);
    vi.mocked(api.listSettling).mockRejectedValue(LOST);

    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "unknown", frozen: false });
    expect(api.publishDocument).not.toHaveBeenCalled();
  });

  it("says a row frozen though its publication was refused", async () => {
    vi.mocked(api.publishDocument).mockRejectedValue(refusal("rights_changed"));

    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: true, notice: { explanation: refusalText("rights_changed") } });
    expect(api.publishDocument).toHaveBeenCalledTimes(1);
  });

  it("reads the document where the publication's answer was lost, and sends once more with the same rights", async () => {
    vi.mocked(api.publishDocument).mockRejectedValue(LOST);
    vi.mocked(api.getDocument).mockResolvedValueOnce(PUBLISHED);
    expect(await freezeAndPublish(ROW)).toEqual({ end: "done", frozen: true });
    expect(api.publishDocument).toHaveBeenCalledTimes(1);

    vi.mocked(api.getDocument).mockResolvedValue(FROZEN);
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "stopped", frozen: true });
    expect(vi.mocked(api.publishDocument).mock.calls.slice(1)).toEqual([["a", "geschuetzt"], ["a", "geschuetzt"]]);
  });

  it("ends signed out, a row frozen before it said so", async () => {
    vi.mocked(api.publishDocument).mockRejectedValue(new ApiError("unauthorized", 401));
    expect(await freezeAndPublish(ROW)).toMatchObject({ end: "signedOut", frozen: true });
  });
});

describe("a frozen row published by itself", () => {
  it("is only published", async () => {
    expect(await publishRow(ROW)).toEqual({ end: "done", frozen: true });
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(api.publishDocument).toHaveBeenCalledWith("a", "geschuetzt");
  });
});
