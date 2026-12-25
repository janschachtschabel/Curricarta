import { afterEach, describe, expect, it, vi } from "vitest";

import {
  closeAlignmentCase,
  findEntries,
  getAlignmentCounts,
  getAlignmentRun,
  getConceptAlignments,
  listAlignments,
  reviewAlignment,
  setAlignment,
  startAlignment,
} from "@/api";

function answering(body: unknown = {}, status = 200) {
  const asked = vi.fn<(path: string, init?: { method?: string; body?: string }) => Promise<Response>>(() =>
    Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status })),
  );
  vi.stubGlobal("fetch", asked);
  return () => asked.mock.calls.map(([path, init]) => [init?.method ?? "GET", path, ...(init?.body ? [JSON.parse(init.body) as unknown] : [])]);
}

afterEach(() => vi.unstubAllGlobals());

describe("the requests of the editors' review of alignments", () => {
  it("ask how a run stands, and what there is to do apart from it", async () => {
    const asked = answering();

    await getAlignmentRun();
    await getAlignmentCounts();

    expect(asked()).toEqual([
      ["GET", "/api/v1/alignments/run"],
      ["GET", "/api/v1/alignments/counts"],
    ]);
  });

  it("start a run by rule or by the model, and tell a new one from the one that was open", async () => {
    const asked = answering({ kind: "align.run" }, 202);
    expect(await startAlignment(false)).toEqual({ job: { kind: "align.run" }, started: true });
    expect(asked()).toEqual([["POST", "/api/v1/alignments/run", { model: false }]]);

    const again = answering({ kind: "align.run" }, 200);
    expect(await startAlignment(true)).toEqual({ job: { kind: "align.run" }, started: false });
    expect(again()).toEqual([["POST", "/api/v1/alignments/run", { model: true }]]);
  });

  it("list what waits from the start or past a key, of all systems or of one", async () => {
    const asked = answering();

    await listAlignments({ after: null, limit: 20, system: null });
    await listAlignments({ after: "3.p9.gnd", limit: 50, system: "gnd" });

    expect(asked()).toEqual([
      ["GET", "/api/v1/alignments/review?limit=20"],
      ["GET", "/api/v1/alignments/review?limit=50&after=3.p9.gnd&system=gnd"],
    ]);
  });

  it("decide on an alignment, set one by hand and close a case, each at the revisions seen", async () => {
    const asked = answering({}, 200);
    await reviewAlignment("a/1", { status: "confirmed", revision: 2, concept: { id: "k1", revision: 3 }, relation: "r" });
    await setAlignment("k/1", { system: "esco", entry_id: "http://data.europa.eu/esco/skill/0", relation: "r", revision: 3 });
    expect(asked()).toEqual([
      ["POST", "/api/v1/alignments/a%2F1/review", { status: "confirmed", revision: 2, concept: { id: "k1", revision: 3 }, relation: "r" }],
      ["POST", "/api/v1/concepts/k%2F1/alignments", { system: "esco", entry_id: "http://data.europa.eu/esco/skill/0", relation: "r", revision: 3 }],
    ]);

    const closing = answering(null, 204);
    await closeAlignmentCase("k/1", { system: "gnd", revision: 3 });
    expect(closing()).toEqual([["POST", "/api/v1/concepts/k%2F1/alignments/close", { system: "gnd", revision: 3 }]]);
  });

  it("read what a concept or an occupation is linked with", async () => {
    const asked = answering({});
    await getConceptAlignments("k/1");
    expect(asked()).toEqual([["GET", "/api/v1/concepts/k%2F1/alignments"]]);
  });

  it("look up entries, of ESCO the occupations for an occupation and the skills for a competency", async () => {
    const asked = answering([]);

    await findEntries("wikidata", "Maß & Zahl", "content");
    await findEntries("esco", "messen", "competency");
    await findEntries("esco", "Elektro", "occupation");

    expect(asked()).toEqual([
      ["GET", "/api/v1/authority/wikidata?q=Ma%C3%9F+%26+Zahl"],
      ["GET", "/api/v1/authority/esco?q=messen&kind=skill"],
      ["GET", "/api/v1/authority/esco?q=Elektro&kind=occupation"],
    ]);
  });
});
