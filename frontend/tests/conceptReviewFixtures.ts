// The editors' review of concepts as the backend answers it (app/api/concept_proposals.py, concept_decisions.py), its
// wording the tests' own. `serve` keeps the open proposals as the server does: each answer is a fresh copy, a page
// follows on a key, and what a decision took is gone from the next reading.
import { vi } from "vitest";

import * as api from "@/api";
import type { Concept, ConceptProposal, ProposalGroup, SeenConcept } from "@/api";

import { OPERATOR, conceptOf } from "./interpretationFixtures";
import { CV } from "./treeFixtures";

export const TOPIC = CV + "gran_topic";
export const TERM = CV + "gran_concept";
const LABELS = { [TOPIC]: "Thema", [TERM]: "Begriff", [OPERATOR]: "messen" };

/** The ids of the server grow with time, and so do these. */
export const uuid = (at: number): string => `01900000-0000-7000-8000-${String(at).padStart(12, "0")}`;

export function proposalOf(at: number, label: string, changes: Partial<ConceptProposal> = {}): ConceptProposal {
  return {
    id: uuid(at),
    revision: 1,
    document_id: `d${at}`,
    label,
    language: "de",
    qualifier: "",
    granularity: TERM,
    origin: CV + "orig_model",
    confidence: "middle",
    links: 1,
    passages: [{ statement_id: `s${at}`, node_id: null, action_text: "messen", object_text: "die Spannung" }],
    ...changes,
  };
}

/** The proposals of `label`, one for each of `places`. */
export function groupOf(label: string, places: number[], changes: Partial<ProposalGroup> = {}): ProposalGroup {
  const proposals = places.map((at) => proposalOf(at, label));
  return { concept_class: "content", label, operator_iri: null, content: null, confirmed: null, proposals, count: proposals.length, ...changes };
}

/** A competency, its content as given. */
export function competencyOf(label: string, at: number, content: api.ConceptBrief, changes: Partial<ProposalGroup> = {}): ProposalGroup {
  const proposals = [proposalOf(at, label, { granularity: null })];
  return groupOf(label, [at], { concept_class: "competency", operator_iri: OPERATOR, content, proposals, ...changes });
}

export function conceptRead(id: string, label: string, changes: Partial<Concept> = {}): Concept {
  return {
    ...conceptOf(id, label, { state: "confirmed" }),
    revision: 1,
    definition: null,
    granularity: null,
    origin: CV + "orig_human",
    iri: `https://example.org/concept/${id}`,
    document_id: null,
    operator_iri: null,
    content: null,
    names: [],
    broader: [],
    merged_into: null,
    alignments: [],
    introductions: {},
    labels: { ...LABELS },
    ...changes,
  };
}

export interface Served {
  groups: ProposalGroup[];
  /** Takes the proposals named from the open ones. */
  take: (seen: SeenConcept[]) => void;
}

const keyOf = (group: ProposalGroup) => group.proposals[0]?.id ?? "";

/** The server's list, and its answers to the decisions; a test puts its own answer in place of one. */
export function serve(groups: ProposalGroup[]): Served {
  const server: Served = {
    groups,
    take(seen) {
      const taken = new Set(seen.map(({ id }) => id));
      server.groups = server.groups
        .map((group) => {
          const proposals = group.proposals.filter(({ id }) => !taken.has(id));
          return { ...group, proposals, count: group.count - (group.proposals.length - proposals.length) };
        })
        .filter((group) => group.proposals.length);
    },
  };
  const before = structuredClone(groups);
  vi.spyOn(api, "listProposals").mockImplementation(({ after, limit }) => {
    const rest = server.groups.filter((group) => after === null || keyOf(group) > after).sort((a, b) => (keyOf(a) < keyOf(b) ? -1 : 1));
    const page = structuredClone(rest.slice(0, limit));
    const named = page.flatMap((group) => group.proposals.map((one) => one.document_id));
    return Promise.resolve({
      groups: page,
      next: rest.length > limit ? keyOf(page[page.length - 1]) : null,
      documents: Object.fromEntries(named.map((id) => [id, `Lehrplan ${id}`])),
      granularities: [TERM, TOPIC],
      labels: { ...LABELS },
    });
  });
  vi.spyOn(api, "confirmProposals").mockImplementation((seen, fields) => {
    server.take(seen);
    return Promise.resolve(conceptRead(seen[0].id, fields.label, { ...fields, revision: seen[0].revision + 1 }));
  });
  vi.spyOn(api, "rejectProposals").mockImplementation((seen) => {
    server.take(seen);
    return Promise.resolve({ revisions: seen.map(({ id, revision }) => ({ id, revision: revision + 1 })) });
  });
  vi.spyOn(api, "reopenProposals").mockImplementation((seen) => {
    const back = before.filter((group) => group.proposals.some(({ id }) => seen.some((one) => one.id === id)));
    server.groups = [...server.groups, ...structuredClone(back)];
    return Promise.resolve({ revisions: seen.map(({ id, revision }) => ({ id, revision: revision + 1 })) });
  });
  vi.spyOn(api, "mergeConcept").mockImplementation((seen) => {
    server.take([seen]);
    return Promise.resolve(conceptRead(seen.id, "zusammengeführt", { state: "merged", revision: seen.revision + 1 }));
  });
  vi.spyOn(api, "undoMerge").mockImplementation((seen) =>
    Promise.resolve({ concept: conceptRead(seen.id, "getrennt", { state: "proposed", revision: seen.revision + 1 }), keeping: [] }),
  );
  return server;
}
