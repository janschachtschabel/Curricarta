<script setup lang="ts">
/** The rows of one state of the editors' list (plan M4 A2; SettlingView.vue), with how many there are and the way to more. */
import { computed, useId } from "vue";

import type { SettlingRow as Row, SettlingState } from "@/api";
import SettlingRow from "@/components/SettlingRow.vue";
import { messages, t } from "@/i18n/de";
import { passOf } from "@/settlingChoice";
import type { SettlingList } from "@/settlingList";
import type { Running } from "@/settlingPass";
import { noteText } from "@/settlingWords";

const props = defineProps<{ state: SettlingState; list: SettlingList; running: Running | null }>();
const emit = defineEmits<{ publish: [row: Row]; refresh: [row: Row, said: string] }>();

const id = useId();
const rows = computed(() => props.list.group(props.state));
const total = computed(() => props.list.totals.value[props.state]);
const chosen = computed(() => props.list.chosen.value);
const iriBase = computed(() => props.list.iriBase.value);
const locked = computed(() => props.running !== null);
const reading = computed(() => props.list.loading.value);

function turnOf(row: Row): "working" | "queued" | null {
  if (props.running?.now.id === row.id) return "working";
  return props.running?.pass === passOf(row) && chosen.value.has(row.id) ? "queued" : null;
}

function more(): void {
  if (!locked.value && !reading.value) void props.list.more(props.state);
}
</script>

<template>
  <section class="settling-group" :aria-labelledby="id">
    <h3 :id="id">{{ messages.settling.groups[state] }}</h3>
    <p class="settling-group__hint">{{ messages.settling.hints[state] }}</p>
    <ul class="settling-group__rows">
      <SettlingRow
        v-for="(row, at) in rows"
        :key="row.id"
        :row="row"
        :place="at + 1"
        :draft="list.draftFor(row)"
        :written="list.writtenFor(row.id)"
        :notes="list.notesOf(row).map(noteText)"
        :offered="list.offers.value.get(row.id)"
        :chosen="chosen.has(row.id)"
        :may-choose="list.mayChoose(row)"
        :iri-base="iriBase"
        :moved="list.moved.value.get(row.id) ?? null"
        :turn="turnOf(row)"
        :locked="locked"
        @choose="list.choose(row.id, $event)"
        @draft="list.setDraft(row, $event)"
        @reset="list.dropDraft(row.id)"
        @publish="emit('publish', row)"
        @refresh="emit('refresh', row, $event)"
      />
    </ul>
    <div v-if="total > rows.length" class="settling-group__foot">
      <p>{{ t("settling.shown", { shown: rows.length, total }) }}</p>
      <button type="button" class="btn secondary btn-sm" :aria-disabled="locked || reading || undefined" @click="more">{{ t("settling.more") }}</button>
    </div>
  </section>
</template>

<style scoped>
.settling-group {
  display: grid;
  gap: var(--space-1);
}

.settling-group h3,
.settling-group p {
  margin: 0;
}

.settling-group__hint {
  max-width: var(--reading-width);
  color: var(--text-muted);
}

.settling-group__rows {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}

.settling-group__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}
</style>
