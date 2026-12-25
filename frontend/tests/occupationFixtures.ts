// A document's occupations as the backend answers them (app/api/occupations.py): names and codes are the tests' own,
// each answer is a fresh copy.
import { vi } from "vitest";

import * as api from "@/api";
import type { DocumentOccupations, OccupationLink, TrainedSpecification, Wording } from "@/api";

import { CV } from "./treeFixtures";

export const PROPOSED = CV + "rev_proposed";
export const CONFIRMED = CV + "rev_confirmed";
export const REJECTED = CV + "rev_rejected";

export function occupationLinkOf(id: string, name: string, changes: Partial<OccupationLink> = {}): OccupationLink {
  return {
    id,
    revision: 1,
    occupation: { id: `o-${id}`, name, code: "90001", version: "2026" },
    mention_text: name,
    origin: CV + "orig_rule",
    review_status: PROPOSED,
    confidence: "middle",
    alignments: [],
    ...changes,
  };
}

export function trainedOf(id: string, links: OccupationLink[] = [], changes: Partial<TrainedSpecification> = {}): TrainedSpecification {
  return { id, title: "Rahmenlehrplan Musterberuf", field_text: "Musterberuf", links, ...changes };
}

/** The server's answers from `held`, which a test changes as another would; decisions change it as the server does. */
export function serveOccupations(specifications: TrainedSpecification[], directory: string | null = "2026", wording: Wording = "full"): DocumentOccupations {
  const held: DocumentOccupations = { directory, wording, specifications };
  const linksOf = () => held.specifications.flatMap(({ links }) => links);
  vi.spyOn(api, "getOccupations").mockImplementation(() => Promise.resolve(structuredClone(held)));
  vi.spyOn(api, "getOpenOccupations").mockImplementation(() => Promise.resolve([]));
  vi.spyOn(api, "findOccupations").mockImplementation(() =>
    Promise.resolve([
      { code: "90002", name: "Mustermechaniker/in", version: "2026" },
      { code: "90002", name: "Mustermechaniker/in (Anlagen)", version: "2026" },
    ]),
  );
  vi.spyOn(api, "reviewOccupation").mockImplementation((_, id, { status }) => {
    const link = linksOf().find((one) => one.id === id)!;
    link.revision += 1;
    link.review_status = `${CV}rev_${status}`;
    return Promise.resolve({ id, revision: link.revision });
  });
  vi.spyOn(api, "setOccupation").mockImplementation((_, { specification_id, code, name, replaces }) => {
    const { links } = held.specifications.find(({ id }) => id === specification_id)!;
    const replaced = links.find(({ id }) => id === replaces);
    if (replaced) Object.assign(replaced, { revision: replaced.revision + 1, review_status: REJECTED });
    const made = occupationLinkOf("new", name, { origin: CV + "orig_human", confidence: null, mention_text: null, review_status: CONFIRMED, revision: 2 });
    made.occupation.code = code;
    links.push(made);
    return Promise.resolve({ id: "new", revision: 2 });
  });
  return held;
}
