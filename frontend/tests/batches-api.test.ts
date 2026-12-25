import { afterEach, describe, expect, it, vi } from "vitest";

import { cancelBatch, getBatch, listBatches, makeBatch, releaseBatch, retryBatch } from "@/api";

const fetched = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(() => Promise.resolve(new Response("{}")));

afterEach(() => {
  vi.unstubAllGlobals();
  fetched.mockClear();
});

describe("the batches' routes", () => {
  it.each([
    ["a list", () => listBatches({ limit: 50, offset: 50 }), "/api/v1/batches?limit=50&offset=50", undefined, undefined],
    ["a batch", () => getBatch("b 1"), "/api/v1/batches/b%201?limit=50&offset=0", undefined, undefined],
    [
      "a page of its sources",
      () => getBatch("b1", { state: "failed", offset: 100 }),
      "/api/v1/batches/b1?state=failed&limit=50&offset=100",
      undefined,
      undefined,
    ],
    [
      "one made",
      () => makeBatch({ request_key: "k", title: "T", source_ids: ["s1"], sector: "school", regions: ["DE-NW"] }),
      "/api/v1/batches",
      "POST",
      { request_key: "k", title: "T", source_ids: ["s1"], sector: "school", regions: ["DE-NW"] },
    ],
    [
      "a release, with what was shown",
      () => releaseBatch("b1", { cap_tokens: 20, shown_rest_tokens: 0, price: "p" }),
      "/api/v1/batches/b1/release",
      "POST",
      { cap_tokens: 20, shown_rest_tokens: 0, price: "p" },
    ],
    ["a retry", () => retryBatch("b1"), "/api/v1/batches/b1/retry", "POST", undefined],
    ["a cancel", () => cancelBatch("b1"), "/api/v1/batches/b1/cancel", "POST", undefined],
  ])("ask for %s", async (_what, ask, path, method, body) => {
    vi.stubGlobal("fetch", fetched);

    await ask();

    const [asked, init] = fetched.mock.calls[0];
    expect(asked).toBe(path);
    expect(init?.method).toBe(method);
    expect(init?.body === undefined ? undefined : JSON.parse(init.body as string)).toEqual(body);
  });
});
