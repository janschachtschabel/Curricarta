// What the editors are asked before a pass begins (plan M4 A2; SettlingView.vue): whether rows with the same new work
// are the same document twice, and, before anything is frozen, whether it is to be, for good. What was asked about is
// what goes: where a row changes while its question stands, the question closes and nothing goes.
import { computed, shallowRef, watch } from "vue";

import type { SettlingRow } from "@/api";
import { isolate } from "@/bidi";
import { t } from "@/i18n/de";
import { changedParts } from "@/settlingChanges";
import type { Pass } from "@/settlingChoice";
import { lacks, newWorkKey, workToSend } from "@/settlingDraft";
import type { SettlingList } from "@/settlingList";
import type { SettlingPassState } from "@/settlingPass";

/** Chosen rows that would make the same new work. */
export interface SameWork {
  key: string;
  title: string;
  /** Each with what is told apart by: two readings of one document mostly have the same title. */
  rows: { row: SettlingRow; facts: string }[];
  /** Two of them have the same issuer and edition as well: they would get one IRI, and only one can be frozen. */
  oneOnly: boolean;
}

export type Question =
  | { kind: "twice"; rows: SettlingRow[]; groups: SameWork[] }
  | { kind: "freeze"; rows: SettlingRow[] }
  | { kind: "publish"; rows: [SettlingRow] };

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

  function sameWorks(rows: SettlingRow[]): SameWork[] {
    const groups = new Map<string, SameWork>();
    const editions = new Set<string>();
    for (const row of rows) {
      const draft = list.draftFor(row);
      const key = newWorkKey(row, draft);
      const work = workToSend(row, draft);
      if (key === null || !work || !("title" in work)) continue;
      const group = groups.get(key) ?? { key, title: work.title, rows: [], oneOnly: false };
      const { looked_at: looked, all } = row.statements;
      const place = list.group(row.state).findIndex((one) => one.id === row.id) + 1;
      const value = (part: "issuer" | "edition") => ((lacks(row, part) ? draft[part] : row[part]) ?? "").trim();
      const named = (part: "issuer" | "edition") => isolate(value(part) || t("settling.row.openValue"));
      const edition = JSON.stringify([key, value("issuer").toLowerCase(), value("edition").toLowerCase()]);
      if (editions.has(edition)) group.oneOnly = true;
      editions.add(edition);
      group.rows.push({ row, facts: t("settling.twice.facts", { issuer: named("issuer"), edition: named("edition"), looked, all, place }) });
      groups.set(key, group);
    }
    return [...groups.values()].filter((group) => group.rows.length > 1);
  }

  function start(kind: Pass): void {
    if (pass.running.value) return;
    const rows = list.chosenOf(kind);
    if (!rows.length) return list.say(t("settling.choose.nowFirst"));
    if (kind === "freeze") return ask({ kind, rows });
    const groups = sameWorks(rows);
    if (groups.length) ask({ kind: "twice", rows, groups });
    else void pass.run(kind, rows);
  }

  function askPublish(row: SettlingRow): void {
    if (!pass.running.value) ask({ kind: "publish", rows: [row] });
  }

  /** Yes; `left`: the rows that are the same document as another, chosen no more. */
  function confirm(left: readonly string[] = []): void {
    const asked = question.value;
    if (!asked) return;
    close();
    for (const id of left) list.choose(id, false);
    const rows = asked.rows.filter((row) => !left.includes(row.id));
    if (asked.kind === "publish") void pass.publish(asked.rows[0]);
    else void pass.run(asked.kind === "freeze" ? "freeze" : "check", rows);
  }

  watch(list.rows, (now) => {
    const known = new Map(now.map((row) => [row.id, row]));
    const stands = question.value?.rows.every((row) => {
      const same = known.get(row.id);
      return same && !changedParts(row, same).length;
    });
    if (stands !== false) return;
    close();
    list.say(t("settling.questionClosed"));
  });

  return { question: computed(() => question.value), start, askPublish, confirm, close };
}
