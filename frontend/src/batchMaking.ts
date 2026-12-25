// The making of a batch, once (BatchStart.vue; plan M4v B5). Its answer may be lost with the batch made, and the
// browser repeats such a request by itself: so the account's batches are read before it is sent, and where it failed
// that way they are read again - one that was not there before, of as many sources, is this one. Tried again after a
// lost answer, it is looked for first: it may have come late. Where title or sources are others by then, it is named and
// nothing sent: whether there is to be another is the person's to say.
import { ApiError, listBatches, makeBatch, type Batch, type BatchAsk } from "@/api";
import { answerLost } from "@/answerLost";
import { sourceCount } from "@/batchWords";

/** No answer, and no list to look in: it may be made. */
export class MakingUnknown extends Error {}

/** One whose answer was lost was made after all, of another title or of other sources than are asked for now. */
export class MadeLate extends Error {
  constructor(readonly batch: Batch) {
    super("made late");
  }
}

/** What was sent, and the batches there were before it. */
interface Sent {
  before: ReadonlySet<string>;
  ask: BatchAsk;
}

const sameAsk = (one: BatchAsk, other: BatchAsk): boolean =>
  one.title === other.title && one.source_ids.length === other.source_ids.length && one.source_ids.every((id) => other.source_ids.includes(id));

const made = (batches: readonly Batch[], { before, ask }: Sent): Batch | undefined =>
  batches.find((batch) => batch.mine && !before.has(batch.id) && sourceCount(batch) === ask.source_ids.length);

export function useBatchMaking() {
  /** The one whose answer was lost. */
  let lost: Sent | null = null;

  /** The batch's id; else throws the refusal, or that it is not known. */
  return async function make(ask: BatchAsk): Promise<string> {
    const { batches } = await listBatches();
    const late = lost && made(batches, lost);
    if (lost && late) {
      if (sameAsk(ask, lost.ask)) return late.id;
      lost = null; // told of once
      throw new MadeLate(late);
    }
    const sent = { before: new Set(batches.map(({ id }) => id)), ask };
    try {
      return (await makeBatch(ask)).id;
    } catch (error) {
      const noAnswer = answerLost(error);
      // refused as one too many: by the repeat of a request that took the last place
      if (!noAnswer && !(error instanceof ApiError && error.code === "too_many_batches")) throw error;
      if (noAnswer) lost = sent;
      const now = await listBatches().catch(() => null);
      const found = now && made(now.batches, sent);
      if (found) return found.id;
      throw noAnswer && !now ? new MakingUnknown() : error;
    }
  };
}
