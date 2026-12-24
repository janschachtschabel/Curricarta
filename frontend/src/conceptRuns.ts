// What runs step by step in the editors' review of concepts (plan M3b H2): merges and their undoing, one request a
// proposal. The page asks before it is left meanwhile; left, or told to stop, each ends after the request under way.
import { onBeforeUnmount, reactive, ref } from "vue";

export interface Run {
  kind: "merge" | "undo";
  done: number;
  /** As it began, whatever the list shows by now. */
  readonly total: number;
  /** Nothing more is sent. */
  stopped: boolean;
}

export function useRuns() {
  const running = ref<Run[]>([]);
  let left = false;

  function begin(kind: Run["kind"], total: number): Run {
    const run = reactive<Run>({ kind, done: 0, total, stopped: false });
    running.value.push(run);
    return run;
  }

  function end(run: Run): void {
    running.value = running.value.filter((one) => one !== run);
  }

  onBeforeUnmount(() => {
    left = true;
    for (const run of running.value) run.stopped = true;
  });

  /** `left`: the page is gone, and with it whom to tell. */
  return { running, begin, end, left: () => left };
}

export type Runs = ReturnType<typeof useRuns>;
