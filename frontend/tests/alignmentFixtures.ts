// The editors' review of alignments as the backend answers it (app/api/alignments.py, alignment_decisions.py), its
// wording and its ids the tests' own. `serve` keeps what waits as the server does: each answer is a fresh copy, a page
// follows on a key, and what a decision took is gone from the next reading.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, RouterView, type RouterHistory } from "vue-router";
import { vi } from "vitest";

import * as api from "@/api";
import type { Alignment, AlignmentCounts, AlignmentJob, AlignmentReviewItem, AlignmentRunState, AlignmentSystem, AuthorityEntry, ConceptAlignments, Introduction } from "@/api";
import AlignmentReviewView from "@/views/AlignmentReviewView.vue";

import { CV } from "./treeFixtures";

export const EXACT = CV + "rel_exactMatch";
export const CLOSE = CV + "rel_closeMatch";
export const BROAD = CV + "rel_broadMatch";
export const LABELS = { [EXACT]: "gleichwertig", [CLOSE]: "nahezu gleichwertig", [BROAD]: "Ziel ist breiter" };

const ADDRESS = {
  wikidata: "http://www.wikidata.org/entity/",
  gnd: "https://d-nb.info/gnd/",
  esco: "http://data.europa.eu/esco/skill/",
};

export function alignmentOf(id: string, label: string, changes: Partial<Alignment> = {}): Alignment {
  const system = changes.system ?? "wikidata";
  return {
    id,
    revision: 1,
    system,
    target: { iri: `${ADDRESS[system]}Q90000${id}`, label, version: "2026-12-01" },
    relation: CLOSE,
    origin: CV + "orig_rule",
    confidence: "middle",
    review_status: CV + "rev_proposed",
    ...changes,
  };
}

/** What an article of this title says, its words the tests' own. */
export const introductionOf = (title: string, changes: Partial<Introduction> = {}): Introduction => ({
  title,
  text: `${title} ist ein erfundenes Wort.`,
  url: `https://de.wikipedia.org/wiki/${encodeURIComponent(title.replaceAll(" ", "_"))}`,
  released_on: "2026-12-14",
  license: "CC BY-SA 4.0",
  license_url: "https://creativecommons.org/licenses/by-sa/4.0/deed.de",
  ...changes,
});

/** A proposal: the concept `k<id>`, called `label`, and the entry of that name. */
export function proposalOf(id: string, label: string, changes: Partial<AlignmentReviewItem> = {}): AlignmentReviewItem {
  const alignment = changes.alignment === undefined ? alignmentOf(id, `${label} (Eintrag)`) : changes.alignment;
  return {
    system: alignment?.system ?? "wikidata",
    concept: { id: `k${id}`, revision: 3, concept_class: "content", label, qualifier: "", definition: null },
    alignment,
    description: null,
    target_gone: false,
    introduction: null,
    ...changes,
  };
}

/** A case left open. */
export const caseOf = (id: string, label: string, changes: Partial<AlignmentReviewItem> = {}): AlignmentReviewItem =>
  proposalOf(id, label, { alignment: null, ...changes });

export const entryOf = (id: string, label: string, changes: Partial<AuthorityEntry> = {}): AuthorityEntry => ({
  id,
  kind: "item",
  label,
  description: null,
  code: null,
  ambiguous: false,
  version: "2026-12-01",
  introduction: null,
  ...changes,
});

/** What a concept is linked with, read at the concept. */
export const conceptWith = (id: string, label: string, alignments: Alignment[], introductions: Record<string, Introduction> = {}): ConceptAlignments => ({
  id,
  revision: 3,
  concept_class: "content",
  label,
  qualifier: "",
  definition: null,
  alignments,
  introductions,
});

export function jobOf(changes: Partial<AlignmentJob> = {}): AlignmentJob {
  return {
    kind: "align.run",
    status: "running",
    progress: null,
    error_code: null,
    job_id: null,
    created_at: "2026-12-24T09:00:00Z",
    finished_at: null,
    ...changes,
  };
}

const LOADED = { version: "2026-12-01", released_on: "2026-12-01", loaded_at: "2026-12-03T08:00:00Z" };
const NOT_LOADED = { version: null, released_on: null, loaded_at: null };

export function runOf(changes: Partial<AlignmentRunState> = {}): AlignmentRunState {
  return {
    enabled: true,
    closed: null,
    job: null,
    sources: [
      { source: "wikidata", ...LOADED },
      { source: "gnd", ...LOADED },
      { source: "esco", ...NOT_LOADED },
      { source: "kldb", ...NOT_LOADED },
      { source: "wikipedia", ...NOT_LOADED },
    ],
    ...changes,
  };
}

