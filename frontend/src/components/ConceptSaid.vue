<script setup lang="ts">
/**
 * What the last decision did (plan M3b H2; ConceptReviewView.vue), at the viewport's end: its entry went from the list,
 * and the way back stands below it. Two lines at most, a longer text opened by its button - it holds the names of
 * concepts, up to 500 signs each -; read out it is whole. On a low viewport it stands at the page's end. It
 * tells its height, by which what the keyboard goes to keeps clear of it.
 */
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import { t } from "@/i18n/de";

const props = defineProps<{ said: string; /** Whether there are decisions to lead to. */ link: boolean }>();
const emit = defineEmits<{ height: [pixels: number] }>();

const box = ref<HTMLElement | null>(null);
const text = ref<HTMLElement | null>(null);
const open = ref(false);
const cut = ref(false);
let observer: ResizeObserver | null = null;

function measure(): void {
  emit("height", box.value?.offsetHeight ?? 0);
  if (text.value && !open.value) cut.value = text.value.scrollHeight > text.value.clientHeight;
}

// each text begins shortened
watch(
  () => props.said,
  () => (open.value = false),
);
// the text may be cut without the box changing its size
watch([() => props.said, open], measure, { flush: "post" });
onMounted(() => {
  observer = new ResizeObserver(measure);
  if (box.value) observer.observe(box.value);
});
onBeforeUnmount(() => observer?.disconnect());
</script>

<template>
  <div ref="box" class="concept-said" :class="{ 'concept-said--shown': said }">
    <!-- in the page from the start, so the first decision is heard -->
    <p ref="text" role="status" class="concept-said__text" :class="{ 'concept-said__text--open': open }" data-test="said">{{ said }}</p>
    <button v-if="cut" type="button" class="btn btn-sm secondary" :aria-expanded="open" @click="open = !open">
      {{ open ? t("conceptReview.said.less") : t("conceptReview.said.whole") }}
    </button>
    <a v-if="link" class="section-link" href="#concept-decisions">{{ t("conceptReview.said.toDecisions") }}</a>
    <!-- what a page offers beside it, as the way back -->
    <slot v-if="said" />
  </div>
</template>

<style scoped>
.concept-said__text {
  display: -webkit-box;
  min-inline-size: 0;
  margin: 0;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}

.concept-said__text--open {
  display: block;
  overflow: visible;
}

.concept-said--shown {
  position: sticky;
  inset-block-end: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 var(--space-2);
  max-block-size: 40vh;
  padding: var(--space-1) var(--space-2);
  overflow-y: auto;
  border-block-start: 1px solid var(--border);
  background: var(--surface);
}

@media (max-height: 479.98px) {
  .concept-said--shown {
    position: static;
    max-block-size: none;
  }
}
</style>
