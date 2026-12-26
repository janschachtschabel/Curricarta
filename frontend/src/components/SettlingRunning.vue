<script setup lang="ts">
/** A pass under way (plan M4 A2; settlingPass.ts): how far it is, which row it is at, and the way to end it after that. */
import { t } from "@/i18n/de";
import type { Running } from "@/settlingPass";
import { spokenTitle } from "@/settlingWords";

defineProps<{ running: Running }>();
const emit = defineEmits<{ stop: [] }>();
</script>

<template>
  <div class="card settling-running">
    <label for="settling-progress">{{ t(`settling.pass.${running.pass}`, { done: running.done, total: running.total }) }}</label>
    <progress id="settling-progress" :value="running.done" :max="running.total" />
    <p>{{ t("settling.pass.now", { title: spokenTitle(running.now) }) }}</p>
    <button v-if="running.total > 1" type="button" class="btn secondary" data-test="stop" :aria-disabled="running.stopping || undefined" @click="emit('stop')">
      <template v-if="running.stopping">{{ t("settling.pass.stopping") }}</template>
      <template v-else>{{ t("settling.pass.stop") }}</template>
    </button>
  </div>
</template>

<style scoped>
.settling-running {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  margin-block: var(--space-2);
  overflow-wrap: anywhere;
}

.settling-running p {
  margin: 0;
}

.settling-running progress {
  inline-size: min(100%, 30rem);
}
</style>
