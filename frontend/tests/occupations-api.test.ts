import { afterEach, describe, expect, it, vi } from "vitest";

import { findOccupations, getOccupations, getOpenOccupations, reviewOccupation, setOccupation } from "@/api";

afterEach(() => vi.unstubAllGlobals());

describe("the requests of a document's occupations", () => {
  it("name the document, the link and what is decided", async () => {
    const asked = vi.fn<(path: string, init?: { method?: string; body?: string }) => Promise<Response>>(() =>
      Promise.resolve(new Response("{}", { status: 200 })),
    );
    vi.stubGlobal("fetch", asked);
    const choice = { specification_id: "p1", code: "90001", name: "Musterberuf", seen: [{ id: "l1", revision: 2 }], replaces: null };

    await getOccupations("d/1");
    await getOpenOccupations("d/1");
    await reviewOccupation("d/1", "l/1", { status: "rejected", revision: 2 });
    await setOccupation("d/1", choice);
    await findOccupations("Maß & Bau");

    expect(asked.mock.calls.map(([path, init]) => [init?.method ?? "GET", path, ...(init?.body ? [JSON.parse(init.body) as unknown] : [])])).toEqual([
      ["GET", "/api/v1/documents/d%2F1/occupations"],
      ["GET", "/api/v1/documents/d%2F1/occupations/open"],
      ["POST", "/api/v1/documents/d%2F1/occupations/l%2F1/review", { status: "rejected", revision: 2 }],
      ["PUT", "/api/v1/documents/d%2F1/occupations", choice],
      ["GET", "/api/v1/occupations?q=Ma%C3%9F+%26+Bau"],
    ]);
  });
});
