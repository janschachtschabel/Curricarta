// What the editors are asked before a pass begins (plan M4 A2; SettlingView.vue): whether rows of the same work, new or
// there, are the same document twice, and, before anything is frozen, whether it is to be, for good. What was asked
// about is what goes: where a row changes, or its edition is found frozen, while its question stands, the question
// closes and nothing goes.
import { computed, shallowRef, watch } from "vue";

import type { SettlingRow } from "@/api";
import { isolate } from "@/bidi";
import { messages, t } from "@/i18n/de";
import { changedParts } from "@/settlingChanges";
import type { Pass } from "@/settlingChoice";
import type { SettlingList } from "@/settlingList";
import type { SettlingPassState } from "@/settlingPass";
import { editionKey, namedAs, workKey } from "@/settlingTwins";
import { namesOf } from "@/settlingWords";

/** Chosen rows of the same work: those of one edition of it, or those that are each of another. */
export interface SameWork {
  key: string;
  title: string;
  /** Each with what is told apart by: two readings of one document mostly have the same title. */
  rows: { row: SettlingRow; facts: string }[];
  /** They have the same issuer and edition as well: they would get one IRI, and only one can be frozen. */
  oneOnly: boolean;
  /** Chosen as well, of another edition of the work: they go on whatever is said of these. */
  others: string;
}

export type Question =
  | { kind: "twice"; pass: Pass; rows: SettlingRow[]; groups: SameWork[] }
  | { kind: "freeze"; rows: SettlingRow[] }
  | { kind: "publish"; rows: [SettlingRow] };

function groupedBy<K>(rows: SettlingRow[], keyOf: (row: SettlingRow) => K): Map<K, SettlingRow[]> {
  const groups = new Map<K, SettlingRow[]>();
  for (const row of rows) groups.set(keyOf(row), [...(groups.get(keyOf(row)) ?? []), row]);
  return groups;
}

export function useSettlingQuestions(list: SettlingList, pass: SettlingPassState) {
  const question = shallowRef<Question | null>(null);

  function ask(asked: Question): void {
    question.value = asked;
    list.hold(true);
  }

  function close(): void {
    question.value = null;
    list.hold(false);
  }

  function told(row: SettlingRow): SameWork["rows"][number] {
    const draft = list.draftFor(row);
    const { looked_at: looked, all } = row.statements;
    const place = list.group(row.state).findIndex((one) => one.id === row.id) + 1;
    const named = (part: "issuer" | "edition") => isolate(namedAs(row, draft, part) || t("settling.row.openValue"));
    const facts = { issuer: named("issuer"), edition: named("edition"), looked, all, place, group: messages.settling.groups[row.state] };
    return { row, facts: t("settling.twice.facts", facts) };
  }

  function titleOfWork(row: SettlingRow): string {
    const { work } = list.draftFor(row);
    return (work.kind === "new" ? work.title : work.kind === "known" ? work.work.title : row.work?.title) ?? "";
  }

  /** A row that carries its IRI is no question: a copy of a frozen edition is of the same by right. */
  function sameWorks(rows: SettlingRow[]): SameWork[] {
    const works = groupedBy(
      rows.filter((row) => !row.named),
      (row) => workKey(row, list.draftFor(row)),
    );
    return [...works].flatMap(([key, ofWork]) => {
      if (key === null || ofWork.length < 2) return [];
      const title = titleOfWork(ofWork[0]);
      const editions = [...groupedBy(ofWork, (row) => editionKey(row, list.draftFor(row)))];
      const alike = editions.filter(([, same]) => same.length > 1);
      const single = editions.flatMap(([, same]) => (same.length > 1 ? [] : same));
      const groups = alike.map(([edition, same]) => {
        const others = namesOf(ofWork.filter((row) => !same.includes(row)));
        return { key: `${key}/${edition}`, title, rows: same.map(told), oneOnly: true, others };
      });
      return single.length > 1 ? [...groups, { key, title, rows: single.map(told), oneOnly: false, others: "" }] : groups;
    });
  }

  function goOn(kind: Pass, rows: SettlingRow[]): void {
    if (kind === "freeze") ask({ kind, rows });
    else void pass.run(kind, rows);
  }

  function start(kind: Pass): void {
    if (pass.running.value) return;
    const rows = list.chosenOf(kind);
    if (!rows.length) return list.say(t("settling.choose.nowFirst"));
    const groups = sameWorks(rows);
    if (groups.length) ask({ kind: "twice", pass: kind, rows, groups });
    else goOn(kind, rows);
  }

  function askPublish(row: SettlingRow): void {
    if (!pass.running.value) ask({ kind: "publish", rows: [row] });
  }

  /** Yes; `left`: the rows that are the same document as another, chosen no more. */
  function confirm(left: readonly string[] = []): void {
    const asked = question.value;
    if (!asked) return;
    close();
    if (asked.kind === "publish") return void pass.publish(asked.rows[0]);
    if (asked.kind === "freeze") return void pass.run("freeze", asked.rows);
    for (const { rows } of asked.groups) {
      const kept = rows.find(({ row }) => !left.includes(row.id));
      for (const { row } of rows) if (left.includes(row.id)) list.mark(row.id, { kind: "aside", title: kept?.row.title ?? null });
    }
    goOn(asked.pass, asked.rows.filter((row) => !left.includes(row.id)));
  }

  watch([list.rows, list.chosen], ([now, chosen]) => {
    const asked = question.value;
    if (!asked) return;
    const known = new Map(now.map((row) => [row.id, row]));
    const same = asked.rows.every((row) => {
      const found = known.get(row.id);
      return found && !changedParts(row, found).length;
    });
    // chosen no more though it is the same: its edition was found frozen meanwhile
    const taken = same && asked.kind !== "publish" && asked.rows.some(({ id }) => !chosen.has(id));
    if (same && !taken) return;
    close();
    list.say(t(taken ? "settling.questionTaken" : "settling.questionClosed"));
  });

  return { question: computed(() => question.value), start, askPublish, confirm, close };
}
