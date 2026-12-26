<script setup lang="ts">
/** How the search in the wording fits words, and what it does not find (plan M4 A5; backend app/db/wording_search.py). */
import { RouterLink } from "vue-router";

import { t } from "@/i18n/de";

const RULES = ["stems", "begun", "compounds"] as const;
</script>

<template>
  <section class="search-help" aria-labelledby="search-help">
    <h2 id="search-help">{{ t("wordingSearch.help.heading") }}</h2>
    <ul>
      <li>
        {{ t("wordingSearch.help.wording") }} <RouterLink :to="{ name: 'documents' }">{{ t("wordingSearch.help.toCurricula") }}</RouterLink>
      </li>
      <li v-for="rule in RULES" :key="rule">{{ t(`wordingSearch.help.${rule}`) }}</li>
    </ul>
  </section>
</template>

<style scoped>
.search-help {
  max-width: var(--reading-width);
  margin-block-start: var(--space-3);
  color: var(--text-muted);
  font-size: var(--step--1);
}

.search-help h2 {
  margin: 0 0 var(--space-0);
  color: var(--text);
  font-size: var(--step-0);
}

.search-help ul {
  margin: 0;
  padding-inline-start: var(--space-2);
}
</style>
