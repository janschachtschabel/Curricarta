<script setup lang="ts">
/**
 * A document's facts on its page (DocumentView.vue): what sector and Länder it is for, who issued it as which edition, the ways to its entry in the
 * register - none where the account does not see that (`sourceHidden`) - and to the original, and when it was made.
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { CurriculumDocument } from "@/api";
import OriginalLink from "@/components/OriginalLink.vue";
import { messages, momentFormat, t } from "@/i18n/de";
import { isWebAddress } from "@/readableAddress";
import { word } from "@/registerWords";

const props = defineProps<{ document: CurriculumDocument; sourceHidden: boolean }>();

const regions = computed(() => props.document.regions.map((code) => word(messages.sources.countries, code)).join(", "));
// with the wording withheld the note at the top names it (WithheldNote)
const original = computed(() => props.document.wording === "full" && isWebAddress(props.document.origin_url));
</script>

<template>
  <section aria-labelledby="document-facts">
    <h2 id="document-facts" tabindex="-1">{{ t("documents.page.facts.heading") }}</h2>
    <dl class="facts">
      <dt>{{ t("documents.page.facts.sector") }}</dt>
      <dd>{{ word(messages.documents.sectors, document.sector) }}</dd>
      <dt>{{ t("documents.page.facts.regions") }}</dt>
      <dd>{{ regions || t("documents.page.noRegions") }}</dd>
      <dt>{{ t("documents.page.edition.issuer") }}</dt>
      <dd><bdi>{{ document.issuer || t("documents.page.edition.none") }}</bdi></dd>
      <dt>{{ t("documents.page.edition.edition") }}</dt>
      <dd><bdi>{{ document.edition || t("documents.page.edition.none") }}</bdi><template v-if="document.revision > 1">{{ t("curricula.editionRevision", { revision: document.revision }) }}</template></dd>
      <dt>{{ t("documents.page.facts.source") }}</dt>
      <dd>
        <span v-if="sourceHidden" data-test="document-source">{{ t("documents.page.sourceHidden") }}</span>
        <RouterLink v-else data-test="document-source" :to="{ name: 'source', params: { id: document.source_id } }">
          {{ t("documents.page.sourceLink") }}
        </RouterLink>
      </dd>
      <template v-if="original">
        <dt>{{ t("documents.page.facts.original") }}</dt>
        <dd><OriginalLink :address="document.origin_url" /></dd>
      </template>
      <dt>{{ t("documents.page.facts.created") }}</dt>
      <dd><time :datetime="document.created_at">{{ momentFormat.format(new Date(document.created_at)) }}</time></dd>
    </dl>
  </section>
</template>
