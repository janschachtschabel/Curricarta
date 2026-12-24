// A document's interpretation as the backend answers it (app/api/interpretation.py, interpretation_rows.py), its
// wording the tests' own. Each call gives a fresh object, as each answer of the server is one.
import { vi } from "vitest";

import * as api from "@/api";
import type { ConceptBrief, ConceptHit, ConceptLink, Decomposition, Interpretation, StatementInterpretation } from "@/api";

import { CV } from "./treeFixtures";

export const OPERATOR = "https://example.org/operators#messen";

export function interpretationOf(changes: Partial<Omit<Interpretation, "statements" | "titles">> & {
  statements?: Partial<Interpretation["statements"]>;
  titles?: Partial<Interpretation["titles"]>;
} = {}): Interpretation {
  return {
    enabled: true,
    closed: null,
    step: null,
    runs: [],
    ...changes,
    statements: { decomposed: 0, due: 0, cut: 0, unformed: 0, too_long: 0, stale: 0, unreviewed: 0, ...changes.statements },
    titles: { stale: 0, unreviewed: 0, ...changes.titles },
  };
}

export function conceptOf(id: string, label: string, changes: Partial<ConceptBrief> = {}): ConceptBrief {
  return { id, concept_class: "content", label, language: "de", qualifier: "", state: "proposed", ...changes };
}

export function linkOf(id: string, concept: ConceptBrief, changes: Partial<ConceptLink> = {}): ConceptLink {
  return {
    id,
    revision: 1,
    relation: "mentions",
    concept,
    mention_text: null,
    origin: CV + "orig_model",
    method: CV + "met_llm",
    review_status: CV + "rev_proposed",
    confidence: "middle",
    stale: false,
    applies: true,
    ...changes,
  };
}

export function decompositionOf(id: string, changes: Partial<Decomposition> = {}): Decomposition {
  return {
    id,
    revision: 3,
    action_text: "messen",
    operator_iri: OPERATOR,
    object_text: "die Spannung",
    condition_text: null,
    quality_criterion: null,
    development_qualifier: null,
    autonomy: null,
    knowledge_type: null,
    competence_dimension: null,
    checks: [],
    origin: CV + "orig_model",
    review_status: CV + "rev_proposed",
    confidence: "high",
    stale: false,
    applies: true,
    links: [linkOf("l1", conceptOf("k1", "Spannung"))],
    ...changes,
  };
}

export function readOf(changes: Partial<StatementInterpretation> = {}): StatementInterpretation {
  return { statement_id: "s1", decompositions: [decompositionOf("z1")], links: [], labels: { [OPERATOR]: "messen (Operator)" }, ...changes };
}

export function hitOf(id: string, label: string, changes: Partial<ConceptHit> = {}): ConceptHit {
  return { id, concept_class: "content", label, language: "de", qualifier: "", broader: null, confirmed: true, ...changes };
}

/** Nothing read of any row, no interpretation begun: for the tests of the pages it is only a part of. */
export function noInterpretation(): void {
  vi.spyOn(api, "getInterpretation").mockImplementation(() => Promise.resolve(interpretationOf()));
  vi.spyOn(api, "getStatementInterpretation").mockImplementation((_, id) =>
    Promise.resolve(readOf({ statement_id: id, decompositions: [] })),
  );
  vi.spyOn(api, "getNodeInterpretation").mockImplementation((_, id) => Promise.resolve({ node_id: id, links: [] }));
}
