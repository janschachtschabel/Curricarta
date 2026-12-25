<script setup lang="ts">
import { computed, ref } from "vue";

const props = defineProps<{
  title: string;
  body?: string;
  /**
   * The heading's level. 3 where the empty state sits in a section with a
   * heading of its own: at 2 the outline showed "nothing found" as a section
   * beside the one it belongs to (old app, audit 2026-09-26, E-104).
   */
  level?: 2 | 3;
}>();

const titleElement = ref<HTMLElement | null>(null);
defineExpose({ /** Brings the keyboard to the title, where this came in place of what it rested on. */ focus: () => titleElement.value?.focus() });

const heading = computed(() => (props.level === 3 ? "h3" : "h2"));
</script>

<template>
  <div class="empty">
    <component :is="heading" ref="titleElement" class="empty__title" tabindex="-1">{{ title }}</component>
    <p v-if="body" class="empty__body">{{ body }}</p>
    <slot />
  </div>
</template>

<style scoped>
.empty {
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  padding: var(--space-4);
  text-align: center;
  color: var(--text-muted);
}
.empty__title {
  margin: 0 0 var(--space-1);
  color: var(--text);
}
.empty__body {
  margin: 0 0 var(--space-2);
}
</style>