export interface Served {
  items: AlignmentReviewItem[];
  run: AlignmentRunState;
  due: number;
  /** Cases the model would be asked, all of Wikidata here: not the open ones, some of which it was asked already. */
  toAsk: number;
}

const keyOf = (item: AlignmentReviewItem) => item.alignment?.id ?? `${item.concept.id}.${item.system}`;

/** The key a page goes on past, as the server makes it, of the row with this number. */
export const placeKey = (id: string, system: AlignmentSystem = "wikidata"): string =>
  `0.00000000-0000-4000-8000-${id.replace(/\D/g, "").padStart(12, "0")}.${system}`;
const placeOf = ({ alignment, concept, system }: AlignmentReviewItem) => placeKey(alignment?.id ?? concept.id, system);

/** The server's answers; a test puts its own in place of one. */
export function serve(items: AlignmentReviewItem[], run: AlignmentRunState = runOf()): Served {
  const server: Served = { items, run, due: 0, toAsk: 1 };
  const taken = new Map<string, AlignmentReviewItem>();
  const revisions = new Map<string, number>();
  const next = (id: string, revision: number) => {
    revisions.set(id, revision + 1);
    return Promise.resolve({ id, revision: revision + 1 });
  };
  const take = (gone: (item: AlignmentReviewItem) => boolean) => {
    for (const item of server.items.filter(gone)) taken.set(keyOf(item), item);
    server.items = server.items.filter((item) => !gone(item));
  };
  vi.spyOn(api, "getAlignmentRun").mockImplementation(() => Promise.resolve(structuredClone(server.run)));
  vi.spyOn(api, "getAlignmentCounts").mockImplementation(() =>
    Promise.resolve(
      (["wikidata", "gnd", "esco"] as const).map((system): AlignmentCounts => {
        const own = server.items.filter((item) => item.system === system);
        const open = own.filter(({ alignment }) => !alignment).length;
        const gone = own.filter(({ alignment }) => alignment?.review_status === CV + "rev_confirmed").length;
        return { system, due: system === "wikidata" ? server.due : 0, to_ask: system === "wikidata" ? server.toAsk : 0, open, unreviewed: own.length - open - gone, target_gone: gone };
      }),
    ),
  );
  vi.spyOn(api, "listAlignments").mockImplementation(({ after, limit, system }) => {
    const own = server.items.filter((item) => !system || item.system === system);
    const at = own.findIndex((item) => placeOf(item) === after);
    const past = own.findIndex((item) => after === null || placeOf(item) > after);
    const from = at >= 0 ? at + 1 : past >= 0 ? past : own.length;
    const page = own.slice(from, from + limit);
    const more = own.length > from + limit;
    return Promise.resolve(
      structuredClone({ items: page, next: more ? placeOf(page[page.length - 1]) : null, relations: [EXACT, CLOSE, BROAD], labels: LABELS }),
    );
  });
  vi.spyOn(api, "reviewAlignment").mockImplementation((id, { status, revision }) => {
    if (status === "proposed") {
      const item = taken.get(id);
      if (item?.alignment) server.items = [{ ...item, alignment: { ...item.alignment, revision: revision + 1 } }, ...server.items];
    } else take((item) => item.alignment?.id === id);
    return next(id, revision);
  });
  vi.spyOn(api, "setAlignment").mockImplementation((conceptId, { system }) => {
    take((item) => item.concept.id === conceptId && item.system === system && !item.alignment);
    return Promise.resolve({ id: "new", revision: 1 });
  });
  vi.spyOn(api, "closeAlignmentCase").mockImplementation((conceptId, { system }) => {
    take((item) => item.concept.id === conceptId && item.system === system && !item.alignment);
    return Promise.resolve();
  });
  return server;
}

let shown: VueWrapper | null = null;

/** The page mounted under a router, in the document. */
export async function page(path = "/verknuepfungen", history: RouterHistory = createMemoryHistory()): Promise<VueWrapper> {
  const router = createRouter({
    history,
    routes: [
      { path: "/verknuepfungen", name: "alignments", component: AlignmentReviewView },
      { path: "/konzepte/:id", name: "concept", component: defineComponent({ render: () => h("p", "concept") }) },
      { path: "/elsewhere", name: "elsewhere", component: defineComponent({ render: () => h("p", "elsewhere") }) },
    ],
  });
  await router.push(path);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

export function leavePage(): void {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
}
