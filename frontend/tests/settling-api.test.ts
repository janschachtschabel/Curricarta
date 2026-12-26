import { beforeEach, describe, expect, it, vi } from "vitest";

import { editDocument, listSettling, setFacets, setWork } from "@/api";

const call = (at = 0) => vi.mocked(fetch).mock.calls[at] as [string, RequestInit];

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("{}", { status: 200 }))));
});

describe("the requests of the editors' list", () => {
  it("ask for the rows of one state, sending only what is given", async () => {
    await listSettling({ region: "DE-NW", sector: "", state: "ready", proposals: false, limit: 50, offset: 100 });

    expect(call()[0]).toBe("/api/v1/documents/settling?region=DE-NW&state=ready&proposals=false&limit=50&offset=100");
  });

  it("ask for chosen rows by their ids, each its own parameter", async () => {
    await listSettling({ documents: ["d1", "d2"] });

    expect(call()[0]).toBe("/api/v1/documents/settling?document=d1&document=d2");
  });

  it("send what was shown with a work, and with the issuer and the edition", async () => {
    await setWork("d1", { work_id: "w1" }, null);
    await editDocument("d1", { issuer: "MSB" }, { issuer: null, edition: "2019" });

    expect(JSON.parse(call(0)[1].body as string)).toEqual({ work_id: "w1", instead_of: null });
    expect(JSON.parse(call(1)[1].body as string)).toEqual({ issuer: "MSB", instead_of: { issuer: null, edition: "2019" } });
  });

  it("send nothing of what was shown where the caller names nothing", async () => {
    await setWork("d1", { work_id: "w1" });
    await editDocument("d1", { issuer: "MSB" });

    expect(JSON.parse(call(0)[1].body as string)).toEqual({ work_id: "w1" });
    expect(JSON.parse(call(1)[1].body as string)).toEqual({ issuer: "MSB" });
  });

  it("set a curriculum's facts with the revision they were shown at", async () => {
    await setFacets("d1", "spec1", { revision: 2, subject: "chemie" });

    expect([call()[0], call()[1].method]).toEqual(["/api/v1/documents/d1/facets/spec1", "PUT"]);
    expect(JSON.parse(call()[1].body as string)).toEqual({ revision: 2, subject: "chemie" });
  });
});
