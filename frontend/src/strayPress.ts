// A button that came in another's place - a dialog's over the one that opened it, one after the other in a section -
// takes no press meant for what stood there before: none of a double click, none for a moment
// (DocumentPublication.vue, SourceRights.vue).

/** Longer than two clicks of one double click are apart. */
const SETTLE_MS = 600;

export function useStrayPress() {
  let since = -Infinity;
  return {
    /** Something came in another's place just now. */
    replaced: (): void => {
      since = performance.now();
    },
    stray: (event?: MouseEvent): boolean => (event?.detail ?? 0) > 1 || performance.now() - since < SETTLE_MS,
  };
}
