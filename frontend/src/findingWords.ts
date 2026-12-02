// A document's findings in words (DocumentFindings.vue): what a rule found, in German where the page
// knows the rule - X5's checks and the reading of the model's answers, named alike at every stage that
// reads one (tests/findingWords.test.ts) -, a message the server says is German (SHACL's, where the
// shape gives one) as it is, any other as the server's English, to be quoted; where in its row a shape's finding
// stands, its path in words (plan M3a L); and the row it is about, with the tree's row where it has one (plan M1
// 9.10, Paket 9d2 P3) - a value's its holder's (plan M3a F2) -, or the entry of the document's page it is about (plan
// M3a L).
import type { DocumentFinding, FindingSeverity } from "@/api";
import { isolate } from "@/bidi";
import type { RowKey } from "@/documentTree";
import { entryAnchor } from "@/entryAnchor";
import { messages, t } from "@/i18n/de";
import { word } from "@/registerWords";

/** A finding's pill by what its severity means (style.css, .status-badge). */
export const SEVERITY_TONES: Readonly<Record<FindingSeverity, string>> = {
  violation: "error",
  warning: "warning",
  info: "neutral",
};

/** In the gravest-first order the server lists them. */
export const SEVERITIES: readonly FindingSeverity[] = ["violation", "warning", "info"];

const RULES: Readonly<Record<string, string>> = messages.documents.findings.rules;
const KINDS: Readonly<Record<string, string>> = messages.documents.findings.kinds;
const PROPERTIES: Readonly<Record<string, string>> = messages.documents.findings.properties;
/** The second layer's values: a finding keeps one as its focus and names the row that holds it. */
const VALUE_KINDS: ReadonlySet<string> = new Set(["level_assignment", "time_span", "workload"]);

/** What the finding says, and `lang` "en" where it is the server's English. */
export function findingText(finding: DocumentFinding): { text: string; lang?: "en" } {
  const [stage, name] = finding.rule.split(".", 2);
  if (/^x\d$/.test(stage) && name && Object.hasOwn(RULES, name)) {
    return { text: t(`documents.findings.rules.${name}`) };
  }
  if (finding.message_lang === "de") return { text: finding.message };
  return { text: finding.message, lang: "en" };
}

// the steps of a path: a slash before a CURIE or a full IRI - not one within an IRI the child could not shorten
const STEP = /\/(?=\^?(?:[a-z]+:[A-Za-z]|https?:\/\/))/;

// a property of the path by its word, an inverse one ("^cur:represents") so said, one without a word by its local name
function propertyWords(step: string): string {
  const name = step.replace(/^\^/, "");
  const said = Object.hasOwn(PROPERTIES, name) ? PROPERTIES[name] : name.split(/[#/:]/).pop() || name;
  return step.startsWith("^") ? t("documents.findings.inverse", { property: said }) : said;
}

/**
 * Where in its row a shape's finding stands: its path from the row down (`cur:applicability/cur:educationSector`) in
 * words; none where it names no property, or is no shape's - another stage's path is a place in a model's answer.
 */
export function findingPath(finding: DocumentFinding): string | null {
  if (!finding.rule.startsWith("shacl.") || !finding.path) return null;
  const steps = finding.path.split(STEP).map(propertyWords);
  return t("documents.findings.at", { path: steps.join(t("documents.findings.pathStep")) });
}

// A statement always has its wording: without one it is gone - a repair of its package dropped it before X6
// took the findings on it along (Paket 9d3), or the list was read while it went.
function goneStatement(finding: DocumentFinding): boolean {
  return finding.focus.kind === "statement" && finding.focus.label === null;
}

/** A row by its kind and its wording or title, set apart, where it has one. */
function rowText(kind: string, label: string | null): string {
  return label ? t("documents.findings.about", { kind, label: isolate(label) }) : kind;
}

/** The row a finding is about: its kind, its wording or title set apart, the work package it names; a
 * statement no longer there said so; a value by its kind and its holder - gone where it has none. */
export function focusText(finding: DocumentFinding): string {
  const { kind, label, holder_kind: holder } = finding.focus;
  let what: string;
  if (VALUE_KINDS.has(kind)) {
    what = holder === null
      ? t("documents.findings.valueGone")
      : t("documents.findings.valueAt", { value: word(KINDS, kind), holder: rowText(word(KINDS, holder), label) });
  } else {
    what = rowText(goneStatement(finding) ? t("documents.findings.statementGone") : word(KINDS, kind), label);
  }
  return finding.unit ? t("documents.findings.inUnit", { what, unit: finding.unit }) : what;
}

/** The tree's row a finding is about: a node's or a statement's - a value's holder's -; none for what has no
 * row (an anchor, the document, a specification's value, a value gone …). */
export function findingRow(finding: DocumentFinding): RowKey | null {
  const { kind, id, holder_kind: holderKind, holder_id: holderId, placed_node_id: placed } = finding.focus;
  if (goneStatement(finding)) return null; // no row to lead to
  if (placed) return `node:${placed}`; // a placement's, or a value's at one: its node's (plan M3a K)
  const [rowKind, rowId] = VALUE_KINDS.has(kind) ? [holderKind, holderId] : [kind, id];
  return (rowKind === "node" || rowKind === "statement") && rowId !== null ? `${rowKind}:${rowId}` : null;
}

/** The section of the document's page that shows each kind of entry, by its heading's id. */
const SECTIONS: Readonly<Record<string, string>> = {
  specification: "document-scope",
  frame_part: "document-rules",
  assessment: "document-assessments",
};

/** The entry of the document's page a finding is about - a specification, rule or assessment, a value's or context's
 * holder -: its heading's id, and its section's, for an entry not there (any more); none for what has no entry: a
 * row of the tree, a frame part that is no rule - which alone has a wording -, the document, a value gone. */
export function findingEntry(finding: DocumentFinding): { id: string; section: string } | null {
  const { kind, id, label, holder_kind: holderKind, holder_id: holderId } = finding.focus;
  const [entryKind, entryId] = holderKind !== null && holderId !== null ? [holderKind, holderId] : [kind, id];
  if (!Object.hasOwn(SECTIONS, entryKind) || (entryKind === "frame_part" && label === null)) return null;
  return { id: entryAnchor(entryId), section: SECTIONS[entryKind] };
}
