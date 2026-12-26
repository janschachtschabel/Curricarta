import { afterEach, describe, expect, it, vi } from "vitest";

import { getCoverage, getDocumentFacets, listKnownPlans, pageDocuments, setDocumentFacets } from "@/api";

const asked: { url: string; init?: RequestInit }[] = [];

function serve(body: unknown): void {
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    asked.push({ url, init });
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }));
  });
}

afterEach(() => {
  asked.length = 0;
  vi.unstubAllGlobals();
});

describe("the map's routes", () => {
  it("asks for the table with the filters set alone", async () => {
    serve({});
    await getCoverage({ sector: "school", stage: "primary", school_form: "" });
    expect(asked[0].url).toBe("/api/v1/coverage?sector=school&stage=primary");
  });

  it("asks for a cell's list and for what the register knows of it by the same names", async () => {
    serve({});
    await pageDocuments({ mapped: true, sector: "school", region: "DE-BY", subject: "physik", superseded: true });
    await listKnownPlans({ sector: "school", region: "DE-BY", subject: "physik" }, { offset: 50 });
    expect(asked.map(({ url }) => url)).toEqual([
      "/api/v1/documents/page?mapped=true&sector=school&region=DE-BY&subject=physik&superseded=true&limit=50&offset=0",
      "/api/v1/coverage/register?sector=school&region=DE-BY&subject=physik&limit=50&offset=50",
    ]);
  });

  it("reads and sets what a document's curricula are counted by", async () => {
    serve([]);
    await getDocumentFacets("d/1");
    await setDocumentFacets("d1", "sp1", { revision: null, subject: "none" });
    expect(asked[0].url).toBe("/api/v1/documents/d%2F1/facets");
    expect([asked[1].url, asked[1].init?.method, asked[1].init?.body]).toEqual([
      "/api/v1/documents/d1/facets/sp1", "PUT", JSON.stringify({ revision: null, subject: "none" }),
    ]);
  });
});
