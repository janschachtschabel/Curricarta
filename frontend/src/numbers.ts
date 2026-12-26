// The three things a figure of the map can be (plan M4, "Zahlen"): a count, which may be 0 - counted, and there is
// none -, nothing counted, which is a dash and says why, and a share of too few to be one.
import { t } from "@/i18n/de";

export type Figure = { kind: "count"; value: number } | { kind: "uncounted"; reason: string } | { kind: "few" };

/** The count, or what `reason` says where there is none. */
export function counted(value: number): Figure;
export function counted(value: number | null, reason: string): Figure;
export function counted(value: number | null, reason = ""): Figure {
  return value === null ? notCounted(reason) : { kind: "count", value };
}

export const notCounted = (reason: string): Figure => ({ kind: "uncounted", reason });

export const tooFew = (): Figure => ({ kind: "few" });

export function figureText(figure: Figure): string {
  if (figure.kind === "count") return t("figures.count", { count: figure.value });
  return figure.kind === "few" ? t("figures.few") : t("figures.uncounted", { reason: figure.reason });
}
