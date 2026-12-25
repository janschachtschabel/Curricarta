// The editors' decisions on a document's occupations (plan M3c F2; DocumentOccupation.vue): each sent at the revisions
// the section shows, which is read again after it, and said. Refused since somebody decided meanwhile, the section shows
// how it stands now beside the reason. One whose answer was lost is looked up before anything is told
// (conceptRefusals.ts): sent again it would be refused for what it did itself.
import { ref } from "vue";

import {
  getOccupations,
  reviewOccupation,
  setOccupation,
  type AtRevision,
  type OccupationLink,
  type OccupationName,
  type ReviewStatus,
  type TrainedSpecification,
} from "@/api";
import { isolate } from "@/bidi";
import { UnknownOutcome, codeOf, refusedBy, seen, useSending, type Refused } from "@/conceptRefusals";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { statusIri } from "@/reviewStatus";

/** Refused since something stands otherwise than shown. */
const OUTDATED: ReadonlySet<string> = new Set(["stale_revision", "no_specification"]);

/** Why the last decision did not go through, and at which specification. */
export interface OccupationRefused {
  specification: string;
  refused: Refused;
  attempt: number;
  /** Not known whether it took effect: looks again, and gives what the decision would have. */
  again?: () => Promise<string | null>;
}

/** `load` reads the section again. */
export function useOccupationDecisions(documentId: () => string, load: () => Promise<void>) {
  const busy = ref(false);
  const problem = ref<OccupationRefused | null>(null);
  const said = ref("");
  const send = useSending();
  let attempts = 0;

  /** The specification's links as they stand on the server. */
  async function linksNow(specification: string): Promise<OccupationLink[]> {
    const { specifications } = await getOccupations(documentId());
    return specifications.find(({ id }) => id === specification)?.links ?? [];
  }

  /** The link it is about once it went through; none where it did not. */
  async function decide(
    specification: string,
    words: string,
    act: (lookOnly: boolean) => Promise<AtRevision>,
    lookOnly = false,
  ): Promise<string | null> {
    if (busy.value) return null;
    busy.value = true;
    let done: string | null = null;
    try {
      done = (await act(lookOnly)).id;
      problem.value = null;
      await load();
      said.value = sayAnew(said.value, words);
    } catch (error) {
      const refused = refusedBy(error, t("occupations.failed"), { no_such_target: t("occupations.noSuchName") });
      const again = error instanceof UnknownOutcome ? () => decide(specification, words, act, true) : undefined;
      if (again) refused.again = () => again().then(() => null);
      if (OUTDATED.has(codeOf(error))) await load();
      said.value = "";
      problem.value = { specification, refused, attempt: ++attempts, again };
    }
    busy.value = false;
    return done;
  }

  function review({ id: at }: TrainedSpecification, { id, revision, occupation }: OccupationLink, status: ReviewStatus): Promise<string | null> {
    const look = async () => {
      const now = (await linksNow(at)).find((link) => link.id === id);
      return now && now.review_status === statusIri(status) ? seen(now) : null;
    };
    return decide(at, t(`occupations.said.${status}`, { name: isolate(occupation.name ?? occupation.code) }), (lookOnly) =>
      send(`${status} ${id}`, () => reviewOccupation(documentId(), id, { status, revision }), look, lookOnly),
    );
  }

  /** In place of the link `replaces`, or beside those there are. */
  function choose(specification: TrainedSpecification, { code, name }: OccupationName, replaces: string | null): Promise<string | null> {
    const { id: at, links } = specification;
    const before = new Map(links.map(({ id, revision }) => [id, revision]));
    const look = async () => {
      const now = await linksNow(at);
      // by the code: the server keeps all the forms of a name as one occupation, under the first it was given
      const confirmed = now.filter(({ occupation, review_status }) => occupation.code === code && review_status === statusIri("confirmed"));
      // one confirmed before keeps its revision: that the link to replace went tells it then
      const made =
        confirmed.find(({ id, revision }) => revision > (before.get(id) ?? 0)) ??
        (replaces === null ? undefined : confirmed.find(({ id }) => id !== replaces));
      const gone = now.every(({ id, review_status }) => id !== replaces || id === made?.id || review_status === statusIri("rejected"));
      return made && gone ? seen(made) : null;
    };
    const choice = { specification_id: at, code, name, seen: links.map(seen), replaces };
    return decide(at, t("occupations.said.set", { name: isolate(name) }), (lookOnly) =>
      send(`${at} ${code} ${name} ${replaces ?? ""}`, () => setOccupation(documentId(), choice), look, lookOnly),
    );
  }

  /** The reason goes with what it was about. */
  function forget(): void {
    problem.value = null;
  }

  return { busy, problem, said, acts: { review, choose, forget } };
}

export type OccupationActs = ReturnType<typeof useOccupationDecisions>["acts"];
