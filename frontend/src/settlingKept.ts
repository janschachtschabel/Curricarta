// What the editors' list holds over a sign-in that ended (plan M4 A2; SettlingView.vue): the result of the pass it
// ended, what was written and not sent, and which rows are to be looked at. In memory alone, as the way back to the
// curricula (curriculaPlace.ts): for the same account when it is back, told once, and gone with a reload. Held as the
// page's own refs, since a pass may end just after its page went.
import type { Ref } from "vue";

import type { SettlingWork } from "@/api";
import type { ChangedPart } from "@/settlingChanges";
import type { RowNote } from "@/settlingChosen";
import type { PassResult } from "@/settlingPass";
import type { WrittenRows } from "@/settlingWritten";

export interface SettlingKept {
  entries: Readonly<Ref<WrittenRows>>;
  moved: Readonly<Ref<ReadonlyMap<string, ChangedPart[]>>>;
  marks: Readonly<Ref<ReadonlyMap<string, RowNote>>>;
  offers: Readonly<Ref<ReadonlyMap<string, SettlingWork>>>;
  result: Readonly<Ref<PassResult | null>>;
}

let kept: { account: string; of: SettlingKept } | null = null;

export function keepSettling(account: string | undefined, of: SettlingKept): void {
  kept = account === undefined ? null : { account, of };
}

export function takeSettling(account: string | undefined): SettlingKept | null {
  const of = kept && kept.account === account ? kept.of : null;
  kept = null;
  return of;
}
