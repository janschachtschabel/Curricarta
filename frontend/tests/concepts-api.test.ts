import { afterEach, describe, expect, it, vi } from "vitest";

import {
  changeConcept,
  confirmProposals,
  getConcept,
  listProposals,
  mergeConcept,
  rejectProposals,
  reopenProposals,
  undoMerge,
} from "@/api";

function answering(body: unknown = {}) {
  const asked = vi.fn<(path: string, init?: { method?: string; body?: string }) => Promise<Response>>(() =>
    Promise.resolve(new Response(JSON.stringify(body))),
  );
  vi.stubGlobal("fetch", asked);
  return () => asked.mock.calls.map(([path, init]) => [init?.method ?? "GET", path, ...(init?.body ? [JSON.parse(init.body) as unknown] : [])]);
}

afterEach(() => vi.unstubAllGlobals());

const SEEN = [
  { id: "p1", revision: 2 },
  { id: "p2", revision: 1 },
];

describe("the requests of the editors' review of concepts", () => {
  it("list the open proposals from the start or past a key, so many at a time", async () => {
    const asked = answering();

    await listProposals({ after: null, limit: 20 });
    await listProposals({ after: "p9", limit: 50 });

    expect(asked()).toEqual([
      ["GET", "/api/v1/concepts/review?limit=20"],
      ["GET", "/api/v1/concepts/review?limit=50&after=p9"],
    ]);
  });

  it("read one concept and change the fields named, at the revision it was read at", async () => {
    const asked = answering();

    await getConcept("k/1");
    await changeConcept("k/1", 4, { label: "Spannung", granularity: null });

    expect(asked()).toEqual([
      ["GET", "/api/v1/concepts/k%2F1"],
      ["PATCH", "/api/v1/concepts/k%2F1", { revision: 4, label: "Spannung", granularity: null }],
    ]);
  });

  it("confirm, turn down and reopen proposals at the revisions they were seen at", async () => {
    const asked = answering();

    await confirmProposals(SEEN, { label: "Spannung", qualifier: "Elektrik", granularity: null });
    await rejectProposals(SEEN);
    await reopenProposals(SEEN);

    expect(asked()).toEqual([
      ["POST", "/api/v1/concepts/confirm", { proposals: SEEN, label: "Spannung", qualifier: "Elektrik", granularity: null }],
      ["POST", "/api/v1/concepts/reject", { concepts: SEEN }],
      ["POST", "/api/v1/concepts/reopen", { concepts: SEEN }],
    ]);
  });

  it("merge a concept into another, and take that back", async () => {
    const asked = answering();

    await mergeConcept(SEEN[0], "k1");
    await undoMerge({ id: "p1", revision: 3 });

    expect(asked()).toEqual([
      ["POST", "/api/v1/concepts/merge", { concept: SEEN[0], target: "k1" }],
      ["POST", "/api/v1/concepts/undo-merge", { concept: { id: "p1", revision: 3 } }],
    ]);
  });
});
