<script setup lang="ts">
/**
 * What is known of a register entry that began as a seed's candidate, on the entry's page: what the dataset or the
 * land's research said of the curriculum, what the check found at its address, and the access notes of its land,
 * school form and subject.
 */
import { MIB, type SeedFields, type SourceDetail } from "@/api";
import { LOCALE, messages, momentFormat, t } from "@/i18n/de";
import { isWebAddress } from "@/readableAddress";
import { word } from "@/registerWords";

defineProps<{ source: SourceDetail }>();

const megabytes = new Intl.NumberFormat(LOCALE, { style: "unit", unit: "megabyte", maximumFractionDigits: 1 });
const kilobytes = new Intl.NumberFormat(LOCALE, { style: "unit", unit: "kilobyte", maximumFractionDigits: 0 });

/** A file's size as the upload limit counts it: MB of 2^20 bytes, below one a kB of 1024. */
function size(bytes: number): string {
  return bytes >= MIB ? megabytes.format(bytes / MIB) : kilobytes.format(bytes / 1024);
}

function grades(seed: SeedFields): string | null {
  const { grade_from: from, grade_to: to } = seed;
  if (from === null && to === null) return null;
  // one grade, or one end only: the grade itself
  if (from === null || to === null || from === to) return String(from ?? to);
  return t("entryPage.seed.gradeRange", { from, to });
}
</script>

<template>
  <section v-if="source.seed" class="candidate__section" aria-labelledby="source-seed">
    <h2 id="source-seed">{{ t("entryPage.seed.heading") }}</h2>
    <dl class="facts">
      <dt>{{ t("entryPage.seed.dataset") }}</dt>
      <dd>{{ word(messages.sources.provenance, source.seed.dataset) }}</dd>
      <template v-if="source.seed.school_form">
        <dt>{{ t("entryPage.seed.schoolForm") }}</dt>
        <dd>{{ source.seed.school_form }}</dd>
      </template>
      <template v-if="source.seed.stage">
        <dt>{{ t("entryPage.seed.stage") }}</dt>
        <dd>{{ source.seed.stage }}</dd>
      </template>
      <template v-if="source.seed.subject">
        <dt>{{ t("entryPage.seed.subject") }}</dt>
        <dd>{{ source.seed.subject }}</dd>
      </template>
      <template v-if="grades(source.seed)">
        <dt>{{ t("entryPage.seed.grades") }}</dt>
        <dd>{{ grades(source.seed) }}</dd>
      </template>
      <template v-if="source.seed.binding">
        <dt>{{ t("entryPage.seed.binding") }}</dt>
        <dd>{{ source.seed.binding }}</dd>
      </template>
      <template v-if="isWebAddress(source.seed.archive_url)">
        <dt>{{ t("entryPage.seed.archive") }}</dt>
        <dd>
          <a :href="source.seed.archive_url" rel="noreferrer">{{ t("entryPage.seed.archiveOpen") }}</a>
        </dd>
      </template>
      <template v-if="source.seed.evidence">
        <dt>{{ t("entryPage.seed.evidence") }}</dt>
        <dd>{{ word(messages.entryPage.evidence, source.seed.evidence) }}</dd>
      </template>
    </dl>
  </section>

  <section v-if="source.seed || source.check" class="candidate__section" aria-labelledby="source-check">
    <h2 id="source-check">{{ t("entryPage.check.heading") }}</h2>
    <dl v-if="source.check" class="facts">
      <dt>{{ t("entryPage.check.outcome") }}</dt>
      <dd>{{ word(messages.entryPage.outcome, source.check.outcome) }}</dd>
      <template v-if="source.check.status_code !== null">
        <dt>{{ t("entryPage.check.statusCode") }}</dt>
        <dd>{{ source.check.status_code }}</dd>
      </template>
      <template v-if="source.check.detected_type">
        <dt>{{ t("entryPage.check.kind") }}</dt>
        <dd>{{ word(messages.entryPage.kind, source.check.detected_type) }}</dd>
      </template>
      <template v-if="source.check.size !== null">
        <dt>{{ t("entryPage.check.size") }}</dt>
        <dd>{{ size(source.check.size) }}</dd>
      </template>
      <dt>{{ t("entryPage.check.checkedAt") }}</dt>
      <dd>
        <time :datetime="source.check.checked_at">{{ momentFormat.format(new Date(source.check.checked_at)) }}</time>
      </dd>
    </dl>
    <p v-else class="candidate__none">{{ t("entryPage.check.none") }}</p>
  </section>

  <section v-if="source.seed" class="candidate__section" aria-labelledby="source-notes">
    <h2 id="source-notes">{{ t("entryPage.notes.heading") }}</h2>
    <p class="candidate__lead">{{ t("entryPage.notes.intro") }}</p>
    <ul v-if="source.access_notes.length" class="notes">
      <li v-for="(note, index) in source.access_notes" :key="index" class="note card">
        <!-- a note that is its address alone (an archived copy) is said once, as the link -->
        <p v-if="note.text !== note.url" class="note__text">{{ note.text }}</p>
        <ul v-if="note.categories.length" class="note__categories">
          <li v-for="category in note.categories" :key="category" class="status-badge neutral">{{ category }}</li>
        </ul>
        <p v-if="isWebAddress(note.url)" class="note__address">
          <a :href="note.url" rel="noreferrer"><bdi>{{ note.url }}</bdi></a>
        </p>
      </li>
    </ul>
    <p v-else class="candidate__none">{{ t("entryPage.notes.none") }}</p>
  </section>
</template>

<style scoped>
.candidate__section {
  margin-block-end: var(--space-4);
}

.candidate__lead,
.candidate__none {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-2);
}

.notes {
  display: grid;
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}

.note {
  margin: 0;
}

.note__text {
  margin: 0 0 var(--space-1);
}

.note__categories {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-0);
  margin: 0 0 var(--space-1);
  padding: 0;
  list-style: none;
}

.note__address {
  margin: 0;
  overflow-wrap: anywhere; /* a long address breaks rather than pushing the page sideways at 320px */
  font-size: var(--step--1);
}

/* small type, so a target of 24 px of its own (WCAG 2.5.8) */
.note__address a {
  display: inline-block;
  padding-block: var(--space-0);
}
</style>
