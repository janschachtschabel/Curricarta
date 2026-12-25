import { afterEach, describe, expect, it, vi } from "vitest";

import {
  findConcepts,
  getInterpretation,
  getNextInterpretation,
  getNodeInterpretation,
  getStatementInterpretation,
  linkConcept,
  proposeConcept,
  reviewInterpretation,
  startInterpretation,
} from "@/api";

function answering(body: unknown = {}) {
  const asked = vi.fn<(path: string, init?: { method?: string; body?: string }) => Promise<Response>>(() =>
    Promise.resolve(new Response(JSON.stringify(body))),
  );
  vi.stubGlobal("fetch", asked);
  return asked;
}

afterEach(() => vi.unstubAllGlobals());

describe("the interpretation's requests", () => {
  it("start it, read how far it is, and read one row of it, by the document's address", async () => {
    const asked = answering();

    await startInterpretation("d/1");
    await getInterpretation("d1");
    await getStatementInterpretation("d1", "s1");
    await getNodeInterpretation("d1", "a");
    await getNextInterpretation("d1", "stale", null);
    await getNextInterpretation("d1", "held", "s1");

    expect(asked.mock.calls.map(([path, init]) => [init?.method ?? "GET", path])).toEqual([
      ["POST", "/api/v1/documents/d%2F1/interpretation"],
      ["GET", "/api/v1/documents/d1/interpretation"],
      ["GET", "/api/v1/documents/d1/interpretation/statements/s1"],
      ["GET", "/api/v1/documents/d1/interpretation/nodes/a"],
      ["GET", "/api/v1/documents/d1/interpretation/next?kind=stale"],
      ["GET", "/api/v1/documents/d1/interpretation/next?kind=held&after=s1"],
    ]);
  });

  it("review rows at the revision they were read at, and link a concept in place of a link", async () => {
    const asked = answering();

    await reviewInterpretation("d1", "confirmed", [{ kind: "decomposition", id: "z1", revision: 3 }]);
    await linkConcept("d1", { kind: "decomposition", id: "z1" }, "k2", { id: "l1", revision: 1 });

    expect(asked.mock.calls.map(([path, init]) => [init?.method, path, JSON.parse(init?.body ?? "null")])).toEqual([
      ["POST", "/api/v1/documents/d1/interpretation/review", { status: "confirmed", items: [{ kind: "decomposition", id: "z1", revision: 3 }] }],
      [
        "PUT",
        "/api/v1/documents/d1/interpretation/links",
        { holder: { kind: "decomposition", id: "z1" }, concept_id: "k2", replaces: { id: "l1", revision: 1 } },
      ],
    ]);
  });

  it("link a passage to what a label names, in place of a link or of none", async () => {
    const asked = answering({ id: "l9" });

    await proposeConcept("d/1", { kind: "node", id: "a" }, "Strom (Gewässer)", null);
    const linked = await proposeConcept("d1", { kind: "statement", id: "s1" }, "Strom", { id: "l1", revision: 2 });

    expect(linked).toEqual({ id: "l9" });
    expect(asked.mock.calls.map(([path, init]) => [init?.method, path, JSON.parse(init?.body ?? "null")])).toEqual([
      [
        "POST",
        "/api/v1/documents/d%2F1/interpretation/concepts",
        { holder: { kind: "node", id: "a" }, label: "Strom (Gewässer)", replaces: null },
      ],
      [
        "POST",
        "/api/v1/documents/d1/interpretation/concepts",
        { holder: { kind: "statement", id: "s1" }, label: "Strom", replaces: { id: "l1", revision: 2 } },
      ],
    ]);
  });

  it("look concepts up by the words, with the document's proposals and of one class", async () => {
    const asked = answering([]);

    await findConcepts("Maß & Zahl", { documentId: "d1", conceptClass: "content", limit: 20 });

    const url = new URL(asked.mock.calls[0]?.[0] ?? "", "http://example.org");
    expect(url.pathname).toBe("/api/v1/concepts");
    expect(Object.fromEntries(url.searchParams)).toEqual({ q: "Maß & Zahl", limit: "20", document_id: "d1", concept_class: "content" });
  });
});
