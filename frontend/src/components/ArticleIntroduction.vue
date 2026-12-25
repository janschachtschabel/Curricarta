<script setup lang="ts">
/**
 * What the German Wikipedia's article about an entry says first (plan M3d B4), cited: set apart from the page's own
 * words, and below it always the article, that it is an excerpt and of what day, its authors and its licence. All of
 * it is text, and ends as the server gave it. Its addresses are links: nothing is asked of Wikipedia before one is
 * followed. Beside an entry that is not the same as the concept, or nearly, it says that it does not explain that.
 */
import { computed } from "vue";

import type { Introduction } from "@/api";
import { CLOSE, EXACT } from "@/alignmentWords";
import AppIcon from "@/components/AppIcon.vue";
import { dayFormat, t } from "@/i18n/de";
import { quoted } from "@/interpretationWords";
import { authorsAddress } from "@/introductionWords";

const props = defineProps<{ introduction: Introduction; /** What the entry is to the concept; none where that is not told. */ relation?: string }>();

const title = computed(() => quoted(props.introduction.title));
const day = computed(() => dayFormat.format(Date.parse(props.introduction.released_on)));
const notConcept = computed(() => props.relation !== undefined && props.relation !== EXACT && props.relation !== CLOSE);
</script>

<template>
  <figure class="article-introduction">
    <blockquote :cite="introduction.url"><bdi>{{ introduction.text }}</bdi></blockquote>
    <p v-if="notConcept">{{ t("alignments.introduction.notConcept") }}</p>
    <figcaption>
      {{ t("alignments.introduction.excerpt") }}
      <a :href="introduction.url" target="_blank" rel="noopener noreferrer"
        ><span class="visually-hidden">{{ t("alignments.introduction.article") }}</span> {{ title }} <AppIcon name="newTab" /> <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span></a
      >
      {{ t("alignments.introduction.of", { day }) }}
      <a :href="authorsAddress(introduction)" target="_blank" rel="noopener noreferrer"
        >{{ t("alignments.introduction.authors") }}
        <!-- a list holds many links that say the same -->
        <span class="visually-hidden">{{ t("alignments.introduction.ofArticle", { title }) }}</span> <AppIcon name="newTab" />
        <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span></a
      >.
      {{ t("alignments.introduction.license") }}
      <a :href="introduction.license_url" target="_blank" rel="noopener noreferrer"
        >{{ introduction.license }} <AppIcon name="newTab" /> <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span></a
      >
    </figcaption>
  </figure>
</template>

<style scoped>
/* Another's words: a line beside them, not the wash alone. */
.article-introduction {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
  margin: 0;
  padding: var(--space-1) var(--space-2);
  border-inline-start: 2px solid var(--control-border);
  background: var(--surface-subtle);
  overflow-wrap: anywhere;
}

.article-introduction blockquote,
.article-introduction p {
  margin: 0;
}

.article-introduction figcaption {
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
